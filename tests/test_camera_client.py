# Tests Sprint 2 pour CameraClient (HTTP, Pillow et file drop-oldest)

import io
import queue

import numpy as np
import pytest
import requests
from PIL import Image

from camera_client import CameraClient


def creer_jpeg_test(couleur=(40, 90, 180), taille=(640, 480)):
    # Fabrique une image JPEG en memoire pour tester sans Internet
    tampon = io.BytesIO()
    img = Image.new("RGB", taille, couleur)
    img.save(tampon, format="JPEG")
    return tampon.getvalue()


def test_fetch_frame_pillow(monkeypatch):
    # Remplace requests.get pour renvoyer notre fausse image JPEG
    jpeg_bytes = creer_jpeg_test()

    class FausseReponse:
        content = jpeg_bytes

        def raise_for_status(self):
            return None

    def faux_get(url, timeout):
        return FausseReponse()

    monkeypatch.setattr(requests, "get", faux_get)

    client = CameraClient("http://exemple.local/cam.jpg", queue.Queue(maxsize=5), timeout=2.0)
    frame = client.fetch_frame()

    assert isinstance(frame, np.ndarray)
    assert frame.shape == (480, 640, 3)
    assert frame.dtype == np.uint8


def test_fetch_frame_timeout(monkeypatch):
    # Verifie que le delai max (2.0 s) est passe et remonte l'erreur
    def faux_get(url, timeout):
        assert timeout == 2.0
        raise requests.Timeout("Delai depasse")

    monkeypatch.setattr(requests, "get", faux_get)

    client = CameraClient("http://exemple.local/cam.jpg", queue.Queue(maxsize=5), timeout=2.0)
    with pytest.raises(requests.Timeout):
        client.fetch_frame()


def test_drop_oldest():
    # File max 5 images : si on en met 6, la plus vieille (0.0) est jetee
    file_img = queue.Queue(maxsize=5)
    client = CameraClient("http://exemple.local/cam.jpg", file_img)

    for i in range(6):
        fausse_image = np.full((480, 640, 3), i, dtype=np.uint8)
        client.ajouter_dans_file(float(i), fausse_image)

    assert file_img.qsize() == 5
    premier_ts, image_restante = file_img.get_nowait()
    assert premier_ts == 1.0
    assert image_restante.shape == (480, 640, 3)
