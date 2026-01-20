"""
Conversion équirectangulaire vers cubemap
Usage simple pour générer les 6 faces pour le viewer
"""

import sys
from PIL import Image
import math

def equirect_to_cubemap(input_path, output_dir, face_size=2048):
    """Convertit une image équirectangulaire en 6 faces cubemap"""
    
    # Charger l'image source
    equirect = Image.open(input_path)
    w, h = equirect.size
    
    # Vérifier que c'est bien une équirect (ratio 2:1)
    ratio = w / h
    if abs(ratio - 2.0) > 0.1:
        print(f"⚠️  Attention: ratio {ratio:.2f} (attendu 2:1). Traitement quand même...")
    
    import os
    os.makedirs(output_dir, exist_ok=True)
    
    # Faces à générer: px, nx, py, ny, pz, nz
    # px = +X (right), nx = -X (left)
    # py = +Y (up), ny = -Y (down)  
    # pz = +Z (front), nz = -Z (back)
    
    faces = ['px', 'nx', 'py', 'ny', 'pz', 'nz']
    
    for face_name in faces:
        print(f"Génération {face_name}.jpg...")
        face_img = generate_cube_face(equirect, face_name, face_size)
        face_img.save(f"{output_dir}/{face_name}.jpg", "JPEG", quality=92)
    
    print(f"✅ Cubemap générée dans {output_dir}/")

def generate_cube_face(equirect, face, size):
    """Génère une face de cube depuis l'équirectangulaire"""
    
    w, h = equirect.size
    face_img = Image.new('RGB', (size, size))
    
    # Mapping pour chaque face
    for x in range(size):
        for y in range(size):
            # Coordonnées normalisées [-1, 1]
            nx = (2 * x / size) - 1
            ny = (2 * y / size) - 1
            
            # Direction 3D selon la face
            if face == 'px':  # +X (right)
                dx, dy, dz = 1, -ny, -nx
            elif face == 'nx':  # -X (left)
                dx, dy, dz = -1, -ny, nx
            elif face == 'py':  # +Y (up)
                dx, dy, dz = nx, 1, ny
            elif face == 'ny':  # -Y (down)
                dx, dy, dz = nx, -1, -ny
            elif face == 'pz':  # +Z (front)
                dx, dy, dz = nx, -ny, 1
            else:  # nz = -Z (back)
                dx, dy, dz = -nx, -ny, -1
            
            # Normaliser le vecteur
            length = math.sqrt(dx*dx + dy*dy + dz*dz)
            dx /= length
            dy /= length
            dz /= length
            
            # Convertir en coordonnées sphériques
            lon = math.atan2(dz, dx)
            lat = math.asin(dy)
            
            # Convertir en coordonnées équirectangulaires
            u = (lon / (2 * math.pi) + 0.5) % 1.0
            v = 0.5 - (lat / math.pi)
            
            # Coordonnées pixel dans l'image source
            px = int(u * w) % w
            py = int(v * h) % h
            
            # Copier le pixel
            pixel = equirect.getpixel((px, py))
            face_img.putpixel((x, y), pixel)
    
    return face_img

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python equirect_to_cubemap.py <input.jpg> <output_dir> [size]")
        sys.exit(1)
    
    input_path = sys.argv[1]
    output_dir = sys.argv[2]
    face_size = int(sys.argv[3]) if len(sys.argv) > 3 else 2048
    
    equirect_to_cubemap(input_path, output_dir, face_size)
