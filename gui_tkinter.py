# Module d'interface graphique Tkinter (ecran de surveillance + fenetre de reglages)
# Aucune fonction OpenCV n'est utilisee : on affiche les images grace a Pillow (ImageTk)

from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk

import numpy as np
from PIL import Image, ImageTk


# Valeurs par defaut si le programme demarre sans fichier .env
DEFAUT_CONFIG = {
    "camera_url": "http://205.237.248.39/axis-cgi/jpg/image.cgi?resolution=640x480",
    "camera_interval_sec": 1.0,
    "camera_timeout_sec": 2.0,
    "fallback_image_dir": "",
    "pixel_threshold": 25,
    "area_threshold_percent": 2.0,
    "alert_cooldown_sec": 60.0,
    "alert_simulation_mode": True,
    "twilio_account_sid": "",
    "twilio_auth_token": "",
    "twilio_from_number": "",
    "twilio_to_number": "",
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_user": "",
    "smtp_password": "",
    "smtp_to_email": "",
    "smtp_use_tls": True,
}


def valider_config_formulaire(valeurs, base_config=None):
    # Cette fonction verifie les valeurs tapees dans le formulaire avant de les appliquer
    # Elle renvoie toujours : (True/False, message_erreur, dictionnaire_propre)
    propre = dict(DEFAUT_CONFIG)
    if base_config:
        propre.update(base_config)

    # 1. Verification de l'adresse HTTP de la camera
    url = str(valeurs.get("camera_url", "")).strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        return False, "L'URL de la camera doit commencer par http:// ou https://.", propre
    if len(url) <= 10:
        return False, "L'URL de la camera est trop courte.", propre
    propre["camera_url"] = url

    # 2. Verification de la cadence en secondes (on remplace la virgule par un point au cas ou)
    try:
        texte_cadence = str(valeurs.get("camera_interval_sec", "")).replace(",", ".")
        cadence = float(texte_cadence)
    except ValueError:
        return False, "La cadence doit etre un nombre valide (ex: 1.0).", propre
    if cadence < 0.1 or cadence > 60.0:
        return False, "La cadence doit etre comprise entre 0.1 et 60.0 secondes.", propre
    propre["camera_interval_sec"] = cadence

    # 3. Verification du delai maximum HTTP (timeout)
    try:
        texte_timeout = str(valeurs.get("camera_timeout_sec", "")).replace(",", ".")
        timeout = float(texte_timeout)
    except ValueError:
        return False, "Le timeout HTTP doit etre un nombre valide (ex: 2.0).", propre
    if timeout < 0.5 or timeout > 30.0:
        return False, "Le timeout HTTP doit etre compris entre 0.5 et 30.0 secondes.", propre
    propre["camera_timeout_sec"] = timeout

    # 4. Verification du seuil de sensibilite (curseur entre 1 % et 20 %)
    try:
        texte_seuil = str(valeurs.get("area_threshold_percent", "")).replace(",", ".")
        seuil = float(texte_seuil)
    except ValueError:
        return False, "Le seuil de sensibilite doit etre un nombre valide.", propre
    if seuil < 1.0 or seuil > 20.0:
        return False, "Le seuil de surface doit etre compris entre 1.0 % et 20.0 %.", propre
    propre["area_threshold_percent"] = round(seuil, 1)

    # 5. Verification du port SMTP (nombre entier entre 1 et 65535)
    try:
        texte_port = str(valeurs.get("smtp_port", "587")).strip()
        port = int(texte_port)
    except ValueError:
        return False, "Le port SMTP doit etre un entier (ex: 587).", propre
    if port < 1 or port > 65535:
        return False, "Le port SMTP doit etre compris entre 1 et 65535.", propre
    propre["smtp_port"] = port

    # 6. Nettoyage des espaces inutiles sur tous les champs texte
    propre["fallback_image_dir"] = str(valeurs.get("fallback_image_dir", "")).strip()
    propre["twilio_account_sid"] = str(valeurs.get("twilio_account_sid", "")).strip()
    propre["twilio_auth_token"] = str(valeurs.get("twilio_auth_token", "")).strip()
    propre["twilio_from_number"] = str(valeurs.get("twilio_from_number", "")).strip()
    propre["twilio_to_number"] = str(valeurs.get("twilio_to_number", "")).strip()
    propre["smtp_host"] = str(valeurs.get("smtp_host", "")).strip()
    propre["smtp_user"] = str(valeurs.get("smtp_user", "")).strip()
    propre["smtp_password"] = str(valeurs.get("smtp_password", "")).strip()
    propre["smtp_to_email"] = str(valeurs.get("smtp_to_email", "")).strip()
    propre["smtp_use_tls"] = bool(valeurs.get("smtp_use_tls", True))
    propre["alert_simulation_mode"] = bool(valeurs.get("alert_simulation_mode", True))

    return True, "", propre


