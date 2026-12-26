"""Security tests for password reset by email.

Contracts under test: expiring signed token, single use (a password
change invalidates outstanding tokens), no user enumeration (known
and unknown emails get the identical response), no mail and an honest
notice when outgoing mail is not configured, and no auto-login after
a reset.
"""
import re

import pytest

from app import mail
from models import User
from routes.auth import make_password_reset_token, verify_password_reset_token

GENERIC_FLASH = b'If an account exists for that email'


@pytest.fixture()
def mail_configured(app):
    app.config['MAIL_USERNAME'] = 'clinic@test.com'
    app.config['MAIL_DEFAULT_SENDER'] = 'clinic@test.com'
    return app


def _request_reset(client, email):
    with mail.record_messages() as outbox:
        response = client.post('/auth/reset-password-request',
                               data={'email': email},
                               follow_redirects=True)
    return response, outbox


def _token_from_email(message):
    match = re.search(r'/auth/reset-password/(\S+)', message.body)
    assert match, message.body
    return match.group(1)


class TestMailNotConfigured:
    def test_page_says_reset_unavailable(self, client, app):
        app.config['MAIL_USERNAME'] = None
        response = client.get('/auth/reset-password-request')
        assert response.status_code == 200
        assert b'not available on this server' in response.data

    def test_post_sends_nothing(self, client, app, admin_user):
        app.config['MAIL_USERNAME'] = None
        response, outbox = _request_reset(client, admin_user.email)
        assert len(outbox) == 0
        assert GENERIC_FLASH not in response.data


class TestResetFlow:
    def test_full_reset_changes_password(self, client, mail_configured,
                                         admin_user):
        response, outbox = _request_reset(client, admin_user.email)
        assert GENERIC_FLASH in response.data
        assert len(outbox) == 1
        assert outbox[0].recipients == [admin_user.email]
        token = _token_from_email(outbox[0])

        assert client.get(f'/auth/reset-password/{token}').status_code == 200
        response = client.post(
            f'/auth/reset-password/{token}',
            data={'password': 'NewPassword456!',
                  'password2': 'NewPassword456!'},
            follow_redirects=True)
        assert b'Your password has been reset' in response.data
        # Reset must not log the user in.
        assert response.request.path == '/auth/login'

        user = User.query.get(admin_user.id)
        assert user.check_password('NewPassword456!')
        assert not user.check_password('Password123!')

    def test_token_is_single_use(self, client, mail_configured, admin_user):
        _, outbox = _request_reset(client, admin_user.email)
        token = _token_from_email(outbox[0])
        client.post(f'/auth/reset-password/{token}',
                    data={'password': 'NewPassword456!',
                          'password2': 'NewPassword456!'})
        response = client.get(f'/auth/reset-password/{token}',
                              follow_redirects=True)
        assert b'invalid or has expired' in response.data
        # And it cannot reset again to something else.
        client.post(f'/auth/reset-password/{token}',
                    data={'password': 'AttackerPass789!',
                          'password2': 'AttackerPass789!'})
        user = User.query.get(admin_user.id)
        assert user.check_password('NewPassword456!')
        assert not user.check_password('AttackerPass789!')

    def test_short_password_rejected_token_still_valid(
            self, client, mail_configured, admin_user):
        _, outbox = _request_reset(client, admin_user.email)
        token = _token_from_email(outbox[0])
        response = client.post(f'/auth/reset-password/{token}',
                               data={'password': 'short',
                                     'password2': 'short'})
        assert response.status_code == 200
        assert User.query.get(admin_user.id).check_password('Password123!')
        response = client.post(
            f'/auth/reset-password/{token}',
            data={'password': 'NewPassword456!',
                  'password2': 'NewPassword456!'},
            follow_redirects=True)
        assert b'Your password has been reset' in response.data


class TestNoEnumeration:
    def test_unknown_email_same_response_no_mail(
            self, client, mail_configured, admin_user):
        known, known_outbox = _request_reset(client, admin_user.email)
        unknown, unknown_outbox = _request_reset(
            client, 'nobody@test.com')
        assert len(known_outbox) == 1
        assert len(unknown_outbox) == 0
        assert known.status_code == unknown.status_code
        assert known.request.path == unknown.request.path == '/auth/login'
        assert GENERIC_FLASH in known.data
        assert GENERIC_FLASH in unknown.data

    def test_inactive_user_gets_no_mail_same_response(
            self, client, mail_configured, db, admin_user):
        admin_user.is_active = False
        db.session.commit()
        response, outbox = _request_reset(client, admin_user.email)
        assert len(outbox) == 0
        assert GENERIC_FLASH in response.data


class TestTokenVerification:
    def test_expired_token_rejected(self, client, mail_configured,
                                    app, admin_user):
        token = make_password_reset_token(admin_user)
        assert verify_password_reset_token(token) is not None
        app.config['PASSWORD_RESET_TOKEN_MAX_AGE'] = -1
        assert verify_password_reset_token(token) is None
        response = client.get(f'/auth/reset-password/{token}',
                              follow_redirects=True)
        assert b'invalid or has expired' in response.data

    def test_tampered_token_rejected(self, client, mail_configured,
                                     admin_user):
        token = make_password_reset_token(admin_user)
        tampered = token[:-2] + ('AA' if not token.endswith('AA') else 'BB')
        assert verify_password_reset_token(tampered) is None
        assert verify_password_reset_token('not-a-token') is None

    def test_password_change_invalidates_token(
            self, mail_configured, db, admin_user):
        token = make_password_reset_token(admin_user)
        admin_user.set_password('ChangedElsewhere1!')
        db.session.commit()
        assert verify_password_reset_token(token) is None

    def test_token_bound_to_its_user(self, mail_configured, admin_user,
                                     doctor_user):
        token = make_password_reset_token(admin_user)
        verified = verify_password_reset_token(token)
        assert verified is not None
        assert verified.id == admin_user.id
        assert verified.id != doctor_user.id

    def test_deactivated_user_token_rejected(
            self, mail_configured, db, admin_user):
        token = make_password_reset_token(admin_user)
        admin_user.is_active = False
        db.session.commit()
        assert verify_password_reset_token(token) is None
