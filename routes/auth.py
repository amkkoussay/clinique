"""
Clinic Management Platform - Authentication Routes
==================================================
Routes for user authentication, registration, and password management.
"""

from flask import Blueprint, current_app, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, current_user, login_required
from urllib.parse import urlparse
from datetime import datetime
import hashlib
import hmac

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from models import db, User, AuditLog, Patient
from forms import (
    LoginForm, RegistrationForm, ResetPasswordRequestForm, ResetPasswordForm
)

auth_bp = Blueprint('auth', __name__)


def log_action(action, entity_type=None, entity_id=None, description=None):
    """Log user action to audit log."""
    log = AuditLog(
        user_id=current_user.id if current_user.is_authenticated else None,
        user_email=current_user.email if current_user.is_authenticated else request.form.get('email'),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        description=description,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string[:255] if request.user_agent else None
    )
    db.session.add(log)
    db.session.commit()


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """User login route."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))
    
    form = LoginForm()
    
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower()).first()
        
        if user and user.check_password(form.password.data):
            if not user.is_active:
                flash('Your account has been deactivated. Please contact an administrator.', 'error')
                return render_template('auth/login.html', form=form)
            
            login_user(user, remember=form.remember_me.data)
            user.last_login = datetime.utcnow()
            db.session.commit()
            
            log_action('login', description=f"User {user.email} logged in")
            
            next_page = request.args.get('next')
            if not next_page or urlparse(next_page).netloc != '':
                next_page = url_for('dashboard.index')
            
            flash(f'Welcome back, {user.first_name}!', 'success')
            return redirect(next_page)
        else:
            flash('Invalid email or password.', 'error')
            log_action('login_failed', description=f"Failed login attempt for {form.email.data}")
    
    return render_template('auth/login.html', form=form, title='Sign In')


@auth_bp.route('/logout')
@login_required
def logout():
    """User logout route."""
    log_action('logout', description=f"User {current_user.email} logged out")
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.index'))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """User registration route."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))
    
    form = RegistrationForm()
    
    if form.validate_on_submit():
        # Check if email already exists
        if User.query.filter_by(email=form.email.data.lower()).first():
            flash('Email address already registered.', 'error')
            return render_template('auth/register.html', form=form)
        
        # Create new user
        user = User(
            email=form.email.data.lower(),
            first_name=form.first_name.data,
            last_name=form.last_name.data,
            phone=form.phone.data,
            # Defense in depth: public registration always creates a
            # patient account, whatever the submitted form claims.
            role='patient',
            specialization=None,
            license_number=None
        )
        user.set_password(form.password.data)
        
        db.session.add(user)
        db.session.flush()

        # Patient accounts also create their patient profile so the AI can
        # safely link the account to the clinic record by email.
        if True:  # every public registration is a patient
            if not form.date_of_birth.data or not form.gender.data:
                db.session.rollback()
                flash('Patients must provide date of birth and gender.', 'error')
                return render_template('auth/register.html', form=form)
            from routes.patients import generate_patient_id
            patient = Patient(
                patient_id=generate_patient_id(),
                first_name=user.first_name, last_name=user.last_name,
                date_of_birth=form.date_of_birth.data, gender=form.gender.data,
                phone=user.phone or '', email=user.email, is_active=True,
                allergies='[]', chronic_conditions='[]', current_medications='[]'
            )
            db.session.add(patient)
        db.session.commit()
        
        log_action('register', 'User', user.id, f"New user registered: {user.email}")
        
        flash('Registration successful! Please sign in.', 'success')
        return redirect(url_for('auth.login'))
    
    return render_template('auth/register.html', form=form, title='Sign Up')


# ---------------------------------------------------------------------------
# Password reset by email
#
# Token design (no token table, no migration):
# - itsdangerous timed serializer signed with SECRET_KEY, dedicated salt,
#   expiry from PASSWORD_RESET_TOKEN_MAX_AGE (default 1 hour).
# - The payload carries the user id plus a fingerprint of the current
#   password hash. A successful reset (or any password change) changes
#   the hash, so every outstanding token for that user stops verifying:
#   tokens are single-use by construction.
# - The request route answers identically whether or not the email
#   belongs to an account (no user enumeration), and only sends mail
#   when mail is actually configured; otherwise the page says reset by
#   email is unavailable instead of pretending instructions were sent.
# ---------------------------------------------------------------------------

_RESET_SALT = 'clinique-password-reset'


def _reset_serializer():
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'],
                                  salt=_RESET_SALT)


def _password_fingerprint(user):
    return hashlib.sha256(user.password_hash.encode('utf-8')).hexdigest()[:32]


def make_password_reset_token(user):
    return _reset_serializer().dumps({
        'uid': user.id,
        'fp': _password_fingerprint(user),
    })


def verify_password_reset_token(token):
    """Return the User for a valid token, else None.

    Expired, tampered, already-used (password changed since issue),
    unknown-user, and deactivated-account tokens all return None; the
    caller shows one generic message for every failure.
    """
    max_age = current_app.config.get('PASSWORD_RESET_TOKEN_MAX_AGE', 3600)
    try:
        payload = _reset_serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict):
        return None
    user = User.query.get(payload.get('uid'))
    if user is None or not user.is_active:
        return None
    if not hmac.compare_digest(str(payload.get('fp', '')),
                               _password_fingerprint(user)):
        return None
    return user


def password_reset_email_configured():
    """True only when outgoing mail is really configured.

    MAIL_SERVER has a default, so it proves nothing; a username (the
    SMTP login, also the fallback sender) is the signal that an
    operator set mail up. Without it we must not claim email was sent.
    """
    return bool(current_app.config.get('MAIL_USERNAME'))


