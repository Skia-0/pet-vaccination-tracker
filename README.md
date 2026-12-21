# PetVax - Pet Vaccination Tracker

A web app for pet owners to record their pets' vaccinations, see what is overdue or coming due,
and print a vaccination passport to hand to a vet. Built with Flask, SQLite and plain CSS.
The look is modelled on the paper vaccination booklet a vet stamps: every shot gets a stamp.

## Features
- Sign up with a **Gmail address** (only @gmail.com is accepted) and an **optional phone number**
  (Ghana 024 123 4567 or international +233 24 123 4567; stored as +233...)
- Password fields have a **Show / Hide** button
- Add, edit and delete pets (species, breed, sex, birth date, microchip, notes)
- Record vaccinations (vaccine, date given, next due, vet, batch, notes) with full history
- Status per vaccine: **Overdue**, **Due soon** (within 30 days) or **Up to date**; a newer dose replaces the older one
- Dashboard that leads with what needs attention
- **Vaccination passport** per pet: a printable page (print or save as PDF) with the owner's contact details and every record, with space for the vet's signature and stamp
- Next-due date pre-filled from a typical annual interval (always overwrite with your vet's schedule)
- Email reminder command for overdue and due-soon vaccines
- Passwords hashed, CSRF protection, each user sees only their own pets

## What you need to install first
| Tool | Version | Check with |
|------|---------|-----------|
| Python | 3.10 or newer (https://www.python.org/downloads/) | `python --version` |
| Git | any recent (https://git-scm.com/downloads) | `git --version` |

On Windows, tick **"Add python.exe to PATH"** in the Python installer. Everything else (Flask) is
installed in step 3. No database server is needed: SQLite is built into Python.
Internet is only needed to load the typeface (Bricolage Grotesque from Google Fonts); without it the
site still works with a plain system font.

## Setup (step by step)
1. **Clone the repo**
   ```
   git clone https://github.com/Skia-0/pet-vaccination-tracker.git
   cd pet-vaccination-tracker
   ```
2. **Create and activate a virtual environment**
   - Windows (PowerShell): `python -m venv venv` then `venv\Scripts\Activate.ps1`
     (if blocked, run `Set-ExecutionPolicy -Scope Process Bypass` first)
   - Windows (cmd): `venv\Scripts\activate.bat`
   - macOS / Linux: `python3 -m venv venv` then `source venv/bin/activate`
3. **Install dependencies**
   ```
   pip install -r requirements.txt
   ```
4. **Run the app**
   ```
   python app.py
   ```
   Open http://127.0.0.1:5000, create an account, add a pet, then record a vaccination.
   The database file `petvax.db` is created automatically on first run. If you already have a
   `petvax.db` from an earlier version, it is upgraded automatically (the phone column is added)
   and your data is kept.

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
```
flask --app app send-reminders
```
Without `SMTP_HOST` it only prints who would be emailed (safe for testing). To automate, run it
once a day with cron (Linux/macOS), Task Scheduler (Windows) or PythonAnywhere's Tasks tab.
Phone numbers are stored but not used for SMS yet.

## Tests
```
python test_app.py
```
Checks login, CSRF, Gmail-only signup, phone validation, upgrading an old database, pets,
vaccinations, status logic, the passport and per-user isolation. It should end with `ALL OK`.

## Project layout
```
app.py            Flask app: routes, database, status logic, reminder command
templates/        Jinja2 pages
static/style.css  All styling
test_app.py       Automated tests
requirements.txt  Python dependencies
```

## Notes
- The pre-filled booster intervals are generic. Follow your veterinarian's schedule.
- Gmail-only signup restricts the format of the address; it does not verify that the person owns it.
- Not yet included: vet/clinic accounts, appointments, SMS reminders, certificate uploads.
