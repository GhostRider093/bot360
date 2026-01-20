/**
 * WEBGL ENGINE - Viewer 360° Pro
 * Moteur de rendu WebGL from scratch
 */

class WebGLEngine {
    constructor(canvas) {
        this.canvas = canvas;
        this.gl = null;
        this.program = null;
        this.textures = {};
        this.buffers = {};
        this.uniforms = {};
        this.attributes = {};
        
        this.init();
    }

    /**
     * Initialisation du contexte WebGL
     */
    init() {
        // Essayer WebGL 2 d'abord, puis WebGL 1
        this.gl = this.canvas.getContext('webgl2', {
            alpha: false,
            antialias: true,
            powerPreference: 'high-performance',
            preserveDrawingBuffer: false
        });

        this.isWebGL2 = !!this.gl;

        if (!this.gl) {
            this.gl = this.canvas.getContext('webgl', {
                alpha: false,
                antialias: true,
                powerPreference: 'high-performance'
            });
        }

        if (!this.gl) {
            throw new Error('WebGL non supporté sur ce navigateur');
        }

        console.log(`WebGL ${this.isWebGL2 ? '2.0' : '1.0'} initialisé`);
        
        // Configuration de base
        const gl = this.gl;
        gl.enable(gl.DEPTH_TEST);
        gl.enable(gl.CULL_FACE);
        gl.cullFace(gl.FRONT);  // On est à l'intérieur de la sphère
        gl.clearColor(0, 0, 0, 1);

        // Extensions pour qualité maximale
        this.loadExtensions();
    }

    /**
     * Charger les extensions WebGL utiles
     */
    loadExtensions() {
        const gl = this.gl;
        
        // Filtrage anisotropique (qualité texture)
        this.extAnisotropic = gl.getExtension('EXT_texture_filter_anisotropic') ||
                              gl.getExtension('WEBKIT_EXT_texture_filter_anisotropic') ||
                              gl.getExtension('MOZ_EXT_texture_filter_anisotropic');
        
        if (this.extAnisotropic) {
            this.maxAnisotropy = gl.getParameter(this.extAnisotropic.MAX_TEXTURE_MAX_ANISOTROPY_EXT);
            console.log(`Filtrage anisotropique: ${this.maxAnisotropy}x`);
        }

        // Textures float pour HDR éventuel
        this.extFloat = gl.getExtension('OES_texture_float');
        this.extFloatLinear = gl.getExtension('OES_texture_float_linear');
    }

    /**
     * Compiler un shader
     */
    compileShader(source, type) {
        const gl = this.gl;
        const shader = gl.createShader(type);
        
        // Utiliser le shader tel quel (compatible WebGL 1.0 et 2.0)
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
            const error = gl.getShaderInfoLog(shader);
            gl.deleteShader(shader);
            throw new Error(`Erreur de compilation shader: ${error}`);
        }
        
