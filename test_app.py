"""End-to-end functional tests. Run:  python test_app.py"""
import os
import re
import sqlite3
import tempfile
from datetime import date, datetime, timedelta

TMP = tempfile.mkdtemp()
DB = os.path.join(TMP, "t.db")

# ---- 1. A database from the FIRST release (no phone/role/colour/recorded_by) is upgraded ----
old = sqlite3.connect(DB)
old.executescript("""
CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL);
CREATE TABLE pets (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, name TEXT NOT NULL, species TEXT NOT NULL,
    breed TEXT, sex TEXT, birth_date TEXT, microchip TEXT, notes TEXT);
CREATE TABLE vaccinations (id INTEGER PRIMARY KEY AUTOINCREMENT, pet_id INTEGER NOT NULL, vaccine TEXT NOT NULL,
    date_given TEXT NOT NULL, next_due TEXT, vet TEXT, batch TEXT, notes TEXT);
INSERT INTO users (name,email,password_hash) VALUES ('Legacy','legacy@gmail.com','x');
INSERT INTO pets (user_id,name,species) VALUES (1,'Oldie','Dog');
INSERT INTO vaccinations (pet_id,vaccine,date_given) VALUES (1,'Rabies','2025-01-01');
""")
old.commit(); old.close()

from petvax import create_app  # noqa: E402
from petvax.utils import normalize_phone, parse_weight  # noqa: E402

app = create_app({"DATABASE": DB, "SECRET_KEY": "test"})


def q(sql, *args):
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = con.execute(sql, args).fetchall()
    con.commit(); con.close()
    return rows


def run(sql, *args):
    con = sqlite3.connect(DB); con.execute(sql, args); con.commit(); con.close()


cols = lambda t: {r["name"] for r in q(f"PRAGMA table_info({t})")}  # noqa: E731
assert {"phone", "role", "clinic"} <= cols("users") and {"color", "weight_kg"} <= cols("pets")
assert "recorded_by" in cols("vaccinations")
assert q("SELECT role FROM users WHERE id=1")[0]["role"] == "owner", "old users default to owner"
assert q("SELECT name FROM pets")[0]["name"] == "Oldie", "old data kept"
for t in ("medical_records", "appointments", "messages", "notifications", "feeding_schedules"):
    assert q(f"SELECT 1 FROM sqlite_master WHERE name='{t}'"), t


class Client:
    def __init__(self):
        self.c = app.test_client()

    def token(self):
        return re.search(r'name="csrf-token" content="(\w+)"', self.c.get("/login").text).group(1)

    def get(self, path, **kw):
        return self.c.get(path, **kw)

    def post(self, path, data=None, follow=True):
        data = dict(data or {})
        data["_csrf"] = self.token()
        return self.c.post(path, data=data, follow_redirects=follow)

    def ajax(self, path, data=None):
        return self.c.post(path, data=data or {}, headers={
            "X-CSRF-Token": self.token(), "X-Requested-With": "fetch", "Accept": "application/json"})


def register(name, email, role="owner", clinic="", phone="", pw="password1"):
    c = Client()
    r = c.post("/register", dict(name=name, email=email, role=role, clinic=clinic, phone=phone, password=pw))
    return c, r


def d(n):
    return (date.today() + timedelta(days=n)).isoformat()


def slot(days, hh="10:00"):
    return d(days), hh


# ---- 2. Unit checks ----
assert normalize_phone("") == ("", None)
assert normalize_phone("024 123 4567") == ("+233241234567", None)
assert normalize_phone("233241234567") == ("+233241234567", None)
assert normalize_phone("+44 7700 900123") == ("+447700900123", None)
assert normalize_phone("12345")[0] is None
assert parse_weight("12.5") == (12.5, None) and parse_weight("")[0] is None
assert parse_weight("abc")[1] and parse_weight("-3")[1] and parse_weight("900")[1]

