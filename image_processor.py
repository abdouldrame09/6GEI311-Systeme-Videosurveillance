# Module de traitement d'images et de detection de mouvement (NumPy + Numba)
# IMPORTANT : aucune fonction OpenCV (cv2) n'est utilisee ici

import queue
import numpy as np
from numba import cuda, int32, njit, prange

# Taille standard des images et seuils par defaut
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
# Difference minimum de luminosite (sur 255) pour dire qu'un pixel a change
DEFAULT_PIXEL_THRESHOLD = 25
# Pourcentage minimum de pixels modifies dans toute l'image pour declencher une alerte
DEFAULT_AREA_THRESHOLD = 2.0


@njit(parallel=True)
def convertir_en_gris(image_rgb):
    # Transforme une image couleur (3 valeurs R, G, B par pixel) en image noir et blanc (1 valeur)
    # Le decorateur @njit(parallel=True) demande a Numba de compiler cette fonction en code rapide
    hauteur = image_rgb.shape[0]
    largeur = image_rgb.shape[1]
    image_gris = np.empty((hauteur, largeur), dtype=np.uint8)

    # prange repartit automatiquement les lignes de l'image sur tous les coeurs du processeur
    for y in prange(hauteur):
        for x in range(largeur):
            r = image_rgb[y, x, 0]
            g = image_rgb[y, x, 1]
            b = image_rgb[y, x, 2]
            # Formule standard de luminance percue par l'oeil humain
            gris = 0.299 * r + 0.587 * g + 0.114 * b
            if gris > 255:
                gris = 255
            image_gris[y, x] = np.uint8(gris)

    return image_gris


@njit(parallel=True)
def compter_pixels_modifies_cpu(img_prec, img_cour, seuil_pixel):
    # Compare chaque pixel de la nouvelle image avec celui de l'image precedente sur le CPU
    hauteur = img_cour.shape[0]
    largeur = img_cour.shape[1]
    nb_modifies = 0

    for y in prange(hauteur):
        for x in range(largeur):
            # Attention : les pixels sont en uint8 (positifs de 0 a 255)
            # On convertit explicitement en int32 (signe) pour eviter un depassement uint8 sur diff < 0
            diff = int32(img_cour[y, x]) - int32(img_prec[y, x])
            if diff < 0:
                diff = -diff
            # On compte le pixel seulement s'il a assez change (sinon c'est du bruit de la camera)
            if diff >= seuil_pixel:
                nb_modifies += 1

    return nb_modifies


@cuda.jit
def noyau_diff_cuda(img_prec, img_cour, seuil_pixel, compteur):
    # Meme calcul que ci-dessus, mais execute en parallele sur carte graphique Nvidia (GPU)
    # Chaque petit calcul (thread GPU) s'occupe d'un seul pixel (x, y)
    y, x = cuda.grid(2)

    # On verifie qu'on ne sort pas des bords de l'image
    if y < img_cour.shape[0] and x < img_cour.shape[1]:
        diff = int32(img_cour[y, x]) - int32(img_prec[y, x])
        if diff < 0:
            diff = -diff
        if diff >= seuil_pixel:
            # atomic.add evite que deux calculs GPU ecrivent dans compteur exactement en meme temps
            cuda.atomic.add(compteur, 0, 1)


