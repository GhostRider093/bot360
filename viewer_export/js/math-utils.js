/**
 * MATH UTILITIES - Viewer 360° Pro
 * Fonctions mathématiques optimisées pour le rendu 3D
 */

const MathUtils = {
    // Conversion degrés <-> radians
    degToRad: (degrees) => degrees * Math.PI / 180,
    radToDeg: (radians) => radians * 180 / Math.PI,

    // Clamp une valeur entre min et max
    clamp: (value, min, max) => Math.max(min, Math.min(max, value)),

    // Interpolation linéaire
    lerp: (a, b, t) => a + (b - a) * t,

    // Interpolation smooth (ease in-out)
    smoothstep: (a, b, t) => {
        t = MathUtils.clamp((t - a) / (b - a), 0, 1);
        return t * t * (3 - 2 * t);
    },

    /**
     * Crée une matrice de projection perspective
     * @param {number} fov - Field of view en degrés
     * @param {number} aspect - Ratio largeur/hauteur
     * @param {number} near - Plan proche
     * @param {number} far - Plan lointain
     * @returns {Float32Array} Matrice 4x4
     */
    createPerspectiveMatrix: (fov, aspect, near, far) => {
        const f = 1.0 / Math.tan(MathUtils.degToRad(fov) / 2);
        const nf = 1 / (near - far);
        
        return new Float32Array([
            f / aspect, 0, 0, 0,
            0, f, 0, 0,
            0, 0, (far + near) * nf, -1,
            0, 0, (2 * far * near) * nf, 0
        ]);
    },

    /**
     * Crée une matrice de rotation combinée (yaw + pitch)
     * @param {number} yaw - Rotation horizontale en radians
     * @param {number} pitch - Rotation verticale en radians
     * @returns {Float32Array} Matrice 4x4
     */
    createRotationMatrix: (yaw, pitch) => {
        const cy = Math.cos(yaw);
        const sy = Math.sin(yaw);
        const cp = Math.cos(pitch);
        const sp = Math.sin(pitch);

        // Rotation Y (yaw) * Rotation X (pitch)
        return new Float32Array([
            cy, 0, -sy, 0,
            sy * sp, cp, cy * sp, 0,
            sy * cp, -sp, cy * cp, 0,
            0, 0, 0, 1
        ]);
    },

    /**
     * Multiplie deux matrices 4x4
     */
    multiplyMatrices: (a, b) => {
        const result = new Float32Array(16);
        for (let i = 0; i < 4; i++) {
            for (let j = 0; j < 4; j++) {
                result[i * 4 + j] = 
                    a[i * 4 + 0] * b[0 * 4 + j] +
                    a[i * 4 + 1] * b[1 * 4 + j] +
                    a[i * 4 + 2] * b[2 * 4 + j] +
                    a[i * 4 + 3] * b[3 * 4 + j];
            }
        }
        return result;
    },

    /**
     * Crée une matrice identité
     */
    createIdentityMatrix: () => {
        return new Float32Array([
            1, 0, 0, 0,
            0, 1, 0, 0,
            0, 0, 1, 0,
            0, 0, 0, 1
        ]);
    }
};

// Export pour utilisation globale
window.MathUtils = MathUtils;
