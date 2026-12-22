# Sports Club Management System

A web application for the administrator of a sports club. It keeps members, trainers, training sessions and memberships in one place. Built with Python, Flask and SQLite.

Team: Çağın Zengi, Azra Cebe, Arda Tatar, Gülce Kurtoğlu, Bilgesu Erman

## Set up on your computer

You need Python 3.10 or newer. Run these in PowerShell, inside the project folder:

```powershell
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python -m flask create-admin
venv\Scripts\python -m flask run
```

`create-admin` creates the database and asks for a username and password. Run it again to change them. Then open http://127.0.0.1:5000 and log in.

For a demo, add made-up records to an empty database:

```powershell
venv\Scripts\python -m flask seed-demo
```

The database is `instance/sportsclub.sqlite`. Copy that file to make a backup. It is not sent to GitHub.

## User guide

**Plans.** Start here, because a membership needs a plan. Open Memberships and choose Create plan. Monthly lasts 30 days, 3-Month 90 days and Yearly 365 days.

**Members.** Open Members and choose Register member. Click a name to see, update or delete that member. Deleting a member also deletes their membership.

**Memberships.** On a member's page, choose Give membership. Later, choose Renew membership on the same page.
- An active membership continues from its current end date.
- An expired membership continues from today.
- The status is Active up to and including the end date, and Expired after it.

**Trainers.** Open Trainers to add a trainer or update their details.

**Schedule.** Open Schedule and choose Create session, then assign a trainer. A trainer cannot have two sessions at the same time. A cancelled session stays in the schedule with the status Cancelled.

**Dashboard.** Shows the totals, the newest members and trainers, the next sessions, memberships that end in 14 days, and two reports: memberships by plan and sessions by trainer.

## Tests

The automatic tests cover the 14 test cases in the implementation plan and use a temporary database:

```powershell
venv\Scripts\python -m unittest discover tests
```

For Postman, import `postman/sports_club.postman_collection.json`, fill in `adminUsername` and `adminPassword` in the collection variables, start the site, and run the whole collection. Use a test database, because it adds records.

## Publish on PythonAnywhere

1. In a Bash console, clone the repository into your home folder, then run:

   ```bash
   cd ~/sports-club-management
   python3 -m venv venv
   venv/bin/python -m pip install -r requirements.txt
   venv/bin/python -m flask create-admin
   ```

2. On the Web tab, add a new web app with manual configuration and the same Python version as the virtual environment.
3. Set the virtualenv path to `/home/YOUR_USERNAME/sports-club-management/venv`.
4. Replace the contents of the WSGI file with `wsgi_pythonanywhere.py` and write your username in it.
5. Reload the web app and open its address.

## Project structure

```
app.py                    starts the site
wsgi_pythonanywhere.py    settings for PythonAnywhere
sportsclub/
  __init__.py             creates the app and registers the Blueprints
  schema.sql              the six tables
  db.py                   database connection and setup commands
  validation.py           server-side form checks
  auth/                   login, logout, login check on every page
  dashboard/              totals, lists, reports
  members/  trainers/  schedule/  memberships/
  templates/base.html     shared layout
  static/                 style.css and forms.js
postman/                  Postman collection
tests/                    automatic tests
```

Each module folder has its own `routes.py` and `templates/`.