def send_password_reset_email(user):
    from app import mail
    from flask_mail import Message

    token = make_password_reset_token(user)
    reset_url = url_for('auth.reset_password', token=token, _external=True)
    max_age = current_app.config.get('PASSWORD_RESET_TOKEN_MAX_AGE', 3600)
    sender = (current_app.config.get('MAIL_DEFAULT_SENDER')
              or current_app.config.get('MAIL_USERNAME'))
    message = Message(
        subject=f"Reset your {current_app.config.get('CLINIC_NAME', 'Clinique')} password",
        sender=sender,
        recipients=[user.email],
        body=(
            f"Hello {user.first_name},\n\n"
            "A password reset was requested for your account. "
            f"Open this link within {max(1, max_age // 60)} minutes "
            "to set a new password:\n\n"
            f"{reset_url}\n\n"
            "The link works once. If you did not request this, ignore "
            "this email; your password stays unchanged.\n"
        ),
    )
    mail.send(message)


@auth_bp.route('/reset-password-request', methods=['GET', 'POST'])
def reset_password_request():
    """Request a password-reset email.

    The response is identical for known and unknown emails, so the
    form cannot be used to enumerate accounts. When mail is not
    configured the page says so plainly and no token is issued.
    """
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    form = ResetPasswordRequestForm()
    mail_configured = password_reset_email_configured()

    if mail_configured and form.validate_on_submit():
        user = User.query.filter_by(
            email=form.email.data.strip().lower()).first()
        if user is not None and user.is_active:
            send_password_reset_email(user)
            log_action('password_reset_requested', 'User', user.id,
                       'Password reset email sent')
        flash('If an account exists for that email, password reset '
              'instructions have been sent.', 'info')
        return redirect(url_for('auth.login'))

    return render_template('auth/reset_password_request.html',
                           title='Reset Password', form=form,
                           mail_configured=mail_configured)


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    """Set a new password from an emailed reset link.

    Any invalid token (expired, tampered, already used) gets the same
    generic message. A successful reset does not log the user in.
    """
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    user = verify_password_reset_token(token)
    if user is None:
        flash('That password reset link is invalid or has expired. '
              'Request a new one.', 'error')
        return redirect(url_for('auth.reset_password_request'))

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        log_action('password_reset_completed', 'User', user.id,
                   'Password reset via emailed link')
        flash('Your password has been reset. Please sign in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/reset_password.html', form=form,
                           title='Reset Password')


@auth_bp.route('/profile')
@login_required
def profile():
    """User profile route."""
    return render_template('auth/profile.html', title='My Profile')


@auth_bp.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    """Edit user profile route."""
    from forms import RegistrationForm
    
    # Create a custom form without password fields
    class EditProfileForm(RegistrationForm):
        password = None
        password2 = None
        role = None
    
    form = EditProfileForm(obj=current_user)
    
    if form.validate_on_submit():
        current_user.first_name = form.first_name.data
        current_user.last_name = form.last_name.data
        current_user.phone = form.phone.data
        
        if current_user.is_doctor():
            current_user.specialization = form.specialization.data
            current_user.license_number = form.license_number.data
        
        db.session.commit()
        
        log_action('update', 'User', current_user.id, "Profile updated")
        
        flash('Profile updated successfully.', 'success')
        return redirect(url_for('auth.profile'))
    
    return render_template('auth/edit_profile.html', form=form, title='Edit Profile')


@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    """Change password route."""
    from wtforms import Form, PasswordField, SubmitField
    from wtforms.validators import DataRequired, EqualTo, Length
    
    class ChangePasswordForm(Form):
        current_password = PasswordField('Current Password', validators=[DataRequired()])
        new_password = PasswordField('New Password', validators=[
            DataRequired(),
            Length(min=8, message='Password must be at least 8 characters')
        ])
        confirm_password = PasswordField('Confirm New Password', validators=[
            DataRequired(),
            EqualTo('new_password', message='Passwords must match')
        ])
        submit = SubmitField('Change Password')
    
    form = ChangePasswordForm()
    
    if request.method == 'POST' and form.validate():
        if not current_user.check_password(form.current_password.data):
            flash('Current password is incorrect.', 'error')
            return render_template('auth/change_password.html', form=form)
        
        current_user.set_password(form.new_password.data)
        db.session.commit()
        
        log_action('password_changed', 'User', current_user.id, "Password changed")
        
        flash('Password changed successfully.', 'success')
        return redirect(url_for('auth.profile'))
    
    return render_template('auth/change_password.html', form=form, title='Change Password')


@auth_bp.route('/users')
@login_required
def list_users():
    """List all users (admin only)."""
    if not current_user.is_admin():
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard.index'))
    
    page = request.args.get('page', 1, type=int)
    users = User.query.paginate(
        page=page, 
        per_page=10, 
        error_out=False
    )
    
    return render_template('auth/users.html', users=users, title='Manage Users')


@auth_bp.route('/users/<int:user_id>/toggle', methods=['POST'])
@login_required
def toggle_user_status(user_id):
    """Toggle user active status (admin only)."""
    if not current_user.is_admin():
        flash('Access denied.', 'error')
        return redirect(url_for('dashboard.index'))
    
    user = User.query.get_or_404(user_id)
    
    if user.id == current_user.id:
        flash('You cannot deactivate your own account.', 'error')
        return redirect(url_for('auth.list_users'))
    
    user.is_active = not user.is_active
    db.session.commit()
    
    status = 'activated' if user.is_active else 'deactivated'
    log_action('update', 'User', user.id, f"User {status}")
    
    flash(f'User {status} successfully.', 'success')
    return redirect(url_for('auth.list_users'))
