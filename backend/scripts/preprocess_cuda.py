#!/usr/bin/env python3
"""
Immo360 - Prétraitement CUDA avant stitching
=============================================
Corrections appliquées :
1. Vignetage (correction radiale)
2. Distorsion optique (modèle Brown-Conrady)
3. Balance des blancs (égalisation)
4. Débruitage (optionnel, GPU accelerated)

Optimisé pour NVIDIA RTX 4070 SUPER (12 Go VRAM)
"""

import cv2
import numpy as np
import os
import sys
import json
import argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import time

# === CONFIGURATION GPU ===
def init_cuda():
    """Initialise CUDA et retourne le nombre de GPU disponibles"""
    try:
        count = cv2.cuda.getCudaEnabledDeviceCount()
        if count > 0:
            cv2.cuda.setDevice(0)
            print(f"[CUDA] GPU détecté: {count} device(s)")
            # Afficher info GPU
            cv2.cuda.printCudaDeviceInfo(0)
            return True
        else:
            print("[CUDA] Aucun GPU CUDA détecté, mode CPU")
            return False
    except Exception as e:
        print(f"[CUDA] Erreur init: {e}, mode CPU")
        return False

# === PROFILS DE CORRECTION ===
LENS_PROFILES = {
    # Profil générique smartphone (à ajuster selon device)
    "smartphone_generic": {
        "k1": -0.15,   # Distorsion radiale (barillet négatif)
        "k2": 0.02,    # Distorsion radiale ordre 2
        "k3": 0.0,     # Distorsion radiale ordre 3
        "p1": 0.0,     # Distorsion tangentielle
        "p2": 0.0,
        "vignette_strength": 0.35,  # Force du vignetage à corriger
        "vignette_radius": 0.7,     # Rayon où commence le vignetage
    },
    # Profil fisheye léger (type 0.5x smartphone)
    "smartphone_ultrawide": {
        "k1": -0.28,
        "k2": 0.08,
        "k3": -0.02,
        "p1": 0.001,
        "p2": -0.001,
        "vignette_strength": 0.45,
        "vignette_radius": 0.6,
    },
    # Profil standard 1x (faible distorsion)
    "smartphone_1x": {
        "k1": -0.05,
        "k2": 0.01,
        "k3": 0.0,
        "p1": 0.0,
        "p2": 0.0,
        "vignette_strength": 0.25,
        "vignette_radius": 0.75,
    },
    # Profil sans correction (bypass)
    "none": {
        "k1": 0.0, "k2": 0.0, "k3": 0.0, "p1": 0.0, "p2": 0.0,
        "vignette_strength": 0.0, "vignette_radius": 1.0,
    }
}