class GUI_Tkinter:
    def __init__(self, root, initial_config=None, orchestrator=None):
        # Fenetre principale Tkinter et lien vers MainOrchestrator
        self.root = root
        self.config_data = dict(DEFAUT_CONFIG)
        if initial_config:
            self.config_data.update(initial_config)
        self.orchestrator = orchestrator

        self.root.title("Systeme de Videosurveillance - 6GEI311")
        self.root.configure(bg="#F7FAFC")
        self.root.resizable(False, False)

        # Elements principaux affiches a l'ecran
        self.canvas_video = None
        self.status_indicator = None
        self.diff_gauge = None

        # IMPORTANT en Tkinter : il faut garder self.photo_image en attribut de classe
        # Sinon Python efface l'image de la memoire des la fin de la fonction et l'ecran reste vide
        self.photo_image = None
        self.video_item_id = None
        self.banner_item_id = None
        self.texte_attente_id = None

        # Fenetre secondaire de configuration et champs de mot de passe
        self.fenetre_config = None
        self.entry_twilio_token = None
        self.entry_smtp_password = None
        self.etat_marche = "arrete"
        self.vars_config = {}

        # Construction de tous les boutons, zones video et journaux
        self.construire_ecran_controle()

    def construire_ecran_controle(self):
        # Cadre general avec une marge autour
        cadre_principal = tk.Frame(self.root, bg="#F7FAFC", padx=12, pady=12)
        cadre_principal.pack(fill="both", expand=True)

        # Partie du haut : la video a gauche et les controles a droite
        cadre_haut = tk.Frame(cadre_principal, bg="#F7FAFC")
        cadre_haut.pack(fill="x")

        # Zone video noire de taille fixe 640x480
        cadre_video = tk.Frame(cadre_haut, bg="#1A202C")
        cadre_video.pack(side="left")

        self.canvas_video = tk.Canvas(
            cadre_video,
            width=640,
            height=480,
            bg="#1A202C",
            highlightthickness=3,
            highlightbackground="#4A5568",
        )
        self.canvas_video.pack()
        self.texte_attente_id = self.canvas_video.create_text(
            320,
            240,
            text="En attente du flux camera (640x480)",
            fill="#A0AEC0",
            font=("Segoe UI", 12),
        )

        # Panneau blanc a droite avec l'etat, la jauge et les boutons
        cadre_droite = tk.Frame(
            cadre_haut,
            bg="#FFFFFF",
            padx=16,
            pady=16,
            highlightthickness=1,
            highlightbackground="#CBD5E0",
        )
        cadre_droite.pack(side="left", fill="both", expand=True, padx=(12, 0))

        # Voyant principal d'etat (gris arrete, vert normal, orange pause, rouge intrusion)
        self.status_indicator = tk.Label(
            cadre_droite,
            text="ETAT : ARRETE",
            bg="#EDF2F7",
            fg="#4A5568",
            font=("Segoe UI", 11, "bold"),
            padx=10,
            pady=10,
            width=24,
            relief="solid",
            bd=1,
        )
        self.status_indicator.pack(fill="x", pady=(0, 14))

        # Affichage du moteur (GPU ou CPU) et de l'adresse de la camera
        self.lbl_moteur = tk.Label(
            cadre_droite,
            text="Moteur : CPU Numba",
            bg="#FFFFFF",
            fg="#2B6CB0",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self.lbl_moteur.pack(fill="x", pady=(0, 4))

        self.lbl_source = tk.Label(
            cadre_droite,
            text="Source : Non connectee",
            bg="#FFFFFF",
            fg="#4A5568",
            font=("Segoe UI", 9),
            anchor="w",
            wraplength=250,
            justify="left",
        )
        self.lbl_source.pack(fill="x", pady=(0, 18))

        # Texte et barre de progression pour le pourcentage de mouvement
        self.lbl_variation = tk.Label(
            cadre_droite,
            text="Variation surfacique : 0.0 %",
            bg="#FFFFFF",
            fg="#1A202C",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self.lbl_variation.pack(fill="x", pady=(0, 6))

        self.diff_gauge = ttk.Progressbar(
            cadre_droite,
            orient="horizontal",
            length=240,
            mode="determinate",
            maximum=100.0,
        )
        self.diff_gauge.pack(fill="x", pady=(0, 4))

        seuil_init = self.config_data.get("area_threshold_percent", 2.0)
        self.lbl_seuil = tk.Label(
            cadre_droite,
            text=f"Seuil d'alerte : {seuil_init:.1f} %",
            bg="#FFFFFF",
            fg="#4A5568",
            font=("Segoe UI", 9),
            anchor="w",
        )
        self.lbl_seuil.pack(fill="x", pady=(0, 20))

        # Rangee des 3 boutons Demarrer, Pause et Arreter
        cadre_boutons = tk.Frame(cadre_droite, bg="#FFFFFF")
        cadre_boutons.pack(fill="x", pady=(0, 12))

        self.btn_demarrer = tk.Button(
            cadre_boutons,
            text="Demarrer",
            command=self.clic_demarrer,
            bg="#2F855A",
            fg="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            width=9,
            pady=6,
            relief="flat",
            cursor="hand2",
        )
        self.btn_demarrer.pack(side="left", expand=True, fill="x", padx=(0, 4))

        self.btn_pause = tk.Button(
            cadre_boutons,
            text="Pause",
            command=self.clic_pause,
            bg="#DD6B20",
            fg="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            width=8,
            pady=6,
            relief="flat",
            cursor="hand2",
            state="disabled",
        )
        self.btn_pause.pack(side="left", expand=True, fill="x", padx=4)

        self.btn_arreter = tk.Button(
            cadre_boutons,
            text="Arreter",
            command=self.clic_arreter,
            bg="#C53030",
            fg="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            width=8,
            pady=6,
            relief="flat",
            cursor="hand2",
            state="disabled",
        )
        self.btn_arreter.pack(side="left", expand=True, fill="x", padx=(4, 0))

        # Bouton bleu pour ouvrir la fenetre des reglages
        self.btn_config = tk.Button(
            cadre_droite,
            text="Ouvrir Configuration...",
            command=self.ouvrir_configuration,
            bg="#2B6CB0",
            fg="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
            pady=8,
            relief="flat",
            cursor="hand2",
        )
        self.btn_config.pack(fill="x", pady=(4, 0))

        # Partie du bas : journal sombre avec ascenseur pour lire les evenements en direct
        cadre_logs = tk.Frame(cadre_principal, bg="#1E1E1E", padx=10, pady=8)
        cadre_logs.pack(fill="both", expand=True, pady=(12, 0))

        tk.Label(
            cadre_logs,
            text="JOURNAL DES EVENEMENTS (LOGS TEMPS REEL) :",
            bg="#1E1E1E",
            fg="#E2E8F0",
            font=("Consolas", 9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        cadre_texte_log = tk.Frame(cadre_logs, bg="#1E1E1E")
        cadre_texte_log.pack(fill="both", expand=True)

        barre_log = tk.Scrollbar(cadre_texte_log)
        barre_log.pack(side="right", fill="y")

        # state="disabled" empeche l'utilisateur de taper dans les logs
        self.zone_logs = tk.Text(
            cadre_texte_log,
            height=7,
            bg="#1E1E1E",
            fg="#E2E8F0",
            font=("Consolas", 9),
            state="disabled",
            wrap="word",
            yscrollcommand=barre_log.set,
            bd=0,
        )
        self.zone_logs.pack(side="left", fill="both", expand=True)
        barre_log.config(command=self.zone_logs.yview)

        # Une couleur par niveau de message
        self.zone_logs.tag_config("INFO", foreground="#68D391")
        self.zone_logs.tag_config("WARN", foreground="#F6AD55")
        self.zone_logs.tag_config("ALERT", foreground="#FC8181")
        self.zone_logs.tag_config("ERROR", foreground="#F56565")

    def clic_demarrer(self):
        if self.orchestrator is not None:
            self.orchestrator.start()

    def clic_pause(self):
        if self.orchestrator is not None:
            self.orchestrator.pause()

    def clic_arreter(self):
        if self.orchestrator is not None:
            self.orchestrator.stop()

    def set_engine_label(self, texte):
        self.lbl_moteur.config(text="Moteur : " + str(texte))

    def set_running_state(self, running, paused=False):
        # Change l'apparence des boutons et du voyant selon que la surveillance tourne ou non
        if not running:
            self.etat_marche = "arrete"
            self.btn_demarrer.config(state="normal")
            self.btn_pause.config(state="disabled", text="Pause")
            self.btn_arreter.config(state="disabled")
            self.status_indicator.config(text="ETAT : ARRETE", bg="#EDF2F7", fg="#4A5568")
            self.canvas_video.config(highlightbackground="#4A5568")
        elif paused:
            self.etat_marche = "pause"
            self.btn_demarrer.config(state="disabled")
            self.btn_pause.config(state="normal", text="Reprendre")
            self.btn_arreter.config(state="normal")
            self.status_indicator.config(text="ETAT : PAUSE", bg="#FFFAF0", fg="#C05621")
            self.canvas_video.config(highlightbackground="#DD6B20")
        else:
            self.etat_marche = "actif"
            self.btn_demarrer.config(state="disabled")
            self.btn_pause.config(state="normal", text="Pause")
            self.btn_arreter.config(state="normal")
            self.status_indicator.config(text="ETAT : SURVEILLANCE", bg="#F0FFF4", fg="#2F855A")
            self.canvas_video.config(highlightbackground="#2F855A")

    def set_connection_state(self, connected, detail=""):
        # Met a jour le texte "Source : ..." en vert ou gris
        if connected:
            if detail:
                texte = "Source : " + str(detail)
            else:
                texte = "Source : Connectee"
            self.lbl_source.config(text=texte, fg="#2F855A")
        else:
            if detail:
                texte = "Source : " + str(detail)
            else:
                texte = "Source : Non connectee"
            self.lbl_source.config(text=texte, fg="#4A5568")

    def update_display(self, frame, diff_percent, is_intrusion):
        # Affiche l'image recue (tableau NumPy -> Pillow -> ImageTk) dans le canevas
        if frame is not None:
            img_np = np.array(frame, dtype=np.uint8)
            if img_np.ndim == 2:
                img_pil = Image.fromarray(img_np).convert("RGB")
            else:
                img_pil = Image.fromarray(img_np)

            if img_pil.size != (640, 480):
                img_pil = img_pil.resize((640, 480))

            self.photo_image = ImageTk.PhotoImage(img_pil)

            # On supprime le message "En attente..." des qu'une vraie image arrive
            if self.texte_attente_id is not None:
                self.canvas_video.delete(self.texte_attente_id)
                self.texte_attente_id = None

            # On modifie l'image deja creee plutot que d'en empiler de nouvelles en memoire
            if self.video_item_id is None:
                self.video_item_id = self.canvas_video.create_image(
                    0, 0, anchor="nw", image=self.photo_image
                )
            else:
                self.canvas_video.itemconfig(self.video_item_id, image=self.photo_image)

        # Mise a jour du pourcentage (borne entre 0 % et 100 %) et de la barre
        valeur = float(diff_percent)
        if valeur < 0.0:
            valeur = 0.0
        if valeur > 100.0:
            valeur = 100.0

        self.lbl_variation.config(text=f"Variation surfacique : {valeur:.1f} %")
        self.diff_gauge["value"] = valeur

        # On retire l'ancien bandeau rouge avant de savoir s'il faut le redessiner
        if self.banner_item_id is not None:
            self.canvas_video.delete(self.banner_item_id)
            self.banner_item_id = None

        if is_intrusion:
            self.status_indicator.config(
                text="ETAT : INTRUSION",
                bg="#FFF5F5",
                fg="#C53030",
            )
            self.canvas_video.config(highlightbackground="#C53030")
            self.banner_item_id = self.canvas_video.create_text(
                320,
                22,
                text="[ INTRUSION DETECTEE ]",
                fill="#FC8181",
                font=("Segoe UI", 12, "bold"),
            )
        elif self.etat_marche == "actif":
            self.status_indicator.config(
                text="ETAT : SURVEILLANCE",
                bg="#F0FFF4",
                fg="#2F855A",
            )
            self.canvas_video.config(highlightbackground="#2F855A")

    def append_log(self, level, source, message):
        # Ajoute une ligne horodatee dans la zone de logs en bas
        horodatage = datetime.now().strftime("%H:%M:%S")
        niveau = str(level).upper()
        ligne = f"{horodatage} [{niveau}] [{source}] {message}\n"

        # Choix de la couleur selon le niveau
        tag = "INFO"
        if niveau == "WARN":
            tag = "WARN"
        elif niveau == "ALERT":
            tag = "ALERT"
        elif niveau == "ERROR":
            tag = "ERROR"

        # On deverrouille temporairement le widget Text pour inserer, puis on reverrouille
        self.zone_logs.config(state="normal")
        self.zone_logs.insert(tk.END, ligne, tag)

        # index("end-1c") renvoie la position de la derniere ligne, par exemple "45.0"
        position_fin = self.zone_logs.index("end-1c")
        nb_lignes = int(position_fin.split(".")[0])
        if nb_lignes > 500:
            self.zone_logs.delete("1.0", "50.0")

        self.zone_logs.see(tk.END)
        self.zone_logs.config(state="disabled")

    def ouvrir_configuration(self):
        # Si la fenetre de reglages est deja ouverte, on la remet devant sans en creer une 2e
        if self.fenetre_config is not None and self.fenetre_config.winfo_exists():
            self.fenetre_config.lift()
            self.fenetre_config.focus_force()
            return

        fen = tk.Toplevel(self.root)
        fen.title("Configuration des parametres")
        fen.configure(bg="#F7FAFC")
        fen.resizable(False, False)
        self.fenetre_config = fen

        cadre = tk.Frame(fen, bg="#F7FAFC", padx=18, pady=14)
        cadre.pack(fill="both", expand=True)

        # Variables Tkinter reliees directement aux champs de saisie du formulaire
        self.vars_config = {
            "camera_url": tk.StringVar(value=self.config_data.get("camera_url", "")),
            "camera_interval_sec": tk.StringVar(
                value=str(self.config_data.get("camera_interval_sec", 1.0))
            ),
            "camera_timeout_sec": tk.StringVar(
                value=str(self.config_data.get("camera_timeout_sec", 2.0))
            ),
            "fallback_image_dir": tk.StringVar(value=self.config_data.get("fallback_image_dir", "")),
            "area_threshold_percent": tk.DoubleVar(
                value=float(self.config_data.get("area_threshold_percent", 2.0))
            ),
            "twilio_account_sid": tk.StringVar(value=self.config_data.get("twilio_account_sid", "")),
            "twilio_auth_token": tk.StringVar(value=self.config_data.get("twilio_auth_token", "")),
            "twilio_from_number": tk.StringVar(value=self.config_data.get("twilio_from_number", "")),
            "twilio_to_number": tk.StringVar(value=self.config_data.get("twilio_to_number", "")),
            "smtp_host": tk.StringVar(value=self.config_data.get("smtp_host", "")),
            "smtp_port": tk.StringVar(value=str(self.config_data.get("smtp_port", 587))),
            "smtp_user": tk.StringVar(value=self.config_data.get("smtp_user", "")),
            "smtp_password": tk.StringVar(value=self.config_data.get("smtp_password", "")),
            "smtp_to_email": tk.StringVar(value=self.config_data.get("smtp_to_email", "")),
            "smtp_use_tls": tk.BooleanVar(value=bool(self.config_data.get("smtp_use_tls", True))),
            "alert_simulation_mode": tk.BooleanVar(
                value=bool(self.config_data.get("alert_simulation_mode", True))
            ),
        }

        # Section 1 : Parametres de la camera IP
        tk.Label(
            cadre, text="1. Source video (Camera IP)", bg="#F7FAFC", fg="#2B6CB0",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 4))
        tk.Label(cadre, text="URL du flux HTTP :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(anchor="w")
        tk.Entry(cadre, textvariable=self.vars_config["camera_url"], width=58).pack(fill="x", pady=(0, 6))

        ligne_cam = tk.Frame(cadre, bg="#F7FAFC")
        ligne_cam.pack(fill="x", pady=(0, 6))
        tk.Label(ligne_cam, text="Cadence (sec) :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(
            ligne_cam, textvariable=self.vars_config["camera_interval_sec"], width=8
        ).pack(side="left", padx=(6, 14))
        tk.Label(ligne_cam, text="Timeout (sec) :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(
            ligne_cam, textvariable=self.vars_config["camera_timeout_sec"], width=8
        ).pack(side="left", padx=(6, 14))
        tk.Label(
            ligne_cam, text="Resolution : 640 x 480", bg="#F7FAFC", fg="#4A5568", font=("Segoe UI", 9)
        ).pack(side="left")

        tk.Label(
            cadre, text="Dossier secours local (optionnel) :", bg="#F7FAFC", font=("Segoe UI", 9)
        ).pack(anchor="w")
        tk.Entry(
            cadre, textvariable=self.vars_config["fallback_image_dir"], width=58
        ).pack(fill="x", pady=(0, 10))

        # Section 2 : Curseur de sensibilite entre 1 % et 20 %
        tk.Label(
            cadre, text="2. Detection de mouvement", bg="#F7FAFC", fg="#2B6CB0",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 4))
        seuil_actuel = self.vars_config["area_threshold_percent"].get()
        self.lbl_seuil_cfg = tk.Label(
            cadre,
            text=f"Sensibilite (% surface modifiee) : {seuil_actuel:.1f} %",
            bg="#F7FAFC",
            font=("Segoe UI", 9),
        )
        self.lbl_seuil_cfg.pack(anchor="w")

        curseur = tk.Scale(
            cadre,
            from_=1.0,
            to=20.0,
            resolution=0.5,
            orient="horizontal",
            variable=self.vars_config["area_threshold_percent"],
            command=self.sur_changement_seuil,
            showvalue=False,
            bg="#F7FAFC",
            highlightthickness=0,
        )
        curseur.pack(fill="x")

        ligne_bornes = tk.Frame(cadre, bg="#F7FAFC")
        ligne_bornes.pack(fill="x", pady=(0, 10))
        tk.Label(
            ligne_bornes, text="1% (Tres sensible)", bg="#F7FAFC", fg="#718096", font=("Segoe UI", 8)
        ).pack(side="left")
        tk.Label(
            ligne_bornes, text="20% (Faible)", bg="#F7FAFC", fg="#718096", font=("Segoe UI", 8)
        ).pack(side="right")

        # Section 3 : Reglages Twilio pour SMS (le token est masque par des etoiles)
        tk.Label(
            cadre, text="3. Passerelle Twilio (SMS)", bg="#F7FAFC", fg="#2B6CB0",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 4))
        tk.Label(cadre, text="Account SID :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(anchor="w")
        tk.Entry(
            cadre, textvariable=self.vars_config["twilio_account_sid"], width=58
        ).pack(fill="x", pady=(0, 4))
        tk.Label(cadre, text="Auth Token :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(anchor="w")
        self.entry_twilio_token = tk.Entry(
            cadre, textvariable=self.vars_config["twilio_auth_token"], width=58, show="*"
        )
        self.entry_twilio_token.pack(fill="x", pady=(0, 4))

        ligne_sms = tk.Frame(cadre, bg="#F7FAFC")
        ligne_sms.pack(fill="x", pady=(0, 10))
        tk.Label(ligne_sms, text="Numero Twilio :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(
            ligne_sms, textvariable=self.vars_config["twilio_from_number"], width=16
        ).pack(side="left", padx=(6, 14))
        tk.Label(ligne_sms, text="Destinataire :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(
            ligne_sms, textvariable=self.vars_config["twilio_to_number"], width=16
        ).pack(side="left", padx=(6, 0))

        # Section 4 : Reglages SMTP pour courriels (le mot de passe est masque par des etoiles)
        tk.Label(
            cadre, text="4. Serveur de courriel SMTP", bg="#F7FAFC", fg="#2B6CB0",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 4))
        ligne_smtp = tk.Frame(cadre, bg="#F7FAFC")
        ligne_smtp.pack(fill="x", pady=(0, 4))
        tk.Label(ligne_smtp, text="Serveur :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(
            ligne_smtp, textvariable=self.vars_config["smtp_host"], width=24
        ).pack(side="left", padx=(6, 10))
        tk.Label(ligne_smtp, text="Port :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(
            ligne_smtp, textvariable=self.vars_config["smtp_port"], width=7
        ).pack(side="left", padx=(6, 10))
        tk.Checkbutton(
            ligne_smtp, text="TLS", variable=self.vars_config["smtp_use_tls"], bg="#F7FAFC"
        ).pack(side="left")

        ligne_cred = tk.Frame(cadre, bg="#F7FAFC")
        ligne_cred.pack(fill="x", pady=(0, 4))
        tk.Label(ligne_cred, text="Compte :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(
            ligne_cred, textvariable=self.vars_config["smtp_user"], width=22
        ).pack(side="left", padx=(6, 10))
        tk.Label(ligne_cred, text="Mot de passe :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        self.entry_smtp_password = tk.Entry(
            ligne_cred, textvariable=self.vars_config["smtp_password"], width=20, show="*"
        )
        self.entry_smtp_password.pack(side="left", padx=(6, 0))

        ligne_dest = tk.Frame(cadre, bg="#F7FAFC")
        ligne_dest.pack(fill="x", pady=(0, 12))
        tk.Label(ligne_dest, text="Destinataire :", bg="#F7FAFC", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(
            ligne_dest, textvariable=self.vars_config["smtp_to_email"], width=24
        ).pack(side="left", padx=(6, 12))
        tk.Checkbutton(
            ligne_dest,
            text="Mode simulation",
            variable=self.vars_config["alert_simulation_mode"],
            bg="#F7FAFC",
        ).pack(side="left")

        # Boutons Tester l'alerte et Enregistrer & Appliquer
        ligne_actions = tk.Frame(cadre, bg="#F7FAFC")
        ligne_actions.pack(fill="x")
        tk.Button(
            ligne_actions,
            text="Tester l'alerte",
            command=self.clic_tester_alerte,
            bg="#FFFFFF",
            fg="#2B6CB0",
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=7,
            relief="solid",
            bd=1,
            cursor="hand2",
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))

        tk.Button(
            ligne_actions,
            text="Enregistrer & Appliquer",
            command=self.clic_enregistrer,
            bg="#2F855A",
            fg="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=7,
            relief="flat",
            cursor="hand2",
        ).pack(side="left", expand=True, fill="x", padx=(6, 0))

        # Petite ligne de texte pour informer tout de suite l'utilisateur apres un clic sur Tester
        self.lbl_statut_cfg = tk.Label(
            cadre,
            text="",
            bg="#F7FAFC",
            fg="#2B6CB0",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        )
        self.lbl_statut_cfg.pack(fill="x", pady=(8, 0))

    def sur_changement_seuil(self, valeur_str):
        # Appele automatiquement des qu'on glisse le curseur : applique le seuil en direct
        try:
            seuil = float(valeur_str)
        except ValueError:
            return
        if hasattr(self, "lbl_seuil_cfg") and self.lbl_seuil_cfg.winfo_exists():
            self.lbl_seuil_cfg.config(text=f"Sensibilite (% surface modifiee) : {seuil:.1f} %")
        self.lbl_seuil.config(text=f"Seuil d'alerte : {seuil:.1f} %")
        self.config_data["area_threshold_percent"] = seuil
        if self.orchestrator is not None:
            self.orchestrator.on_threshold_change(seuil)

    def lire_vars_formulaire(self):
        # Lit le contenu de chaque champ Tkinter pour en faire un dictionnaire Python normal
        valeurs = {}
        for cle in self.vars_config:
            var = self.vars_config[cle]
            valeurs[cle] = var.get()
        return valeurs

    def clic_tester_alerte(self):
        # Verifie la saisie, affiche un rappel utile et lance le message de test
        valeurs = self.lire_vars_formulaire()
        ok, err, propre = valider_config_formulaire(valeurs, self.config_data)
        if not ok:
            messagebox.showerror("Parametre invalide", err, parent=self.fenetre_config)
            return
        if hasattr(self, "lbl_statut_cfg") and self.lbl_statut_cfg.winfo_exists():
            if propre.get("alert_simulation_mode"):
                self.lbl_statut_cfg.config(
                    text="Mode simulation coche : test local seulement (decochez pour vrai courriel/SMS).",
                    fg="#C05621",
                )
            else:
                self.lbl_statut_cfg.config(
                    text="Envoi du test en cours... Consultez le journal de la fenetre principale.",
                    fg="#2B6CB0",
                )
        if self.orchestrator is not None:
            self.orchestrator.on_test_alerts(propre)

    def clic_enregistrer(self):
        # Verifie la saisie, applique la nouvelle configuration et ferme la fenetre secondaire
        valeurs = self.lire_vars_formulaire()
        ok, err, propre = valider_config_formulaire(valeurs, self.config_data)
        if not ok:
            messagebox.showerror("Parametre invalide", err, parent=self.fenetre_config)
            return
        self.config_data = propre
        self.lbl_seuil.config(text=f"Seuil d'alerte : {propre['area_threshold_percent']:.1f} %")
        if self.orchestrator is not None:
            self.orchestrator.on_apply_config(propre)
        if self.fenetre_config is not None and self.fenetre_config.winfo_exists():
            self.fenetre_config.destroy()
            self.fenetre_config = None

    def get_config(self):
        return dict(self.config_data)