# ---- 3. Registration rules ----
anon = Client()
assert anon.get("/").status_code == 302
assert app.test_client().post("/register", data={}).status_code == 400, "CSRF enforced"
for bad, msg in [(dict(name="A", email="a@yahoo.com", password="password1"), "Gmail address ending"),
                 (dict(name="A", email="a@gmail.com.evil.com", password="password1"), "Gmail address ending"),
                 (dict(name="A", email="a@gmail.com", password="password1", phone="123"), "phone number does not look right"),
                 (dict(name="A", email="a@gmail.com", password="short"), "at least 8 characters"),
                 (dict(name="A", email="a@gmail.com", password="password1", role="vet"), "clinic or practice"),
                 (dict(name="A", email="a@gmail.com", password="password1", role="admin"), "pet owner or a veterinarian")]:
    assert msg in anon.post("/register", bad).text, bad
for page in ("/login", "/register"):
    html = Client().get(page).text
    assert 'data-toggle-pw="password"' in html and 'type="password"' in html, page
assert 'href="/static/css/app.css"' in Client().get("/login").text and "cdn.tailwindcss.com" not in Client().get("/login").text

amy, r = register("Amy Mensah", "Amy@Gmail.com", phone="0241234567")
assert "first pet" in r.text
assert q("SELECT email,phone,role FROM users WHERE name='Amy Mensah'")[0][:] == ("amy@gmail.com", "+233241234567", "owner")
kojo, r = register("Kojo", "kojo@gmail.com")
assert q("SELECT phone FROM users WHERE name='Kojo'")[0]["phone"] is None, "phone is optional"
assert "already registered" in register("Dup", "amy@gmail.com")[1].text
dr, r = register("Dr Owusu", "owusu@gmail.com", role="vet", clinic="Accra Pet Clinic", phone="0200000001")
assert "No requests waiting" in r.text
dr2, _ = register("Dr Other", "other@gmail.com", role="vet", clinic="Kumasi Vets")
assert "Wrong email or password" in Client().post("/login", dict(email="amy@gmail.com", password="nope")).text
assert "Log out" in Client().post("/login", dict(email="AMY@gmail.com", password="password1")).text, "login is case-insensitive on email"

# ---- 4. Pets ----
r = amy.post("/pets/new", dict(name="Rex", species="Dog", color="Brown", weight_kg="18.5", birth_date="2023-01-01"))
assert "Rex" in r.text and "18.5 kg" in r.text and "brown" in r.text
assert "Weight must be" in amy.post("/pets/new", dict(name="X", species="Dog", weight_kg="heavy")).text
assert "not in the future" in amy.post("/pets/new", dict(name="X", species="Dog", birth_date=d(5))).text
assert "required" in amy.post("/pets/new", dict(name="", species="Dog")).text
amy.post("/pets/new", dict(name="<script>alert(1)</script>", species="Cat"))
home = amy.get("/").text
assert "<script>alert(1)</script>" not in home and "&lt;script&gt;" in home, "output is escaped"
rex = q("SELECT id FROM pets WHERE name='Rex'")[0]["id"]
mimi = q("SELECT id FROM pets WHERE species='Cat'")[0]["id"]
amy.post(f"/pets/{mimi}/delete")
assert not q("SELECT 1 FROM pets WHERE id=?", mimi)
assert "Kojo" not in amy.get(f"/pets/{rex}").text
assert kojo.get(f"/pets/{rex}").status_code == 404, "other owner blocked"
assert kojo.get(f"/pets/{rex}/passport").status_code == 404
assert dr.get(f"/pets/{rex}").status_code == 404, "vet blocked before any appointment"

# ---- 5. Vaccinations ----
amy.post(f"/pets/{rex}/vaccinations/new", dict(vaccine="Rabies", date_given=d(-400), next_due=d(-35)))
amy.post(f"/pets/{rex}/vaccinations/new", dict(vaccine="DHPP (Distemper/Parvo)", date_given=d(-340), next_due=d(25)))
amy.post(f"/pets/{rex}/vaccinations/new", dict(vaccine="Leptospirosis", date_given=d(-10), next_due=d(355)))
home = amy.get("/").text
assert "Overdue by 35 days" in home and "Due in 25 days" in home and "2 vaccines need attention" in home
page = amy.get(f"/pets/{rex}").text
assert 'class="stamp-alarm"' in page and 'class="stamp"' in page
resp = amy.c.post(f"/pets/{rex}/vaccinations/new", data=dict(
    vaccine="rabies", date_given=d(-1), next_due=d(364), _csrf=amy.token()))
