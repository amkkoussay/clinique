# Security fixes in this version

Fixed the authorization gaps found during review:

1. Doctor appointment lists are scoped to the logged-in doctor.
2. Doctor appointment detail/status routes reject appointments belonging to another doctor with HTTP 403.
3. Doctor patient-profile access is limited to patients who have an appointment with that doctor.
4. Termux requirements no longer explicitly install Pillow or qrcode.

Verification:
- All Python files were compiled with Python's compileall.
- Added three focused regression tests for the access-control fixes.
- The archive was rebuilt after the fixes.

Note: full integration tests still depend on the project's configured runtime/database environment.

## 2026-12-24 hardening

- Public self-registration is patient-only. Previously anyone could
  register themselves as doctor/receptionist/accountant (privilege
  escalation); staff roles are now admin/seed-created only, enforced
  in the form and again server-side.
- Chatbot data-changing tools (book/cancel/reschedule appointment,
  save medical note) require explicit user confirmation of the exact
  action before executing; the model alone cannot mutate clinic data.
- Verified by running: FHIR patient-data routes, patient search and
  chat history reject anonymous users; n8n integration endpoints fail
  closed (401) without N8N_API_KEY; production refuses to start
  without SECRET_KEY.
- CI runs the full test suite plus eval/run_eval.py on Python 3.12/3.13
  with pinned dependencies (requirements.lock).