class ImageProcessor:
    def __init__(self, pixel_threshold=25, area_threshold=2.0, prefer_cuda=True):
        self.pixel_threshold = int(pixel_threshold)
        self.area_threshold = float(area_threshold)
        # Contient la derniere image en noir et blanc pour la comparer a la suivante
        self.previous_frame = None

        # On verifie si ce PC possede une carte graphique Nvidia compatible CUDA
        # Sinon on passe automatiquement sur CPU (comme sur les ordinateurs du labo UQAC)
        self.use_cuda = False
        if prefer_cuda:
            try:
                self.use_cuda = cuda.is_available()
            except Exception:
                self.use_cuda = False

    def reset(self):
        # Efface l'image de reference en memoire (repart a zero a la prochaine image)
        self.previous_frame = None

    def compute_diff(self, frame, area_threshold=None):
        # Si l'image est deja en 2 dimensions (noir et blanc), on la garde telle quelle
        # Sinon elle est en 3 dimensions (RGB) et on la passe en niveaux de gris
        if frame.ndim == 2:
            img_courante = np.array(frame, dtype=np.uint8)
        else:
            img_couleur = np.array(frame, dtype=np.uint8)
            img_courante = convertir_en_gris(img_couleur)

        # Pour la toute premiere image (ou si la taille change), on n'a pas encore de comparaison
        if self.previous_frame is None or self.previous_frame.shape != img_courante.shape:
            self.previous_frame = img_courante
            return 0.0, False

        nb_modifies = 0
        if self.use_cuda:
            try:
                # On copie les deux images et un compteur (a 0) dans la memoire de la carte graphique
                d_prec = cuda.to_device(self.previous_frame)
                d_cour = cuda.to_device(img_courante)
                d_compteur = cuda.to_device(np.zeros(1, dtype=np.int32))

                # On decoupe l'image en petits carres de 16x16 pixels pour le GPU
                threads = (16, 16)
                blocs_y = (img_courante.shape[0] + 15) // 16
                blocs_x = (img_courante.shape[1] + 15) // 16
                noyau_diff_cuda[(blocs_y, blocs_x), threads](
                    d_prec, d_cour, self.pixel_threshold, d_compteur
                )
                # On ramene uniquement le resultat du compteur depuis le GPU vers le PC
                nb_modifies = int(d_compteur.copy_to_host()[0])
            except Exception:
                # Si la carte graphique rencontre un probleme, on continue sur CPU sans planter
                self.use_cuda = False
                nb_modifies = compter_pixels_modifies_cpu(
                    self.previous_frame, img_courante, self.pixel_threshold
                )
        else:
            # Calcul normal sur le processeur (CPU) avec Numba
            nb_modifies = compter_pixels_modifies_cpu(
                self.previous_frame, img_courante, self.pixel_threshold
            )

        # L'image actuelle devient la reference pour le tour suivant
        self.previous_frame = img_courante

        # Pourcentage de la surface modifiee par rapport au nombre total de pixels (307 200)
        pourcentage = (nb_modifies / img_courante.size) * 100.0
        diff_percent = round(pourcentage, 2)

        # Choix du seuil : soit celui passe en parametre (curseur), soit celui par defaut
        if area_threshold is None:
            seuil = self.area_threshold
        else:
            seuil = float(area_threshold)

        is_intrusion = diff_percent > seuil
        return diff_percent, is_intrusion


def run_worker(
    img_q,
    res_q,
    stop_evt,
    shared_threshold=None,
    pixel_threshold=DEFAULT_PIXEL_THRESHOLD,
    prefer_cuda=True,
):
    # Cette fonction tourne dans un processus Python separe
    # Cela evite que les gros calculs ne figent la fenetre graphique Tkinter
    processor = ImageProcessor(
        pixel_threshold=pixel_threshold,
        prefer_cuda=prefer_cuda,
    )

    # Echauffement rapide : on execute une fois sur une minuscule image 8x8
    # Comme ca Numba compile le code tout de suite au demarrage au lieu d'attendre la vraie camera
    convertir_en_gris(np.zeros((8, 8, 3), dtype=np.uint8))
    compter_pixels_modifies_cpu(
        np.zeros((8, 8), dtype=np.uint8),
        np.zeros((8, 8), dtype=np.uint8),
        pixel_threshold,
    )

    # Boucle de travail jusqu'a ce que stop_evt soit active par MainOrchestrator
    while not stop_evt.is_set():
        try:
            # On attend au maximum 0.2 s une image dans la file pour pouvoir verifier stop_evt souvent
            element = img_q.get(timeout=0.2)
        except queue.Empty:
            continue

        # Si MainOrchestrator envoie None, c'est le signal pour sortir tout de suite
        if element is None:
            break

        timestamp, frame = element

        # Si le curseur graphique partage une valeur, on lit son nouveau seuil en direct
        seuil = processor.area_threshold
        if shared_threshold is not None:
            seuil = float(shared_threshold.value)

        diff_percent, is_intrusion = processor.compute_diff(frame, seuil)
        # On envoie le resultat calcule vers la file de sortie lue par l'ecran
        res_q.put((timestamp, frame, diff_percent, is_intrusion))