        return shader;
    }

    /**
     * Créer le programme shader
     */
    createProgram(vertexSource, fragmentSource) {
        const gl = this.gl;
        
        const vertexShader = this.compileShader(vertexSource, gl.VERTEX_SHADER);
        const fragmentShader = this.compileShader(fragmentSource, gl.FRAGMENT_SHADER);
        
        const program = gl.createProgram();
        gl.attachShader(program, vertexShader);
        gl.attachShader(program, fragmentShader);
        gl.linkProgram(program);
        
        if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
            const error = gl.getProgramInfoLog(program);
            throw new Error(`Erreur de linkage programme: ${error}`);
        }
        
        // Nettoyer les shaders individuels
        gl.deleteShader(vertexShader);
        gl.deleteShader(fragmentShader);
        
        this.program = program;
        gl.useProgram(program);
        
        // Récupérer les locations des uniforms et attributes
        this.cacheLocations();
        
        return program;
    }

    /**
     * Cache les locations pour performance
     */
    cacheLocations() {
        const gl = this.gl;
        const program = this.program;
        
        // Attributes
        this.attributes = {
            position: gl.getAttribLocation(program, 'aPosition'),
            texCoord: gl.getAttribLocation(program, 'aTexCoord')
        };
        
        // Uniforms
        this.uniforms = {
            projectionMatrix: gl.getUniformLocation(program, 'uProjectionMatrix'),
            viewMatrix: gl.getUniformLocation(program, 'uViewMatrix'),
            texture: gl.getUniformLocation(program, 'uTexture'),
            distortionK1: gl.getUniformLocation(program, 'uDistortionK1'),
            distortionK2: gl.getUniformLocation(program, 'uDistortionK2'),
            sharpness: gl.getUniformLocation(program, 'uSharpness'),
            resolution: gl.getUniformLocation(program, 'uResolution')
        };
    }

    /**
     * Créer la géométrie de la sphère
     * @param {number} radius - Rayon de la sphère
     * @param {number} segments - Nombre de segments (qualité)
     */
    createSphereGeometry(radius = 1, segments = 64) {
        const gl = this.gl;
        
        const positions = [];
        const texCoords = [];
        const indices = [];
        
        // Générer les vertices
        for (let lat = 0; lat <= segments; lat++) {
            const theta = lat * Math.PI / segments;
            const sinTheta = Math.sin(theta);
            const cosTheta = Math.cos(theta);
            
            for (let lon = 0; lon <= segments; lon++) {
                const phi = lon * 2 * Math.PI / segments;
                const sinPhi = Math.sin(phi);
                const cosPhi = Math.cos(phi);
                
                // Position sur la sphère
                const x = radius * sinTheta * cosPhi;
                const y = radius * cosTheta;
                const z = radius * sinTheta * sinPhi;
                
                positions.push(x, y, z);
                
                // Coordonnées UV
                const u = lon / segments;
                const v = lat / segments;
                texCoords.push(u, v);
            }
        }
        
        // Générer les indices des triangles
        for (let lat = 0; lat < segments; lat++) {
            for (let lon = 0; lon < segments; lon++) {
                const first = lat * (segments + 1) + lon;
                const second = first + segments + 1;
                
                indices.push(first, second, first + 1);
                indices.push(second, second + 1, first + 1);
            }
        }
        
        // Créer les buffers
        this.buffers.position = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, this.buffers.position);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(positions), gl.STATIC_DRAW);
        
        this.buffers.texCoord = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, this.buffers.texCoord);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(texCoords), gl.STATIC_DRAW);
        
        this.buffers.index = gl.createBuffer();
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.buffers.index);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
        
        this.indexCount = indices.length;
        
        console.log(`Sphère créée: ${positions.length / 3} vertices, ${indices.length / 3} triangles`);
    }

    /**
     * Charger une texture depuis une image
     * @param {string} url - URL de l'image
     * @returns {Promise<WebGLTexture>}
     */
    loadTexture(url) {
        return new Promise((resolve, reject) => {
            const gl = this.gl;
            const texture = gl.createTexture();
            const image = new Image();
            
            image.onload = () => {
                gl.bindTexture(gl.TEXTURE_2D, texture);
                
                // Upload de l'image
                gl.texImage2D(
                    gl.TEXTURE_2D,
                    0,
                    gl.RGBA,
                    gl.RGBA,
                    gl.UNSIGNED_BYTE,
                    image
                );
                
                // Vérifier si les dimensions sont des puissances de 2
                const isPowerOf2 = (value) => (value & (value - 1)) === 0;
                const canMipmap = isPowerOf2(image.width) && isPowerOf2(image.height);
                
                // Paramètres de filtrage HAUTE QUALITÉ
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
                
                if (canMipmap) {
                    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
                    gl.generateMipmap(gl.TEXTURE_2D);
                } else {
                    // Sans mipmaps pour les dimensions non-puissance de 2
                    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
                }
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
                
                // Appliquer le filtrage anisotropique si disponible
                if (this.extAnisotropic) {
                    gl.texParameterf(
                        gl.TEXTURE_2D,
                        this.extAnisotropic.TEXTURE_MAX_ANISOTROPY_EXT,
                        this.maxAnisotropy
                    );
                }
                
                this.textures.panorama = texture;
                console.log(`Texture chargée: ${image.width}x${image.height}`);
                
                resolve(texture);
            };
            
            image.onerror = () => {
                reject(new Error(`Impossible de charger l'image: ${url}`));
            };
            
            // Permettre le chargement cross-origin
            image.crossOrigin = 'anonymous';
            image.src = url;
        });
    }

    /**
     * Redimensionner le canvas
     */
    resize() {
        const dpr = window.devicePixelRatio || 1;
        const width = this.canvas.clientWidth * dpr;
        const height = this.canvas.clientHeight * dpr;
        
        if (this.canvas.width !== width || this.canvas.height !== height) {
            this.canvas.width = width;
            this.canvas.height = height;
            this.gl.viewport(0, 0, width, height);
        }
        
        return { width, height, aspect: width / height };
    }

    /**
     * Rendu d'une frame
     */
    render(projectionMatrix, viewMatrix, params = {}) {
        const gl = this.gl;
        
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        
        // Activer le programme
        gl.useProgram(this.program);
        
        // Matrices
        gl.uniformMatrix4fv(this.uniforms.projectionMatrix, false, projectionMatrix);
        gl.uniformMatrix4fv(this.uniforms.viewMatrix, false, viewMatrix);
        
        // Paramètres de distorsion
        gl.uniform1f(this.uniforms.distortionK1, params.distortionK1 || 0);
        gl.uniform1f(this.uniforms.distortionK2, params.distortionK2 || 0);
        gl.uniform1f(this.uniforms.sharpness, params.sharpness || 0);
        gl.uniform2f(this.uniforms.resolution, this.canvas.width, this.canvas.height);
        
        // Texture
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, this.textures.panorama);
        gl.uniform1i(this.uniforms.texture, 0);
        
        // Geometry - Position
        gl.bindBuffer(gl.ARRAY_BUFFER, this.buffers.position);
        gl.enableVertexAttribArray(this.attributes.position);
        gl.vertexAttribPointer(this.attributes.position, 3, gl.FLOAT, false, 0, 0);
        
        // Geometry - TexCoord
        gl.bindBuffer(gl.ARRAY_BUFFER, this.buffers.texCoord);
        gl.enableVertexAttribArray(this.attributes.texCoord);
        gl.vertexAttribPointer(this.attributes.texCoord, 2, gl.FLOAT, false, 0, 0);
        
        // Indices
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.buffers.index);
        
        // Draw!
        gl.drawElements(gl.TRIANGLES, this.indexCount, gl.UNSIGNED_SHORT, 0);
    }
}

window.WebGLEngine = WebGLEngine;