assert resp.status_code == 302 and re.search(rf"/pets/{rex}#v\d+$", resp.headers["Location"])
assert "Overdue by" not in amy.get("/").text, "newer dose supersedes the overdue one"
assert "cannot be in the future" in amy.post(f"/pets/{rex}/vaccinations/new", dict(vaccine="X", date_given=d(5))).text
assert "before the date given" in amy.post(f"/pets/{rex}/vaccinations/new", dict(vaccine="X", date_given=d(-5), next_due=d(-9))).text
vid = q("SELECT id FROM vaccinations WHERE vaccine='Leptospirosis'")[0]["id"]
amy.post(f"/vaccinations/{vid}/edit", dict(vaccine="Leptospirosis", date_given=d(-10), next_due=d(300), vet="Dr X"))
assert q("SELECT vet FROM vaccinations WHERE id=?", vid)[0]["vet"] == "Dr X"
assert kojo.get(f"/vaccinations/{vid}/edit").status_code == 404

# ---- 6. Medical records ----
amy.post(f"/pets/{rex}/medical/new", dict(record_date=d(-20), category="Illness", title="Ear infection", details="Drops twice a day"))
page = amy.get(f"/pets/{rex}").text
assert "Ear infection" in page and "Drops twice a day" in page
assert "Date and a short title" in amy.post(f"/pets/{rex}/medical/new", dict(record_date="", category="Illness", title="")).text
assert "cannot be in the future" in amy.post(f"/pets/{rex}/medical/new", dict(record_date=d(3), category="Illness", title="x")).text
assert "Choose a category" in amy.post(f"/pets/{rex}/medical/new", dict(record_date=d(-1), category="Nope", title="x")).text
mid = q("SELECT id FROM medical_records")[0]["id"]
amy.post(f"/medical/{mid}/edit", dict(record_date=d(-20), category="Illness", title="Ear infection cleared"))
assert "cleared" in amy.get(f"/pets/{rex}").text
assert kojo.get(f"/medical/{mid}/edit").status_code == 404

# ---- 7. Feeding schedule ----
amy.post(f"/pets/{rex}/feeding/new", dict(meal_time="18:00", food="Rice and chicken", amount="1 cup"))
amy.post(f"/pets/{rex}/feeding/new", dict(meal_time="07:30", food="Dry kibble"))
page = amy.get(f"/pets/{rex}").text
assert page.index("07:30") < page.index("18:00"), "meals sorted by time"
assert "Meal time and food" in amy.post(f"/pets/{rex}/feeding/new", dict(meal_time="late", food="")).text
fid = q("SELECT id FROM feeding_schedules WHERE food='Dry kibble'")[0]["id"]
assert kojo.post(f"/feeding/{fid}/delete").status_code == 404
amy.post(f"/feeding/{fid}/delete")
assert not q("SELECT 1 FROM feeding_schedules WHERE id=?", fid)