class ImagePreprocessor:
    """Préprocesseur d'images avec accélération CUDA"""
    
    def __init__(self, use_cuda=True, profile="smartphone_1x"):
        self.use_cuda = use_cuda and init_cuda()
        self.profile = LENS_PROFILES.get(profile, LENS_PROFILES["smartphone_1x"])
        self.profile_name = profile
        
        # Cache pour les matrices de correction (même taille d'image)
        self._vignette_mask_cache = {}
        self._undistort_maps_cache = {}
        
    def _get_camera_matrix(self, w, h):
        """Génère la matrice caméra pour une image de taille w x h"""
        fx = fy = max(w, h)  # Focale approximative
        cx, cy = w / 2, h / 2
        return np.array([
            [fx, 0, cx],
            [0, fy, cy],
            [0, 0, 1]
        ], dtype=np.float64)
    
    def _get_dist_coeffs(self):
        """Retourne les coefficients de distorsion du profil"""
        p = self.profile
        return np.array([p["k1"], p["k2"], p["p1"], p["p2"], p["k3"]], dtype=np.float64)
    
    def _create_vignette_correction_mask(self, w, h):
        """Crée un masque de correction du vignetage"""
        key = (w, h, self.profile["vignette_strength"], self.profile["vignette_radius"])
        if key in self._vignette_mask_cache:
            return self._vignette_mask_cache[key]
        
        strength = self.profile["vignette_strength"]
        radius = self.profile["vignette_radius"]
        
        if strength <= 0:
            mask = np.ones((h, w), dtype=np.float32)
        else:
            # Créer grille de coordonnées normalisées
            y, x = np.ogrid[:h, :w]
            cx, cy = w / 2, h / 2
            # Distance normalisée au centre
            dist = np.sqrt((x - cx)**2 + (y - cy)**2) / np.sqrt(cx**2 + cy**2)
            
            # Modèle de vignetage : cos^4 law approximé
            # On inverse le vignetage : plus sombre aux bords → on éclaircit
            vignette = 1 - strength * np.clip((dist - radius) / (1 - radius), 0, 1)**2
            
            # Masque de correction = inverse du vignetage
            mask = (1 / np.maximum(vignette, 0.5)).astype(np.float32)
        
        self._vignette_mask_cache[key] = mask
        return mask
    
    def _get_undistort_maps(self, w, h):
        """Génère les maps de correction de distorsion"""
        key = (w, h, self.profile_name)
        if key in self._undistort_maps_cache:
            return self._undistort_maps_cache[key]
        
        camera_matrix = self._get_camera_matrix(w, h)
        dist_coeffs = self._get_dist_coeffs()
        
        # Nouvelle matrice caméra (on garde la même mais on peut ajuster)
        new_camera_matrix, _ = cv2.getOptimalNewCameraMatrix(
            camera_matrix, dist_coeffs, (w, h), 0.0, (w, h)
        )
        
        # Générer les maps
        map1, map2 = cv2.initUndistortRectifyMap(
            camera_matrix, dist_coeffs, None, new_camera_matrix,
            (w, h), cv2.CV_32FC1
        )
        
        self._undistort_maps_cache[key] = (map1, map2)
        return map1, map2
    
    def correct_vignette(self, img):
        """Corrige le vignetage d'une image"""
        h, w = img.shape[:2]
        mask = self._create_vignette_correction_mask(w, h)
        
        if self.use_cuda:
            try:
                gpu_img = cv2.cuda_GpuMat()
                gpu_img.upload(img.astype(np.float32))
                gpu_mask = cv2.cuda_GpuMat()
                
                # Appliquer la correction par canal
                channels = cv2.cuda.split(gpu_img)
                corrected = []
                for ch in channels:
                    gpu_mask.upload(mask)
                    result = cv2.cuda.multiply(ch, gpu_mask)
                    corrected.append(result)
                
                gpu_result = cv2.cuda.merge(corrected)
                result = gpu_result.download()
                return np.clip(result, 0, 255).astype(np.uint8)
            except Exception as e:
                print(f"[CUDA] Fallback CPU pour vignetage: {e}")
        
        # Version CPU
        img_float = img.astype(np.float32)
        for c in range(img.shape[2]):
            img_float[:, :, c] *= mask
        return np.clip(img_float, 0, 255).astype(np.uint8)
    
    def correct_distortion(self, img):
        """Corrige la distorsion optique"""
        h, w = img.shape[:2]
        map1, map2 = self._get_undistort_maps(w, h)
        
        if self.use_cuda:
            try:
                gpu_img = cv2.cuda_GpuMat()
                gpu_img.upload(img)
                gpu_map1 = cv2.cuda_GpuMat()
                gpu_map1.upload(map1)
                gpu_map2 = cv2.cuda_GpuMat()
                gpu_map2.upload(map2)
                
                gpu_result = cv2.cuda.remap(gpu_img, gpu_map1, gpu_map2, cv2.INTER_LANCZOS4)
                return gpu_result.download()
            except Exception as e:
                print(f"[CUDA] Fallback CPU pour distorsion: {e}")
        
        # Version CPU
        return cv2.remap(img, map1, map2, cv2.INTER_LANCZOS4)
    
    def denoise(self, img, strength=5):
        """Débruitage GPU (optionnel)"""
        if strength <= 0:
            return img
            
        if self.use_cuda:
            try:
                gpu_img = cv2.cuda_GpuMat()
                gpu_img.upload(img)
                
                # Débruitage CUDA (Fast NL Means)
                gpu_denoised = cv2.cuda.fastNlMeansDenoisingColored(
                    gpu_img, None, strength, strength, 7, 21
                )
                return gpu_denoised.download()
            except Exception as e:
                print(f"[CUDA] Fallback CPU pour débruitage: {e}")
        
        # Version CPU
        return cv2.fastNlMeansDenoisingColored(img, None, strength, strength, 7, 21)
    
    def equalize_exposure(self, img):
        """Égalisation douce de l'exposition (CLAHE)"""
        # Convertir en LAB
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        
        # CLAHE sur le canal L
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l = clahe.apply(l)
        
        # Recombiner
        lab = cv2.merge([l, a, b])
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    
    def process(self, img, correct_vignette=True, correct_distortion=True, 
                denoise_strength=0, equalize=False):
        """Pipeline complet de prétraitement"""
        result = img.copy()
        
        if correct_distortion:
            result = self.correct_distortion(result)
        
        if correct_vignette:
            result = self.correct_vignette(result)
        
        if equalize:
            result = self.equalize_exposure(result)
        
        if denoise_strength > 0:
            result = self.denoise(result, denoise_strength)
        
        return result


