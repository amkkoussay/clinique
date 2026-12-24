"""Single source for clinic/chatbot parameters (params.json).

Secrets never live here — API keys and SECRET_KEY come from the
environment only. Invalid values fail fast at startup instead of
silently changing booking or chatbot behavior.
"""
import json
import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
PARAMS_PATH = os.path.join(BASE_DIR, 'params.json')

DEFAULTS = {
    'clinic_open_hour': 9,
    'clinic_close_hour': 17,
    'slot_minutes': 30,
    'chat_max_tool_steps': 6,
    'chat_history_limit': 12,
    'chat_confirmation_ttl_seconds': 600,
}


def load_params(path=PARAMS_PATH):
    params = dict(DEFAULTS)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            params.update(json.load(fh))
    _validate(params)
    return params


def _validate(p):
    if not (0 <= p['clinic_open_hour'] < p['clinic_close_hour'] <= 24):
        raise ValueError('clinic hours must satisfy 0 <= open < close <= 24')
    if p['slot_minutes'] not in (10, 15, 20, 30, 60):
        raise ValueError('slot_minutes must be one of 10/15/20/30/60')
    if not (1 <= p['chat_max_tool_steps'] <= 12):
        raise ValueError('chat_max_tool_steps must be between 1 and 12')
    if not (1 <= p['chat_history_limit'] <= 50):
        raise ValueError('chat_history_limit must be between 1 and 50')
    if not (60 <= p['chat_confirmation_ttl_seconds'] <= 3600):
        raise ValueError('chat_confirmation_ttl_seconds must be 60..3600')
