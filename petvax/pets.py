"""Dashboards, pet profiles, vaccinations, medical records, feeding, passport."""
from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   url_for)

from .db import get_db
from .notifications import notify, refresh_reminders
from .utils import (MEDICAL_CATEGORIES, SPECIES, VACCINE_PRESETS, can_modify,
                    login_required, now, owner_pet, parse_date, parse_time,
                    parse_weight, pet_access, pet_summary, role_required, vet_label)

bp = Blueprint("pets", __name__)


def form_values(record=None):
    """Values to show in a form: what was just posted, else the saved record."""
    if request.method == "POST":
        return request.form
    return dict(record) if record else {}


# ---------- dashboards ----------
@bp.route("/")
@login_required
def dashboard():
    refresh_reminders(g.user)
    return _vet_dashboard() if g.user["role"] == "vet" else _owner_dashboard()


def _owner_dashboard():
    db = get_db()
    pets = db.execute("SELECT * FROM pets WHERE user_id=? ORDER BY name",
                      (g.user["id"],)).fetchall()
    cards, attention = [], []
    for p in pets:
        key, label, vaccines = pet_summary(p["id"])
        cards.append({"pet": p, "status": key, "label": label, "count": len(vaccines)})
        for v in vaccines:
            if v["status"] in ("overdue", "soon"):
                attention.append({"pet": p, **v})
    attention.sort(key=lambda v: v["next_due"])
    overdue = sum(1 for v in attention if v["status"] == "overdue")
    upcoming = db.execute(
        "SELECT a.*, p.name AS pet_name, u.name AS vet_name, u.clinic FROM appointments a "
        "JOIN pets p ON p.id=a.pet_id LEFT JOIN users u ON u.id=a.vet_id "
        "WHERE p.user_id=? AND a.status IN ('requested','confirmed') AND a.scheduled_at >= ? "
        "ORDER BY a.scheduled_at LIMIT 3",
        (g.user["id"], now().strftime("%Y-%m-%dT%H:%M"))).fetchall()
    return render_template("dashboard_owner.html", cards=cards, attention=attention,
                           overdue=overdue, soon=len(attention) - overdue, upcoming=upcoming)


def _vet_dashboard():
    db = get_db()
    stamp = now().strftime("%Y-%m-%dT%H:%M")
    base = ("SELECT a.*, p.name AS pet_name, p.species, u.name AS owner_name FROM appointments a "
            "JOIN pets p ON p.id=a.pet_id JOIN users u ON u.id=p.user_id WHERE a.vet_id=? ")
    requests_ = db.execute(base + "AND a.status='requested' AND a.scheduled_at >= ? "
                           "ORDER BY a.scheduled_at", (g.user["id"], stamp)).fetchall()
    upcoming = db.execute(base + "AND a.status='confirmed' AND a.scheduled_at >= ? "
                          "ORDER BY a.scheduled_at LIMIT 8", (g.user["id"], stamp)).fetchall()
    patients = db.execute(
        "SELECT COUNT(DISTINCT pet_id) FROM appointments WHERE vet_id=? "
        "AND status IN ('confirmed','completed')", (g.user["id"],)).fetchone()[0]
    return render_template("dashboard_vet.html", requests=requests_, upcoming=upcoming,
                           patients=patients)


@bp.route("/patients")
@role_required("vet")
def patients():
    rows = get_db().execute(
        "SELECT p.id, p.name, p.species, p.breed, p.birth_date, u.name AS owner_name, "
        "u.phone AS owner_phone, MAX(a.scheduled_at) AS last_visit "
        "FROM appointments a JOIN pets p ON p.id=a.pet_id JOIN users u ON u.id=p.user_id "
        "WHERE a.vet_id=? AND a.status IN ('confirmed','completed') "
        "GROUP BY p.id ORDER BY p.name", (g.user["id"],)).fetchall()
    return render_template("patients.html", patients=rows)


