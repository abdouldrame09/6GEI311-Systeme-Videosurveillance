# Tests unitaires pour ImageProcessor (CPU, repli GPU, fixtures JPEG et worker)

import multiprocessing
import os
import time

import numpy as np
from PIL import Image

from image_processor import ImageProcessor, cuda, run_worker

# Chemin vers le dossier tests/fixtures/ contenant nos 3 images de test
DOSSIER_COURANT = os.path.dirname(os.path.abspath(__file__))
DOSSIER_FIXTURES = os.path.join(DOSSIER_COURANT, "fixtures")


def test_images_identiques():
    # Deux images exactement pareilles doivent donner 0.0 % de mouvement
    proc = ImageProcessor(pixel_threshold=25, area_threshold=2.0, prefer_cuda=False)
    image = np.full((480, 640, 3), 120, dtype=np.uint8)

    diff1, alerte1 = proc.compute_diff(image)
    diff2, alerte2 = proc.compute_diff(image.copy())

    assert diff1 == 0.0
    assert alerte1 is False
    assert diff2 == 0.0
    assert alerte2 is False


def test_bruit_leger():
    # Une petite difference de +10 ou -10 sur 255 (< seuil pixel 25) doit etre ignoree
    proc = ImageProcessor(pixel_threshold=25, area_threshold=2.0, prefer_cuda=False)
    fond = np.full((480, 640, 3), 100, dtype=np.uint8)
    bruit_plus = np.full((480, 640, 3), 110, dtype=np.uint8)
    bruit_moins = np.full((480, 640, 3), 90, dtype=np.uint8)

    proc.compute_diff(fond)
    diff_plus, alerte_plus = proc.compute_diff(bruit_plus)
    diff_moins, alerte_moins = proc.compute_diff(bruit_moins)

    assert diff_plus == 0.0
    assert alerte_plus is False
    assert diff_moins == 0.0
    assert alerte_moins is False


def test_intrusion():
    # On change 24 lignes sur 480 (soit exactement 5 % de l'image) : alerte (> 2 %)
    proc = ImageProcessor(pixel_threshold=25, area_threshold=2.0, prefer_cuda=False)
    fond = np.zeros((480, 640, 3), dtype=np.uint8)
    intrusion = fond.copy()
    intrusion[0:24, :, :] = 255

    proc.compute_diff(fond)
    diff, alerte = proc.compute_diff(intrusion)

    assert diff == 5.0
    assert alerte is True


def test_fixtures_jpeg_reelles():
    # Teste nos 3 vraies images JPEG du dossier tests/fixtures/
    img_ref = Image.open(os.path.join(DOSSIER_FIXTURES, "01_reference_calme.jpg"))
    img_bruit = Image.open(os.path.join(DOSSIER_FIXTURES, "02_bruit_leger.jpg"))
    img_intr = Image.open(os.path.join(DOSSIER_FIXTURES, "03_intrusion_detectee.jpg"))

    ref = np.array(img_ref)
    bruit = np.array(img_bruit)
    intrusion = np.array(img_intr)

    proc = ImageProcessor(pixel_threshold=25, area_threshold=2.0, prefer_cuda=False)
    diff_ref, alerte_ref = proc.compute_diff(ref)
    assert diff_ref == 0.0
    assert alerte_ref is False

    # Le petit bruit doit rester sous le seuil
    diff_bruit, alerte_bruit = proc.compute_diff(bruit)
    assert diff_bruit < 1.0
    assert alerte_bruit is False

    # reset() remet l'image de reference a None avant un nouveau test
    proc.reset()
    assert proc.previous_frame is None
    proc.compute_diff(ref)
    diff_intr, alerte_intr = proc.compute_diff(intrusion)
    assert diff_intr > 2.0
    assert alerte_intr is True

    # Si on monte le seuil a 10 %, la meme intrusion ne declenche plus d'alerte
    proc.reset()
    proc.compute_diff(ref)
    diff_haut, alerte_haut = proc.compute_diff(intrusion, area_threshold=10.0)
    assert diff_haut == diff_intr
    assert alerte_haut is False


def test_repli_si_cuda_absent(monkeypatch):
    # Simule un PC sans carte Nvidia et verifie le passage sur CPU sans erreur
    def faux_cuda_absent():
        return False

    monkeypatch.setattr(cuda, "is_available", faux_cuda_absent)
    proc = ImageProcessor(prefer_cuda=True)
    assert proc.use_cuda is False

    img1 = np.zeros((480, 640, 3), dtype=np.uint8)
    img2 = np.full((480, 640, 3), 200, dtype=np.uint8)
    proc.compute_diff(img1)
    diff, alerte = proc.compute_diff(img2)
    assert diff == 100.0
    assert alerte is True


def test_worker_processus_separe():
    # Lance run_worker dans un vrai sous-processus avec les files multiprocessing
    img_q = multiprocessing.Queue(maxsize=5)
    res_q = multiprocessing.Queue()
    stop_evt = multiprocessing.Event()
    seuil = multiprocessing.Value("d", 2.0)

    worker = multiprocessing.Process(
        target=run_worker,
        args=(img_q, res_q, stop_evt, seuil, 25, False),
    )
    worker.start()
    try:
        img_a = np.zeros((480, 640, 3), dtype=np.uint8)
        img_b = img_a.copy()
        img_b[0:48, :, :] = 200  # 48 lignes sur 480 = 10 % modifies

        img_q.put((time.time(), img_a))
        img_q.put((time.time(), img_b))

        ts1, frame1, diff1, alerte1 = res_q.get(timeout=15)
        ts2, frame2, diff2, alerte2 = res_q.get(timeout=15)

        assert diff1 == 0.0
        assert alerte1 is False
        assert diff2 == 10.0
        assert alerte2 is True
    finally:
        stop_evt.set()
        worker.join(timeout=3.0)
        if worker.is_alive():
            worker.terminate()
        assert not worker.is_alive()
