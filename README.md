<div align="center">

# ◈ DD Controller

**Application bureau Windows prête à l'emploi (`.exe`) pour piloter un bot Discord, composer des embeds complexes, consulter les salons en direct et automatiser les publications.**

![Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0F172A?style=for-the-badge&logo=windows&logoColor=white)
![Release](https://img.shields.io/badge/Download-.EXE%20Ready-22C55E?style=for-the-badge)
![Discord](https://img.shields.io/badge/FortX%20Glitch-5865F2?style=for-the-badge&logo=discord&logoColor=white)
![Version](https://img.shields.io/badge/Version-v1.0.0-47E3FF?style=for-the-badge)

</div>

---

## ⬇️ Téléchargement & Utilisation rapide (Version `.exe`)

Aucune installation de Python n'est requise pour utiliser la version compilée :

1. Va dans la section **[Releases](https://github.com/FortX-Glitch/DD-Controller/releases)** du dépôt.
2. Télécharge la dernière version (`.exe` ou archive `.zip` contenant l'exécutable).
3. Lance **`DD Controller.exe`** *(si Windows SmartScreen affiche un avertissement, clique sur **Informations complémentaires** puis **Exécuter quand même**)*.
4. Ouvre l'onglet **⚙ Bot & Système**, colle le **Token** de ton bot Discord, puis clique sur **Enregistrer** et **Connecter**.

> **💡 Astuce :** Pour afficher le contenu complet des messages des membres dans l'onglet *Serveurs & Messages*, active l'option **Message Content Intent** dans le [Discord Developer Portal](https://discord.com/developers/applications) de ton bot.

---

## ✨ Fonctionnalités principales

| Module | Description |
| :--- | :--- |
| **◈ Studio Embed & Suite** | Création de messages simples ou d'embeds complets (couleur hexadécimale, auteur, titre, description, footer, champs *inline* ou en bloc, images/vidéos) avec **aperçu Discord en direct** et **séquences multi-messages**. |
| **☰ Serveurs & Messages** | Exploration des serveurs et salons textuels du bot. Affichage fidèle des messages (avatars, badges `APP`, horodatage, mentions résolues, emojis personnalisés, embeds, réactions, aperçu d'images et **vignettes vidéo avec bouton lecture**). |
| **❖ Presets JSON** | Sauvegarde, chargement, suppression et édition JSON en direct de tes modèles de messages dans `%APPDATA%\DD Controller\presets.json`. |
| **◷ Planificateur** | Programmation d'envois différés (`YYYY-MM-DD HH:MM`) avec file d'attente persistante et suivi d'état (`En attente`, `Envoyé`, `Échec`). |
| **⚙ Bot & Système** | Connexion/déconnexion du bot, personnalisation de la visibilité (`En ligne`, `Inactif`, `Ne pas déranger`, `Hors ligne`), statut d'activité, image d'arrière-plan, **console de logs** et **réduction dans la barre des tâches (system tray)**. |

---

## 🧑‍💻 Pour les développeurs (Code source)

Si tu souhaites modifier le code ou compiler toi-même l'application depuis Python :

1. **Cloner le dépôt :**
   ```bash
   git clone [https://github.com/FortX-Glitch/DD-Controller.git](https://github.com/FortX-Glitch/DD-Controller.git)
   cd DD-Controller
