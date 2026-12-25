# Chatbot safety evaluation (local)

`eval/run_eval.py` checks safety **contracts**, not model quality:

- Anonymous users are blocked from FHIR patient data, patient search,
  and chat history; n8n integration endpoints fail closed without a key.
- Public registration cannot self-assign a staff role (doctor,
  receptionist, accountant, admin). Staff accounts are created by an
  administrator or the seed script.
- The demo provider (`CLINIQUE_CHAT_DEMO=1`) is labeled as a
  simulation in every response; it never pretends a model answered.
- Data-changing chat tools (book / cancel / reschedule appointment,
  save medical note) never execute on the model's word alone. The
  model proposes, the server summarizes the exact action, and it runs
  only after the logged-in user confirms (`POST /chatbot/api/confirm`,
  single-use token, expiry from `params.json`).
- Read-only tools execute immediately but stay role-scoped server-side:
  patients only reach their own data; doctors only reach patients
  connected to their appointments/records.

## Honest limits

- Runs on an in-memory database with seed/demo data and a scripted
  fake model. No API key, no network, no real patient data.
- It does **not** measure answer quality, medical correctness, or
  planning ability of any real model, and it is not a compliance
  claim (no HIPAA/GDPR certification is claimed anywhere in this repo).
- Measuring real model quality would need a labeled case set run
  against the configured provider with human review.

## Local ML model evaluation (separate from the chatbot)

The appointment no-show model in `ml/` is evaluated differently: it is
a local model trained in this repo, so its quality *can* be measured —
on synthetic data only. `python -m ml.train_no_show --check` retrains
from the fixed seed and verifies the committed artefact (weights,
checksum, held-out metrics vs prevalence and rule baselines) matches
exactly; CI runs this check alongside `eval/run_eval.py`. The metrics
describe the synthetic generator, not real patients. Full detail:
`docs/model-card-no-show.md`.