# ---------- pet profile ----------
def pet_fields():
    f = request.form
    weight, weight_error = parse_weight(f.get("weight_kg"))
    values = (f.get("name", "").strip(), f.get("species", ""), f.get("breed", "").strip(),
              f.get("sex", ""), f.get("birth_date") or None, f.get("color", "").strip(),
              weight, f.get("microchip", "").strip(), f.get("notes", "").strip())
    error = weight_error
    if not error and (not values[0] or values[1] not in SPECIES):
        error = "Pet name and species are required."
    birth = parse_date(values[4]) if values[4] else None
    if not error and values[4] and (birth is None or birth > now().date()):
        error = "Date of birth must be a valid date that is not in the future."
    return error, values


@bp.route("/pets/new", methods=["GET", "POST"])
@role_required("owner")
def new():
    if request.method == "POST":
        error, data = pet_fields()
        if error:
            flash(error, "error")
        else:
            db = get_db()
            cur = db.execute(
                "INSERT INTO pets (user_id,name,species,breed,sex,birth_date,color,weight_kg,"
                "microchip,notes) VALUES (?,?,?,?,?,?,?,?,?,?)", (g.user["id"], *data))
            db.commit()
            return redirect(url_for("pets.detail", pet_id=cur.lastrowid))
    return render_template("pet_form.html", pet=None, values=form_values(), species=SPECIES)


@bp.route("/pets/<int:pet_id>")
@login_required
def detail(pet_id):
    pet, mode = pet_access(pet_id)
    db = get_db()
    key, label, current = pet_summary(pet_id)
    history = db.execute(
        "SELECT * FROM vaccinations WHERE pet_id=? ORDER BY date_given DESC, id DESC",
        (pet_id,)).fetchall()
    medical = db.execute(
        "SELECT * FROM medical_records WHERE pet_id=? ORDER BY record_date DESC, id DESC",
        (pet_id,)).fetchall()
    feeding = db.execute("SELECT * FROM feeding_schedules WHERE pet_id=? ORDER BY meal_time",
                         (pet_id,)).fetchall()
    sql = ("SELECT a.*, u.name AS vet_name, u.clinic FROM appointments a "
           "LEFT JOIN users u ON u.id=a.vet_id WHERE a.pet_id=? ")
    args = [pet_id]
    if mode == "vet":
        sql += "AND a.vet_id=? "
        args.append(g.user["id"])
    appointments = db.execute(sql + "ORDER BY a.scheduled_at DESC LIMIT 10", args).fetchall()
    owner = db.execute("SELECT name, phone, email FROM users WHERE id=?",
                       (pet["user_id"],)).fetchone()
    return render_template("pet_detail.html", pet=pet, mode=mode, pet_status=key, label=label,
                           current=current, history=history, medical=medical, feeding=feeding,
                           appointments=appointments, owner=owner, can_modify=can_modify)


@bp.route("/pets/<int:pet_id>/passport")
@login_required
def passport(pet_id):
    pet, _mode = pet_access(pet_id)
    db = get_db()
    owner = db.execute("SELECT name, email, phone FROM users WHERE id=?",
                       (pet["user_id"],)).fetchone()
    history = db.execute(
        "SELECT * FROM vaccinations WHERE pet_id=? ORDER BY date_given DESC, id DESC",
        (pet_id,)).fetchall()
    return render_template("passport.html", pet=pet, owner=owner, history=history)


@bp.route("/pets/<int:pet_id>/edit", methods=["GET", "POST"])
@role_required("owner")
def edit(pet_id):
    pet = owner_pet(pet_id)
    if request.method == "POST":
        error, data = pet_fields()
        if error:
            flash(error, "error")
        else:
            db = get_db()
            db.execute("UPDATE pets SET name=?,species=?,breed=?,sex=?,birth_date=?,color=?,"
                       "weight_kg=?,microchip=?,notes=? WHERE id=?", (*data, pet_id))
            db.commit()
            return redirect(url_for("pets.detail", pet_id=pet_id))
    return render_template("pet_form.html", pet=pet, values=form_values(pet), species=SPECIES)


