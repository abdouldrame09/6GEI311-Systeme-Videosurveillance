# Module d'alertes : envoie les SMS (Twilio) et les courriels (SMTP TLS)
# Gere aussi le delai d'attente de 60 secondes (cooldown) pour ne pas envoyer trop de messages

import smtplib #pour envoyer des courriels via SMTP
import threading 
import time
from datetime import datetime
from email.message import EmailMessage

import requests

# Duree minimum entre deux alertes consecutives (en secondes)
DEFAULT_COOLDOWN_SEC = 60.0
# Port standard pour envoyer des courriels securises avec STARTTLS
DEFAULT_SMTP_PORT = 587


class AlertManager:
    def __init__(
        self,
        cooldown_duration=DEFAULT_COOLDOWN_SEC,
        simulation_mode=True,
        status_queue=None,
    ):
        self.cooldown_duration = float(cooldown_duration)
        # Si simulation_mode vaut True, aucun vrai SMS ni courriel n'est envoye (juste un log)
        self.simulation_mode = bool(simulation_mode)
        self.status_queue = status_queue
        # Retient l'heure de la derniere alerte envoyee (None au demarrage)
        self.last_alert_time = None

        # Dictionnaires qui contiendront les identifiants Twilio et SMTP
        self.twilio_config = {}
        self.smtp_config = {}

    def envoyer_log(self, niveau, message):
        # Ajoute un message dans le journal de l'interface si status_queue existe
        if self.status_queue is not None:
            self.status_queue.put((niveau, "AlertManager", message))

    def configure_from_dict(self, config):
        # Remplit tous les reglages d'alerte a partir du dictionnaire de configuration
        self.cooldown_duration = float(config.get("alert_cooldown_sec", DEFAULT_COOLDOWN_SEC))
        self.simulation_mode = bool(config.get("alert_simulation_mode", True))

        self.twilio_config = {
            "sid": config.get("twilio_account_sid", ""),
            "token": config.get("twilio_auth_token", ""),
            "from": config.get("twilio_from_number", ""),
            "to": config.get("twilio_to_number", ""),
        }
        self.smtp_config = {
            "host": config.get("smtp_host", ""),
            "port": int(config.get("smtp_port", DEFAULT_SMTP_PORT)),
            "user": config.get("smtp_user", ""),
            "password": config.get("smtp_password", ""),
            "to": config.get("smtp_to_email", ""),
            "use_tls": bool(config.get("smtp_use_tls", True)),
        }

    def send_sms(self, message):
        # Recupere les 4 parametres Twilio obligatoires
        sid = self.twilio_config.get("sid", "")
        token = self.twilio_config.get("token", "")
        numero_from = self.twilio_config.get("from", "")
        numero_to = self.twilio_config.get("to", "")

        if not sid or not token or not numero_from or not numero_to:
            raise ValueError("Parametres Twilio manquants.")

        # Adresse web de l'API Twilio pour envoyer un message texte
        url = "https://api.twilio.com/2010-04-01/Accounts/" + sid + "/Messages.json"
        donnees = {
            "From": numero_from,
            "To": numero_to,
            "Body": message,
        }
        # Envoi HTTP POST securise en HTTPS avec identification (sid, token)
        reponse = requests.post(url, auth=(sid, token), data=donnees, timeout=5.0)
        # Repli automatique si le compte Twilio est en mode gratuit (Trial, code 572006)
        if getattr(reponse, "status_code", 200) == 400 and "572006" in str(getattr(reponse, "text", "")):
            donnees["Body"] = "sms_appointment_reminders"
            reponse = requests.post(url, auth=(sid, token), data=donnees, timeout=5.0)
        reponse.raise_for_status()

    def send_email(self, subject, body):
        # Recupere les parametres du serveur de courriel SMTP
        host = self.smtp_config.get("host", "")
        port = self.smtp_config.get("port", DEFAULT_SMTP_PORT)
        user = self.smtp_config.get("user", "")
        password = self.smtp_config.get("password", "")
        destinataire = self.smtp_config.get("to", "")
        use_tls = self.smtp_config.get("use_tls", True)

        if not host or not user or not password or not destinataire:
            raise ValueError("Parametres SMTP manquants.")

        # Construction simple du courriel (sujet, expediteur, destinataire et texte)
        courriel = EmailMessage()
        courriel["Subject"] = subject
        courriel["From"] = user
        courriel["To"] = destinataire
        courriel.set_content(body)

        # Connexion au serveur SMTP avec delai max de 10 s (certains serveurs comme Gmail repondent lentement)
        with smtplib.SMTP(host, port, timeout=10.0) as serveur:
            serveur.ehlo()
            if use_tls:
                # Active le chiffrement TLS avant d'envoyer le mot de passe
                serveur.starttls()
                serveur.ehlo()
            serveur.login(user, password)
            serveur.send_message(courriel)

    def _envoyer_en_arriere_plan(self, subject, message):
        # Si on est en mode simulation, on ecrit juste dans le journal sans rien envoyer sur Internet
        if self.simulation_mode:
            self.envoyer_log("ALERT", "[SIMULATION] " + message)
            return

        # Envoie un SMS seulement si un identifiant Twilio a ete saisi
        if self.twilio_config.get("sid"):
            try:
                self.send_sms(message)
                self.envoyer_log("ALERT", "SMS envoye via Twilio.")
            except Exception as err:
                # Si Twilio echoue, on affiche l'erreur sans arreter le reste de l'application
                self.envoyer_log("ERROR", "Erreur SMS Twilio : " + str(err))

        # Envoie un courriel seulement si un serveur SMTP a ete saisi
        if self.smtp_config.get("host"):
            try:
                self.send_email(subject, message)
                self.envoyer_log("ALERT", "Courriel envoye via SMTP.")
            except Exception as err:
                self.envoyer_log("ERROR", "Erreur courriel SMTP : " + str(err))

    def process_result(self, timestamp, diff_percent, is_intrusion):
        # S'il n'y a pas d'intrusion, on n'envoie rien
        if not is_intrusion:
            return False

        # Verifie s'il s'est ecoule assez de temps depuis la derniere alerte (cooldown 60 s)
        maintenant = time.time()
        if self.last_alert_time is not None:
            temps_passe = maintenant - self.last_alert_time
            if temps_passe < self.cooldown_duration:
                msg = (
                    f"Mouvement ({diff_percent:.1f} %), bloque par le cooldown "
                    f"({int(self.cooldown_duration)} s)."
                )
                self.envoyer_log("INFO", msg)
                return False

        # On note l'heure actuelle comme debut de la nouvelle attente de 60 s
        self.last_alert_time = maintenant

        # Prepare le texte lisible avec l'heure de la detection et le pourcentage
        heure = datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
        sujet = f"[Videosurveillance] Intrusion detectee ({diff_percent:.1f} %)"
        message = f"Mouvement detecte le {heure}. Variation : {diff_percent:.1f} %."

        # On lance l'envoi reseau dans un thread separe pour que la fenetre reste fluide
        t = threading.Thread(
            target=self._envoyer_en_arriere_plan,
            args=(sujet, message),
            daemon=True,
        )
        t.start()
        return True

    def send_test_alert(self):
        # Utilise par le bouton "Tester l'alerte" dans la fenetre de configuration
        # Ne change pas last_alert_time pour ne pas bloquer une vraie alerte juste apres
        heure = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sujet = "[Videosurveillance] Test des alertes"
        message = f"Message de test envoye le {heure} (6GEI311)."

        t = threading.Thread(
            target=self._envoyer_en_arriere_plan,
            args=(sujet, message),
            daemon=True,
        )
        t.start()
