# Tests de base : verifie que les 5 fichiers s'importent bien sans OpenCV

import os

DOSSIER_PROJET = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FICHIERS_APP = [
    "camera_client.py",
    "image_processor.py",
    "alert_manager.py",
    "gui_tkinter.py",
    "main.py",
]


def test_imports():
    # Controle que chaque classe et fonction principale du projet est bien importable
    import alert_manager
    import camera_client
    import gui_tkinter
    import image_processor
    import main

    assert hasattr(camera_client, "CameraClient")
    assert hasattr(image_processor, "ImageProcessor")
    assert hasattr(image_processor, "run_worker")
    assert hasattr(alert_manager, "AlertManager")
    assert hasattr(gui_tkinter, "GUI_Tkinter")
    assert hasattr(main, "MainOrchestrator")
    assert hasattr(main, "charger_config")


def test_sans_opencv():
    # Contrainte obligatoire du cours : aucun import OpenCV dans tout le projet
    for nom in FICHIERS_APP:
        chemin = os.path.join(DOSSIER_PROJET, nom)
        with open(chemin, "r", encoding="utf-8") as f:
            texte = f.read()
        assert "import cv2" not in texte
        assert "from cv2" not in texte


def test_valeurs_config():
    # Verification des parametres nominaux fixes dans nos specifications
    from main import charger_config

    cfg = charger_config()
    assert cfg["camera_timeout_sec"] == 2.0
    assert cfg["camera_interval_sec"] == 1.0
    assert cfg["pixel_threshold"] == 25
    assert cfg["area_threshold_percent"] == 2.0
    assert cfg["alert_cooldown_sec"] == 60.0
