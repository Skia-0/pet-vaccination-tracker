"""Appointment booking, vet confirmation and owner-vet messages."""
from datetime import timedelta

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template,
                   request, url_for)

from .db import get_db
from .notifications import notify, wants_json
from .utils import (fmt_stamp_time, login_required, now, parse_date, parse_datetime,
                    parse_time, role_required, vet_label)

bp = Blueprint("appointments", __name__, url_prefix="/appointments")

REASONS = ["Vaccination", "Check-up", "Illness or injury", "Follow-up visit",
           "Dental", "Surgery consultation", "Other"]
BASE = ("SELECT a.*, p.name AS pet_name, p.species, p.user_id AS owner_id, "
        "o.name AS owner_name, o.phone AS owner_phone, "
        "v.name AS vet_name, v.clinic AS vet_clinic "
        "FROM appointments a JOIN pets p ON p.id=a.pet_id JOIN users o ON o.id=p.user_id "
        "LEFT JOIN users v ON v.id=a.vet_id ")


def provider_text(a):
    if a["vet_id"]:
        return f"{a['vet_name']}, {a['vet_clinic']}" if a["vet_clinic"] else a["vet_name"]
    return a["provider_name"] or "Other provider"


def load_appointment(appt_id):
    """The appointment, if the current user is its owner or its vet; else 404."""
    a = get_db().execute(BASE + "WHERE a.id=?", (appt_id,)).fetchone()
    if a is None:
        abort(404)
    if g.user["id"] not in (a["owner_id"], a["vet_id"]):
        abort(404)
    return a


def other_party(a):
    return a["vet_id"] if g.user["id"] == a["owner_id"] else a["owner_id"]


def vet_busy(vet_id, scheduled_at, ignore_id=0):
    return get_db().execute(
        "SELECT 1 FROM appointments WHERE vet_id=? AND scheduled_at=? AND status='confirmed' "
        "AND id<>?", (vet_id, scheduled_at, ignore_id)).fetchone() is not None


def available_actions(a):
    """(action, label, style) buttons the current user may press right now."""
    acts, is_past = [], a["scheduled_at"] <= now().strftime("%Y-%m-%dT%H:%M")
    if g.user["id"] == a["owner_id"]:
        if a["status"] in ("requested", "confirmed"):
            acts.append(("cancel", "Cancel appointment", "danger"))
        if a["status"] == "confirmed" and not a["vet_id"] and is_past:
            acts.append(("complete", "Mark as done", "primary"))
    elif g.user["id"] == a["vet_id"]:
        if a["status"] == "requested":
            if not is_past:
                acts.append(("confirm", "Confirm", "primary"))
            acts.append(("decline", "Decline", "danger"))
        if a["status"] == "confirmed":
            if is_past:
                acts.append(("complete", "Mark as completed", "primary"))
            acts.append(("cancel", "Cancel appointment", "danger"))
    return acts


# ---------- list ----------
@bp.route("")
@login_required
def index():
    db = get_db()
    stamp = now().strftime("%Y-%m-%dT%H:%M")
    if g.user["role"] == "owner":
        rows = db.execute(BASE + "WHERE p.user_id=? ORDER BY a.scheduled_at", (g.user["id"],)).fetchall()
    else:
        rows = db.execute(BASE + "WHERE a.vet_id=? ORDER BY a.scheduled_at", (g.user["id"],)).fetchall()
    upcoming = [a for a in rows if a["status"] in ("requested", "confirmed") and a["scheduled_at"] >= stamp]
    upcoming_ids = {a["id"] for a in upcoming}
    past = [a for a in reversed(rows) if a["id"] not in upcoming_ids]
    return render_template("appointments.html", upcoming=upcoming, past=past,
                           provider_text=provider_text)


