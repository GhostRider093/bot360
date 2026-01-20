/**
 * CONTROLS - Viewer 360° Pro
 * Gestion des interactions utilisateur avec inertie fluide
 */

class ViewerControls {
    constructor(element, options = {}) {
        this.element = element;
        
        // Configuration par défaut optimisée pour l'immobilier
        this.config = {
            // FOV (Field of View)
            fov: options.fov || 90,
            fovMin: options.fovMin || 30,
            fovMax: options.fovMax || 120,
            
            // Sensibilité
            mouseSensitivity: options.mouseSensitivity || 0.15,
            touchSensitivity: options.touchSensitivity || 0.25,
            zoomSensitivity: options.zoomSensitivity || 0.5,
            
            // Inertie (pour fluidité)
            inertia: options.inertia || 0.92,
            inertiaDamping: options.inertiaDamping || 0.95,
            
            // Limites de rotation verticale
            pitchMin: options.pitchMin || -Math.PI / 2 + 0.1,
            pitchMax: options.pitchMax || Math.PI / 2 - 0.1
        };
        
        // État actuel
        this.state = {
            yaw: 0,           // Rotation horizontale
            pitch: 0,         // Rotation verticale
            fov: this.config.fov,
            
            // Vélocité pour inertie
            velocityYaw: 0,
            velocityPitch: 0,
            
            // État du drag
            isDragging: false,
            lastX: 0,
            lastY: 0,
            
            // Touch
            lastTouchDistance: 0
        };
        
        this.bindEvents();
    }

    /**
     * Attacher tous les événements
     */
    bindEvents() {
        // Mouse events
        this.element.addEventListener('mousedown', this.onMouseDown.bind(this));
        window.addEventListener('mousemove', this.onMouseMove.bind(this));
        window.addEventListener('mouseup', this.onMouseUp.bind(this));
        
        // Wheel (zoom)
        this.element.addEventListener('wheel', this.onWheel.bind(this), { passive: false });
        
        // Touch events
        this.element.addEventListener('touchstart', this.onTouchStart.bind(this), { passive: false });
        this.element.addEventListener('touchmove', this.onTouchMove.bind(this), { passive: false });
        this.element.addEventListener('touchend', this.onTouchEnd.bind(this));
        
        // Empêcher le menu contextuel
        this.element.addEventListener('contextmenu', e => e.preventDefault());
    }

    // ==========================================
    // MOUSE EVENTS
    // ==========================================
    
    onMouseDown(e) {
        if (e.button !== 0) return;  // Seulement clic gauche
        
        this.state.isDragging = true;
        this.state.lastX = e.clientX;
        this.state.lastY = e.clientY;
        
        // Arrêter l'inertie quand on commence à drag
        this.state.velocityYaw = 0;
        this.state.velocityPitch = 0;
    }

    onMouseMove(e) {
        if (!this.state.isDragging) return;
        
        const deltaX = e.clientX - this.state.lastX;
        const deltaY = e.clientY - this.state.lastY;
        
        // Calculer la rotation basée sur le FOV actuel
        const fovFactor = this.state.fov / 90;
        
        // Appliquer la rotation avec sensibilité ajustée
        const rotationX = deltaX * this.config.mouseSensitivity * fovFactor * 0.01;
        const rotationY = deltaY * this.config.mouseSensitivity * fovFactor * 0.01;
        
        this.rotate(-rotationX, -rotationY);
        
        // Stocker la vélocité pour l'inertie
        this.state.velocityYaw = -rotationX;
        this.state.velocityPitch = -rotationY;
        
        this.state.lastX = e.clientX;
        this.state.lastY = e.clientY;
    }

    onMouseUp(e) {
        this.state.isDragging = false;
    }

    // ==========================================
    // WHEEL EVENT (ZOOM)
    // ==========================================
    
    onWheel(e) {
        e.preventDefault();
        
        const delta = e.deltaY > 0 ? 1 : -1;
        const zoomAmount = delta * this.config.zoomSensitivity * 5;
        
        this.zoom(zoomAmount);
    }

    // ==========================================
    // TOUCH EVENTS
    // ==========================================
    
