# Fichier principal du logiciel : coordonne la camera, le calcul, l'interface et les alertes

import multiprocessing
import os
import queue
import threading
import tkinter as tk

from dotenv import load_dotenv

from alert_manager import AlertManager
from camera_client import CameraClient
from gui_tkinter import GUI_Tkinter
from image_processor import ImageProcessor, run_worker

# La fenetre verifie les nouvelles images toutes les 50 millisecondes
GUI_POLL_INTERVAL_MS = 50
# Maximum 5 images en attente vers le moteur de calcul
IMAGE_QUEUE_MAXSIZE = 5
# On attend au maximum 3 secondes a l'arret avant de forcer la fermeture du processus de calcul
WORKER_JOIN_TIMEOUT_SEC = 3.0


def charger_config():
    # Cherche le fichier .env exactement dans le meme dossier que main.py
    dossier_courant = os.path.dirname(os.path.abspath(__file__))
    chemin_env = os.path.join(dossier_courant, ".env")
    # override=True permet de toujours lire les valeurs du .env a jour
    load_dotenv(dotenv_path=chemin_env, override=True)

    sim_txt = os.getenv("ALERT_SIMULATION_MODE", "true").lower()
    tls_txt = os.getenv("SMTP_USE_TLS", "true").lower()

    # On regroupe tous les parametres lus dans un dictionnaire simple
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
    def __init__(self, config=None, root=None, prefer_cuda=True):
        # Si aucune config n'est passee, on lit .env via charger_config()
        if config is not None:
            self.config = dict(config)
        else:
            self.config = charger_config()

        self.prefer_cuda = bool(prefer_cuda)
        if root is not None:
            self.root = root
        else:
            self.root = tk.Tk()

        # Files partagees entre les processus (sous Windows multiprocessing demarre en mode spawn)
        self.image_queue = multiprocessing.Queue(maxsize=IMAGE_QUEUE_MAXSIZE)
        self.result_queue = multiprocessing.Queue()
        # Drapeau partage pour prevenir tout le monde quand on appuie sur Arreter
        self.stop_event = multiprocessing.Event()
        # Nombre decimal partage en memoire pour modifier le seuil (1-20 %) en direct
        seuil_depart = float(self.config["area_threshold_percent"])
        self.shared_threshold = multiprocessing.Value("d", seuil_depart)

        # File normale dans le programme principal pour recevoir les messages du journal
        self.status_queue = queue.Queue()
        # Drapeau de pause pour le thread camera
        self.pause_event = threading.Event()
        self.calc_process = None
        self.en_cours = False
        self.en_pause = False
        self.en_fermeture = False
        self.tache_poll = None
        self.dernier_etat_cam = None

        # Creation des 4 modules qui composent le logiciel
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

        # Quand on ferme la fenetre avec la croix X, on arrete tout proprement d'abord
        if hasattr(self.root, "protocol"):
            self.root.protocol("WM_DELETE_WINDOW", self.shutdown)

    def vider_file(self, file_q):
        # Retire tout ce qui pourrait rester dans une file avant de redemarrer
        while True:
            try:
                file_q.get_nowait()
            except Exception:
                break

    def planifier_poll(self):
        # Demande a Tkinter de rappeler _poll_events dans 50 millisecondes
        if self.en_fermeture or self.tache_poll is not None:
            return
        try:
            self.tache_poll = self.root.after(GUI_POLL_INTERVAL_MS, self._poll_events)
        except tk.TclError:
            self.tache_poll = None

    def start(self):
        # Si ca tourne deja, on ne lance pas deux fois
        if self.en_cours:
            return

        # Nettoyage des files et remise a zero des drapeaux
        self.vider_file(self.image_queue)
        self.vider_file(self.result_queue)
        self.stop_event.clear()
        self.pause_event.clear()

        self.camera_client.connectee = False
        self.camera_client.en_secours = False
        self.camera_client.index_secours = 0
        self.dernier_etat_cam = None

        # Lancement du processus separe de calcul (ImageProcessor.run_worker)
        self.calc_process = multiprocessing.Process(
            target=run_worker,
            args=(
                self.image_queue,
                self.result_queue,
                self.stop_event,
                self.shared_threshold,
                self.config["pixel_threshold"],
                self.prefer_cuda,
            ),
            daemon=True,
        )
        self.calc_process.start()

        # Lancement du thread camera pour telecharger les images HTTP
        self.camera_client.start_thread(self.stop_event, self.pause_event)

        self.en_cours = True
        self.en_pause = False
        self.gui.set_running_state(True, paused=False)
        self.status_queue.put(("INFO", "MainOrchestrator", "Surveillance demarree."))
        self.planifier_poll()

    def pause(self):
        # Met en pause ou reprend la capture camera sans fermer le processus de calcul
        if not self.en_cours:
            return

        if self.en_pause:
            self.en_pause = False
            self.pause_event.clear()
            self.status_queue.put(("INFO", "MainOrchestrator", "Surveillance reprise."))
        else:
            self.en_pause = True
            self.pause_event.set()
            self.status_queue.put(("INFO", "MainOrchestrator", "Surveillance mise en pause."))

        self.gui.set_running_state(True, paused=self.en_pause)

    def stop(self):
        # Si rien ne tourne, on remet juste les boutons a l'arret
        if not self.en_cours and self.calc_process is None:
            self.gui.set_running_state(False)
            return

        # On previent la camera et le calcul qu'il faut s'arreter
        self.stop_event.set()
        self.pause_event.clear()

        # On met None dans image_queue pour que run_worker sorte tout de suite de son attente
        if self.image_queue.full():
            try:
                self.image_queue.get_nowait()
            except Exception:
                pass
        try:
            self.image_queue.put_nowait(None)
        except Exception:
            pass

        # On attend la fin du thread camera (2 secondes max)
        if self.camera_client.thread is not None and self.camera_client.thread.is_alive():
            self.camera_client.thread.join(timeout=2.0)

        # On attend le processus de calcul (3 secondes max), sinon on le coupe avec terminate()
        if self.calc_process is not None:
            self.calc_process.join(timeout=WORKER_JOIN_TIMEOUT_SEC)
            if self.calc_process.is_alive():
                self.calc_process.terminate()
                self.calc_process.join(timeout=1.0)
            self.calc_process = None

        self.vider_file(self.image_queue)
        self.vider_file(self.result_queue)

        self.en_cours = False
        self.en_pause = False
        self.dernier_etat_cam = None
        self.gui.set_running_state(False)
        self.gui.set_connection_state(False, "")
        self.status_queue.put(("INFO", "MainOrchestrator", "Surveillance arretee."))

    def shutdown(self):
        # Appele quand on ferme la fenetre principale
        self.en_fermeture = True
        if self.tache_poll is not None:
            try:
                self.root.after_cancel(self.tache_poll)
            except tk.TclError:
                pass
            self.tache_poll = None

        self.stop()

        # On ferme proprement les files multiprocessing pour ne rien laisser ouvert
        for file_q in (self.image_queue, self.result_queue):
            try:
                file_q.close()
                file_q.cancel_join_thread()
            except Exception:
                pass

        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def on_threshold_change(self, new_percent):
        # Garde le seuil entre 1.0 % et 20.0 % et le partage tout de suite avec run_worker
        valeur = float(new_percent)
        if valeur < 1.0:
            valeur = 1.0
        if valeur > 20.0:
            valeur = 20.0
        self.shared_threshold.value = valeur
        self.config["area_threshold_percent"] = valeur

    def on_apply_config(self, new_config):
        # Applique les nouveaux reglages de la fenetre sans redemarrer le logiciel
        self.config.update(new_config)
        self.on_threshold_change(self.config["area_threshold_percent"])

        self.camera_client.update_config(
            url=self.config["camera_url"],
            interval=self.config["camera_interval_sec"],
            timeout=self.config["camera_timeout_sec"],
            fallback_dir=self.config.get("fallback_image_dir", ""),
        )
        self.alert_manager.configure_from_dict(self.config)
        self.status_queue.put(("INFO", "MainOrchestrator", "Configuration mise a jour."))

    def on_test_alerts(self, current_config):
        # Charge temporairement les champs de la fenetre et envoie un message de test
        self.alert_manager.configure_from_dict(current_config)
        self.alert_manager.send_test_alert()

    def _poll_events(self):
        # Methode interne appelee toutes les 50 ms : elle est la seule a lire result_queue
        self.tache_poll = None
        if self.en_fermeture:
            return

        # 1. On lit les messages texte en attente pour les afficher dans le journal
        for i in range(50):
            try:
                niveau, source, message = self.status_queue.get_nowait()
                self.gui.append_log(niveau, source, message)
            except queue.Empty:
                break

        # 2. On lit jusqu'a 10 images analysees dans result_queue pour rester fluide
        dernier_resultat = None
        for i in range(10):
            try:
                timestamp, frame, diff_percent, is_intrusion = self.result_queue.get_nowait()
            except queue.Empty:
                break

            alerte_lancee = self.alert_manager.process_result(
                timestamp, diff_percent, is_intrusion
            )
            if is_intrusion:
                msg_alerte = f"Mouvement detecte : {diff_percent:.1f} % (alerte={alerte_lancee})"
                self.gui.append_log("ALERT", "ImageProcessor", msg_alerte)
            dernier_resultat = (frame, diff_percent, is_intrusion)

        # 3. On affiche seulement la derniere image recue si on n'est pas en pause
        if dernier_resultat is not None and self.en_cours and not self.en_pause:
            frame, diff_percent, is_intrusion = dernier_resultat
            self.gui.update_display(frame, diff_percent, is_intrusion)

        # 4. On met a jour le texte "Source : ..." seulement quand l'etat camera change
        if self.en_cours:
            etat_cam = (self.camera_client.connectee, self.camera_client.en_secours)
            if etat_cam != self.dernier_etat_cam:
                self.dernier_etat_cam = etat_cam
                if self.camera_client.connectee:
                    self.gui.set_connection_state(True, self.config["camera_url"])
                elif self.camera_client.en_secours:
                    self.gui.set_connection_state(True, "Secours local")
                else:
                    self.gui.set_connection_state(False, "Reconnexion...")

        # 5. On se reprogramme pour dans 50 millisecondes
        self.planifier_poll()

    def run(self):
        # Au lancement, on verifie si ce PC a une carte graphique CUDA ou s'il tourne sur CPU
        proc_temp = ImageProcessor(prefer_cuda=self.prefer_cuda)
        if proc_temp.use_cuda:
            moteur = "Numba GPU (CUDA)"
        else:
            moteur = "CPU Numba"

        self.gui.set_engine_label(moteur)
        self.status_queue.put(("INFO", "MainOrchestrator", "Moteur detecte : " + moteur))
        self.planifier_poll()
        self.root.mainloop()


def main():
    # Ligne obligatoire sous Windows sinon chaque sous-processus relance la fenetre en boucle
    multiprocessing.freeze_support()
    app = MainOrchestrator()
    app.run()


if __name__ == "__main__":
    main()
