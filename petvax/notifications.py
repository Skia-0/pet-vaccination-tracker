"""In-app notifications and reminders (with small JSON endpoints for AJAX)."""
from datetime import timedelta

from flask import (Blueprint, g, jsonify, redirect, render_template, request,
                   url_for)

from .db import get_db
from .utils import current_vaccines, login_required, now, parse_datetime

bp = Blueprint("notifications", __name__)


def notify(user_id, message, link=None, key=None):
    """Create a notification. A repeated key for the same user is ignored,
    so generated reminders never pile up."""
    db = get_db()
    db.execute(
        "INSERT OR IGNORE INTO notifications (user_id, message, link, dedupe_key, created_at) "
        "VALUES (?,?,?,?,?)",
        (user_id, message, link, key, now().strftime("%Y-%m-%d %H:%M:%S")))
    db.commit()


def refresh_reminders(user):
    """Turn due vaccines and near appointments into notifications (idempotent)."""
    db = get_db()
    if user["role"] == "owner":
        for pet in db.execute("SELECT id, name FROM pets WHERE user_id=?", (user["id"],)):
            link = url_for("pets.detail", pet_id=pet["id"])
            for v in current_vaccines(pet["id"]):
                if v["status"] == "overdue":
                    notify(user["id"], f"{pet['name']}: {v['vaccine']} is overdue. {v['status_label']}.",
                           link, f"vax-overdue-{v['id']}")
                elif v["status"] == "soon":
                    notify(user["id"], f"{pet['name']}: {v['vaccine']} is due. {v['status_label']}.",
                           link, f"vax-soon-{v['id']}")
        window, tag, who = timedelta(hours=48), "48h", "pet_owner"
        rows = db.execute(
            "SELECT a.id, a.scheduled_at, p.name AS pet FROM appointments a "
            "JOIN pets p ON p.id=a.pet_id WHERE p.user_id=? AND a.status='confirmed'",
            (user["id"],)).fetchall()
    else:
        window, tag, who = timedelta(hours=24), "24h", "vet"
        rows = db.execute(
            "SELECT a.id, a.scheduled_at, p.name AS pet FROM appointments a "
            "JOIN pets p ON p.id=a.pet_id WHERE a.vet_id=? AND a.status='confirmed'",
            (user["id"],)).fetchall()
    for a in rows:
        when = parse_datetime(a["scheduled_at"])
        if when and now() <= when <= now() + window:
            notify(user["id"], f"Reminder: {a['pet']} has an appointment on "
                   f"{when.strftime('%a %d %b at %H:%M')}.",
                   url_for("appointments.detail", appt_id=a["id"]), f"appt-{a['id']}-{tag}")


def unread_count(user_id):
    return get_db().execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id=? AND read_at IS NULL",
        (user_id,)).fetchone()[0]


def wants_json():
    return request.headers.get("X-Requested-With") == "fetch" or \
        request.accept_mimetypes.best == "application/json"


@bp.route("/notifications")
@login_required
def index():
    refresh_reminders(g.user)
    items = get_db().execute(
        "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100",
        (g.user["id"],)).fetchall()
    return render_template("notifications.html", items=items)


@bp.route("/notifications/<int:note_id>/read", methods=["POST"])
@login_required
def mark_read(note_id):
    db = get_db()
    db.execute("UPDATE notifications SET read_at=COALESCE(read_at, ?) WHERE id=? AND user_id=?",
               (now().strftime("%Y-%m-%d %H:%M:%S"), note_id, g.user["id"]))
    db.commit()
    if wants_json():
        return jsonify(ok=True, unread=unread_count(g.user["id"]))
    return redirect(url_for("notifications.index"))


@bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_read():
    db = get_db()
    db.execute("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL",
               (now().strftime("%Y-%m-%d %H:%M:%S"), g.user["id"]))
    db.commit()
    if wants_json():
        return jsonify(ok=True, unread=0)
    return redirect(url_for("notifications.index"))


@bp.route("/api/notifications/count")
@login_required
def count():
    refresh_reminders(g.user)
    return jsonify(unread=unread_count(g.user["id"]))
