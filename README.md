# Sports Club Management System

A web application for a sports club. The administrator keeps members, trainers, training sessions and memberships in one place. Members and trainers can log in to see their own pages. Built with Python, Flask and SQLite.

Team: Çağın Zengi, Azra Cebe, Arda Tatar, Gülce Kurtoğlu, Bilgesu Erman

## Set up on your computer

You need Python 3.10 or newer. Run these in PowerShell, inside the project folder:

```powershell
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python -m flask run
```

Then open http://127.0.0.1:5000 and log in. The first time, the site creates its database with made-up records and these logins:

| Username | Password | Role |
|---|---|---|
| `admin` | `admin` | Admin |
| `deniz` | `admin` | Member |
| `burak` | `admin` | Basketball trainer |
| `naz` | `admin` | Swimming trainer |
| `can` | `admin` | Fitness trainer |

If your database already has records, or a password does not work, set these logins again. The records are kept:

```powershell
venv\Scripts\python -m flask demo-logins
```

These passwords are public. Use them only on your own computer, never on a published site.

To start with an empty club instead, run `venv\Scripts\python -m flask create-admin` before the first start. It asks for your own username and password.

The database is `instance/sportsclub.sqlite`. Copy that file to make a backup. It is not sent to GitHub.

## Who can see what

Everyone uses the same login page and lands on their own first page.

| Role | Can open |
|---|---|
| Admin | Everything |
| Trainer | Their own sessions, private trainings and the requests sent to them |
| Member | Their own details, membership, private trainings and requests, and the club's upcoming sessions |

Trainers and members cannot change other records, only their own password. Their logins, private trainings and the AI features were added on top of the implementation plan, which only has the admin.

## AI with Qwen 2.5

The tips for trainers and the hint about the right trainer come from the Qwen 2.5 model, which runs on your own computer in [Ollama](https://ollama.com). Install Ollama, then download the model once (about 2 GB):

```powershell
ollama pull qwen2.5:3b
```

Ollama must be running when a trainer asks for a tip. Without it the rest of the site works: the tip button says that the AI is not available, and requests are sent without a hint. To use another address or model, set `OLLAMA_URL` or `QWEN_MODEL` before starting the site.

Ollama does not run on PythonAnywhere, so the published site has no tips and no hints.

**What is sent to the model.** Only the training is described: its title, the sport and the length, and the club's list of lessons. Member names and contact details are not sent.

## User guide

**Private trainings.** A trainer chooses Give private training, picks a member and a time. A member chooses Request training and picks a trainer; the trainer then accepts it, declines it or forwards it to another trainer. An accepted request becomes a private training. Only that member, that trainer and the admin see it. A trainer can cancel their own private trainings.

**The right trainer.** When a member asks a trainer for something they do not teach, the site says which trainer does, or that no trainer at the club teaches it. The member can still send the request. The trainer sees the same hint. When a trainer forwards a request, the member gets a notice on their first page that says who was recommended. Qwen 2.5 decides which lesson the title belongs to, and it can be wrong, so it never blocks a request.

**Advice.** After accepting a request or giving a training, the trainer can write advice for the member, such as a movement to look at or what to wear. The member reads it in their schedule. Get a tip from AI writes a draft with Qwen 2.5; the trainer checks it and saves it.

**Logins.** Only the admin creates them. For a member, open their page and choose Create login. For a trainer, choose Create login in the Trainers list. Use the same place to change the username, set a new password or remove the login.

**Plans.** Start here, because a membership needs a plan. Open Memberships and choose Create plan. Monthly lasts 30 days, 3-Month 90 days and Yearly 365 days.

**Members.** Open Members and choose Register member. Click a name to see, update or delete that member. Deleting a member also deletes their membership, login and private trainings.

**Memberships.** On a member's page, choose Give membership. Later, choose Renew membership on the same page.
- An active membership continues from its current end date.
- An expired membership continues from today.
- The status is Active up to and including the end date, and Expired after it.

**Trainers.** Open Trainers to add a trainer or update their details.

**Schedule.** Open Schedule and choose Create session, then assign a trainer. A trainer cannot have two sessions at the same time. A cancelled session stays in the schedule with the status Cancelled.

**Dashboard.** Shows the totals, the newest members and trainers, the next sessions, memberships that end in 14 days, and two reports: memberships by plan and sessions by trainer.

## Settings

All optional, set as environment variables before starting the site:

| Variable | What it does | Default |
|---|---|---|
| `OLLAMA_URL` | address of Ollama | `http://127.0.0.1:11434` |
| `QWEN_MODEL` | model used for tips and hints | `qwen2.5:3b` |
| `SECRET_KEY` | signs the login cookie | a random key saved in `instance/secret_key` |
| `SPORTSCLUB_HTTPS` | set to `1` to send the login cookie only over HTTPS | off |

## Security

- Passwords are stored as hashes and must have at least 8 characters. Only the demo logins are shorter.
- Every page except the login page needs a login, and the role is checked on each request.
- Forms are checked on the server, not only in the browser.
- The `instance/` folder holds the database and the secret key. Keep it private.
- The login cookie is `SameSite=Lax`, so other sites cannot submit forms with it. There is no limit on wrong login attempts.

## Database

`sportsclub/schema.sql` creates eight tables:

| Table | Contents |
|---|---|
| `users` | the single admin account |
| `accounts` | logins of members and trainers |
| `members`, `trainers` | personal and contact details |
| `training_sessions` | club sessions and private trainings, with the trainer's advice |
| `training_requests` | requests from members, their status and forwarding |
| `membership_plans` | plan name, length and price |
| `memberships` | each member's plan, start date and end date |

When the site starts with an older database, missing tables and columns are added and the records are kept.

## Tests

The automatic tests cover the 14 test cases in the implementation plan and the access rules of each role. They use a temporary database:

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

   Choose a strong password. Do not run `seed-demo` or `demo-logins` here, because everyone can read those passwords on GitHub.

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
  schema.sql              the eight tables
  db.py                   database connection and setup commands
  validation.py           server-side form checks
  auth/                   login, logout, access check on every page
  accounts/               logins of members and trainers
  portal/                 the pages members and trainers see
  dashboard/              totals, lists, reports
  members/  trainers/  schedule/  memberships/
  templates/base.html     shared layout
  static/                 style.css and forms.js
postman/                  Postman collection
tests/                    automatic tests
```

Each module folder has its own `routes.py` and `templates/`.
