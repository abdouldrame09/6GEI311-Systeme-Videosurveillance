# Tests Sprint 2 pour ImageProcessor (sans OpenCV)

import multiprocessing
import time

import numpy as np

from image_processor import ImageProcessor, run_worker


def test_images_identiques():
    # Deux images identiques donnent 0.0 % de difference
    proc = ImageProcessor(pixel_threshold=25, area_threshold=2.0, prefer_cuda=False)
    image = np.full((480, 640, 3), 120, dtype=np.uint8)

    diff1, alerte1 = proc.compute_diff(image)
    diff2, alerte2 = proc.compute_diff(image.copy())

    assert diff1 == 0.0
    assert alerte1 is False
    assert diff2 == 0.0
    assert alerte2 is False


def test_bruit_leger():
    # Une petite variation de 10/255 (< seuil pixel 25) est filtree
    proc = ImageProcessor(pixel_threshold=25, area_threshold=2.0, prefer_cuda=False)
    fond = np.full((480, 640, 3), 100, dtype=np.uint8)
    bruit = np.full((480, 640, 3), 110, dtype=np.uint8)

    proc.compute_diff(fond)
    diff, alerte = proc.compute_diff(bruit)

    assert diff == 0.0
    assert alerte is False


def test_intrusion():
    # On change 24 lignes sur 480 (5 % de l'image) : declenche l'alerte (> 2 %)
    proc = ImageProcessor(pixel_threshold=25, area_threshold=2.0, prefer_cuda=False)
    fond = np.zeros((480, 640, 3), dtype=np.uint8)
    intrusion = fond.copy()
    intrusion[0:24, :, :] = 255

    proc.compute_diff(fond)
    diff, alerte = proc.compute_diff(intrusion)

    assert diff == 5.0
    assert alerte is True


def test_worker_processus_separe():
    # Verifie la boucle run_worker dans un sous-processus separe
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
        img_b[0:48, :, :] = 200  # 10 % modifies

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
