"""
notifier.py — Envoi des alertes par Webhook et/ou Email SMTP
"""
import json
import logging
import smtplib
import urllib.request
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime, timezone

from app.config import (
    WEBHOOK_URL, SMTP_HOST, SMTP_PORT,
    SMTP_USER, SMTP_PASSWORD, ALERT_FROM, ALERT_TO,
)

logger = logging.getLogger(__name__)

SEVERITY_EMOJI = {
    "critical": "🔴",
    "high":     "🟠",
    "medium":   "🟡",
    "low":      "🟢",
}


# ── Webhook ──────────────────────────────────────────────────

def send_webhook(alert: dict):
    if not WEBHOOK_URL:
        return
    payload = json.dumps({
        "anomaly_type": alert["anomaly_type"],
        "severity":     alert["severity"],
        "room_name":    alert["room_name"],
        "sensor_id":    alert["sensor_id"],
        "detail":       alert["detail"],
        "action":       alert["action"],
        "detected_at":  str(alert["detected_at"]),
    }, ensure_ascii=False).encode()
    req = urllib.request.Request(
        WEBHOOK_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            logger.info(f"📤 Webhook envoyé → {resp.status}")
    except Exception as e:
        logger.warning(f"⚠ Webhook échoué : {e}")


# ── Email SMTP ────────────────────────────────────────────────

def send_email(alerts: list[dict]):
    """Envoie un email récapitulatif pour une liste d'alertes."""
    if not (SMTP_USER and SMTP_PASSWORD and ALERT_TO):
        return
    if not alerts:
        return

    subject = _build_subject(alerts)
    html    = _build_html(alerts)
    plain   = _build_plain(alerts)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = ALERT_FROM or SMTP_USER
    msg["To"]      = ALERT_TO
    msg.attach(MIMEText(plain, "plain", "utf-8"))
    msg.attach(MIMEText(html,  "html",  "utf-8"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(ALERT_FROM or SMTP_USER, ALERT_TO, msg.as_string())
        logger.info(f"📧 Email envoyé → {ALERT_TO} ({len(alerts)} alerte(s))")
    except Exception as e:
        logger.error(f"❌ Email échoué : {e}")


def _build_subject(alerts: list[dict]) -> str:
    n        = len(alerts)
    criticals = sum(1 for a in alerts if a["severity"] == "critical")
    emoji     = "🔴" if criticals else "🟠"
    return f"{emoji} [{n} alerte(s)] WaveOn IoT — Détection d'anomalies"


def _build_plain(alerts: list[dict]) -> str:
    lines = ["=== ALERTES ANOMALIES WAVEON IoT ===\n"]
    for a in alerts:
        e = SEVERITY_EMOJI.get(a["severity"], "⚠")
        lines.append(
            f"{e} [{a['severity'].upper()}] {a['room_name']} — {a['anomaly_type']}\n"
            f"   Détection : {a['detected_at']}\n"
            f"   Détail    : {a['detail']}\n"
            f"   Action    : {a['action']}\n"
        )
    return "\n".join(lines)


def _build_html(alerts: list[dict]) -> str:
    rows = ""
    for a in alerts:
        e    = SEVERITY_EMOJI.get(a["severity"], "⚠")
        color = {
            "critical": "#E24B4A",
            "high":     "#E8A838",
            "medium":   "#378ADD",
            "low":      "#2CAF6E",
        }.get(a["severity"], "#888780")
        rows += f"""
        <tr>
          <td style="padding:8px;border-bottom:1px solid #eee">
            {e} <strong style="color:{color}">{a['severity'].upper()}</strong>
          </td>
          <td style="padding:8px;border-bottom:1px solid #eee">{a['room_name']}</td>
          <td style="padding:8px;border-bottom:1px solid #eee">{a['anomaly_type']}</td>
          <td style="padding:8px;border-bottom:1px solid #eee">{a['detail']}</td>
          <td style="padding:8px;border-bottom:1px solid #eee">{a['action']}</td>
          <td style="padding:8px;border-bottom:1px solid #eee;white-space:nowrap">
            {a['detected_at']}
          </td>
        </tr>"""

    return f"""
    <html><body style="font-family:Arial,sans-serif;font-size:14px;color:#333">
      <h2 style="color:#E24B4A">⚠ Alertes WaveOn IoT — Détection d'anomalies</h2>
      <table width="100%" cellspacing="0" style="border-collapse:collapse">
        <thead>
          <tr style="background:#f5f5f5">
            <th style="padding:8px;text-align:left">Sévérité</th>
            <th style="padding:8px;text-align:left">Salle</th>
            <th style="padding:8px;text-align:left">Type</th>
            <th style="padding:8px;text-align:left">Détail</th>
            <th style="padding:8px;text-align:left">Action</th>
            <th style="padding:8px;text-align:left">Heure</th>
          </tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
      <p style="color:#888;font-size:12px;margin-top:20px">
        WaveOn IoT Anomaly Detection Service
      </p>
    </body></html>"""


# ── Dispatch principal ────────────────────────────────────────

def notify_all(alerts: list[dict]):
    """
    Point d'entrée unique : envoie webhook (par alerte) + email (batch).
    Appeler après insert_alerts_batch().
    """
    for alert in alerts:
        send_webhook(alert)
    if alerts:
        send_email(alerts)
