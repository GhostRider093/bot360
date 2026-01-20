/**
 * SHADER SOURCES - Viewer 360° Pro
 * Shaders GLSL compatibles WebGL 1.0 et 2.0
 */

const ShaderSources = {
    
    // ============================================
    // VERTEX SHADER
    // ============================================
    vertex: `
        attribute vec3 aPosition;
        attribute vec2 aTexCoord;
        
        uniform mat4 uProjectionMatrix;
        uniform mat4 uViewMatrix;
        
        varying vec2 vTexCoord;
        varying vec3 vPosition;
        
        void main() {
            vTexCoord = aTexCoord;
            vPosition = aPosition;
            
            gl_Position = uProjectionMatrix * uViewMatrix * vec4(aPosition, 1.0);
        }
    `,

    // ============================================
    // FRAGMENT SHADER - Compatible WebGL 1.0
    // ============================================
    fragment: `
        precision highp float;
        
        uniform sampler2D uTexture;
        uniform float uDistortionK1;
        uniform float uDistortionK2;
        
        varying vec2 vTexCoord;
        varying vec3 vPosition;
        
        const float PI = 3.14159265359;
        
        /**
         * Conversion coordonnées 3D sphère -> UV équirectangulaire
         */
        vec2 sphereToEquirectangular(vec3 pos) {
            vec3 n = normalize(pos);
            
            float longitude = atan(n.z, n.x);
            float latitude = asin(clamp(n.y, -1.0, 1.0));
            
            vec2 uv;
            uv.x = (longitude / PI + 1.0) * 0.5;
            uv.y = (latitude / (PI * 0.5) + 1.0) * 0.5;
            
            return uv;
        }
        
        /**
         * Correction de distorsion radiale
         */
        vec2 correctDistortion(vec2 uv, float k1, float k2) {
            vec2 center = vec2(0.5, 0.5);
            vec2 delta = uv - center;
            
            float r2 = dot(delta, delta);
            float r4 = r2 * r2;
            
            float factor = 1.0 + k1 * r2 + k2 * r4;
            
            return center + delta * factor;
        }
        
        void main() {
            vec2 uv = sphereToEquirectangular(vPosition);
            
            uv = correctDistortion(uv, uDistortionK1, uDistortionK2);
            
            uv.x = fract(uv.x);
            uv.y = clamp(uv.y, 0.001, 0.999);
            
            gl_FragColor = texture2D(uTexture, uv);
        }
    `,

    // Version identique pour fallback
    fragmentSimple: `
        precision highp float;
        
        uniform sampler2D uTexture;
        uniform float uDistortionK1;
        uniform float uDistortionK2;
        
        varying vec2 vTexCoord;
        varying vec3 vPosition;
        
        const float PI = 3.14159265359;
        
        vec2 sphereToEquirectangular(vec3 pos) {
            vec3 n = normalize(pos);
            float longitude = atan(n.z, n.x);
            float latitude = asin(clamp(n.y, -1.0, 1.0));
            
            vec2 uv;
            uv.x = (longitude / PI + 1.0) * 0.5;
            uv.y = (latitude / (PI * 0.5) + 1.0) * 0.5;
            
            return uv;
        }
        
        vec2 correctDistortion(vec2 uv, float k1, float k2) {
            vec2 center = vec2(0.5, 0.5);
            vec2 delta = uv - center;
            float r2 = dot(delta, delta);
            float r4 = r2 * r2;
            float factor = 1.0 + k1 * r2 + k2 * r4;
            return center + delta * factor;
        }
        
        void main() {
            vec2 uv = sphereToEquirectangular(vPosition);
            uv = correctDistortion(uv, uDistortionK1, uDistortionK2);
            uv.x = fract(uv.x);
            uv.y = clamp(uv.y, 0.001, 0.999);
            
            gl_FragColor = texture2D(uTexture, uv);
        }
    `
};

window.ShaderSources = ShaderSources;
