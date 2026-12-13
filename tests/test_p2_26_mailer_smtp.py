"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : P2-26 — couverture de api/core/mailer.py. Exercice de la branche
        SMTP réelle (succès et échec) via un double de smtplib, des modes
        de repli (test, SMTP incomplet) et du masquage des adresses e-mail.
        Aucun réseau : smtplib.SMTP est remplacé par une classe mémoire.
================================================================================
"""

from __future__ import annotations

import pytest
from api.core import mailer


class FauxSMTP:
    """Double de smtplib.SMTP enregistrant les appels."""

    instances: list[FauxSMTP] = []
    echec: Exception | None = None

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.appels: list[tuple] = []
        self.starttls_appele = False
        self.login_args: tuple | None = None
        self.message_envoyee: str | None = None
        FauxSMTP.instances.append(self)
        if FauxSMTP.echec is not None:
            raise FauxSMTP.echec

    def starttls(self):
        self.starttls_appele = True
        self.appels.append(("starttls",))

    def login(self, user, password):
        self.login_args = (user, password)
        self.appels.append(("login", user))

    def sendmail(self, sender, destinataires, message):
        self.message_envoyee = message
        self.appels.append(("sendmail", sender, list(destinataires)))

    def quit(self):
        self.appels.append(("quit",))


@pytest.fixture
def smtp_reel(monkeypatch):
    FauxSMTP.instances = []
    FauxSMTP.echec = None
    monkeypatch.setattr(mailer, "is_test_runtime", lambda: False)
    monkeypatch.setattr(
        mailer,
        "_get_smtp_config",
        lambda: ("smtp.exemple.dz", 587, "robot@exemple.dz", "mot de passe", "robot@exemple.dz", True),
    )
    monkeypatch.setattr(mailer.smtplib, "SMTP", FauxSMTP)
    return FauxSMTP


def test_mode_test_simule(monkeypatch):
    monkeypatch.setattr(mailer, "is_test_runtime", lambda: True)
    appels: list = []
    monkeypatch.setattr(
        mailer.smtplib, "SMTP", lambda *a, **k: appels.append(a) or FauxSMTP(*a, **k)
    )
    assert mailer.send_activation_email("ingenieur@exemple.dz", "123456") is True
    assert appels == []  # aucun SMTP initialisé en mode test


def test_smtp_reel_succes(smtp_reel):
    assert mailer.send_activation_email("ingenieur@exemple.dz", "654321", "Hakim") is True

    assert len(smtp_reel.instances) == 1
    serveur = smtp_reel.instances[0]
    assert serveur.starttls_appele is True
    # Le mot de passe est nettoyé des espaces avant login
    assert serveur.login_args == ("robot@exemple.dz", "motdepasse")
    assert serveur.message_envoyee is not None
    assert "654321" in serveur.message_envoyee
    assert ("quit",) in serveur.appels


def test_smtp_reel_echec_bascule_repli(smtp_reel):
    smtp_reel.echec = OSError("connexion refusée")
    assert mailer.send_activation_email("ingenieur@exemple.dz", "111111") is True


def test_smtp_incomplet_bascule_simulation(monkeypatch):
    monkeypatch.setattr(mailer, "is_test_runtime", lambda: False)
    monkeypatch.setattr(
        mailer, "_get_smtp_config", lambda: (None, 587, None, None, "robot@exemple.dz", False)
    )
    assert mailer.send_activation_email("ingenieur@exemple.dz", "222222") is True


def test_masquer_email():
    assert mailer._masquer_email("hakim@exemple.dz") == "h***@e***.dz"
    assert mailer._masquer_email("a@b") == "a***@b***"
    assert mailer._masquer_email("sans-arobase") == "***"
