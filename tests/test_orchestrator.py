# Tests du module GUI_Tkinter et de l'orchestrateur MainOrchestrator

import time
import tkinter as tk

import numpy as np
import pytest

from gui_tkinter import valider_config_formulaire
from main import MainOrchestrator, charger_config


@pytest.fixture(scope="module")
def tk_racine():
    # Cree une seule fenetre principale Tkinter cachee pour tous les tests du fichier
    root = tk.Tk()
    root.withdraw()
    yield root
    try:
        root.destroy()
    except tk.TclError:
        pass


def creer_fenetre_test(tk_racine):
    # Ouvre une petite fenetre secondaire cachee pour isoler chaque test
    fen = tk.Toplevel(tk_racine)
    fen.withdraw()
    return fen


def creer_config_test(tmp_path):
    # Configuration de test hors ligne avec un dossier temporaire comme secours local
    cfg = charger_config()
    cfg["camera_url"] = "http://127.0.0.1:9/invalid.jpg"
    cfg["camera_interval_sec"] = 0.2
    cfg["camera_timeout_sec"] = 0.5
    cfg["fallback_image_dir"] = str(tmp_path)
    cfg["area_threshold_percent"] = 2.0
    cfg["alert_simulation_mode"] = True
    return cfg


def test_validation_formulaire_saisies_invalides():
    # Verifie qu'on refuse bien les URL sans http, cadences nulles, seuils > 20 % et faux ports
    base = charger_config()

    ok, err, propre = valider_config_formulaire({"camera_url": "ftp://mauvaise-url"}, base)
    assert ok is False
    assert "http" in err.lower()

    ok, err, propre = valider_config_formulaire(
        {"camera_url": "http://192.168.1.10/img.jpg", "camera_interval_sec": "0"},
        base,
    )
    assert ok is False

    ok, err, propre = valider_config_formulaire(
        {
            "camera_url": "http://192.168.1.10/img.jpg",
            "camera_interval_sec": "1.0",
            "camera_timeout_sec": "2.0",
            "area_threshold_percent": "35",
            "smtp_port": "587",
        },
        base,
    )
    assert ok is False

    ok, err, propre = valider_config_formulaire(
        {
            "camera_url": "http://192.168.1.10/img.jpg",
            "camera_interval_sec": "1.0",
            "camera_timeout_sec": "2.0",
            "area_threshold_percent": "4.0",
            "smtp_port": "abc",
        },
        base,
    )
    assert ok is False

    ok, err, propre = valider_config_formulaire(
        {
            "camera_url": "https://camera.exemple.com/image.jpg",
            "camera_interval_sec": "1.5",
            "camera_timeout_sec": "2.0",
            "area_threshold_percent": "5.0",
            "smtp_port": "587",
        },
        base,
    )
    assert ok is True
    assert err == ""
    assert propre["area_threshold_percent"] == 5.0
    assert propre["smtp_port"] == 587


def test_gui_affichage_et_logs(tmp_path, tk_racine):
    # Verifie l'affichage d'une image, du voyant INTRUSION, de la jauge et du journal
    fen = creer_fenetre_test(tk_racine)
    orch = MainOrchestrator(config=creer_config_test(tmp_path), root=fen, prefer_cuda=False)
    try:
        frame = np.full((480, 640, 3), 80, dtype=np.uint8)
        orch.gui.set_running_state(True, paused=False)
        orch.gui.update_display(frame, 8.5, True)

        assert "INTRUSION" in orch.gui.status_indicator.cget("text")
        assert abs(float(orch.gui.diff_gauge["value"]) - 8.5) < 0.01

        orch.gui.append_log("INFO", "Test", "Ligne de verification")
        contenu = orch.gui.zone_logs.get("1.0", tk.END)
        assert "Ligne de verification" in contenu
    finally:
        orch.shutdown()


