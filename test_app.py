import os, re, tempfile
from datetime import date, timedelta
os.environ["DATABASE"] = os.path.join(tempfile.mkdtemp(), "t.db")
import app as A
c = A.app.test_client()
def tok(path="/login"):
    return re.search(r'name="_csrf" value="(\w+)"', c.get(path).text).group(1)
def post(path, data, form_page=None):
    data["_csrf"] = tok(form_page)
    return c.post(path, data=data, follow_redirects=True)
d = lambda n: (date.today()+timedelta(days=n)).isoformat()

assert c.get("/").status_code == 302
assert c.post("/register", data={}).status_code == 400           # CSRF enforced
r = post("/register", dict(name="Amy", email="a@x.com", password="password1"), "/register"); assert "My pets" in r.text
r = post("/pets/new", dict(name="Rex", species="Dog", birth_date="2023-01-01"), "/pets/new"); assert "Rex" in r.text
r = post("/pets/1/vaccinations/new", dict(vaccine="Rabies", date_given=d(-400), next_due=d(-35)), "/pets/1/vaccinations/new")
r = post("/pets/1/vaccinations/new", dict(vaccine="DHPP (Distemper/Parvo)", date_given=d(-340), next_due=d(25)), "/pets/1/vaccinations/new")
r = post("/pets/1/vaccinations/new", dict(vaccine="Leptospirosis", date_given=d(-10), next_due=d(355)), "/pets/1/vaccinations/new")
r = c.get("/"); assert "Overdue by 35" in r.text and "Due in 25" in r.text, r.text
# a newer rabies dose supersedes the overdue one
post("/pets/1/vaccinations/new", dict(vaccine="rabies", date_given=d(-1), next_due=d(364)), "/pets/1/vaccinations/new")
r = c.get("/"); assert "Overdue" not in r.text.split("Needs attention")[-1][:50] or "Overdue by" not in r.text
assert "Overdue by" not in r.text
# validation
r = post("/pets/1/vaccinations/new", dict(vaccine="X", date_given=d(5)), "/pets/1/vaccinations/new"); assert "cannot be in the future" in r.text
r = post("/pets/1/vaccinations/new", dict(vaccine="X", date_given=d(-5), next_due=d(-9)), "/pets/1/vaccinations/new"); assert "before the date given" in r.text
# isolation between users
c2 = A.app.test_client()
t = re.search(r'name="_csrf" value="(\w+)"', c2.get("/register").text).group(1)
c2.post("/register", data=dict(name="Bob", email="b@x.com", password="password2", _csrf=t))
assert c2.get("/pets/1").status_code == 404 and c2.get("/vaccinations/1/edit").status_code == 404
for p in ["/pets/1", "/pets/1/edit", "/vaccinations/1/edit", "/pets/new"]: assert c.get(p).status_code == 200, p
print(A.app.test_cli_runner().invoke(A.send_reminders).output)
print("ALL OK")
