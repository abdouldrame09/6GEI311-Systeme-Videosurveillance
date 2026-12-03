# Point d'entree principal et orchestrateur qui coordonne tous les modules

import multiprocessing
import os
import queue
import threading
import tkinter as tk

from dotenv import load_dotenv

from alert_manager import AlertManager
from camera_client import CameraClient
from gui_tkinter import GUI_Tkinter
from image_processor import ImageProcessor

GUI_POLL_INTERVAL_MS = 50
IMAGE_QUEUE_MAXSIZE = 5
WORKER_JOIN_TIMEOUT_SEC = 3.0


def charger_config():
    # Lecture des parametres depuis .env pour ne rien mettre en dur
    load_dotenv()

    sim_txt = os.getenv("ALERT_SIMULATION_MODE", "true").lower()
    tls_txt = os.getenv("SMTP_USE_TLS", "true").lower()

    config = {
        "camera_url": os.getenv(
            "CAMERA_URL",
            "http://205.237.248.39/axis-cgi/jpg/image.cgi?resolution=640x480",
        ),
        "camera_interval_sec": float(os.getenv("CAMERA_INTERVAL_SEC", "1.0")),
        "camera_timeout_sec": float(os.getenv("CAMERA_TIMEOUT_SEC", "2.0")),
        "fallback_image_dir": os.getenv("FALLBACK_IMAGE_DIR", ""),
        "pixel_threshold": int(os.getenv("PIXEL_THRESHOLD", "25")),
        "area_threshold_percent": float(os.getenv("AREA_THRESHOLD_PERCENT", "2.0")),
        "alert_cooldown_sec": float(os.getenv("ALERT_COOLDOWN_SEC", "60.0")),
        "alert_simulation_mode": (sim_txt == "true"),
        "twilio_account_sid": os.getenv("TWILIO_ACCOUNT_SID", ""),
        "twilio_auth_token": os.getenv("TWILIO_AUTH_TOKEN", ""),
        "twilio_from_number": os.getenv("TWILIO_FROM_NUMBER", ""),
        "twilio_to_number": os.getenv("TWILIO_TO_NUMBER", ""),
        "smtp_host": os.getenv("SMTP_HOST", ""),
        "smtp_port": int(os.getenv("SMTP_PORT", "587")),
        "smtp_user": os.getenv("SMTP_USER", ""),
        "smtp_password": os.getenv("SMTP_PASSWORD", ""),
        "smtp_to_email": os.getenv("SMTP_TO_EMAIL", ""),
        "smtp_use_tls": (tls_txt == "true"),
    }
    return config


class MainOrchestrator:
    def __init__(self, config=None, root=None):
        if config is not None:
            self.config = dict(config)
        else:
            self.config = charger_config()

        self.root = root or tk.Tk()

        # Files IPC pour echanger les images et resultats avec le processus de calcul
        self.image_queue = multiprocessing.Queue(maxsize=IMAGE_QUEUE_MAXSIZE)
        self.result_queue = multiprocessing.Queue()
        self.stop_event = multiprocessing.Event()
        self.shared_threshold = multiprocessing.Value("d", self.config["area_threshold_percent"])

        # File locale dans le processus principal pour afficher les logs dans la fenetre
        self.status_queue = queue.Queue()
        self.pause_event = threading.Event()
        self.calc_process = None

        self.camera_client = CameraClient(
            url=self.config["camera_url"],
            image_queue=self.image_queue,
            timeout=self.config["camera_timeout_sec"],
            interval=self.config["camera_interval_sec"],
            status_queue=self.status_queue,
            fallback_dir=self.config["fallback_image_dir"],
        )

        self.alert_manager = AlertManager(
            cooldown_duration=self.config["alert_cooldown_sec"],
            simulation_mode=self.config["alert_simulation_mode"],
            status_queue=self.status_queue,
        )
        self.alert_manager.configure_from_dict(self.config)

        self.gui = GUI_Tkinter(
            root=self.root,
            initial_config=self.config,
            orchestrator=self,
        )

    def start(self):
        # reste a demarrer le processus ImageProcessor et le thread camera
        pass

    def pause(self):
        # reste a gerer la mise en pause et la reprise
        pass

    def stop(self):
        # reste a arreter la camera et fermer le processus de calcul proprement
        pass

    def shutdown(self):
        self.stop()
        self.root.destroy()

    def on_threshold_change(self, new_percent):
        valeur = float(new_percent)
        if valeur < 1.0:
            valeur = 1.0
        if valeur > 20.0:
            valeur = 20.0
        self.shared_threshold.value = valeur
        self.config["area_threshold_percent"] = valeur

    def on_apply_config(self, new_config):
        # reste a appliquer les nouveaux reglages de la fenetre
        pass

    def on_test_alerts(self, current_config):
        self.alert_manager.configure_from_dict(current_config)
        self.alert_manager.send_test_alert()

    def _poll_events(self):
        # reste a lire result_queue toutes les 50 ms et mettre a jour GUI + alertes
        pass

    def run(self):
        proc_temp = ImageProcessor(prefer_cuda=True)
        moteur = "CUDA GPU" if proc_temp.use_cuda else "CPU Numba"
        self.status_queue.put(("INFO", "MainOrchestrator", f"Moteur detecte : {moteur}"))
        self.root.mainloop()


def main():
    # Obligatoire sous Windows sinon multiprocessing relance l'interface en boucle
    multiprocessing.freeze_support()
    app = MainOrchestrator()
    app.run()


if __name__ == "__main__":
    main()
