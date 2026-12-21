# PetVax - Pet Vaccination Tracker

A web app for pet owners to record their pets' vaccinations and see at a glance what is
overdue or coming due. Built with Flask, SQLite and Tailwind CSS.

## Features
- Register / log in (passwords hashed, CSRF protection, each user sees only their own pets)
- Add, edit and delete pets (species, breed, sex, birth date, microchip, notes)
- Record vaccinations (vaccine, date given, next due, vet, batch, notes) with full history
- Status per vaccine: **Overdue**, **Due soon** (within 30 days) or **Up to date**; a newer dose replaces the older one
- Dashboard "Needs attention" list across all pets
- Next-due date pre-filled from a typical annual interval (always overwrite with your vet's schedule)
- Email reminder command for overdue and due-soon vaccines

## What you need to install first
| Tool | Version | Check with |
|------|---------|-----------|
| Python | 3.10 or newer (https://www.python.org/downloads/) | `python --version` |
| Git | any recent (https://git-scm.com/downloads) | `git --version` |
| A browser and internet | Tailwind loads from a CDN, so pages need internet | |

Everything else (Flask) is installed in step 3. No database server is needed: SQLite is built into Python.

## Setup (step by step)
1. **Clone the repo**
   ```
   git clone https://github.com/<your-username>/<repo-name>.git
   cd <repo-name>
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
   Open http://127.0.0.1:5000, click *Create an account*, add a pet, then record a vaccination.
   The database file `petvax.db` is created automatically on first run.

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

## Tests
```
python test_app.py
```
Runs an end-to-end check of login, CSRF, pets, vaccinations, status logic, validation and per-user isolation.

## Project layout
```
app.py            Flask app: routes, database, status logic, reminder command
templates/        Jinja2 pages (Tailwind via CDN)
test_app.py       Automated tests
requirements.txt  Python dependencies
```

## Notes
- The pre-filled booster intervals are generic. Follow your veterinarian's schedule.
- Not yet included: vet/clinic accounts, appointments, file uploads of certificates.