def test_orchestrator_seuil_en_direct_et_pause(tmp_path, tk_racine):
    # Verifie que le seuil est bien borne entre 1 % et 20 % en memoire partagee
    fen = creer_fenetre_test(tk_racine)
    orch = MainOrchestrator(config=creer_config_test(tmp_path), root=fen, prefer_cuda=False)
    try:
        orch.on_threshold_change(25.0)
        assert orch.shared_threshold.value == 20.0

        orch.on_threshold_change(0.2)
        assert orch.shared_threshold.value == 1.0

        orch.on_threshold_change(7.5)
        assert orch.shared_threshold.value == 7.5
        assert orch.config["area_threshold_percent"] == 7.5
    finally:
        orch.shutdown()


def test_orchestrator_demarrage_calcul_spawn_et_arret_propre(tmp_path, tk_racine):
    # Verifie start(), pause(), detection dans le sous-processus et fermeture sans blocage
    fen = creer_fenetre_test(tk_racine)
    orch = MainOrchestrator(config=creer_config_test(tmp_path), root=fen, prefer_cuda=False)
    try:
        orch.start()
        assert orch.en_cours is True
        assert orch.calc_process is not None
        assert orch.calc_process.is_alive()

        # On met 2 images differentes dans image_queue pour declencher une detection
        img1 = np.zeros((480, 640, 3), dtype=np.uint8)
        img2 = np.full((480, 640, 3), 220, dtype=np.uint8)
        orch.image_queue.put((time.time(), img1))
        orch.image_queue.put((time.time() + 0.1, img2))

        intrusion_recue = False
        limite = time.time() + 15.0
        while time.time() < limite and not intrusion_recue:
            orch._poll_events()
            texte_logs = orch.gui.zone_logs.get("1.0", tk.END)
            if "Mouvement detecte" in texte_logs:
                intrusion_recue = True
                break
            time.sleep(0.05)

        assert intrusion_recue is True

        orch.pause()
        assert orch.en_pause is True
        orch.pause()
        assert orch.en_pause is False

        proc_ref = orch.calc_process
        orch.stop()
        assert orch.en_cours is False
        assert orch.calc_process is None
        assert not proc_ref.is_alive()
    finally:
        orch.shutdown()


def test_fenetre_config_et_secours_local_bout_en_bout(tmp_path, tk_racine):
    from PIL import Image

    # Cree 2 images JPEG dans tmp_path pour tester toute la chaine sans reseau
    img_calme = Image.fromarray(np.full((480, 640, 3), 40, dtype=np.uint8))
    img_mouv = Image.fromarray(np.full((480, 640, 3), 230, dtype=np.uint8))
    img_calme.save(tmp_path / "01_calme.jpg", format="JPEG")
    img_mouv.save(tmp_path / "02_mouvement.jpg", format="JPEG")

    fen_test = creer_fenetre_test(tk_racine)
    orch = MainOrchestrator(config=creer_config_test(tmp_path), root=fen_test, prefer_cuda=False)
    try:
        # Ouvre la fenetre de configuration et verifie les champs masques par *
        orch.gui.ouvrir_configuration()
        fen = orch.gui.fenetre_config
        assert fen is not None
        assert fen.winfo_exists()
        assert orch.gui.entry_twilio_token.cget("show") == "*"
        assert orch.gui.entry_smtp_password.cget("show") == "*"

        orch.gui.vars_config["area_threshold_percent"].set(5.0)
        orch.gui.clic_tester_alerte()
        orch.gui.clic_enregistrer()
        assert orch.shared_threshold.value == 5.0

        # Demarre tout et attend que le mode secours + calcul declenchent l'alerte simulee
        orch.start()
        alerte_simulee = False
        limite = time.time() + 15.0
        while time.time() < limite:
            orch._poll_events()
            fen_test.update_idletasks()
            contenu = orch.gui.zone_logs.get("1.0", tk.END)
            if "[SIMULATION]" in contenu and "Mouvement detecte" in contenu:
                alerte_simulee = True
                break
            time.sleep(0.05)

        assert alerte_simulee is True
        orch.stop()
    finally:
        orch.shutdown()