@bp.route("/pets/<int:pet_id>/delete", methods=["POST"])
@role_required("owner")
def delete(pet_id):
    owner_pet(pet_id)
    db = get_db()
    db.execute("DELETE FROM pets WHERE id=?", (pet_id,))
    db.commit()
    flash("Pet and its records deleted.", "ok")
    return redirect(url_for("pets.dashboard"))


# ---------- vaccinations ----------
def vax_fields():
    f = request.form
    vaccine = f.get("vaccine", "").strip()
    given = parse_date(f.get("date_given"))
    due = parse_date(f.get("next_due"))
    error = None
    if not vaccine or not given:
        error = "Vaccine name and date given are required."
    elif given > now().date():
        error = "Date given cannot be in the future."
    elif due and due < given:
        error = "Next due date cannot be before the date given."
    return error, (vaccine, given.isoformat() if given else None,
                   due.isoformat() if due else None, f.get("vet", "").strip(),
                   f.get("batch", "").strip(), f.get("notes", "").strip())


def own_vax(vax_id):
    vax = get_db().execute("SELECT * FROM vaccinations WHERE id=?", (vax_id,)).fetchone()
    if vax is None:
        abort(404)
    pet, mode = pet_access(vax["pet_id"])
    if not can_modify(vax):
        abort(403)
    return vax, pet


@bp.route("/pets/<int:pet_id>/vaccinations/new", methods=["GET", "POST"])
@login_required
def vax_new(pet_id):
    pet, mode = pet_access(pet_id)
    if request.method == "POST":
        error, data = vax_fields()
        if error:
            flash(error, "error")
        else:
            db = get_db()
            cur = db.execute(
                "INSERT INTO vaccinations (pet_id,vaccine,date_given,next_due,vet,batch,notes,"
                "recorded_by) VALUES (?,?,?,?,?,?,?,?)", (pet_id, *data, g.user["id"]))
            db.commit()
            if mode == "vet":
                notify(pet["user_id"], f"{vet_label(g.user)} recorded a {data[0]} vaccination "
                       f"for {pet['name']}.", url_for("pets.detail", pet_id=pet_id))
            # The #v<id> anchor lets the page "press" the new stamp (CSS :target).
            return redirect(url_for("pets.detail", pet_id=pet_id) + f"#v{cur.lastrowid}")
    values = form_values()
    if mode == "vet" and request.method == "GET":
        values = {"vet": vet_label(g.user)}
    return render_template("vax_form.html", pet=pet, vax=None, values=values,
                           presets=VACCINE_PRESETS.get(pet["species"], {}))


@bp.route("/vaccinations/<int:vax_id>/edit", methods=["GET", "POST"])
@login_required
def vax_edit(vax_id):
    vax, pet = own_vax(vax_id)
    if request.method == "POST":
        error, data = vax_fields()
        if error:
            flash(error, "error")
        else:
            db = get_db()
            db.execute("UPDATE vaccinations SET vaccine=?,date_given=?,next_due=?,vet=?,"
                       "batch=?,notes=? WHERE id=?", (*data, vax_id))
            db.commit()
            return redirect(url_for("pets.detail", pet_id=pet["id"]) + f"#v{vax_id}")
    return render_template("vax_form.html", pet=pet, vax=vax, values=form_values(vax),
                           presets=VACCINE_PRESETS.get(pet["species"], {}))


@bp.route("/vaccinations/<int:vax_id>/delete", methods=["POST"])
@login_required
def vax_delete(vax_id):
    vax, pet = own_vax(vax_id)
    db = get_db()
    db.execute("DELETE FROM vaccinations WHERE id=?", (vax_id,))
    db.commit()
    return redirect(url_for("pets.detail", pet_id=pet["id"]))


# ---------- medical records ----------
def medical_fields():
    f = request.form
    when = parse_date(f.get("record_date"))
    category, title = f.get("category", ""), f.get("title", "").strip()
    error = None
    if not when or not title:
        error = "Date and a short title are required."
    elif when > now().date():
        error = "The date cannot be in the future."
    elif category not in MEDICAL_CATEGORIES:
        error = "Choose a category."
    elif len(title) > 120:
        error = "Keep the title under 120 characters."
    return error, (when.isoformat() if when else None, category, title,
                   f.get("details", "").strip(), f.get("vet", "").strip())