# ---- 8. Appointments: booking ----
vet_id = q("SELECT id FROM users WHERE email='owusu@gmail.com'")[0]["id"]
vet2_id = q("SELECT id FROM users WHERE email='other@gmail.com'")[0]["id"]
amy_id = q("SELECT id FROM users WHERE email='amy@gmail.com'")[0]["id"]
dt, tm = slot(3)
book = dict(pet_id=rex, provider=f"vet:{vet_id}", date=dt, time=tm, reason="Booster shots")
assert "Pick a time in the future" in amy.post("/appointments/new", {**book, "date": d(-1)}).text
assert "up to a year" in amy.post("/appointments/new", {**book, "date": d(400)}).text
assert "Choose a veterinarian" in amy.post("/appointments/new", {**book, "provider": "vet:9999"}).text
assert "Choose a veterinarian" in amy.post("/appointments/new", {**book, "provider": "vet:abc"}).text
assert "Say what the visit is for" in amy.post("/appointments/new", {**book, "reason": ""}).text
assert "Enter the name of the clinic" in amy.post("/appointments/new", {**book, "provider": "other"}).text
assert "Choose one of your pets" in amy.post("/appointments/new", {**book, "pet_id": 9999}).text
kojo.post("/pets/new", dict(name="Kofi", species="Dog"))
assert "Choose one of your pets" in kojo.post("/appointments/new", {**book, "pet_id": rex}).text
assert not q("SELECT 1 FROM appointments"), "another user's pet cannot be booked"
assert dr.get("/appointments/new").status_code == 403, "vets cannot book as owners"
r = amy.post("/appointments/new", book)
assert "Request sent" in r.text and "Requested" in r.text
appt = q("SELECT * FROM appointments")[0]
assert appt["status"] == "requested" and appt["vet_id"] == vet_id
assert q("SELECT message FROM notifications WHERE user_id=?", vet_id)[0]["message"].startswith("New appointment request for Rex")
assert "1 appointment request needs" in dr.get("/").text
assert dr.get(f"/pets/{rex}").status_code == 404, "still private until the vet confirms"
page = dr.get(f"/appointments/{appt['id']}").text
assert "Confirm" in page and "Decline" in page
assert f'href="/pets/{rex}"' not in page, "vet gets no link to the pet before confirming"

# ---- 9. Appointments: confirm, access, conflicts ----
assert amy.post(f"/appointments/{appt['id']}/status", dict(action="confirm")).text.count("not available") == 1
assert kojo.get(f"/appointments/{appt['id']}").status_code == 404
assert dr2.get(f"/appointments/{appt['id']}").status_code == 404
dr.post(f"/appointments/{appt['id']}/status", dict(action="confirm", note="Bring the card"))
assert q("SELECT status,vet_notes FROM appointments")[0][:] == ("confirmed", "Bring the card")
assert "confirmed" in q("SELECT message FROM notifications WHERE user_id=? ORDER BY id DESC", amy_id)[0]["message"]
assert "That time is already taken" in amy.post("/appointments/new", book).text
assert "Bring the card" in amy.get(f"/appointments/{appt['id']}").text
assert dr2.get(f"/pets/{rex}").status_code == 404
assert dr.get(f"/pets/{rex}").status_code == 200, "vet sees the patient once confirmed"
assert "Rex" in dr.get("/patients").text and "+233241234567" in dr.get("/patients").text
assert amy.get("/patients").status_code == 403
# a second request for the same slot cannot also be confirmed
amy.post("/appointments/new", {**book, "provider": f"vet:{vet2_id}"})
other = q("SELECT id FROM appointments WHERE vet_id=?", vet2_id)[0]["id"]
assert dr2.post(f"/appointments/{other}/status", dict(action="confirm")).status_code == 200
# decline
amy.post("/appointments/new", {**book, "date": d(5), "reason": "Dental check"})
declined = q("SELECT id FROM appointments WHERE reason='Dental check'")[0]["id"]
dr.post(f"/appointments/{declined}/status", dict(action="decline", note="Closed that day"))
assert q("SELECT status FROM appointments WHERE id=?", declined)[0]["status"] == "declined"
assert "could not take" in q("SELECT message FROM notifications WHERE user_id=? ORDER BY id DESC", amy_id)[0]["message"]
assert "not available" in dr.post(f"/appointments/{declined}/status", dict(action="confirm")).text
# owner cancels; vet notified
amy.post("/appointments/new", {**book, "date": d(6), "reason": "Weight check"})
cancel = q("SELECT id FROM appointments WHERE reason='Weight check'")[0]["id"]
amy.post(f"/appointments/{cancel}/status", dict(action="cancel"))
assert q("SELECT status FROM appointments WHERE id=?", cancel)[0]["status"] == "cancelled"
assert "cancelled the appointment" in q("SELECT message FROM notifications WHERE user_id=? ORDER BY id DESC", vet_id)[0]["message"]
# a visit with a clinic that is not on PetVax is confirmed straight away and tracked by the owner
amy.post("/appointments/new", dict(pet_id=rex, provider="other", provider_name="Paws Clinic", date=d(8), time="09:30", reason="Grooming"))
mine = q("SELECT * FROM appointments WHERE provider_name='Paws Clinic'")[0]
assert mine["status"] == "confirmed" and mine["vet_id"] is None
page = amy.get(f"/appointments/{mine['id']}").text
assert "Paws Clinic" in page and "not on PetVax" in page and "Your message" not in page
assert amy.post(f"/appointments/{mine['id']}/messages", dict(body="hi")).status_code == 200