# ---------- book ----------
@bp.route("/new", methods=["GET", "POST"])
@role_required("owner")
def new():
    db = get_db()
    pets = db.execute("SELECT id, name, species FROM pets WHERE user_id=? ORDER BY name",
                      (g.user["id"],)).fetchall()
    vets = db.execute("SELECT id, name, clinic FROM users WHERE role='vet' ORDER BY clinic, name").fetchall()
    if not pets:
        flash("Add a pet before booking an appointment.", "error")
        return redirect(url_for("pets.new"))
    if request.method == "POST":
        f = request.form
        pet = db.execute("SELECT * FROM pets WHERE id=? AND user_id=?",
                         (f.get("pet_id", type=int), g.user["id"])).fetchone()
        when = None
        if parse_date(f.get("date")) and parse_time(f.get("time")):
            when = parse_datetime(f"{f['date']}T{parse_time(f['time'])}")
        provider, reason = f.get("provider", ""), f.get("reason", "").strip()
        vet, provider_name = None, f.get("provider_name", "").strip()
        error = None
        if pet is None:
            error = "Choose one of your pets."
        elif when is None:
            error = "Choose a date and a time."
        elif when <= now():
            error = "Pick a time in the future."
        elif when > now() + timedelta(days=365):
            error = "Appointments can be booked up to a year ahead."
        elif not reason or len(reason) > 200:
            error = "Say what the visit is for (up to 200 characters)."
        elif provider.startswith("vet:"):
            vet = db.execute("SELECT * FROM users WHERE id=? AND role='vet'",
                             (provider[4:] if provider[4:].isdigit() else 0,)).fetchone()
            if vet is None:
                error = "Choose a veterinarian from the list."
        elif provider == "other":
            if not provider_name:
                error = "Enter the name of the clinic or vet."
        else:
            error = "Choose who the appointment is with."
        slot = when.strftime("%Y-%m-%dT%H:%M") if when else None
        if not error and vet and vet_busy(vet["id"], slot):
            error = "That time is already taken. Pick another time."
        if error:
            flash(error, "error")
        else:
            status = "requested" if vet else "confirmed"
            cur = db.execute(
                "INSERT INTO appointments (pet_id,vet_id,provider_name,scheduled_at,reason,status,"
                "created_at) VALUES (?,?,?,?,?,?,?)",
                (pet["id"], vet["id"] if vet else None, None if vet else provider_name, slot,
                 reason, status, now().strftime("%Y-%m-%d %H:%M:%S")))
            db.commit()
            if vet:
                notify(vet["id"], f"New appointment request for {pet['name']} on "
                       f"{when.strftime('%a %d %b at %H:%M')}: {reason}.",
                       url_for("appointments.detail", appt_id=cur.lastrowid))
                flash("Request sent. You will be notified when the vet responds.", "ok")
            else:
                flash("Appointment saved.", "ok")
            return redirect(url_for("appointments.detail", appt_id=cur.lastrowid))
    values = request.form if request.method == "POST" else {"pet_id": request.args.get("pet_id", "")}
    return render_template("appointment_form.html", pets=pets, vets=vets, values=values,
                           reasons=REASONS, min_date=now().date().isoformat())


# ---------- detail + actions ----------
@bp.route("/<int:appt_id>")
@login_required
def detail(appt_id):
    a = load_appointment(appt_id)
    msgs = get_db().execute(
        "SELECT m.*, u.name AS sender FROM messages m JOIN users u ON u.id=m.sender_id "
        "WHERE m.appointment_id=? ORDER BY m.id", (appt_id,)).fetchall()
    can_see_patient = g.user["id"] == a["owner_id"] or (
        g.user["id"] == a["vet_id"] and a["status"] in ("confirmed", "completed"))
    return render_template("appointment_detail.html", a=a, msgs=msgs, provider=provider_text(a),
                           actions=available_actions(a), can_see_patient=can_see_patient,
                           can_message=bool(a["vet_id"]), fmt_stamp_time=fmt_stamp_time)


