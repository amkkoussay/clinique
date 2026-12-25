"""Tests for the local synthetic no-show model and its app wiring.

The model is trained on synthetic data only; these tests verify the
training/evaluation machinery, artefact integrity, honest labelling,
and staff-only access — never clinical validity (there is none).
"""
import json
import os
import shutil

import pytest

from ml.inference import load_model, predict
from ml.no_show import (FEATURE_NAMES, artefact_checksum,
                        generate_synthetic, stratified_split,
                        train_pipeline, vectorize)
from tests.conftest import login

BASE_RAW = {
    'lead_time_days': 7,
    'prior_no_shows': 0,
    'prior_completed_visits': 5,
    'reminder_sent': True,
    'start_hour': 10,
    'weekday': 2,
    'age_years': 40,
    'is_recurring': False,
    'appointment_type': 'consultation',
}


def test_synthetic_generation_is_deterministic_and_labelled():
    rows_a = generate_synthetic(n=200, seed=42)
    rows_b = generate_synthetic(n=200, seed=42)
    assert rows_a == rows_b
    prevalence = sum(label for _, label in rows_a) / len(rows_a)
    assert 0.05 < prevalence < 0.6
    # Every generated row vectorises to the fixed feature order.
    assert len(vectorize(rows_a[0][0])) == len(FEATURE_NAMES)


def test_stratified_split_keeps_prevalence_and_sizes():
    rows = generate_synthetic(n=1000, seed=7)
    train, test = stratified_split(rows, seed=7)
    assert len(train) + len(test) == 1000
    assert len(test) == pytest.approx(250, abs=2)
    train_prev = sum(l for _, l in train) / len(train)
    test_prev = sum(l for _, l in test) / len(test)
    assert abs(train_prev - test_prev) < 0.03


@pytest.fixture(scope='module')
def trained():
    return train_pipeline()


def test_model_beats_baselines_on_held_out_synthetic(trained):
    _, artefact = trained
    metrics = artefact['held_out_metrics']
    model = metrics['model']
    for baseline in ('prevalence_baseline', 'rule_baseline'):
        assert model['auc'] > metrics[baseline]['auc']
        assert model['logloss'] < metrics[baseline]['logloss']
        assert model['brier'] < metrics[baseline]['brier']
    assert artefact['data_label'] == 'synthetic-demo-only'
    assert 'No real patient data' in artefact['trained_on']


def test_training_is_reproducible(trained):
    _, artefact = trained
    _, artefact_again = train_pipeline()
    assert artefact_again['checksum_sha256'] == artefact['checksum_sha256']
    assert artefact_again['weights'] == artefact['weights']


def test_committed_artefact_matches_retraining(trained):
    _, artefact = trained
    path = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'ml', 'artifacts',
        'no_show_model.json')
    with open(path, encoding='utf-8') as fh:
        committed = json.load(fh)
    assert committed['checksum_sha256'] == artefact['checksum_sha256']


def test_tampered_artefact_is_rejected(tmp_path):
    src = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'ml', 'artifacts',
        'no_show_model.json')
    dst = tmp_path / 'tampered.json'
    shutil.copy(src, dst)
    payload = json.loads(dst.read_text(encoding='utf-8'))
    payload['weights'][0] += 1.0  # tamper without fixing checksum
    dst.write_text(json.dumps(payload), encoding='utf-8')
    with pytest.raises(ValueError, match='checksum'):
        load_model(str(dst))


def test_prediction_is_labelled_and_bounded():
    result = predict(BASE_RAW)
    assert 0.0 <= result['probability'] <= 1.0
    assert result['band'] in ('low', 'moderate', 'high')
    assert result['data_label'] == 'synthetic-demo-only'
    assert 'not clinically valid' in result['disclaimer']
    assert result['top_contributions']


def test_prediction_moves_the_right_way():
    low = predict(BASE_RAW)['probability']
    risky = predict({**BASE_RAW, 'prior_no_shows': 4,
                     'lead_time_days': 45,
                     'reminder_sent': False})['probability']
    assert risky > low


def test_no_show_endpoint_requires_login(client, sample_appointment):
    resp = client.get(
        f'/appointments/{sample_appointment.id}/no-show-risk')
    assert resp.status_code in (302, 401)


def test_no_show_endpoint_staff_only_and_labelled(
        client, receptionist_user, accountant_user, sample_appointment):
    login(client, accountant_user.email)
    resp = client.get(
        f'/appointments/{sample_appointment.id}/no-show-risk')
    assert resp.status_code == 403
    client.get('/auth/logout')

    login(client, receptionist_user.email)
    resp = client.get(
        f'/appointments/{sample_appointment.id}/no-show-risk')
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload['data_label'] == 'synthetic-demo-only'
    assert 'not medical advice' in payload['disclaimer']
    assert 0.0 <= payload['probability'] <= 1.0
    assert payload['appointment_id'] == sample_appointment.id


def test_appointment_view_shows_labelled_panel_to_staff(
        client, receptionist_user, sample_appointment):
    login(client, receptionist_user.email)
    resp = client.get(f'/appointments/{sample_appointment.id}')
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert 'synthetic-data demo model' in body
    assert 'not clinically valid' in body


def test_appointment_view_hides_panel_from_accountant(
        client, accountant_user, sample_appointment):
    login(client, accountant_user.email)
    resp = client.get(f'/appointments/{sample_appointment.id}')
    assert resp.status_code == 200
    assert 'No-show risk' not in resp.get_data(as_text=True)
