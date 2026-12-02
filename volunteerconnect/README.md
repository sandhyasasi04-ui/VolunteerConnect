# VolunteerConnect - Live Shift Planner

Django real-time web application for **Cybernaut SRS 10** (Mini Project 3).
Community organisations schedule volunteers across events; this portal prevents overlapping
assignments and outdated headcounts, and shows live vacancies on an animated coordination dashboard.

| Item | Choice |
|---|---|
| Framework | Django 5.1/5.2 (server-side authorization, ORM transactions, built-in auth + CSRF) |
| Live updates | Short polling of `/api/state/` every 3 s (works on Render free tier, no extra services) |
| Database | SQLite locally, PostgreSQL on Render (via `DATABASE_URL`) |
| Roles | Volunteer, Organizer, Zone lead, Administrator |

---------------------------------------------------------------------

## 1. Requirements (install once)

* **Python 3.10 or newer** (3.12 recommended) - check with `python --version`
* **VS Code** with the *Python* extension
* **Git** and a **GitHub** account
* A **Render** account (free) for deployment

## 2. Run in VS Code (step by step)

1. Unzip `volunteerconnect.zip`, then in VS Code use **File > Open Folder** and select the `volunteerconnect` folder.
2. Open the terminal: **Terminal > New Terminal** (PowerShell on Windows).
3. Create and activate a virtual environment.

   **Windows (PowerShell)**
   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
   If PowerShell blocks the script, run `Set-ExecutionPolicy -Scope Process Bypass` and activate again.

   **macOS / Linux**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
4. In VS Code press `Ctrl+Shift+P` > **Python: Select Interpreter** > choose the `.venv` one.
5. Install the dependencies:
   ```bash
   pip install -r requirements.txt
   ```
6. Create your settings file:
   ```bash
   copy .env.example .env        # Windows
   cp .env.example .env          # macOS / Linux
   ```
   Open `.env` and replace `SECRET_KEY` with any long random text.
7. Create the database tables (**the `makemigrations` step is required the first time** so the migration files exist in your repo):
   ```bash
   python manage.py makemigrations planner
   python manage.py migrate
   ```
8. Load the synthetic demo data (zones, users, shifts, a few sign-ups):
   ```bash
   python manage.py seed_data
   ```
9. Start the server:
   ```bash
   python manage.py runserver
   ```
10. Open **http://127.0.0.1:8000** and log in.

You can also press **F5** in VS Code and choose *VolunteerConnect: runserver* (config is in `.vscode/launch.json`).

### Demo logins (synthetic data, password = `Demo@12345` unless you changed `DEMO_PASSWORD`)

| Username | Role |
|---|---|
| `admin` | Administrator (approves roles, sees everything) |
| `organizer1` | Organizer (publishes shifts, changes capacity, cancels) |
| `lead_reg` | Zone lead for *Registration* (attendance for own zone) |
| `pending_org` | Organizer **request not yet approved** (behaves as a volunteer) |
| `vol1` ... `vol8` | Volunteers |

Change these passwords before showing the app to anyone outside your college.

## 3. Run the automated tests

```bash
python manage.py test -v 2
```
28 tests run on SQLite (covers last-seat signup, unapproved roles, duplicate assignment, withdrawal,
mid-session capacity change, CSRF, permissions, filters, live API). Test 29 (a true simultaneous
thread race) runs only on PostgreSQL because it needs row locks; it is skipped on SQLite.
To run it too, set `DATABASE_URL` to a local PostgreSQL database and run the tests again.

## 4. Demo scripts for the mentor checkpoints

**CP-4 Live demo (two browsers, 3 timestamped updates)**
1. Browser A: normal window, log in as `vol1`. Browser B: private window, log in as `organizer1`. Put them side by side.
2. In B, click **Set seats** on a shift (e.g. 3 to 5). In A, the ring, seat count and ticker change within 3 s. *(update 1)*
3. In A, sign up for an open shift. B's roster/vacancy count changes and the live activity list shows it. *(update 2)*
4. In B, publish a new shift (menu > Publish shift). It appears on A's dashboard. *(update 3)*
5. Show the **Audit trail** page: each action has actor, time, old state, new state and result.
6. Stale state: stop the server (Ctrl+C). After about 6 s the live badge turns red: *"Disconnected - showing data from HH:MM:SS"*. Restart it and it recovers by itself.

**CP-5 Hidden challenge (mentor lowers capacity, then assigns a clashing shift)**
1. Fill a shift with volunteers, then as `organizer1` lower its capacity below the confirmed count.
2. The newest sign-ups move to the **waitlist** (not deleted). Audit trail shows `capacity_change` and `demote` rows.
3. Try to sign the same volunteer up for an overlapping shift: it is rejected with *"Overlaps with ..."* and the rejection is logged.
4. Raise the capacity again: waitlisted volunteers are promoted automatically, skipping anyone who now clashes.
5. Re-run `python manage.py test`.

## 5. Push to GitHub

```bash
git init
git add .
git commit -m "VolunteerConnect live shift planner"
git branch -M main
```
Create an empty repository on github.com (no README), then:
```bash
git remote add origin https://github.com/<your-username>/volunteerconnect.git
git push -u origin main
```
`.env` and `db.sqlite3` are ignored by `.gitignore`, so no secrets are committed. Make sure the
`planner/migrations/0001_initial.py` file **is** committed (it is created in step 7 above).

