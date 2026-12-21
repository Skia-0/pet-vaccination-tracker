"""End-to-end checks. Run:  python test_app.py"""
import os
import re
import sqlite3
import tempfile
from datetime import date, timedelta

TMP = tempfile.mkdtemp()
os.environ["DATABASE"] = os.path.join(TMP, "t.db")

# An OLD database (no phone column) must be upgraded automatically.
old = sqlite3.connect(os.environ["DATABASE"])
old.executescript("""CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL);""")
old.commit(); old.close()

import app as A  # noqa: E402

cols = {r[1] for r in sqlite3.connect(os.environ["DATABASE"]).execute("PRAGMA table_info(users)")}
assert "phone" in cols, "migration did not add phone column"

c = A.app.test_client()


def tok(client, path):
    return re.search(r'name="_csrf" value="(\w+)"', client.get(path).text).group(1)


def post(client, path, data, form_page):
    data["_csrf"] = tok(client, form_page)
    return client.post(path, data=data, follow_redirects=True)


d = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731

# --- phone normalisation (unit) ---
assert A.normalize_phone("") == ("", None)
assert A.normalize_phone("024 123 4567") == ("+233241234567", None)
assert A.normalize_phone("233241234567") == ("+233241234567", None)
assert A.normalize_phone("+44 7700 900123") == ("+447700900123", None)
assert A.normalize_phone("12345")[0] is None and A.normalize_phone("abc")[0] is None

# --- auth rules ---
assert c.get("/").status_code == 302
assert c.post("/register", data={}).status_code == 400  # CSRF enforced
r = post(c, "/register", dict(name="Amy", email="amy@yahoo.com", password="password1"), "/register")
assert "Gmail address ending in @gmail.com" in r.text
r = post(c, "/register", dict(name="Amy", email="amy@gmail.com.evil.com", password="password1"), "/register")
assert "Gmail address ending in @gmail.com" in r.text
r = post(c, "/register", dict(name="Amy", email="amy@gmail.com", password="password1", phone="12345"), "/register")
assert "phone number does not look right" in r.text
r = post(c, "/register", dict(name="Amy", email="amy@gmail.com", password="short"), "/register")
assert "at least 8 characters" in r.text
r = post(c, "/register", dict(name="Amy", email="Amy@Gmail.com", password="password1", phone="0241234567"), "/register")
assert "Every vaccine is up to date" not in r.text and "first pet" in r.text   # logged in, empty state
stored = sqlite3.connect(os.environ["DATABASE"]).execute("SELECT email, phone FROM users").fetchone()
assert stored == ("amy@gmail.com", "+233241234567"), stored
# phone is optional
c3 = A.app.test_client()
r = post(c3, "/register", dict(name="Kojo", email="kojo@gmail.com", password="password1"), "/register")
assert "first pet" in r.text
# duplicate
c4 = A.app.test_client()
r = post(c4, "/register", dict(name="Amy2", email="amy@gmail.com", password="password1"), "/register")
assert "already registered" in r.text
# password show/hide control present on both forms
for page in ("/login", "/register"):
    html = A.app.test_client().get(page).text
    assert 'data-toggle-pw="password"' in html and 'type="password"' in html, page

# --- pets and vaccinations ---
r = post(c, "/pets/new", dict(name="Rex", species="Dog", birth_date="2023-01-01"), "/pets/new")
assert "Rex" in r.text
post(c, "/pets/1/vaccinations/new", dict(vaccine="Rabies", date_given=d(-400), next_due=d(-35)), "/pets/1/vaccinations/new")
post(c, "/pets/1/vaccinations/new", dict(vaccine="DHPP (Distemper/Parvo)", date_given=d(-340), next_due=d(25)), "/pets/1/vaccinations/new")
post(c, "/pets/1/vaccinations/new", dict(vaccine="Leptospirosis", date_given=d(-10), next_due=d(355)), "/pets/1/vaccinations/new")
r = c.get("/")
assert "Overdue by 35 days" in r.text and "Due in 25 days" in r.text
assert "2 vaccines need attention" in r.text
page = c.get("/pets/1").text
assert 'class="stamp-alarm"' in page and 'class="stamp"' in page
# a newer rabies dose supersedes the overdue one
resp = c.post("/pets/1/vaccinations/new", data=dict(
    vaccine="rabies", date_given=d(-1), next_due=d(364), _csrf=tok(c, "/pets/1/vaccinations/new")))
assert resp.status_code == 302 and re.search(r"/pets/1#v\d+$", resp.headers["Location"])
assert "Overdue by" not in c.get("/").text
# validation
r = post(c, "/pets/1/vaccinations/new", dict(vaccine="X", date_given=d(5)), "/pets/1/vaccinations/new")
assert "cannot be in the future" in r.text
r = post(c, "/pets/1/vaccinations/new", dict(vaccine="X", date_given=d(-5), next_due=d(-9)), "/pets/1/vaccinations/new")
assert "before the date given" in r.text

# --- passport shows owner phone ---
p = c.get("/pets/1/passport").text
assert "+233241234567" in p and "amy@gmail.com" in p and "Rabies" in p and "not a veterinary certificate" in p

# --- isolation between users ---
c2 = A.app.test_client()
post(c2, "/register", dict(name="Bob", email="bob@gmail.com", password="password2"), "/register")
for path in ("/pets/1", "/pets/1/passport", "/vaccinations/1/edit"):
    assert c2.get(path).status_code == 404, path
for path in ["/pets/1", "/pets/1/edit", "/vaccinations/1/edit", "/pets/new", "/pets/1/passport"]:
    assert c.get(path).status_code == 200, path

print(A.app.test_cli_runner().invoke(A.send_reminders).output)
print("ALL OK")
