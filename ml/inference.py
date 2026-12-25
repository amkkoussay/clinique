"""Inference for the synthetic no-show demo model.

Loads the committed artefact, verifies its SHA-256 checksum before any
prediction, and returns a labelled result. Every result carries the
synthetic-data label and disclaimer so no caller can present the score
as a clinical judgement by accident.
"""
import json
import os
from datetime import date

from ml.no_show import (DATA_LABEL, LogisticRegression, artefact_checksum,
                        band_for, vectorize)

ARTEFACT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             'artifacts', 'no_show_model.json')

DISCLAIMER = ('Synthetic-data demo model: trained on invented data only, '
              'not clinically valid, not medical advice. For staff '
              'workflow demonstration (e.g. who to remind first) only.')

_cache = {}


def load_model(path=ARTEFACT_PATH):
    """Load artefact -> (LogisticRegression, artefact dict).

    Raises ValueError if the checksum does not verify: a tampered or
    truncated artefact must fail loudly, never predict silently.
    """
    if path in _cache:
        return _cache[path]
    with open(path, encoding='utf-8') as fh:
        artefact = json.load(fh)
    stored = artefact.pop('checksum_sha256', None)
    if stored != artefact_checksum(artefact):
        raise ValueError('no-show model artefact checksum mismatch')
    artefact['checksum_sha256'] = stored
    model = LogisticRegression(l2=artefact['l2'],
                               iterations=artefact['iterations'])
    model.means = artefact['means']
    model.stds = artefact['stds']
    model.weights = artefact['weights']
    model.intercept = artefact['intercept']
    _cache[path] = (model, artefact)
    return model, artefact


def predict(raw_features, path=ARTEFACT_PATH):
    """Score one raw feature dict; return a fully labelled result."""
    model, artefact = load_model(path)
    x = vectorize(raw_features)
    probability = model.predict_proba_one(x)
    top = model.contributions(x)[:4]
    return {
        'probability': round(probability, 4),
        'band': band_for(probability),
        'band_thresholds': artefact['band_thresholds'],
        'top_contributions': [
            {'feature': name, 'log_odds_contribution': round(value, 4),
             'direction': 'increases_risk' if value > 0 else 'lowers_risk'}
            for name, value in top
        ],
        'model_name': artefact['model_name'],
        'model_version': artefact['model_version'],
        'data_label': DATA_LABEL,
        'disclaimer': DISCLAIMER,
    }


def raw_features_from_appointment(appointment, prior_no_shows,
                                  prior_completed_visits, today=None):
    """Build raw features from an Appointment row (duck-typed).

    Lead time is booking->appointment days (created_at may be missing
    on legacy rows; then lead time is measured from today, floored at
    0). Age is computed at the appointment date.
    """
    today = today or date.today()
    booked_on = (appointment.created_at.date()
                 if getattr(appointment, 'created_at', None) else today)
    lead_time = max(0, (appointment.appointment_date - booked_on).days)
    dob = appointment.patient.date_of_birth
    appt_date = appointment.appointment_date
    age = appt_date.year - dob.year - (
        (appt_date.month, appt_date.day) < (dob.month, dob.day))
    return {
        'lead_time_days': lead_time,
        'prior_no_shows': prior_no_shows,
        'prior_completed_visits': prior_completed_visits,
        'reminder_sent': bool(appointment.reminder_sent),
        'start_hour': appointment.start_time.hour,
        'weekday': appt_date.weekday(),
        'age_years': age,
        'is_recurring': bool(appointment.is_recurring),
        'appointment_type': appointment.appointment_type or 'consultation',
    }
