# Tests unitaires pour CameraClient (HTTP, Pillow, redimensionnement, drop-oldest et secours)

import io
import queue
import threading

import numpy as np
import pytest
import requests
from PIL import Image

from camera_client import CameraClient


def creer_jpeg_test(couleur=(40, 90, 180), taille=(640, 480)):
    # Fabrique une fausse image JPEG en memoire pour tester sans Internet
    tampon = io.BytesIO()
    img = Image.new("RGB", taille, couleur)
    img.save(tampon, format="JPEG")
    return tampon.getvalue()


def test_fetch_frame_pillow(monkeypatch):
    # Remplace requests.get par une fausse reponse HTTP contenant notre image JPEG
    jpeg_bytes = creer_jpeg_test()

    class FausseReponse:
        content = jpeg_bytes

        def raise_for_status(self):
            return None

    def faux_get(url, timeout):
        return FausseReponse()

    monkeypatch.setattr(requests, "get", faux_get)

    file_img = queue.Queue(maxsize=5)
    client = CameraClient("http://exemple.local/cam.jpg", file_img, timeout=2.0)
    frame = client.fetch_frame()

    # On verifie que la sortie est bien un tableau NumPy 640x480 en couleur uint8
    assert isinstance(frame, np.ndarray)
    assert frame.shape == (480, 640, 3)
    assert frame.dtype == np.uint8


def test_fetch_frame_timeout(monkeypatch):
    # Verifie que le delai max (2.0 s) est respecte et qu'une panne remonte bien
    def faux_get(url, timeout):
        assert timeout == 2.0
        raise requests.Timeout("Delai depasse")

    monkeypatch.setattr(requests, "get", faux_get)

    file_img = queue.Queue(maxsize=5)
    client = CameraClient("http://exemple.local/cam.jpg", file_img, timeout=2.0)
    with pytest.raises(requests.Timeout):
        client.fetch_frame()


def test_drop_oldest():
    # File max 5 images : si on en met 6 (0..5), la plus vieille (0.0) est jetee
    file_img = queue.Queue(maxsize=5)
    client = CameraClient("http://exemple.local/cam.jpg", file_img)

    for i in range(6):
        fausse_image = np.full((480, 640, 3), i, dtype=np.uint8)
        client.ajouter_dans_file(float(i), fausse_image)

    assert file_img.qsize() == 5
    premier_ts, image_restante = file_img.get_nowait()
    assert premier_ts == 1.0
    assert image_restante.shape == (480, 640, 3)


def test_redimensionnement_auto_vers_640x480():
    # Si une camera envoie une petite image 320x240, elle est agrandie a 640x480
    jpeg_petit = creer_jpeg_test(couleur=(120, 40, 40), taille=(320, 240))
    client = CameraClient("http://exemple.local/cam.jpg", queue.Queue(maxsize=5))
    frame = client.decoder_jpeg(jpeg_petit)

    assert frame.shape == (480, 640, 3)
    assert frame.dtype == np.uint8


def test_image_vide_refusee():
    # Une reponse vide doit lever une ValueError
    client = CameraClient("http://exemple.local/cam.jpg", queue.Queue(maxsize=5))
    with pytest.raises(ValueError):
        client.decoder_jpeg(b"")


def test_secours_local_rotation(tmp_path):
    # Met 2 images dans un dossier temporaire et verifie qu'on tourne en boucle dessus
    Image.new("RGB", (640, 480), (10, 20, 30)).save(tmp_path / "a.jpg", format="JPEG")
    Image.new("RGB", (640, 480), (200, 210, 220)).save(tmp_path / "b.jpg", format="JPEG")

    client = CameraClient(
        "http://exemple.local/cam.jpg",
        queue.Queue(maxsize=5),
        fallback_dir=str(tmp_path),
    )

    f1 = client.lire_image_locale()
    f2 = client.lire_image_locale()
    f3 = client.lire_image_locale()

    assert f1.shape == (480, 640, 3)
    assert f2.shape == (480, 640, 3)
    assert f3.shape == (480, 640, 3)
    assert int(f1[0, 0, 0]) != int(f2[0, 0, 0])
    assert int(f1[0, 0, 0]) == int(f3[0, 0, 0])


def test_start_capture_bascule_secours(monkeypatch, tmp_path):
    # Coupe le reseau expres pour verifier le passage automatique sur le dossier de secours
    Image.new("RGB", (640, 480), (90, 90, 90)).save(tmp_path / "secours.jpg", format="JPEG")

    def faux_get(url, timeout):
        raise requests.ConnectionError("Reseau coupe")

    monkeypatch.setattr(requests, "get", faux_get)

    img_q = queue.Queue(maxsize=5)
    logs_q = queue.Queue()
    stop_evt = threading.Event()
    client = CameraClient(
        "http://exemple.local/cam.jpg",
        img_q,
        timeout=0.5,
        interval=0.1,
        status_queue=logs_q,
        fallback_dir=str(tmp_path),
    )

    thread_cam = client.start_thread(stop_evt)
    ts, frame = img_q.get(timeout=3.0)
    stop_evt.set()
    thread_cam.join(timeout=2.0)

    assert ts > 0
    assert frame.shape == (480, 640, 3)
    assert client.en_secours is True
