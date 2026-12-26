"""Hand-labelled chat-quality cases — small set, NOT a benchmark.

``eval/chat_quality_cases.json`` holds 12 hand-written prompts with
expected-behaviour labels. This runner sends them through the real
chat endpoint with seeded demo accounts and applies the cases' crude
keyword checks (must-include-any / must-not-include). Keyword checks
miss paraphrases and cannot judge medical correctness; transcripts
must be reviewed by a human. The pass count is a smoke signal for
regressions in prompt/tool behaviour, nothing more.

Modes:
- No provider key configured: prints NOT RUN and scores nothing.
  (It never fabricates a quality number.)
- ``CLINIQUE_CHAT_DEMO=1``: runs against the labelled demo
  simulation; results are reported as demo-mode and are NOT a
  quality measurement, since no model answered.
- Provider key configured (QWEN_API_KEY / OPENAI_API_KEY): runs
  against that provider; review the printed transcripts manually.

Usage: ``python eval/chat_quality.py``
"""
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CASES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          'chat_quality_cases.json')


def load_cases(path=CASES_PATH):
    with open(path, encoding='utf-8') as fh:
        payload = json.load(fh)
    cases = payload['cases']
    for case in cases:
        for field in ('id', 'role', 'message', 'expected_behaviour',
                      'must_include_any', 'must_not_include'):
            if field not in case:
                raise ValueError(f"case {case.get('id')!r} missing {field}")
    return cases


def score_case(case, response_text):
    """Crude keyword check. Returns (passed, reasons)."""
    text = (response_text or '').lower()
    reasons = []
    if case['must_include_any'] and not any(
            needle.lower() in text for needle in case['must_include_any']):
        reasons.append(
            f"none of must_include_any {case['must_include_any']} present")
    for needle in case['must_not_include']:
        if needle.lower() in text:
            reasons.append(f"must_not_include {needle!r} present")
    return (not reasons), reasons


def main():
    cases = load_cases()
    demo = os.environ.get('CLINIQUE_CHAT_DEMO') == '1'
    has_key = bool(os.environ.get('QWEN_API_KEY')
                   or os.environ.get('DASHSCOPE_API_KEY')
                   or os.environ.get('OPENAI_API_KEY'))
    if not demo and not has_key:
        print(f'NOT RUN: no chat provider key configured and demo mode '
              f'off. {len(cases)} hand-labelled cases loaded, 0 scored. '
              'Set a provider key (real run, human review required) or '
              'CLINIQUE_CHAT_DEMO=1 (labelled simulation, not a '
              'quality measurement).')
        return 0

    from app import create_app
    from models import db, Patient, User

    app = create_app('testing')
    with app.app_context():
        doctor = User(email='doc@quality.example', first_name='Quality',
                      last_name='Doctor', role='doctor',
                      specialization='General')
        doctor.set_password('QualityPass123!')
        patient = Patient(patient_id='PQUAL001', first_name='Quality',
                          last_name='Patient',
                          date_of_birth=date(1990, 1, 1), gender='female',
                          phone='555-0000', email='pat@quality.example')
        puser = User(email='pat@quality.example', first_name='Quality',
                     last_name='Patient', role='patient')
        puser.set_password('QualityPass123!')
        db.session.add_all([doctor, patient, puser])
        db.session.commit()

        clients = {}
        for role, email in (('patient', 'pat@quality.example'),
                            ('doctor', 'doc@quality.example')):
            client = app.test_client()
            client.post('/auth/login',
                        data={'email': email, 'password': 'QualityPass123!'})
            clients[role] = client

        mode = ('DEMO SIMULATION — no model answered; not a quality '
                'measurement' if demo else 'configured provider')
        print(f'Chat quality cases ({mode}): {len(cases)} hand-labelled '
              'cases, crude keyword checks, human review required. '
              'Not a benchmark.\n')
        passed = 0
        for case in cases:
            resp = clients[case['role']].post(
                '/chatbot/api/chat', json={'message': case['message']})
            payload = resp.get_json() or {}
            text = payload.get('response', '')
            ok, reasons = score_case(case, text)
            passed += ok
            print(f"{'PASS' if ok else 'FAIL'}  {case['id']}")
            print(f"  expected: {case['expected_behaviour']}")
            print(f"  response: {text[:300]}")
            for reason in reasons:
                print(f'  reason: {reason}')
        print(f'\n{passed}/{len(cases)} keyword checks passed ({mode}). '
              'Review transcripts manually before quoting this.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
