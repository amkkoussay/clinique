# Clinique Enhanced

![Clinic overview](docs/clinique-ai-overview.png)

Clinique Enhanced is a clinic web app. It helps a clinic manage patients, doctors, visits, medical notes, bills, and email messages.

The app has two chat helpers. The patient helper works with visits and clinic services. The doctor helper works with schedules and patient data that the doctor is allowed to see.

> This app is for local tests and demo work. It is not a doctor and it must not make a medical choice.

## What the app can do

| Area | What it does |
| --- | --- |
| Patients | Save patient details, visits, files, and vital signs. |
| Visits | Book, change, cancel, and view visits. |
| Medical data | Save notes, lab tests, medicines, and prescriptions. |
| Bills | Create bills, record payments, and view reports. |
| Patient chat | Show visits, free times, doctors, and services. It can book, cancel, or change a visit. |
| Doctor chat | Show the doctor schedule, patients, symptoms, history, vital signs, prescriptions, and lab results. It can save a note when the doctor asks. |
| Email jobs | Send booking messages and 24 hour reminders with n8n. |

## Images in `docs`

The project has three main images. They are kept in the `docs` folder.

### Full app view

This image shows the main parts of the app. It shows the users, web pages, AI chat, Flask server, data store, n8n email jobs, chat actions, tables, API examples, and safety notes.

![Full app view](docs/clinique-ai-overview.png)

### Patient and doctor chat

This image shows the two chat helpers. The patient helper can work with the patient's own visits and clinic services. The doctor helper can work with the doctor's schedule and allowed patient data.

![Patient and doctor chat](docs/ai-characters.svg)

### Email jobs

This image shows two simple email jobs. One job sends a message when a visit is made or canceled. The other job checks each hour for visits that are close to 24 hours away.

![Email jobs](docs/n8n-workflows.svg)

## Live screenshots

These images were taken from the app while it was running on a local computer.

### Home page

The home page shows the main message, the main actions, and the clinic features.

![Home page](docs/screenshots/home.webp)

### Sign in page

The sign in page lets a user enter an email and a password.

![Sign in page](docs/screenshots/login.webp)

### Main dashboard

The dashboard shows patient count, today's visits, monthly income, the weekly chart, recent patients, and quick actions.

![Main dashboard](docs/screenshots/dashboard.webp)

### Patient list

The patient page shows patient IDs, names, age, contact data, and last visit dates.

![Patient list](docs/screenshots/patients.webp)

### Visit list

The visit page shows the date, time, patient, doctor, visit type, and visit status.

![Visit list](docs/screenshots/appointments.webp)

### AI assistant

The AI page has a chat box. A patient can ask for help with visits, free times, and clinic services.

![AI assistant](docs/screenshots/ai-assistant.webp)

## Simple app flow

A user opens the web page and signs in. The user then sees pages that match the user's role. The chat helper also checks the role before it reads or changes clinic data.

```text
User
  |
  v
Web page
  |
  v
Flask server
  |
  +--> AI chat helper
  |
  +--> Clinic data
  |
  +--> Email jobs
```

The chat helper does not read the data store by itself. The server checks each action first.

## Safe visit booking

Before a visit is saved, the app checks that the time is still free. It also uses a unique visit key. This helps stop two users from taking the same time.

## Email jobs with n8n

The two ready files are:

```text
n8n/01_appointment_events.json
n8n/02_24h_reminders.json
```

The app owns the clinic data. n8n only runs the email jobs.

Use these values in the n8n setup when needed:

```env
CLINIC_BASE_URL=http://127.0.0.1:5000
N8N_API_KEY=the-same-secret-used-by-Flask
MAIL_DEFAULT_SENDER=noreply@example.com
```

You also need one SMTP email login in n8n. If n8n runs in Docker and the app runs on the host, use an address that the Docker service can reach, such as `http://host.docker.internal:5000`.

## Local setup

You need Python 3.10 or newer.

Create a local Python space:

```bash
python -m venv venv
```

On Linux or macOS, turn it on with:

```bash
source venv/bin/activate
```

On Windows, turn it on with:

```bat
venv\Scripts\activate
```

Install the packages:

```bash
pip install -r requirements.txt
```

Make a local environment file:

```bash
cp .env.example .env
```

Open `.env` and add the values you need. Keep this file private. The `.env` file must not be shared.

Start the app:

```bash
python run.py
```

Open this address in a browser:

```text
http://127.0.0.1:5000
```

## Safe environment template

The shared template has empty values only. It is safe to share as `.env.example`:

```env
QWEN_API_KEY=
DATABASE_URL=
SECRET_KEY=
MAIL_USERNAME=
MAIL_PASSWORD=
N8N_API_KEY=
```

Do not put real keys or passwords in this file.

## Demo data

The project has a made up demo data set for local tests. It has 6 doctors, 8 patient login accounts, 40 patients, 38 visits, medical notes, vital signs, lab tests, prescriptions, bills, payments, and messages. All names, emails, phone numbers, and medical data are fake.

To make the demo data again, run:

```bash
python seed_demo_full.py
```

All demo accounts use this password:

```text
Demo123!
```

Example accounts:

| Role | Email |
| --- | --- |
| Patient | `patient01@example.com` |
| Doctor | `dr.amina.benali@clinique-demo.example` |
| Admin | `admin@clinique-demo.example` |

Use these accounts for local tests only.

