# NanoApp – Infrastructure Serveur OVH (Méthode Réutilisable)

⚠️ **Sécurité**
Ce document est volontairement rédigé comme **DOCUMENT MAÎTRE**.
Aucun mot de passe réel n’est stocké ici.
Tous les secrets doivent être conservés dans un **gestionnaire de mots de passe sécurisé**.

---

## 🎯 Objectif

Ce document décrit **la méthode complète et reproductible** pour :
- Déployer une application web sur un **VPS OVH**
- Utiliser **Nginx + Docker**
- Gérer HTTPS, bases de données et sécurité
- Répliquer exactement la même architecture pour d’autres applications

➡️ Ce document est **réutilisable tel quel** pour un 2ᵉ, 3ᵉ, Nᵉ projet.

---

## 🖥️ Serveur OVH

### Fournisseur
- OVHcloud

### VPS
- Type : VPS SSD
- OS : Ubuntu 22.04 LTS
- Accès : SSH

### Réseau
```
IP publique : xxx.xxx.xxx.xxx
IPv6       : xxxx:xxxx:xxxx::xxxx
```

---

## 🔐 Accès SSH

### Utilisateur principal
```
Utilisateur : nano
Port SSH    : 22 (ou personnalisé)
```

🔒 Clé SSH obligatoire (RSA / ED25519)

---

## 🔥 Sécurité de base serveur

### Firewall (UFW)
```
ufw allow OpenSSH
ufw allow 80
ufw allow 443
ufw enable
```

---

## 🐳 Docker

### Installation
```
apt update
apt install docker docker-compose -y
systemctl enable docker
```

---

## 📦 Docker Compose (exemple)

```yaml
version: "3.9"

services:
  backend:
    build: ./backend
    container_name: nanoapp_api
    restart: always
    env_file:
      - .env

  frontend:
    image: nginx:alpine
    container_name: nanoapp_front
    volumes:
      - ./frontend:/usr/share/nginx/html
    restart: always
```

---

## 🗄️ Base de données

### SQLite (v1)
- /data/database.db

### PostgreSQL (évolution)
```
DB_NAME=xxxx
DB_USER=xxxx
DB_PASSWORD=xxxx
```

---

## 🌐 Nginx

Reverse proxy + HTTPS + Docker

---

## 🔒 HTTPS

Let’s Encrypt via Certbot

---

## 🧠 Méthode de duplication

- Dupliquer le dossier projet
- Changer domaine + DB
- Conserver la structure

---

## 🧾 Checklist

- VPS
- SSH
- Docker
- Nginx
- HTTPS
- DB

---

**DOCUMENT MAÎTRE – NANOAPP**
