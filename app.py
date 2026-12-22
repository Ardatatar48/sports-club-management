"""Entry point. `flask run` and `python app.py` both start the site from here."""
from sportsclub import create_app

app = create_app()

if __name__ == "__main__":
    app.run()
