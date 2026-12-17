# Module camera : recupere les images JPEG de la camera IP par HTTP
# IMPORTANT : on utilise Pillow pour lire le JPEG (interdiction d'utiliser OpenCV)

import io
import os
import queue
import threading
import time

import numpy as np
import requests
from PIL import Image

# Taille fixe de toutes les images manipulees par le logiciel (640 par 480 pixels)
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
# Delai maximum d'attente d'une reponse HTTP avant d'abandonner la requete
DEFAULT_TIMEOUT_SEC = 2.0
# Pause entre deux photos (1.0 seconde = environ 1 image par seconde)
DEFAULT_INTERVAL_SEC = 1.0


class CameraClient:
    def __init__(
        self,
        url,
        image_queue,
        timeout=DEFAULT_TIMEOUT_SEC,
        interval=DEFAULT_INTERVAL_SEC,
        status_queue=None,
        fallback_dir="",
    ):
        # Adresse web HTTP de la camera (exemple : http://.../image.cgi)
        self.url = url
        # File d'attente partagee pour envoyer les images vers ImageProcessor
        self.image_queue = image_queue
        # Duree maximale d'une requete HTTP en secondes
        self.timeout = float(timeout)
        # Temps souhaite entre deux captures d'images
        self.interval = float(interval)
        # File optionnelle pour ecrire des messages dans le journal de l'ecran
        self.status_queue = status_queue
        # Dossier d'images locales utilise en secours si la camera web coupe
        self.fallback_dir = fallback_dir

        # Thread qui tournera en arriere-plan pour ne pas bloquer l'interface
        self.thread = None
        # Indique si la derniere requete vers la camera web a reussi
        self.connectee = False
        # Indique si on est actuellement en train de lire le dossier de secours local
        self.en_secours = False
        # Compteur pour passer d'une image a la suivante dans le dossier de secours
        self.index_secours = 0

    def decoder_jpeg(self, octets_jpeg):
        # Si le serveur a renvoye 0 octet, on arrete tout de suite avec une erreur claire
        if not octets_jpeg:
            raise ValueError("Image vide recue de la camera.")

        # io.BytesIO met les octets recus du reseau dans un faux fichier en memoire
        # Ensuite Pillow ouvre ce flux et force le format couleur RGB (Rouge, Vert, Bleu)
        flux_memoire = io.BytesIO(octets_jpeg)
        img = Image.open(flux_memoire).convert("RGB")

        # Si l'image recue n'a pas la bonne taille, on la redimensionne en 640x480
        if img.size != (FRAME_WIDTH, FRAME_HEIGHT):
            img = img.resize((FRAME_WIDTH, FRAME_HEIGHT))

        # On transforme l'image Pillow en tableau de nombres entiers (0 a 255) pour NumPy
        # La forme finale du tableau est (480 lignes, 640 colonnes, 3 couleurs)
        tableau = np.array(img, dtype=np.uint8)
        return tableau

    def fetch_frame(self):
        # Envoie une requete HTTP GET vers la camera avec un delai maximum (timeout)
        reponse = requests.get(self.url, timeout=self.timeout)
        # Declenche une erreur Python si le site repond 404, 500, etc.
        reponse.raise_for_status()
        # Transforme les octets bruts recus en tableau NumPy RGB 640x480
        return self.decoder_jpeg(reponse.content)

    def lire_image_locale(self):
        # Si aucun dossier secours n'est configure ou s'il n'existe pas, on ne fait rien
        if not self.fallback_dir:
            return None
        if not os.path.isdir(self.fallback_dir):
            return None

        # On recupere la liste de toutes les images .jpg, .jpeg ou .png du dossier
        fichiers = []
        for nom in sorted(os.listdir(self.fallback_dir)):
            nom_min = nom.lower()
            if nom_min.endswith(".jpg") or nom_min.endswith(".jpeg") or nom_min.endswith(".png"):
                chemin_complet = os.path.join(self.fallback_dir, nom)
                fichiers.append(chemin_complet)

        # Si le dossier est vide, on retourne None
        if len(fichiers) == 0:
            return None

        # Le modulo (%) permet de revenir a la 1re image quand on depasse la derniere
        position = self.index_secours % len(fichiers)
        chemin = fichiers[position]
        self.index_secours = self.index_secours + 1

        try:
            with open(chemin, "rb") as fichier:
                contenu = fichier.read()
            return self.decoder_jpeg(contenu)
        except Exception:
            # Si un fichier image est abime, on l'ignore sans faire planter l'application
            return None

    def ajouter_dans_file(self, timestamp, frame):
        # Regle "drop-oldest" : la file ne garde que 5 images maximum
        # Si elle est deja pleine, on jette d'abord la plus vieille image avant d'ajouter la neuve
        if self.image_queue.full():
            try:
                self.image_queue.get_nowait()
            except queue.Empty:
                pass

        try:
            # On depose l'heure exacte et l'image ensemble dans un tuple (timestamp, frame)
            self.image_queue.put_nowait((timestamp, frame))
        except queue.Full:
            pass

    def envoyer_log(self, niveau, message):
        # Envoie un texte d'information ou d'avertissement vers le journal de l'ecran
        if self.status_queue is not None:
            self.status_queue.put((niveau, "CameraClient", message))

    def update_config(self, url, interval, timeout=DEFAULT_TIMEOUT_SEC, fallback_dir=None):
        # Met a jour les reglages camera pendant que le programme tourne
        self.url = url

        # On evite des valeurs trop petites qui surchargeraient le reseau ou bloqueraient le PC
        nouvel_intervalle = float(interval)
        if nouvel_intervalle < 0.1:
            nouvel_intervalle = 0.1
        self.interval = nouvel_intervalle

        nouveau_timeout = float(timeout)
        if nouveau_timeout < 0.5:
            nouveau_timeout = 0.5
        self.timeout = nouveau_timeout

        if fallback_dir is not None:
            self.fallback_dir = fallback_dir

    def start_capture(self, stop_event, pause_event=None):
        # Cette boucle tourne en continu dans un thread separe tant qu'on n'a pas clique sur Arreter
        while not stop_event.is_set():
            # Si l'utilisateur a mis sur Pause, on attend 0.1 s et on recommence la boucle
            if pause_event is not None and pause_event.is_set():
                stop_event.wait(0.1)
                continue

            debut = time.time()
            try:
                # 1. On essaie de recuperer une image sur la camera HTTP
                frame = self.fetch_frame()

                # Si on etait deconnecte avant, on signale dans le journal que c'est revenu
                if not self.connectee:
                    self.connectee = True
                    self.en_secours = False
                    self.envoyer_log("INFO", "Camera connectee : " + str(self.url))

                # 2. On envoie l'image vers le calcul
                self.ajouter_dans_file(time.time(), frame)

                # 3. On calcule combien de temps il reste a attendre pour respecter la cadence
                temps_ecoule = time.time() - debut
                attente = self.interval - temps_ecoule
                if attente < 0.05:
                    attente = 0.05
                stop_event.wait(attente)

            except Exception as err:
                # Si la camera ne repond pas (pas de reseau, timeout, mauvaise URL)
                if self.connectee:
                    self.connectee = False
                self.envoyer_log("WARN", "Camera indisponible : " + str(err))

                # On cherche une image de remplacement dans le dossier local s'il est configure
                frame_secours = self.lire_image_locale()
                if frame_secours is not None:
                    if not self.en_secours:
                        self.en_secours = True
                        self.envoyer_log("INFO", "Mode secours local active.")
                    self.ajouter_dans_file(time.time(), frame_secours)
                    stop_event.wait(self.interval)
                else:
                    # Sinon on attend quelques secondes (max 5 s) avant de reessayer sans planter
                    attente_err = self.interval
                    if attente_err < 1.0:
                        attente_err = 1.0
                    if attente_err > 5.0:
                        attente_err = 5.0
                    stop_event.wait(attente_err)

    def start_thread(self, stop_event, pause_event=None):
        # On lance start_capture dans un thread "daemon" (se ferme tout seul si le main s'arrete)
        self.thread = threading.Thread(
            target=self.start_capture,
            args=(stop_event, pause_event),
            daemon=True,
        )
        self.thread.start()
        return self.thread
