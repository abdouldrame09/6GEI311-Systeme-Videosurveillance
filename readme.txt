====================================================================
6GEI311 - Systeme de Videosurveillance Intelligent (UQAC, Automne 2026)
====================================================================

Equipe :
- Abdramane Drame
- Ibrahim Doumbia
- Djasra Wilson Thoroum

1. Environnement teste
----------------------
- Systeme      : Windows 11
- Version      : Python 3.14.2 (compatible Python 3.11+)
- Environnement: virtualenv dans le dossier venv\
- Contrainte   : Aucune utilisation d'OpenCV (traitement avec NumPy, Numba et Pillow)

2. Installation automatique et lancement (Windows)
--------------------------------------------------
Executer le script a la racine du projet :
    setup.bat

Le script cree l'environnement virtuel venv\, installe requirements.txt,
copie .env.example vers .env si ce fichier n'existe pas encore, verifie
les modules Python puis lance automatiquement l'application (main.py).
Pour installer sans lancer l'interface graphique :
    setup.bat --no-run

3. Installation manuelle
------------------------
    python -m venv venv
    venv\Scripts\python.exe -m pip install -r requirements.txt
    copy .env.example .env

4. Configuration (.env)
-----------------------
Renseigner dans .env (sans jamais le pousser sur Git) :
- CAMERA_URL             : URL HTTP de la camera IP (ex: Axis)
- FALLBACK_IMAGE_DIR     : dossier local de secours (optionnel, ex: tests\fixtures)
- AREA_THRESHOLD_PERCENT : seuil de surface par defaut (2.0 %)
- ALERT_SIMULATION_MODE  : true pour simuler les alertes sans appel reseau
- TWILIO_* et SMTP_*     : identifiants Twilio et serveur courriel TLS (port 587)

5. Execution du logiciel
------------------------
    venv\Scripts\python.exe main.py

6. Execution des tests
----------------------
Tests unitaires et d'integration (27 tests PyTest) :
    venv\Scripts\python.exe -m pytest -v

7. Architecture des fichiers Python
-----------------------------------
- main.py            : point d'entree et orchestrateur (MainOrchestrator)
- camera_client.py   : acquisition HTTP JPEG + Pillow et file drop-oldest (CameraClient)
- image_processor.py : niveaux de gris, CUDA / repli CPU Numba en processus separe (ImageProcessor)
- alert_manager.py   : alertes SMS Twilio et courriel SMTP TLS avec cooldown 60 s (AlertManager)
- gui_tkinter.py     : interface Tkinter (ecran controle + fenetre configuration)
