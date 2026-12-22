"""PetVax entry point.

    python app.py                       run the site at http://127.0.0.1:5000
    flask --app app run --debug         same, with auto-reload while developing
    flask --app app send-reminders      email due vaccines and upcoming appointments
"""
import os

from petvax import create_app

app = create_app()

if __name__ == "__main__":
    # Debug mode is OFF unless you ask for it: never expose it to the internet.
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
