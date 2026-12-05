"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-08
Objet : Service d'envoi de courriels transactionnels et notifications d'alertes
================================================================================
"""

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional, Tuple

from config.settings import is_test_runtime, settings

logger = logging.getLogger(__name__)


def _get_smtp_config() -> Tuple[Optional[str], int, Optional[str], Optional[str], str, bool]:
    """Configuration SMTP depuis Settings (P1-10) — .env déjà chargé au démarrage."""
    host = settings.smtp_host or None
    user = settings.smtp_user or None
    password = settings.smtp_password or None
    sender = settings.smtp_from or user or "activation@swmm-platform.dz"
    return host, settings.smtp_port, user, password, sender, settings.smtp_tls


def send_activation_email(to_email: str, code: str, full_name: str = "") -> bool:
    """
    Expédie l'e-mail contenant le code d'activation à 6 chiffres.
    Si le serveur SMTP est configuré, envoie le courriel réel.
    Sinon, bascule en mode simulation locale pour le développement.
    """
    if is_test_runtime():
        # P1-50 : jamais de code ni d'email en clair dans les logs
        logger.info("Mode test actif : email d'activation simulé pour %s", _masquer_email(to_email))
        return True

    smtp_host, smtp_port, smtp_user, smtp_password, smtp_from, smtp_tls = _get_smtp_config()
    subject = f"SWMM Platform — Code d'activation : {code}"

    # Corps HTML de l'email
    html_content = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f1f5f9; margin: 0; padding: 24px; color: #1e293b; }}
  .card {{ background-color: #ffffff; border-radius: 12px; max-width: 520px; margin: 0 auto; padding: 32px; box-shadow: 0 4px 12px rgba(0,0,0,0.06); border: 1px solid #e2e8f0; }}
  .logo {{ text-align: center; margin-bottom: 24px; color: #0284c7; font-size: 28px; font-weight: 800; }}
  .code-box {{ background-color: #f0f9ff; border: 2px dashed #0284c7; border-radius: 8px; padding: 18px; text-align: center; margin: 24px 0; }}
  .code {{ font-size: 32px; font-weight: 800; letter-spacing: 6px; color: #0369a1; }}
  .footer {{ font-size: 12px; color: #94a3b8; text-align: center; margin-top: 24px; border-top: 1px solid #e2e8f0; padding-top: 16px; }}
</style>
</head>
<body>
  <div class="card">
    <div class="logo">🌊 SWMM Platform</div>
    <h3 style="margin-top: 0; color: #0f172a;">Activation de votre compte</h3>
    <p>Bonjour {full_name or 'Cher ingénieur'},</p>
    <p>Merci de vous être inscrit sur <strong>SWMM Platform</strong>. Pour valider votre adresse e-mail et activer votre espace de travail, veuillez saisir le code de vérification suivant :</p>

    <div class="code-box">
      <div class="code">{code}</div>
      <small style="color: #64748b; display: block; margin-top: 6px;">Ce code est valable pendant 15 minutes.</small>
    </div>

    <p style="font-size: 13px; color: #64748b;">Si vous n'êtes pas à l'origine de cette demande, vous pouvez ignorer cet e-mail en toute sécurité.</p>

    <div class="footer">
      SWMM Platform SaaS — Plateforme d'audit capacitaire et de modélisation hydraulique.<br>
      Fascicule 70 du CCTG Travaux (réseaux d'assainissement).
    </div>
  </div>
</body>
</html>
"""

    text_content = f"""Bonjour {full_name or ''},

Votre code d'activation SWMM Platform est : {code}
Ce code est valable pendant 15 minutes.

SWMM Platform SaaS
"""

    # 1. Mode Production avec SMTP réel configuré
    if smtp_host and smtp_user and smtp_password:
        try:
            import email.utils
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"SWMM Platform <{smtp_from}>" if "<" not in smtp_from else smtp_from
            msg["To"] = to_email
            msg["Date"] = email.utils.formatdate(localtime=True)
            msg["Message-ID"] = email.utils.make_msgid(domain="gmail.com")
            msg["X-Mailer"] = "SWMM Platform SaaS Mailer"

            msg.attach(MIMEText(text_content, "plain", "utf-8"))
            msg.attach(MIMEText(html_content, "html", "utf-8"))

            logger.info("Tentative d'envoi SMTP à %s via %s:%s...", _masquer_email(to_email), smtp_host, smtp_port)
            server = smtplib.SMTP(smtp_host, smtp_port, timeout=12)
            if smtp_tls:
                server.starttls()
            clean_pwd = smtp_password.replace(" ", "").strip() if smtp_password else ""
            server.login(smtp_user, clean_pwd)
            server.sendmail(smtp_from, [to_email], msg.as_string())
            server.quit()

            logger.info("Email d'activation expédié avec succès à %s", _masquer_email(to_email))
            return True
        except Exception as e:
            logger.error("Erreur lors de l'envoi SMTP réel à %s : %s", _masquer_email(to_email), e)

    # 2. Mode Développement / Simulation locale (fallback)
    # P1-50 : le code n'est JAMAIS journalisé — en dev il est exposé par
    # l'API (dev_code) ; l'email est masqué (donnée personnelle).
    logger.warning(
        "Mode simulation email actif — destinataire=%s "
        "(code non journalisé, voir dev_code en dev)",
        _masquer_email(to_email))

    return True


def _masquer_email(email: str) -> str:
    """Masque un email pour les logs : u***@d***.ex (jamais de donnée personnelle en clair)."""
    try:
        local, domain = str(email).split("@", 1)
        d_parts = domain.split(".")
        return f"{local[:1]}***@{d_parts[0][:1]}***" + (
            "." + ".".join(d_parts[1:]) if len(d_parts) > 1 else "")
    except Exception:
        return "***"
