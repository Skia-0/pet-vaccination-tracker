"""Command line: flask --app app send-reminders"""
import os
import smtplib
from datetime import timedelta
from email.message import EmailMessage

import click

from .db import get_db, init_db
from .utils import current_vaccines, fmt_datetime, now, parse_datetime


def collect_lines(db, user):
    """Reminder lines for one user: due vaccines (owners) and near appointments."""
    lines = []
    if user["role"] == "owner":
        for pet in db.execute("SELECT * FROM pets WHERE user_id=?", (user["id"],)):
            for v in current_vaccines(pet["id"]):
                if v["status"] in ("overdue", "soon"):
                    lines.append(f"- {pet['name']}: {v['vaccine']} - {v['status_label']} (due {v['next_due']})")
        rows = db.execute(
            "SELECT a.scheduled_at, a.reason, p.name AS pet FROM appointments a JOIN pets p ON p.id=a.pet_id "
            "WHERE p.user_id=? AND a.status='confirmed'", (user["id"],)).fetchall()
        window = timedelta(hours=48)
    else:
        rows = db.execute(
            "SELECT a.scheduled_at, a.reason, p.name AS pet FROM appointments a JOIN pets p ON p.id=a.pet_id "
            "WHERE a.vet_id=? AND a.status='confirmed'", (user["id"],)).fetchall()
        window = timedelta(hours=24)
    for a in rows:
        when = parse_datetime(a["scheduled_at"])
        if when and now() <= when <= now() + window:
            lines.append(f"- Appointment for {a['pet']}: {fmt_datetime(a['scheduled_at'])} ({a['reason']})")
    return lines


def register_cli(app):
    @app.cli.command("send-reminders")
    def send_reminders():
        """Email each user their due vaccines and upcoming appointments.

        Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_FROM to send real mail;
        without SMTP_HOST the reminders are printed instead (safe for testing).
        """
        init_db(app.config["DATABASE"])
        db = get_db()
        sent = 0
        for u in db.execute("SELECT * FROM users").fetchall():
            lines = collect_lines(db, u)
            if not lines:
                continue
            body = f"Hello {u['name']},\n\nPetVax reminders:\n" + "\n".join(lines)
            host = os.environ.get("SMTP_HOST")
            if not host:
                click.echo(f"--- would email {u['email']} ---\n{body}\n")
                continue
            msg = EmailMessage()
            msg["Subject"], msg["To"] = "PetVax reminder", u["email"]
            msg["From"] = os.environ.get("SMTP_FROM", os.environ.get("SMTP_USER", ""))
            msg.set_content(body)
            with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", 587))) as s:
                s.starttls()
                s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
                s.send_message(msg)
            sent += 1
            click.echo(f"sent to {u['email']}")
        if os.environ.get("SMTP_HOST"):
            click.echo(f"{sent} email(s) sent")