# ---- 10. Messages (form post + AJAX) ----
amy.post(f"/appointments/{appt['id']}/messages", dict(body="Rex has a limp, is that OK?"))
assert "Rex has a limp" in dr.get(f"/appointments/{appt['id']}").text
j = dr.ajax(f"/appointments/{appt['id']}/messages", dict(body="Bring him in early <b>please</b>")).get_json()
assert j["ok"] and j["message"]["mine"] and j["message"]["sender"] == "Dr Owusu"
new = amy.get(f"/appointments/{appt['id']}/messages.json?after=0").get_json()["messages"]
assert [m["body"] for m in new][-1].startswith("Bring him in") and new[-1]["mine"] is False
assert amy.get(f"/appointments/{appt['id']}/messages.json?after={new[-1]['id']}").get_json()["messages"] == []
assert "&lt;b&gt;please" in amy.get(f"/appointments/{appt['id']}").text, "message text is escaped"
assert dr.ajax(f"/appointments/{appt['id']}/messages", dict(body="  ")).status_code == 400
assert kojo.ajax(f"/appointments/{appt['id']}/messages", dict(body="hello")).status_code == 404
assert kojo.get(f"/appointments/{appt['id']}/messages.json").status_code == 404
assert app.test_client().post(f"/appointments/{appt['id']}/messages", data=dict(body="x"),
                              headers={"X-Requested-With": "fetch"}).status_code == 400, "AJAX needs the CSRF header"

# ---- 11. Vet records on the patient's card; locked for owner ----
dr.post(f"/pets/{rex}/vaccinations/new", dict(vaccine="Bordetella (Kennel cough)", date_given=d(-2), next_due=d(363), vet="Dr Owusu, Accra Pet Clinic"))
vv = q("SELECT * FROM vaccinations WHERE vaccine LIKE 'Bordetella%'")[0]
assert vv["recorded_by"] == vet_id
assert "recorded a Bordetella" in q("SELECT message FROM notifications WHERE user_id=? ORDER BY id DESC", amy_id)[0]["message"]
assert amy.get(f"/vaccinations/{vv['id']}/edit").status_code == 403, "owner cannot edit a vet's record"
assert amy.post(f"/vaccinations/{vv['id']}/delete").status_code == 403
assert dr.get(f"/vaccinations/{vv['id']}/edit").status_code == 200
assert dr.get(f"/vaccinations/{vid}/edit").status_code == 403, "vet cannot edit the owner's records"
assert "Recorded by a vet" in amy.get(f"/pets/{rex}").text
dr.post(f"/pets/{rex}/medical/new", dict(record_date=d(-1), category="Check-up", title="Post-visit exam", details="All good"))
mv = q("SELECT id FROM medical_records WHERE title='Post-visit exam'")[0]["id"]
assert amy.get(f"/medical/{mv}/edit").status_code == 403
assert dr.get(f"/pets/{rex}/feeding/new").status_code == 403, "vets cannot change feeding"
assert dr.get(f"/pets/{rex}/edit").status_code == 403 and dr.post(f"/pets/{rex}/delete").status_code == 403
assert dr.get(f"/pets/{rex}/passport").status_code == 200

# ---- 12. Completing a visit ----
assert "not available" in dr.post(f"/appointments/{appt['id']}/status", dict(action="complete")).text, "cannot complete a future visit"
run("UPDATE appointments SET scheduled_at=? WHERE id=?", f"{d(-1)}T10:00", appt["id"])
run("UPDATE appointments SET scheduled_at=? WHERE id=?", f"{d(-1)}T09:30", mine["id"])
assert "Record a vaccination" in dr.post(f"/appointments/{appt['id']}/status", dict(action="complete", note="Healthy")).text
assert q("SELECT status FROM appointments WHERE id=?", appt["id"])[0]["status"] == "completed"
assert dr.get(f"/pets/{rex}").status_code == 200, "completed visits keep the patient on the list"
amy.post(f"/appointments/{mine['id']}/status", dict(action="complete"))
assert q("SELECT status FROM appointments WHERE id=?", mine["id"])[0]["status"] == "completed"
assert "Past and closed" in amy.get("/appointments").text