def own_medical(rec_id):
    rec = get_db().execute("SELECT * FROM medical_records WHERE id=?", (rec_id,)).fetchone()
    if rec is None:
        abort(404)
    pet, _mode = pet_access(rec["pet_id"])
    if not can_modify(rec):
        abort(403)
    return rec, pet


@bp.route("/pets/<int:pet_id>/medical/new", methods=["GET", "POST"])
@login_required
def medical_new(pet_id):
    pet, mode = pet_access(pet_id)
    if request.method == "POST":
        error, data = medical_fields()
        if error:
            flash(error, "error")
        else:
            db = get_db()
            cur = db.execute(
                "INSERT INTO medical_records (pet_id,record_date,category,title,details,vet,"
                "recorded_by) VALUES (?,?,?,?,?,?,?)", (pet_id, *data, g.user["id"]))
            db.commit()
            if mode == "vet":
                notify(pet["user_id"], f"{vet_label(g.user)} added a medical record for "
                       f"{pet['name']}: {data[2]}.", url_for("pets.detail", pet_id=pet_id))
            return redirect(url_for("pets.detail", pet_id=pet_id) + f"#m{cur.lastrowid}")
    values = form_values()
    if mode == "vet" and request.method == "GET":
        values = {"vet": vet_label(g.user)}
    return render_template("medical_form.html", pet=pet, rec=None, values=values,
                           categories=MEDICAL_CATEGORIES)


@bp.route("/medical/<int:rec_id>/edit", methods=["GET", "POST"])
@login_required
def medical_edit(rec_id):
    rec, pet = own_medical(rec_id)
    if request.method == "POST":
        error, data = medical_fields()
        if error:
            flash(error, "error")
        else:
            db = get_db()
            db.execute("UPDATE medical_records SET record_date=?,category=?,title=?,details=?,"
                       "vet=? WHERE id=?", (*data, rec_id))
            db.commit()
            return redirect(url_for("pets.detail", pet_id=pet["id"]) + f"#m{rec_id}")
    return render_template("medical_form.html", pet=pet, rec=rec, values=form_values(rec),
                           categories=MEDICAL_CATEGORIES)


@bp.route("/medical/<int:rec_id>/delete", methods=["POST"])
@login_required
def medical_delete(rec_id):
    _rec, pet = own_medical(rec_id)
    db = get_db()
    db.execute("DELETE FROM medical_records WHERE id=?", (rec_id,))
    db.commit()
    return redirect(url_for("pets.detail", pet_id=pet["id"]))


# ---------- feeding schedule (owner only) ----------
@bp.route("/pets/<int:pet_id>/feeding/new", methods=["GET", "POST"])
@role_required("owner")
def feeding_new(pet_id):
    pet = owner_pet(pet_id)
    if request.method == "POST":
        f = request.form
        meal_time, food = parse_time(f.get("meal_time")), f.get("food", "").strip()
        if not meal_time or not food:
            flash("Meal time and food are required.", "error")
        else:
            db = get_db()
            db.execute("INSERT INTO feeding_schedules (pet_id,meal_time,food,amount,notes) "
                       "VALUES (?,?,?,?,?)",
                       (pet_id, meal_time, food, f.get("amount", "").strip(),
                        f.get("notes", "").strip()))
            db.commit()
            return redirect(url_for("pets.detail", pet_id=pet_id) + "#feeding")
    return render_template("feeding_form.html", pet=pet, values=form_values())


@bp.route("/feeding/<int:feed_id>/delete", methods=["POST"])
@role_required("owner")
def feeding_delete(feed_id):
    row = get_db().execute("SELECT * FROM feeding_schedules WHERE id=?", (feed_id,)).fetchone()
    if row is None:
        abort(404)
    owner_pet(row["pet_id"])
    db = get_db()
    db.execute("DELETE FROM feeding_schedules WHERE id=?", (feed_id,))
    db.commit()
    return redirect(url_for("pets.detail", pet_id=row["pet_id"]) + "#feeding")
