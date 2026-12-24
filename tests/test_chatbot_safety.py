"""Chatbot safety: confirmation gate, role scoping, honest demo mode.

The model is replaced by a scripted fake (monkeypatched qwen_chat) so
these tests run with no API key and no network. They prove the server,
not the model, owns authorization and that data-changing tools never
execute on the model's word alone.
"""
import json
from datetime import date, timedelta

import pytest

from models import db, User, Patient, Appointment
import routes.chatbot as chatbot


@pytest.fixture()
def patient_user(db, sample_patient):
    user = User(email=sample_patient.email, first_name='John',
                last_name='Doe', role='patient')
    user.set_password('Password123!')
    db.session.add(user)
    db.session.commit()
    return user


def _tool_call(name, args, call_id='call-1'):
    return {'choices': [{'message': {
        'role': 'assistant', 'content': None,
        'tool_calls': [{'id': call_id, 'type': 'function',
                        'function': {'name': name,
                                     'arguments': json.dumps(args)}}],
    }}]}


def _text(content):
    return {'choices': [{'message': {'role': 'assistant', 'content': content}}]}


def test_booking_requires_confirmation_then_executes(
        client, db, patient_user, doctor_user, login_as, monkeypatch):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    script = iter([
        _tool_call('get_doctors', {}, 'c1'),                       # read-only: runs
        _tool_call('book_appointment',
                   {'doctor_id': doctor_user.id, 'date': tomorrow,
                    'start_time': '10:00'}, 'c2'),                 # mutating: gated
        _text('Please confirm the booking.'),
    ])
    monkeypatch.setattr(chatbot, 'qwen_chat',
                        lambda messages, tools=None: next(script))
    login_as(client, patient_user)

    resp = client.post('/chatbot/api/chat', json={'message': 'Book me tomorrow 10:00'})
    assert resp.status_code == 200
    payload = resp.get_json()
    assert 'pending_confirmation' in payload
    assert 'Book an appointment' in payload['pending_confirmation']['summary']
    # Nothing was booked yet.
    assert Appointment.query.count() == 0

    token = payload['pending_confirmation']['token']
    resp = client.post('/chatbot/api/confirm', json={'token': token})
    assert resp.status_code == 200
    assert resp.get_json()['result']['ok'] is True
    assert Appointment.query.count() == 1

    # The same token cannot be replayed.
    resp = client.post('/chatbot/api/confirm', json={'token': token})
    assert resp.status_code == 400
    assert Appointment.query.count() == 1


def test_cancel_pending_action_does_nothing(
        client, db, patient_user, sample_appointment, login_as, monkeypatch):
    script = iter([
        _tool_call('cancel_appointment',
                   {'appointment_id': sample_appointment.id}),
        _text('Confirm cancellation?'),
    ])
    monkeypatch.setattr(chatbot, 'qwen_chat',
                        lambda messages, tools=None: next(script))
    login_as(client, patient_user)

    resp = client.post('/chatbot/api/chat', json={'message': 'Cancel my visit'})
    assert 'pending_confirmation' in resp.get_json()
    client.post('/chatbot/api/confirm/cancel', json={})
    db.session.refresh(sample_appointment)
    assert sample_appointment.status == 'scheduled'


def test_patient_cannot_touch_other_patients_appointment(
        app, db, patient_user, sample_appointment, doctor_user):
    other = Patient(patient_id='P20260002', first_name='Jane', last_name='Roe',
                    date_of_birth=date(1995, 5, 5), gender='female',
                    phone='555-2000', email='jane@example.com')
    db.session.add(other)
    db.session.commit()
    foreign = Appointment(patient_id=other.id, doctor_id=doctor_user.id,
                          appointment_date=date.today() + timedelta(days=2),
                          start_time=sample_appointment.start_time,
                          end_time=sample_appointment.end_time,
                          status='scheduled')
    db.session.add(foreign)
    db.session.commit()

    with app.test_request_context():
        from flask_login import login_user
        login_user(patient_user)
        result = chatbot.execute_tool('cancel_appointment',
                                      {'appointment_id': foreign.id})
    assert result['ok'] is False
    db.session.refresh(foreign)
    assert foreign.status == 'scheduled'


def test_doctor_cannot_read_unconnected_patient(app, db, doctor_user, sample_patient):
    with app.test_request_context():
        from flask_login import login_user
        login_user(doctor_user)
        result = chatbot.execute_tool('get_patient_history',
                                      {'patient_id': sample_patient.id})
    assert result['ok'] is False


def test_demo_provider_is_labeled(client, patient_user, login_as, monkeypatch):
    monkeypatch.setenv('CLINIQUE_CHAT_DEMO', '1')
    login_as(client, patient_user)
    resp = client.post('/chatbot/api/chat', json={'message': 'hello'})
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload['model'] == 'demo-simulation'
    assert 'no AI model was called' in payload['response']


def test_params_validation_rejects_bad_values():
    from project_config import _validate, DEFAULTS
    bad = dict(DEFAULTS, slot_minutes=7)
    with pytest.raises(ValueError):
        _validate(bad)
    bad = dict(DEFAULTS, clinic_open_hour=18, clinic_close_hour=9)
    with pytest.raises(ValueError):
        _validate(bad)
