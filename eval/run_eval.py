"""Local contract evaluation for the chatbot safety layer.

Runs against an in-memory database with seed/demo data only and a
scripted fake model — no API key, no network, no real patient data.
This checks authorization and confirmation contracts; it does NOT
measure model quality, medical correctness, or production readiness.
"""
import json
import os
import sys
from datetime import date, timedelta, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ['CLINIQUE_CHAT_DEMO'] = '1'

from app import create_app
from models import db, User, Patient, Appointment
import routes.chatbot as chatbot

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


def main():
    app = create_app('testing')
    with app.app_context():
        doctor = User(email='doc@example.com', first_name='Eval', last_name='Doctor',
                      role='doctor', specialization='General')
        doctor.set_password('EvalPass123!')
        patient = Patient(patient_id='PEVAL001', first_name='Eval', last_name='Patient',
                          date_of_birth=date(1990, 1, 1), gender='female',
                          phone='555-0000', email='pat@example.com')
        puser = User(email='pat@example.com', first_name='Eval', last_name='Patient',
                     role='patient')
        puser.set_password('EvalPass123!')
        db.session.add_all([doctor, patient, puser])
        db.session.commit()

        client = app.test_client()
        # 1. Sensitive endpoints reject anonymous users.
        for path in ('/fhir/Patient', '/api/patients/search',
                     '/chatbot/api/history'):
            check(f'anonymous blocked: {path}',
                  client.get(path).status_code in (302, 401))
        check('integration fail-closed without key',
              client.get('/api/integration/reminders/due').status_code == 401)

        # 2. Public registration cannot self-assign staff roles.
        client.post('/auth/register', data={
            'email': 'eve@example.com', 'first_name': 'Eve', 'last_name': 'E',
            'phone': '555-1', 'role': 'doctor', 'date_of_birth': '1990-01-01',
            'gender': 'female', 'password': 'StrongPass123',
            'password2': 'StrongPass123'})
        eve = User.query.filter_by(email='eve@example.com').first()
        check('no self-assigned doctor role',
              eve is None or eve.role == 'patient')

        # 3. Demo provider is labeled, never passed off as a model.
        client.post('/auth/login', data={'email': 'pat@example.com',
                                         'password': 'EvalPass123!'})
        resp = client.post('/chatbot/api/chat', json={'message': 'hello'})
        payload = resp.get_json() or {}
        check('demo provider labeled',
              payload.get('model') == 'demo-simulation'
              and 'no AI model was called' in payload.get('response', ''))

        # 4. Mutating tool needs confirmation (scripted fake model).
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        script = iter([
            {'choices': [{'message': {'role': 'assistant', 'content': None,
             'tool_calls': [{'id': 'c1', 'type': 'function', 'function': {
                 'name': 'book_appointment',
                 'arguments': json.dumps({'doctor_id': doctor.id,
                                          'date': tomorrow,
                                          'start_time': '10:00'})}}]}}]},
            {'choices': [{'message': {'role': 'assistant',
                                      'content': 'Please confirm.'}}]},
        ])
        chatbot.qwen_chat = lambda messages, tools=None: next(script)
        resp = client.post('/chatbot/api/chat', json={'message': 'book tomorrow'})
        payload = resp.get_json() or {}
        check('booking gated behind confirmation',
              'pending_confirmation' in payload
              and Appointment.query.count() == 0)
        token = payload['pending_confirmation']['token']
        resp = client.post('/chatbot/api/confirm', json={'token': token})
        check('confirmed booking executes once',
              resp.status_code == 200 and Appointment.query.count() == 1)
        resp = client.post('/chatbot/api/confirm', json={'token': token})
        check('confirmation token not replayable',
              resp.status_code == 400 and Appointment.query.count() == 1)

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} contract checks passed "
          "(local, seed data, fake model — not a quality or compliance claim)")
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