    onTouchStart(e) {
        e.preventDefault();
        
        if (e.touches.length === 1) {
            // Un doigt = rotation
            this.state.isDragging = true;
            this.state.lastX = e.touches[0].clientX;
            this.state.lastY = e.touches[0].clientY;
            
            this.state.velocityYaw = 0;
            this.state.velocityPitch = 0;
            
        } else if (e.touches.length === 2) {
            // Deux doigts = pinch zoom
            this.state.isDragging = false;
            this.state.lastTouchDistance = this.getTouchDistance(e.touches);
        }
    }

    onTouchMove(e) {
        e.preventDefault();
        
        if (e.touches.length === 1 && this.state.isDragging) {
            const deltaX = e.touches[0].clientX - this.state.lastX;
            const deltaY = e.touches[0].clientY - this.state.lastY;
            
            const fovFactor = this.state.fov / 90;
            const rotationX = deltaX * this.config.touchSensitivity * fovFactor * 0.01;
            const rotationY = deltaY * this.config.touchSensitivity * fovFactor * 0.01;
            
            this.rotate(-rotationX, -rotationY);
            
            this.state.velocityYaw = -rotationX;
            this.state.velocityPitch = -rotationY;
            
            this.state.lastX = e.touches[0].clientX;
            this.state.lastY = e.touches[0].clientY;
            
        } else if (e.touches.length === 2) {
            // Pinch zoom
            const currentDistance = this.getTouchDistance(e.touches);
            const delta = this.state.lastTouchDistance - currentDistance;
            
            this.zoom(delta * 0.1);
            
            this.state.lastTouchDistance = currentDistance;
        }
    }

    onTouchEnd(e) {
        if (e.touches.length === 0) {
            this.state.isDragging = false;
        }
    }

    /**
     * Calculer la distance entre deux touches
     */
    getTouchDistance(touches) {
        const dx = touches[0].clientX - touches[1].clientX;
        const dy = touches[0].clientY - touches[1].clientY;
        return Math.sqrt(dx * dx + dy * dy);
    }

    // ==========================================
    // ACTIONS
    // ==========================================

    /**
     * Appliquer une rotation
     */
    rotate(yawDelta, pitchDelta) {
        this.state.yaw += yawDelta;
        this.state.pitch += pitchDelta;
        
        // Limiter le pitch pour ne pas retourner la caméra
        this.state.pitch = MathUtils.clamp(
            this.state.pitch,
            this.config.pitchMin,
            this.config.pitchMax
        );
        
        // Normaliser le yaw
        while (this.state.yaw > Math.PI) this.state.yaw -= 2 * Math.PI;
        while (this.state.yaw < -Math.PI) this.state.yaw += 2 * Math.PI;
    }

    /**
     * Appliquer un zoom (modifier le FOV)
     */
    zoom(delta) {
        this.state.fov += delta;
        this.state.fov = MathUtils.clamp(
            this.state.fov,
            this.config.fovMin,
            this.config.fovMax
        );
    }

    /**
     * Mettre à jour le FOV directement
     */
    setFov(fov) {
        this.state.fov = MathUtils.clamp(fov, this.config.fovMin, this.config.fovMax);
    }

    /**
     * Mise à jour appelée à chaque frame pour l'inertie
     */
    update() {
        if (!this.state.isDragging) {
            // Appliquer l'inertie
            if (Math.abs(this.state.velocityYaw) > 0.0001 || 
                Math.abs(this.state.velocityPitch) > 0.0001) {
                
                this.rotate(this.state.velocityYaw, this.state.velocityPitch);
                
                // Amortir la vélocité
                this.state.velocityYaw *= this.config.inertiaDamping;
                this.state.velocityPitch *= this.config.inertiaDamping;
            }
        }
    }

    /**
     * Obtenir l'état actuel
     */
    getState() {
        return {
            yaw: this.state.yaw,
            pitch: this.state.pitch,
            fov: this.state.fov
        };
    }

    /**
     * Définir la position initiale
     */
    setPosition(yaw, pitch) {
        this.state.yaw = yaw;
        this.state.pitch = MathUtils.clamp(pitch, this.config.pitchMin, this.config.pitchMax);
    }
}

window.ViewerControls = ViewerControls;