## 6. Deploy on Render (recommended)

1. Sign in at render.com with GitHub.
2. **New > Blueprint**, pick your repository. Render reads `render.yaml` and creates the web service and a free PostgreSQL database.
3. Click **Apply**. The build runs `build.sh` (install, collectstatic, migrate, seed demo data).
4. When the deploy is live, open the `https://volunteerconnect-xxxx.onrender.com` URL and log in with the demo users.

Manual alternative: **New > Web Service**, build command `bash build.sh`, start command
`gunicorn config.wsgi:application --workers 2`, and environment variables `DEBUG=False`,
`SECRET_KEY=<random>`, `DATABASE_URL=<Render Postgres internal URL>`, `SEED_DEMO=true`.

Notes: the free web service sleeps after inactivity (first load takes ~30 s), and the free PostgreSQL
database expires after about 30 days - re-create it before your final viva if needed.

**About Vercel:** Vercel is built for serverless sites. Django can run there, but it needs an external
database (e.g. Neon PostgreSQL) and extra serverless configuration, and long-running work is awkward.
Render is the simpler and more reliable choice for this project.

## 7. Requirement coverage (SRS 10)

| SRS item | Where it is implemented |
|---|---|
| FR-01 role entry screen + validated CRUD | `register`, `login`, `shift_create`, `shift_edit`, `forms.py` |
| FR-02 normalized DB, IDs, timestamps | `models.py` (Zone, Event, Volunteer, Shift, Signup, Attendance, Announcement, AuditLog) |
| FR-03 two users on shared records, authorized changes only | `permissions.py`, `role_required`, `services.py` |
| FR-04 live updates + last successful update | `api_state` + `static/planner/js/dashboard.js` (polling) |
| FR-05 conflict / retry / idempotency | `services.py` locks + unique constraint + `already` response |
| FR-06 server-side filters, empty/denied/disconnected states | `shifts_list`, `audit_log`, `403.html`, dashboard stale banner |
| FR-07 audit history | `AuditLog` + `/audit/` page (append-only in admin) |
| FR-08 tests, seed data, instructions | `tests.py`, `seed_data` command, this README |
| Security (section 6) | server-side roles, CSRF, hashed passwords, secure cookies in production, no committed secrets (`.env.example`) |

### Permission matrix

| Action | Volunteer | Zone lead | Organizer | Admin |
|---|---|---|---|---|
| View dashboard / shifts | yes | yes | yes | yes |
| Sign up / withdraw (self) | yes | yes | yes | yes |
| See shift roster | no | yes | yes | yes |
| Mark attendance | no | own zone | all | all |
| Post announcement | no | yes | yes | yes |
| Publish / edit / cancel shift, change capacity | no | no | yes | yes |
| Approve roles | no | no | no | yes |
| See full audit trail | own only | all | all | all |

### Three verifiable acceptance criteria
1. A volunteer can never hold two confirmed shifts that overlap in time (tests 04, 05, 07, 28).
2. Confirmed volunteers on a shift never exceed its capacity, including a simultaneous last-seat race and a mid-session capacity cut (tests 02, 08, 09, 29).
3. Every accepted, rejected or duplicate action is recorded with actor, time, old/new state and result, and unauthorized actions are refused on the server (tests 13, 16-23).

## 8. Likely viva questions

* **Why Django?** Built-in auth, ORM transactions and `select_for_update`, CSRF protection, migrations and admin let me enforce rules on the server instead of trusting the browser.
* **What happens on a simultaneous update?** Inside `transaction.atomic()` I lock the volunteer row and then the shift row. The second request waits, then sees the seat is gone and is waitlisted. A unique constraint is the last safety net.
* **Who can change a record?** Only approved roles (see matrix). The check runs in `role_required` on every request, so hiding buttons is only cosmetic.
* **What if the client disconnects?** The dashboard keeps showing the last data, turns the badge red with the last-update time, and retries every 3 s.
* **Why polling and not WebSockets?** Simple, reliable, works on Render free tier; 3 s freshness meets the "two-browser" requirement. WebSockets (Django Channels) would be the next step.
* **Mentor changes a requirement?** Rules live in `planner/services.py`; each has a test in `planner/tests.py`.

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `No module named django` | Activate the virtual environment, then `pip install -r requirements.txt` |
| `no such table` | Run `python manage.py makemigrations planner` then `python manage.py migrate` |
| Page has no styling on Render | Check build logs for `collectstatic`; make sure `whitenoise` is in `requirements.txt` |
| `DisallowedHost` | Add your domain to `ALLOWED_HOSTS` (Render's is added automatically) |
| `SECRET_KEY must be set` | Set `SECRET_KEY` in `.env` (local) or Render environment |
| Port busy | `python manage.py runserver 8001` |

## 10. Project layout

```
config/        settings, urls, wsgi/asgi
planner/       models, services (business rules), views, forms, permissions, tests
planner/templates/planner/   pages     planner/static/planner/   css + js
planner/management/commands/seed_data.py   synthetic demo data
render.yaml  build.sh  requirements.txt  .env.example  docs/REPORT_TEMPLATE.md
```

## 11. Originality and AI disclosure

The SRS requires you to disclose AI assistance and to be able to explain and modify your own solution.
This code was generated with AI help: say so in the report's originality declaration, read every file,
and practise changing a rule and its test before the viva.