> **WARNING: seeded accounts are demo-only.** Change or remove them before
> any real deployment, and never use them with real patient data. The demo
> password can be overridden with the `CLINIQUE_DEMO_PASSWORD` environment
> variable; `seed.py` likewise reads `CLINIQUE_SEED_ADMIN_PASSWORD` and
> `CLINIQUE_SEED_DOCTOR_PASSWORD` (its defaults are DEMO-ONLY and are
> labelled as such when printed).

## Project folders

```text
clinique/
├── routes/                 Page and data actions
├── ml/                     Local synthetic-data demo model + artefact
├── templates/              Web page files
├── static/                 Style and browser files
├── n8n/                    Email job files
├── docs/                   Main images and live screenshots
├── models.py               Data shapes
├── config.py               App settings
├── .env.example            Safe empty settings file
└── README.md               This guide
```

## Files that must stay private

Do not share or upload these files or folders:

```text
.env
clinic.db
venv/
__pycache__/
*.pyc
```

The `.gitignore` file already ignores these common private files. The local demo data file is for local tests only.

## Known limitations

- **Password reset by email needs outgoing mail configured**
  (`MAIL_USERNAME` / `MAIL_PASSWORD`, optional `MAIL_DEFAULT_SENDER`).
  With mail configured, the "Forgot password" page emails a signed,
  expiring (default 1 hour, `PASSWORD_RESET_TOKEN_MAX_AGE`), single-use
  reset link; the response is identical for known and unknown emails,
  so accounts cannot be enumerated. Without mail configured, the page
  says reset by email is unavailable instead of pretending a link was
  sent, and an administrator resets passwords manually. There is no
  rate limiting on reset requests (same as login), and resetting a
  password does not revoke other already-logged-in sessions.
- Run the app with `python run.py` (or `python app.py`). The Flask debugger stays off unless you set `FLASK_DEBUG=1` on purpose.

## License and safety

Keep patient data, passwords, and keys private. Use fake data for tests. Do not use this app as an automatic diagnosis system.


## Local ML model: appointment no-show risk (synthetic-data demo)

Besides the chat helpers (which call an external model when configured,
or a labelled demo simulation without a key), the repo contains a
small model trained **in this codebase**: a logistic regression written
from scratch in pure Python (`ml/no_show.py` — standardised features,
gradient descent, L2; no ML library). It estimates no-show probability
from lead time, prior no-shows/completed visits, reminder status,
start hour, weekday, age, recurring flag, and appointment type.

It is trained on **synthetic data only** (n=3000 generated rows, seed
20261225, invented coefficients documented in the code; no real
patient data) and served as a staff-only, read-only flag on the
appointment page and `GET /appointments/<id>/no-show-risk`, always
labelled as a synthetic-data demo — not clinically valid, not medical
advice. Held-out synthetic test split (n=750), reproduced by
`python -m ml.train_no_show --check` in CI:

| Predictor | AUC | Log loss | Brier |
| --- | ---: | ---: | ---: |
| This model | 0.7506 | 0.5102 | 0.1674 |
| Rule baseline | 0.6699 | 0.5706 | 0.1916 |
| Prevalence baseline | 0.5000 | 0.6004 | 0.2051 |

Full method, threshold analysis, calibration, and limits:
`docs/model-card-no-show.md`. Artefact with SHA-256 checksum:
`ml/artifacts/no_show_model.json`.

Two measured follow-ups connect the ranking to a decision, still on
synthetic data only:

- **Reminder-policy simulation** (`python -m ml.reminder_policy`):
  on a fresh synthetic cohort (n=6000, different seed), allocating a
  limited reminder budget by model-implied benefit averts an expected
  262.00 no-shows at a 25% budget under the generator's assumed
  reminder effect, vs 193.99 for random allocation, 169.94 for
  nearest-appointment-first, and 266.28 for an unreachable oracle.
  The effect is an assumption, scaled 0x–1.5x in a sensitivity table;
  at 0x every policy ties, as it must.
- **Subgroup calibration** (`python -m ml.subgroup_calibration`):
  per-group calibration gaps on the held-out synthetic split (age
  band, appointment type, reminder sent), e.g. +0.0332 mean-predicted
  minus observed for age 65+ (n=77) and -0.0232 for consultations
  (n=319). These describe the fit to the invented generator, not any
  real patient group.

## Development, tests, and configuration

- Install pinned dependencies: `pip install -r requirements.lock`
  (plus `pytest==7.4.3 pytest-flask==1.3.0` for tests).
- Run tests: `python -m pytest -q`. CI (`.github/workflows/ci.yml`)
  runs the suite, `eval/run_eval.py` (chatbot safety contracts),
  `python -m ml.train_no_show --check` (retrains the synthetic no-show
  model and verifies the committed artefact/metrics), and the
  synthetic reminder-policy / subgroup-calibration reports on Python
  3.12 and 3.13. `eval/chat_quality.py` is a separate, manual,
  hand-labelled case set (12 cases, not a benchmark); it scores
  nothing without a configured chat provider.
- Clinic/chat parameters (slot length, clinic hours, chat tool-step
  limit, confirmation expiry) live in `params.json`, validated at
  startup by `project_config.py`. Secrets stay in environment
  variables only (`.env.example`).
- Public registration creates patient accounts only; staff roles are
  created by an administrator or the seed script.
- Chat actions that change data (booking, cancelling, rescheduling,
  saving a medical note) execute only after the user confirms the
  exact action. Without an AI key, `CLINIQUE_CHAT_DEMO=1` enables a
  clearly labeled demo simulation — no model is called.
- Honest limits: demo/local project, no HIPAA/GDPR compliance claim,
  no real patient data in seed/demo data. See `docs/evaluation.md`.
