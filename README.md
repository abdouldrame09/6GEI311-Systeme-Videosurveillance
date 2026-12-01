# 6GEI311-Systeme-Videosurveillance

Projet d'architecture logicielle - Systeme de videosurveillance en Python (sans OpenCV), UQAC.

## Organisation des branches

- `main` : version finale stable (pour la demonstration et la remise).
- `develop` : branche principale de travail ou on fusionne les taches de chacun. On part toujours de `develop` pour creer sa branche.
- Branches de travail (`feature/...`) :
  - `feature/architecture-base` (Abdramane) : `requirements.txt`, `.env.example`, `docs/contrats_ipc.md`, `main.py`, `tests/test_imports.py`
  - `feature/gpu-numba` (Ibrahim) : `image_processor.py`, `tests/test_image_processor.py`
  - `feature/camera-alert-gui` (Wilson) : `camera_client.py`, `alert_manager.py`, `gui_tkinter.py`, `tests/test_camera_client.py`, `tests/test_alert_manager.py`

## Comment travailler sur sa branche

```bash
git checkout develop
git pull origin develop
git checkout -b feature/ma-branche
```

Une fois les tests passes et le code verifie, faire un commit clair en francais, pousser la branche et ouvrir une Pull Request vers `develop`.

Ne jamais pousser de mots de passe (`.env`), le dossier `venv/` ou `__pycache__/`.

## Structure des fichiers

- `main.py` : point d'entree et orchestrateur principal (`MainOrchestrator`)
- `camera_client.py` : recuperation des images JPEG par HTTP (`CameraClient`)
- `image_processor.py` : detection de mouvement CPU/GPU avec Numba sans OpenCV (`ImageProcessor`)
- `alert_manager.py` : alertes SMS Twilio et courriel SMTP avec cooldown 60 s (`AlertManager`)
- `gui_tkinter.py` : interface graphique Tkinter (`GUI_Tkinter`)
- `docs/contrats_ipc.md` : formats des files IPC entre les processus
- `tests/` : tests automatises PyTest
