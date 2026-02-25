"""Email alert system.

Sends HTML emails for property matches using async SMTP.
Supports immediate, daily, and weekly digest modes.
"""

import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape
import os

from househunter.config import settings
from househunter.models import CriteriaProfile, Property


logger = logging.getLogger(__name__)

# Load email templates from ui/templates/emails/
_template_dir = os.path.join(os.path.dirname(__file__), "ui", "templates", "emails")
_jinja = Environment(
    loader=FileSystemLoader(_template_dir),
    autoescape=select_autoescape(["html"]),
)


async def send_alert_email(
    to_email: str,
    properties: list[Property],
    profile: CriteriaProfile,
    subject: Optional[str] = None,
):
    """Send an alert email for one or more matching properties."""
    if not properties:
        return

    if not settings.smtp_user or not settings.smtp_password:
        logger.warning("[alerts] SMTP not configured — skipping email send")
        _log_alert_to_console(to_email, properties, profile)
        return

    if subject is None:
        count = len(properties)
        subject = (
            f"[HouseHunter] {count} new akiya match{'es' if count > 1 else ''} — {profile.name}"
        )

    html_body = _render_alert_html(properties, profile)
    text_body = _render_alert_text(properties, profile)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.alert_from_email
    msg["To"] = to_email
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        await aiosmtplib.send(
            msg,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_user,
            password=settings.smtp_password,
            start_tls=True,
        )
        logger.info(f"[alerts] Sent alert to {to_email} ({len(properties)} properties)")
    except Exception as e:
        logger.error(f"[alerts] Failed to send email to {to_email}: {e}")


def _render_alert_html(properties: list[Property], profile: CriteriaProfile) -> str:
    try:
        template = _jinja.get_template("alert.html")
        return template.render(properties=properties, profile=profile)
    except Exception:
        # Fallback: build simple HTML inline
        lines = [
            f"<h2>New Akiya Matches — {profile.name}</h2>",
            "<p>The following properties match your search criteria:</p>",
        ]
        for prop in properties:
            price_str = "Free" if prop.is_free else (f"¥{prop.price:,}" if prop.price else "Price N/A")
            lines.append(f"""
            <div style="border:1px solid #ccc; padding:12px; margin:12px 0; border-radius:4px;">
              <h3>{prop.title or prop.address or "Unnamed listing"}</h3>
              <p><strong>Location:</strong> {prop.prefecture or ''} {prop.city or ''}</p>
              <p><strong>Price:</strong> {price_str}</p>
              <p><strong>Condition:</strong> {prop.condition_label or 'Unknown'}</p>
              <p><a href="{prop.source_url}">View listing →</a></p>
            </div>
            """)
        return "\n".join(lines)


def _render_alert_text(properties: list[Property], profile: CriteriaProfile) -> str:
    lines = [f"New Akiya Matches — {profile.name}", "=" * 40, ""]
    for prop in properties:
        price_str = "Free" if prop.is_free else (f"¥{prop.price:,}" if prop.price else "Price N/A")
        lines += [
            prop.title or prop.address or "Unnamed listing",
            f"Location: {prop.prefecture or ''} {prop.city or ''}",
            f"Price: {price_str}",
            f"Condition: {prop.condition_label or 'Unknown'}",
            f"Link: {prop.source_url}",
            "",
        ]
    return "\n".join(lines)


def _log_alert_to_console(
    to_email: str, properties: list[Property], profile: CriteriaProfile
):
    """Fallback when SMTP is not configured — log to stdout."""
    logger.info(f"[alerts] Would send to {to_email}: {len(properties)} matches for '{profile.name}'")
    for prop in properties:
        logger.info(f"  → {prop.source_url} | {prop.prefecture} {prop.city} | {prop.condition_label}")
