/**
 * VIEWER 360° PRO - Classe principale
 * Application immobilière haute qualité
 */

class Viewer360 {
    constructor(containerId, options = {}) {
        this.container = document.getElementById(containerId);
        this.canvas = this.container.querySelector('canvas');
        
        if (!this.canvas) {
            throw new Error('Canvas non trouvé dans le container');
        }
        
        // Options par défaut optimisées pour l'immobilier
        this.options = {
            // Image source
            imagePath: options.imagePath || null,
            
            // FOV - Optimisé pour sensation de profondeur
            defaultFov: options.defaultFov || 90,
            minFov: options.minFov || 30,
            maxFov: options.maxFov || 120,
            
            // Position initiale
            initialYaw: options.initialYaw || 0,
            initialPitch: options.initialPitch || 0,
            
            // Correction de distorsion
            distortionK1: options.distortionK1 || 0,
            distortionK2: options.distortionK2 || 0,
            
            // Qualité
            sphereSegments: options.sphereSegments || 64,
            sharpness: options.sharpness || 0,
            
            // Auto-rotation
            autoRotate: options.autoRotate || false,
            autoRotateSpeed: options.autoRotateSpeed || 0.001,
            
            // Callbacks
            onLoad: options.onLoad || null,
            onError: options.onError || null
        };
        
        // Composants
        this.engine = null;
        this.controls = null;
        
        // État
        this.isRunning = false;
        this.lastTime = 0;
        
        // Paramètres de rendu
        this.renderParams = {
            distortionK1: this.options.distortionK1,
            distortionK2: this.options.distortionK2,
            sharpness: this.options.sharpness
        };
    }

    /**
     * Initialiser le viewer
     */
    async init() {
        try {
            // Créer le moteur WebGL
            this.engine = new WebGLEngine(this.canvas);
            
            // Compiler les shaders
            const fragmentShader = this.engine.isWebGL2 
                ? ShaderSources.fragment 
                : ShaderSources.fragmentSimple;
            
            this.engine.createProgram(ShaderSources.vertex, fragmentShader);
            
            // Créer la géométrie de la sphère
            this.engine.createSphereGeometry(1, this.options.sphereSegments);
            
            // Initialiser les contrôles
            this.controls = new ViewerControls(this.canvas, {
                fov: this.options.defaultFov,
                fovMin: this.options.minFov,
                fovMax: this.options.maxFov
            });
            
            // Position initiale
            this.controls.setPosition(
                MathUtils.degToRad(this.options.initialYaw),
                MathUtils.degToRad(this.options.initialPitch)
            );
            
            // Gérer le redimensionnement
            window.addEventListener('resize', () => this.handleResize());
            this.handleResize();
            
            console.log('Viewer 360° initialisé');
            
        } catch (error) {
            console.error('Erreur d\'initialisation:', error);
            if (this.options.onError) {
                this.options.onError(error);
            }
            throw error;
        }
    }

    /**
     * Charger une image panoramique
     */
    async loadPanorama(imagePath) {
        const loadingEl = document.getElementById('loading');
        
        try {
            if (loadingEl) loadingEl.classList.remove('hidden');
            
            await this.engine.loadTexture(imagePath);
            
            if (loadingEl) loadingEl.classList.add('hidden');
            
            if (this.options.onLoad) {
                this.options.onLoad();
            }
            
            console.log('Panorama chargé avec succès');
            
        } catch (error) {
            console.error('Erreur de chargement du panorama:', error);
            if (loadingEl) {
                loadingEl.querySelector('p').textContent = 'Erreur de chargement';
            }
            if (this.options.onError) {
                this.options.onError(error);
            }
            throw error;
        }
    }

    /**
     * Gérer le redimensionnement
     */
    handleResize() {
        this.engine.resize();
    }

    /**
     * Démarrer la boucle de rendu
     */
    start() {
        if (this.isRunning) return;
        
        this.isRunning = true;
        this.lastTime = performance.now();
        this.render();
    }

    /**
     * Arrêter la boucle de rendu
     */
    stop() {
        this.isRunning = false;
    }

    /**
     * Boucle de rendu principale
     */
    render() {
        if (!this.isRunning) return;
        
        const currentTime = performance.now();
        const deltaTime = (currentTime - this.lastTime) / 1000;
        this.lastTime = currentTime;
        
        // Mise à jour des contrôles (inertie)
        this.controls.update();
        
        // Auto-rotation si activée
        if (this.options.autoRotate && !this.controls.state.isDragging) {
            this.controls.rotate(this.options.autoRotateSpeed, 0);
        }
        
        // Obtenir l'état actuel
        const state = this.controls.getState();
        
        // Calculer les matrices
        const { aspect } = this.engine.resize();
        const projectionMatrix = MathUtils.createPerspectiveMatrix(
            state.fov,
            aspect,
            0.1,
            100
        );
        const viewMatrix = MathUtils.createRotationMatrix(state.yaw, state.pitch);
        
        // Rendu
        this.engine.render(projectionMatrix, viewMatrix, this.renderParams);
        
        // Prochaine frame
        requestAnimationFrame(() => this.render());
    }

    // ==========================================
    // API PUBLIQUE
    // ==========================================

    /**
     * Définir le FOV
     */
    setFov(fov) {
        this.controls.setFov(fov);
    }

    /**
     * Obtenir le FOV actuel
     */
    getFov() {
        return this.controls.getState().fov;
    }

    /**
     * Définir la correction de distorsion
     */
    setDistortion(k1, k2 = 0) {
        this.renderParams.distortionK1 = k1;
        this.renderParams.distortionK2 = k2;
    }

    /**
     * Définir la netteté
     */
    setSharpness(value) {
        this.renderParams.sharpness = value;
    }

    /**
     * Regarder vers une direction
     */
    lookAt(yawDeg, pitchDeg, animate = true) {
        const yaw = MathUtils.degToRad(yawDeg);
        const pitch = MathUtils.degToRad(pitchDeg);
        
        if (animate) {
            // Animation fluide vers la cible
            this.animateTo(yaw, pitch);
        } else {
            this.controls.setPosition(yaw, pitch);
        }
    }

    /**
     * Animation vers une position
     */
    animateTo(targetYaw, targetPitch, duration = 1000) {
        const startYaw = this.controls.state.yaw;
        const startPitch = this.controls.state.pitch;
        const startTime = performance.now();
        
        const animate = () => {
            const elapsed = performance.now() - startTime;
            const t = Math.min(elapsed / duration, 1);
            
            // Easing (ease-out)
            const eased = 1 - Math.pow(1 - t, 3);
            
            const currentYaw = MathUtils.lerp(startYaw, targetYaw, eased);
            const currentPitch = MathUtils.lerp(startPitch, targetPitch, eased);
            
            this.controls.setPosition(currentYaw, currentPitch);
            
            if (t < 1) {
                requestAnimationFrame(animate);
            }
        };
        
        animate();
    }

    /**
     * Activer/désactiver l'auto-rotation
     */
    setAutoRotate(enabled, speed = 0.001) {
        this.options.autoRotate = enabled;
        this.options.autoRotateSpeed = speed;
    }

    /**
     * Obtenir la position actuelle
     */
    getPosition() {
        const state = this.controls.getState();
        return {
            yaw: MathUtils.radToDeg(state.yaw),
            pitch: MathUtils.radToDeg(state.pitch),
            fov: state.fov
        };
    }

    /**
     * Détruire le viewer et libérer les ressources
     */
    destroy() {
        this.stop();
        // Le garbage collector s'occupera du reste
        console.log('Viewer 360° détruit');
    }
}

window.Viewer360 = Viewer360;