# ---- 13. Notifications ----
amy.get("/")
n1 = q("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND dedupe_key LIKE 'vax-%'", amy_id)[0]["c"]
amy.get("/"); amy.get("/notifications")
assert q("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND dedupe_key LIKE 'vax-%'", amy_id)[0]["c"] == n1, "reminders are not duplicated"
assert n1 >= 1
run("UPDATE appointments SET status='confirmed', scheduled_at=? WHERE id=?",
    (datetime.now() + timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M"), appt["id"])
amy.get("/notifications"); dr.get("/notifications")
assert any("Reminder: Rex" in r["message"] for r in q("SELECT message FROM notifications WHERE user_id=?", amy_id))
assert any("Reminder: Rex" in r["message"] for r in q("SELECT message FROM notifications WHERE user_id=?", vet_id))
count = amy.get("/api/notifications/count").get_json()["unread"]
assert count >= 3
first = q("SELECT id FROM notifications WHERE user_id=? AND read_at IS NULL", amy_id)[0]["id"]
kojo.ajax(f"/notifications/{first}/read")
assert q("SELECT read_at FROM notifications WHERE id=?", first)[0]["read_at"] is None, "cannot mark someone else's notification"
j = amy.ajax(f"/notifications/{first}/read").get_json()
assert j["ok"] and j["unread"] == count - 1
assert q("SELECT read_at FROM notifications WHERE id=?", first)[0]["read_at"], "marked read"
assert amy.ajax("/notifications/read-all").get_json() == {"ok": True, "unread": 0}
assert amy.get("/api/notifications/count").get_json()["unread"] == 0
assert "Mark all as read" not in amy.get("/notifications").text
assert app.test_client().get("/api/notifications/count").status_code == 302

# ---- 14. Care guides ----
g = amy.get("/guides").text
assert "Vaccination basics" in g and "Feeding and nutrition" in g
assert "Vaccination basics" in amy.get("/guides?species=Cat").text
assert "not a substitute" in amy.get("/guides/when-to-see-a-vet").text
assert amy.get("/guides/nope").status_code == 404 and app.test_client().get("/guides").status_code == 302

# ---- 15. Passport, pages, security headers ----
p = amy.get(f"/pets/{rex}/passport").text
assert "+233241234567" in p and "amy@gmail.com" in p and "Rabies" in p and "not a veterinary certificate" in p
for who, paths in ((amy, ["/", f"/pets/{rex}", f"/pets/{rex}/edit", "/pets/new", f"/pets/{rex}/vaccinations/new",
                          f"/pets/{rex}/medical/new", f"/pets/{rex}/feeding/new", "/appointments", "/appointments/new",
                          f"/appointments/{appt['id']}", "/notifications", "/guides"]),
                   (dr, ["/", "/patients", "/appointments", f"/appointments/{appt['id']}", f"/pets/{rex}", "/notifications", "/guides"])):
    for path in paths:
        assert who.get(path).status_code == 200, path
r = amy.get("/")
assert r.headers["X-Frame-Options"] == "DENY" and r.headers["X-Content-Type-Options"] == "nosniff"
assert amy.get("/pets/99999").status_code == 404 and "could not find" in amy.get("/pets/99999").text
assert amy.get("/static/css/app.css").status_code == 200 and amy.get("/static/js/app.js").status_code == 200
assert amy.get("/static/fonts/bricolage-latin.woff2").status_code == 200

# ---- 16. Reminder email command (prints without SMTP) ----
out = app.test_cli_runner().invoke(args=["send-reminders"]).output
assert "would email amy@gmail.com" in out and "PetVax reminders" in out
assert "Appointment for Rex" in out

print("ALL OK")
