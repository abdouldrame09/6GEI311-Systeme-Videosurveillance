# Tests unitaires pour AlertManager (cooldown 60s, Twilio, SMTP et simulation)

import queue
import smtplib
import time

import pytest
import requests

from alert_manager import AlertManager


def test_cooldown_60s(monkeypatch):
    # On remplace time.time par une fausse horloge pour tester 60 s sans attendre vraiment
    temps_simule = [100.0]

    def fausse_heure():
        return temps_simule[0]

    monkeypatch.setattr(time, "time", fausse_heure)

    logs = queue.Queue()
    mgr = AlertManager(cooldown_duration=60.0, simulation_mode=True, status_queue=logs)

    # 1re detection a t=100s : l'alerte est envoyee
    assert mgr.process_result(1700000000.0, 4.5, True) is True

    # 10s plus tard (t=110s) : bloquee par le cooldown de 60s
    temps_simule[0] = 110.0
    assert mgr.process_result(1700000010.0, 5.2, True) is False

    # A t=160s (60s passees) : autorisee de nouveau
    temps_simule[0] = 160.0
    assert mgr.process_result(1700000060.0, 6.0, True) is True


def test_sans_intrusion_ne_declenche_pas():
    # Si is_intrusion est False, rien n'est envoye et last_alert_time reste vide
    mgr = AlertManager(cooldown_duration=60.0, simulation_mode=True)
    assert mgr.process_result(1700000000.0, 0.5, False) is False
    assert mgr.last_alert_time is None


def test_twilio_form_urlencoded(monkeypatch):
    # Remplace requests.post pour verifier l'appel Twilio sans depenser de SMS
    appel = {}

    class FausseReponse:
        def raise_for_status(self):
            return None

    def faux_post(url, auth, data, timeout):
        appel["url"] = url
        appel["auth"] = auth
        appel["data"] = data
        appel["timeout"] = timeout
        return FausseReponse()

    monkeypatch.setattr(requests, "post", faux_post)

    mgr = AlertManager()
    mgr.configure_from_dict(
        {
            "twilio_account_sid": "AC123",
            "twilio_auth_token": "secret_token",
            "twilio_from_number": "+15005550006",
            "twilio_to_number": "+14185551234",
        }
    )
    mgr.send_sms("Mouvement 4.2 %")

    assert "AC123/Messages.json" in appel["url"]
    assert appel["auth"] == ("AC123", "secret_token")
    assert appel["data"] == {
        "From": "+15005550006",
        "To": "+14185551234",
        "Body": "Mouvement 4.2 %",
    }


def test_smtp_starttls_envoye(monkeypatch):
    # Remplace smtplib.SMTP par une fausse classe pour verifier STARTTLS et login
    etapes = []

    class FauxSMTP:
        def __init__(self, host, port, timeout=10.0):
            etapes.append(("init", host, port))

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def ehlo(self):
            etapes.append(("ehlo",))

        def starttls(self):
            etapes.append(("starttls",))

        def login(self, user, password):
            etapes.append(("login", user))

        def send_message(self, msg):
            etapes.append(("send", msg["To"], msg["Subject"]))

    monkeypatch.setattr(smtplib, "SMTP", FauxSMTP)

    mgr = AlertManager()
    mgr.configure_from_dict(
        {
            "smtp_host": "smtp.exemple.ca",
            "smtp_port": 587,
            "smtp_user": "alerte@exemple.ca",
            "smtp_password": "secret",
            "smtp_to_email": "dest@exemple.ca",
            "smtp_use_tls": True,
        }
    )
    mgr.send_email("Intrusion", "Mouvement detecte.")

    assert ("init", "smtp.exemple.ca", 587) in etapes
    assert ("starttls",) in etapes
    assert ("login", "alerte@exemple.ca") in etapes
    assert ("send", "dest@exemple.ca", "Intrusion") in etapes


def test_parametres_manquants_erreur():
    # Si Twilio ou SMTP est vide, une erreur ValueError doit etre levee
    mgr = AlertManager()
    with pytest.raises(ValueError):
        mgr.send_sms("Test")
    with pytest.raises(ValueError):
        mgr.send_email("Test", "Corps")


def test_mode_simulation_ecrit_dans_status_queue():
    # En mode simulation, le message [SIMULATION] arrive dans status_queue sans appel reseau
    logs = queue.Queue()
    mgr = AlertManager(cooldown_duration=60.0, simulation_mode=True, status_queue=logs)

    lance = mgr.process_result(1700000000.0, 6.2, True)
    assert lance is True

    niveau, source, message = logs.get(timeout=2.0)
    assert niveau == "ALERT"
    assert source == "AlertManager"
    assert "[SIMULATION]" in message
