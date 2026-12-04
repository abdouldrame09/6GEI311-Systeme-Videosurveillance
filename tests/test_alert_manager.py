# Tests Sprint 2 pour AlertManager (cooldown 60s et format Twilio)

import queue
import time

import requests

from alert_manager import AlertManager


def test_cooldown_60s(monkeypatch):
    # Remplace time.time par une fausse horloge pour tester 60 s sans attendre
    temps_simule = [100.0]

    def fausse_heure():
        return temps_simule[0]

    monkeypatch.setattr(time, "time", fausse_heure)

    logs = queue.Queue()
    mgr = AlertManager(cooldown_duration=60.0, simulation_mode=True, status_queue=logs)

    # 1re detection : l'alerte part
    assert mgr.process_result(1700000000.0, 4.5, True) is True

    # 10s plus tard : bloquee par le cooldown
    temps_simule[0] = 110.0
    assert mgr.process_result(1700000010.0, 5.2, True) is False

    # Apres 60s : autorisee de nouveau
    temps_simule[0] = 160.0
    assert mgr.process_result(1700000060.0, 6.0, True) is True


def test_twilio_form_urlencoded(monkeypatch):
    # Intercepte requests.post pour verifier l'envoi vers Twilio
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
