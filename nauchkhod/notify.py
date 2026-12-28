"""Отправка кодов по email через SMTP (Mail.ru по умолчанию).

Учётные данные задаются на сервере в .env или переменных окружения.
Без настроенной отправки код не показывается пользователю и не пишется в журнал.
"""
import os
import smtplib
import ssl
from email.message import EmailMessage


class EmailNotConfigured(RuntimeError):
    """Не заполнены настройки почтового ящика."""


def email_configured():
    return all(os.environ.get(key, "").strip()
               for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"))


def send(contact_type, to, text, subject="Научход"):
    """Совместимый интерфейс отправки. Регистрация и восстановление — только email."""
    if contact_type != "email":
        raise ValueError("Коды подтверждения отправляются только на email.")
    send_email(to, subject, text)
    return True


def send_email(to, subject, text):
    if not email_configured():
        raise EmailNotConfigured("Заполните SMTP_HOST, SMTP_USER и SMTP_PASSWORD на сервере.")
    host = os.environ["SMTP_HOST"].strip()
    port = int(os.environ.get("SMTP_PORT", "465"))
    user = os.environ["SMTP_USER"].strip()
    password = os.environ["SMTP_PASSWORD"]
    sender = os.environ.get("SMTP_FROM", "").strip() or user

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to
    msg.set_content(text)

    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=15) as smtp:
            smtp.login(user, password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ctx)
            smtp.ehlo()
            smtp.login(user, password)
            smtp.send_message(msg)
