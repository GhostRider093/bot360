/**
 * MAIN - Point d'entrée de l'application
 * Viewer 360° Pro pour l'immobilier
 */

// Configuration
const CONFIG = {
    // Chemin vers le panorama (à adapter)
    panoramaPath: '../blended_corrected.tif',
    
    // FOV élargi pour avoir une zone frontale plus large (limites adaptées au zoom)
    defaultFov: 110,
    minFov: 40,
    maxFov: 130,
    
    // Correction de distorsion (ajuster selon l'appareil photo)
    // Valeurs négatives = correction barrel (grand angle)
    // Valeurs positives = correction pincushion
    distortionK1: 0,
    distortionK2: 0
};

// Instance globale du viewer
let viewer = null;

/**
 * Initialisation au chargement de la page
 */
document.addEventListener('DOMContentLoaded', async () => {
    try {
        console.log('=== Viewer 360° Pro - Démarrage ===');
        
        // Créer le viewer
        viewer = new Viewer360('viewer-container', {
            defaultFov: CONFIG.defaultFov,
            minFov: CONFIG.minFov,
            maxFov: CONFIG.maxFov,
            distortionK1: CONFIG.distortionK1,
            distortionK2: CONFIG.distortionK2,
            sphereSegments: 96,  // Haute qualité
            
            onLoad: () => {
                console.log('Panorama prêt!');
            },
            
            onError: (error) => {
                console.error('Erreur:', error);
                alert('Erreur de chargement du panorama. Vérifiez le chemin de l\'image.');
            }
        });
        
        // Initialiser
        await viewer.init();
        
        // Charger le panorama
        // Note: Les navigateurs ne supportent pas nativement le TIFF
        // On doit convertir en JPEG ou PNG
        await loadPanoramaWithFallback();
        
        // Démarrer le rendu
        viewer.start();
        
        // Configurer les contrôles UI
        setupUIControls();
        
        console.log('=== Viewer 360° Pro - Prêt ===');
        
    } catch (error) {
        console.error('Erreur fatale:', error);
    }
});

/**
 * Charger le panorama avec fallback pour différents formats
 */
async function loadPanoramaWithFallback() {
    // Liste des formats à essayer
    const formats = [
        'panorama_180.jpg',       // Original 180° en premier
        'panorama.jpg',           // 360° créé par duplication
        'panorama_mirror.jpg',    // 360° avec effet miroir
    ];
    
    for (const path of formats) {
        try {
            console.log(`Tentative de chargement: ${path}`);
            await viewer.loadPanorama(path);
            console.log(`Succès: ${path}`);
            return;
        } catch (e) {
            console.log(`Échec: ${path}`);
        }
    }
    
    throw new Error('Aucun format d\'image supporté trouvé');
}

/**
 * Configurer les contrôles de l'interface utilisateur
 */
function setupUIControls() {
    // Slider FOV
    const fovSlider = document.getElementById('fov-slider');
    const fovValue = document.getElementById('fov-value');
    
    if (fovSlider) {
        fovSlider.value = CONFIG.defaultFov;
        
        fovSlider.addEventListener('input', (e) => {
            const fov = parseFloat(e.target.value);
            viewer.setFov(fov);
            if (fovValue) fovValue.textContent = Math.round(fov);
        });
        
        // Synchroniser avec le zoom à la molette
        setInterval(() => {
            const currentFov = viewer.getFov();
            if (Math.abs(fovSlider.value - currentFov) > 0.5) {
                fovSlider.value = currentFov;
                if (fovValue) fovValue.textContent = Math.round(currentFov);
            }
        }, 100);
    }
    
    // Slider distorsion
    const distortionSlider = document.getElementById('distortion-slider');
    
    if (distortionSlider) {
        distortionSlider.addEventListener('input', (e) => {
            const value = parseFloat(e.target.value) / 100;
            viewer.setDistortion(value, value * 0.5);
        });
    }
}

/**
 * API globale pour contrôle externe
 */
window.Viewer360API = {
    // Charger un nouveau panorama
    loadPanorama: (path) => viewer.loadPanorama(path),
    
    // Contrôle du FOV
    setFov: (fov) => viewer.setFov(fov),
    getFov: () => viewer.getFov(),
    
    // Contrôle de la position
    lookAt: (yaw, pitch) => viewer.lookAt(yaw, pitch),
    getPosition: () => viewer.getPosition(),
    
    // Correction de distorsion
    setDistortion: (k1, k2) => viewer.setDistortion(k1, k2),
    
    // Auto-rotation
    setAutoRotate: (enabled, speed) => viewer.setAutoRotate(enabled, speed),
    
    // Plein écran
    toggleFullscreen: () => {
        if (!document.fullscreenElement) {
            document.getElementById('viewer-container').requestFullscreen();
        } else {
            document.exitFullscreen();
        }
    }
};

console.log('API disponible: window.Viewer360API');