@bp.route("/<int:appt_id>/status", methods=["POST"])
@login_required
def set_status(appt_id):
    a = load_appointment(appt_id)
    action = request.form.get("action", "")
    note = request.form.get("note", "").strip()[:500]
    allowed = {x[0] for x in available_actions(a)}
    if action not in allowed:
        flash("That action is not available for this appointment.", "error")
        return redirect(url_for("appointments.detail", appt_id=appt_id))
    new_status = {"confirm": "confirmed", "decline": "declined", "cancel": "cancelled",
                  "complete": "completed"}[action]
    if action == "confirm" and vet_busy(g.user["id"], a["scheduled_at"], appt_id):
        flash("You already have a confirmed appointment at that time.", "error")
        return redirect(url_for("appointments.detail", appt_id=appt_id))
    db = get_db()
    db.execute("UPDATE appointments SET status=?, vet_notes=COALESCE(NULLIF(?,''), vet_notes) "
               "WHERE id=?", (new_status, note if g.user["id"] == a["vet_id"] else "", appt_id))
    db.commit()
    link = url_for("appointments.detail", appt_id=appt_id)
    when = parse_datetime(a["scheduled_at"]).strftime("%a %d %b at %H:%M")
    if g.user["id"] == a["vet_id"]:
        who = vet_label({"name": a["vet_name"], "clinic": a["vet_clinic"]})
        text = {"confirmed": f"{who} confirmed {a['pet_name']}'s appointment on {when}.",
                "declined": f"{who} could not take {a['pet_name']}'s appointment on {when}.",
                "cancelled": f"{who} cancelled {a['pet_name']}'s appointment on {when}.",
                "completed": f"{a['pet_name']}'s visit with {who} is marked completed."}[new_status]
        notify(a["owner_id"], text, link)
    elif a["vet_id"]:
        notify(a["vet_id"], f"{a['owner_name']} cancelled the appointment for {a['pet_name']} on {when}.", link)
    flash(f"Appointment {new_status}.", "ok")
    return redirect(link)


# ---------- messages (plain form post, or fetch() with JSON) ----------
def message_json(m, sender):
    return {"id": m["id"], "sender": sender, "mine": m["sender_id"] == g.user["id"],
            "body": m["body"], "created_at": fmt_stamp_time(m["created_at"])}


@bp.route("/<int:appt_id>/messages", methods=["POST"])
@login_required
def post_message(appt_id):
    a = load_appointment(appt_id)
    body = request.form.get("body", "").strip()
    error = None
    if not a["vet_id"]:
        error = "Messages are only available for appointments with a registered vet."
    elif not body or len(body) > 1000:
        error = "Write a message of up to 1000 characters."
    if error:
        if wants_json():
            return jsonify(ok=False, error=error), 400
        flash(error, "error")
        return redirect(url_for("appointments.detail", appt_id=appt_id))
    db = get_db()
    cur = db.execute("INSERT INTO messages (appointment_id,sender_id,body,created_at) "
                     "VALUES (?,?,?,?)", (appt_id, g.user["id"], body,
                                          now().strftime("%Y-%m-%d %H:%M:%S")))
    db.commit()
    notify(other_party(a), f"New message from {g.user['name']} about {a['pet_name']}.",
           url_for("appointments.detail", appt_id=appt_id) + "#messages")
    if wants_json():
        m = db.execute("SELECT * FROM messages WHERE id=?", (cur.lastrowid,)).fetchone()
        return jsonify(ok=True, message=message_json(m, g.user["name"]))
    return redirect(url_for("appointments.detail", appt_id=appt_id) + "#messages")


@bp.route("/<int:appt_id>/messages.json")
@login_required
def messages_json(appt_id):
    load_appointment(appt_id)
    after = request.args.get("after", 0, type=int)
    rows = get_db().execute(
        "SELECT m.*, u.name AS sender FROM messages m JOIN users u ON u.id=m.sender_id "
        "WHERE m.appointment_id=? AND m.id>? ORDER BY m.id", (appt_id, after)).fetchall()
    return jsonify(messages=[message_json(m, m["sender"]) for m in rows])
