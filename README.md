# PetVax - Pet Management System

A web system that helps pet owners, veterinarians and pet service providers manage pet records,
vaccinations, medical history, feeding, appointments and reminders in one place.
Built with **Flask**, **SQLite**, **Tailwind CSS** and JavaScript (AJAX), as set out in the project proposal.

The design is modelled on the paper vaccination booklet a vet stamps: every vaccination gets a stamp.

## Features, mapped to the proposal

| Proposal objective | Where it is in PetVax |
|---|---|
| Register pets and store detailed information | Pet profiles: species, breed, sex, colour, birth date, weight, microchip, notes |
| Track medical history and vaccination records | Vaccination card with overdue / due soon / up to date status; medical records (check-ups, illness, surgery, lab tests, medication...) |
| Schedule and manage appointments | Owners book with a registered vet (request, confirm / decline, cancel, complete) or log a visit with any other clinic |
| Improve communication between owners and service providers | Vet accounts, an in-app message thread on every appointment, and notifications for each update |
| Receive notifications and reminders | In-app notification bell with live unread count (AJAX), generated for due / overdue vaccines and upcoming appointments; email reminder command |
| Access pet care guidelines / educational resources | Care guides for dogs and cats (vaccination, feeding, parasites, grooming, exercise, when to see a vet, first aid, ID and neutering) |
| Feeding schedules (problem statement) | Feeding schedule per pet |
| Secure, accessible database | Hashed passwords, CSRF protection, role-based access, per-user data isolation, SQLite with foreign keys |
| Easy retrieval and updating of pet data | Edit and delete for every record; printable vaccination passport |

### Two kinds of account
- **Pet owner**: manages their own pets, books appointments, sees reminders.
- **Veterinarian or clinic**: receives and answers appointment requests, sees a patient only after confirming an appointment for that pet, and can add vaccinations and medical records to that patient's card.
  Records a vet adds are marked and locked for the owner, so they stay trustworthy.

Sign-up needs a **Gmail address** (@gmail.com only); a **phone number is optional**.

## What you need to install first
| Tool | Version | Needed for | Check with |
|------|---------|-----------|------------|
| Python | 3.10 or newer (https://www.python.org/downloads/) | running the site | `python --version` |
| Git | any recent (https://git-scm.com/downloads) | cloning the repo | `git --version` |
| Node.js | 18 or newer (https://nodejs.org) | **only if you change the styling** | `node --version` |

On Windows, tick **"Add python.exe to PATH"** in the Python installer.
The compiled stylesheet (`static/css/app.css`) and the font are committed to the repo, so **you do not need Node
just to run the site**, and the site works fully offline: no CDN is used.

## Setup (step by step)
1. **Clone the repo**
   ```
   git clone https://github.com/Skia-0/pet-vaccination-tracker.git
   cd pet-vaccination-tracker
   ```
2. **Create and activate a virtual environment**
   - Windows (PowerShell): `python -m venv venv` then `venv\Scripts\Activate.ps1`
     (if blocked: `Set-ExecutionPolicy -Scope Process Bypass` first)
   - Windows (cmd): `venv\Scripts\activate.bat`
   - macOS / Linux: `python3 -m venv venv` then `source venv/bin/activate`
3. **Install the Python dependency** (Flask)
   ```
   pip install -r requirements.txt
   ```
4. **Run the app**
   ```
   python app.py
   ```
   Open http://127.0.0.1:5000 and create an account. Register one **owner** account and one **veterinarian**
   account (use two different browsers, or one normal and one private window) to try the full appointment flow.
   The database `petvax.db` is created automatically. A database from an earlier version is upgraded
   automatically and keeps its data.

### Working on the styling (optional, needs Node.js)
Tailwind CSS is installed locally through npm. From the project folder:
```
npm install            # downloads Tailwind CSS 4 and the font package into node_modules/
npm run build:css      # rebuilds static/css/app.css from static/src/input.css and the templates
npm run watch:css      # rebuilds automatically while you edit
```
Design tokens (colours, font) and the reusable component classes live in `static/src/input.css`.

### Developing
`python app.py` runs without debug mode. For auto-reload while coding use `flask --app app run --debug`.
Never run debug mode on a public link.

## Updating to the latest version
```
git pull
pip install -r requirements.txt
python app.py
```

## Configuration (optional environment variables)
| Variable | Purpose |
|----------|---------|
| `SECRET_KEY` | Session signing key. **Set a long random value in production.** |
| `DATABASE` | Path to the SQLite file (default `petvax.db` in the project folder) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` | Needed only to send real reminder emails |

## Reminders
In-app notifications appear automatically. To also send email:
```
flask --app app send-reminders
```
Without `SMTP_HOST` it prints who would be emailed (safe for testing). Run it once a day with cron (Linux/macOS),
Task Scheduler (Windows) or PythonAnywhere's Tasks tab.

## Tests
```
python test_app.py
```
Functional tests cover registration rules, roles and access control, pets, vaccinations and status logic,
medical records, feeding, the full appointment lifecycle, messaging (form and AJAX), notifications,
care guides, the passport, security headers, the reminder command and upgrading an old database. It ends with `ALL OK`.

## System design

**Architecture**: client-server. The browser talks to a Flask application (blueprints per module) that reads and
writes one SQLite database. Small JavaScript `fetch()` calls (AJAX) update the notification count, mark
notifications read and send / receive messages without reloading the page.

```
app.py                 entry point
petvax/
  __init__.py          application factory, CSRF, security headers, error pages
  db.py                schema, foreign keys, automatic upgrade of older databases
  auth.py              registration (owner / vet, Gmail-only, optional phone), login, logout
  pets.py              dashboards, pets, vaccinations, medical records, feeding, passport
  appointments.py      booking, vet confirm / decline / complete, cancel, messages
  notifications.py     notifications and reminders, JSON endpoints
  guides.py            care guides
  cli.py               email reminder command
  utils.py             dates, validation, status logic, access rules
templates/             Jinja2 pages styled with Tailwind utility classes
static/src/input.css   Tailwind source (theme and components)
static/css/app.css     compiled stylesheet (committed)
static/js/app.js       AJAX helpers
static/fonts/          self-hosted Bricolage Grotesque (SIL Open Font License)
test_app.py            automated tests
```

**Database tables**
| Table | Purpose |
|---|---|
| `users` | owners and vets (`role`, `clinic`, optional `phone`) |
| `pets` | one row per pet, belongs to an owner |
| `vaccinations` | each dose given; `recorded_by` shows who entered it |
| `medical_records` | check-ups, illnesses, treatments, surgeries and so on |
| `feeding_schedules` | meal times per pet |
| `appointments` | pet, vet (or other provider), time, reason, status |
| `messages` | owner-vet conversation per appointment |
| `notifications` | in-app notifications, de-duplicated per user |

**Access rules**: owners see only their own pets. A vet sees a pet only while they have a confirmed or completed
appointment for it. Owners cannot edit records a vet created, and vets can edit only their own entries.

## Limitations
- Vet accounts are self-registered; PetVax does not verify veterinary credentials.
- Gmail-only sign-up checks the address format, not ownership (there is no confirmation email).
- Phone numbers are stored and shown to vets and on the passport, but no SMS is sent.
- The booster intervals pre-filled on the form are generic. Follow your vet's schedule.
- The passport is an owner-kept record, not a veterinary certificate.
- Care guides are general information, not veterinary advice.