def process_images(input_paths, output_dir, profile="smartphone_1x", 
                   use_cuda=True, denoise=0, equalize=False):
    """Traite un lot d'images"""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    preprocessor = ImagePreprocessor(use_cuda=use_cuda, profile=profile)
    
    results = []
    total = len(input_paths)
    start_time = time.time()
    
    for i, path in enumerate(input_paths, 1):
        path = Path(path)
        if not path.exists():
            print(f"[SKIP] {path} n'existe pas")
            continue
        
        print(f"[{i}/{total}] Traitement: {path.name}")
        
        # Charger
        img = cv2.imread(str(path))
        if img is None:
            print(f"[ERREUR] Impossible de lire {path}")
            continue
        
        # Traiter
        processed = preprocessor.process(
            img, 
            correct_vignette=True, 
            correct_distortion=True,
            denoise_strength=denoise,
            equalize=equalize
        )
        
        # Sauvegarder
        output_path = output_dir / f"pre_{path.name}"
        cv2.imwrite(str(output_path), processed, [cv2.IMWRITE_JPEG_QUALITY, 95])
        results.append(str(output_path))
        
    elapsed = time.time() - start_time
    print(f"\n[DONE] {len(results)} images traitées en {elapsed:.1f}s")
    print(f"       Sortie: {output_dir}")
    
    return results


def main():
    parser = argparse.ArgumentParser(description="Prétraitement CUDA pour Immo360")
    parser.add_argument("images", nargs="+", help="Images à traiter")
    parser.add_argument("-o", "--output", required=True, help="Dossier de sortie")
    parser.add_argument("-p", "--profile", default="smartphone_1x",
                        choices=list(LENS_PROFILES.keys()),
                        help="Profil de correction optique")
    parser.add_argument("--no-cuda", action="store_true", help="Forcer mode CPU")
    parser.add_argument("--denoise", type=int, default=0, help="Force débruitage (0-15)")
    parser.add_argument("--equalize", action="store_true", help="Égaliser exposition")
    parser.add_argument("--list-profiles", action="store_true", help="Lister les profils")
    
    args = parser.parse_args()
    
    if args.list_profiles:
        print("Profils disponibles:")
        for name, params in LENS_PROFILES.items():
            print(f"  {name}: k1={params['k1']}, vignette={params['vignette_strength']}")
        return
    
    process_images(
        args.images,
        args.output,
        profile=args.profile,
        use_cuda=not args.no_cuda,
        denoise=args.denoise,
        equalize=args.equalize
    )


if __name__ == "__main__":
    main()
