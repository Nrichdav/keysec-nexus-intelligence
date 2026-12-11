# ============================================================
# KEYSEC Nexus Intelligence — Authentication Routes
# File: routes/auth.py
# ============================================================

import logging
import time
from datetime import datetime, timedelta, timezone
from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from models.user import User
from models.audit import AuditLog
from routes._helpers import safe_next

logger = logging.getLogger(__name__)
auth_bp = Blueprint("auth", __name__)
_DUMMY = User(username="_", email="_", full_name="_")
_DUMMY.set_password("dummy-password-for-timing")


LOCK_MINUTES = 15
_attempts = {}   # ip -> [timestamps]; light per-IP throttle on top of per-account lockout


def _throttled(ip, limit=20, window=300):
    now = time.time()
    hits = [t for t in _attempts.get(ip, []) if now - t < window]
    _attempts[ip] = hits
    return len(hits) >= limit


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        ip = request.remote_addr
        username = request.form.get("username", "").strip()[:64]
        password = request.form.get("password", "")[:256]
        remember = bool(request.form.get("remember"))
        generic = "Invalid username or password, or account unavailable."

        if _throttled(ip):
            flash("Too many attempts from this address. Try again in a few minutes.", "danger")
            return render_template("auth/login.html"), 429

        user = User.query.filter_by(username=username).first()

        # Auto-expire lockouts (CJIS-style timed lockout, avoids permanent admin DoS)
        if user and user.is_locked and user.locked_at:
            locked_at = user.locked_at.replace(tzinfo=timezone.utc) if user.locked_at.tzinfo is None else user.locked_at
            if datetime.now(timezone.utc) - locked_at > timedelta(minutes=LOCK_MINUTES):
                user.is_locked, user.failed_login_count, user.locked_at = False, 0, None
                db.session.commit()

        # Constant-ish work for unknown users (no username enumeration by timing)
        if user:
            ok = user.check_password(password)
        else:
            _DUMMY.check_password(password)   # burn the same hashing time
            ok = False

        if not user or user.is_locked or not user.is_active or not ok:
            _attempts.setdefault(ip, []).append(time.time())
            if user and not user.is_locked and user.is_active:
                user.record_failed_login()
            AuditLog.log(
                action=AuditLog.ACTION_AUTH_FAILED,
                user_id=user.id if user else None,
                username=username or "(blank)",
                ip_address=ip,
                description="Failed or blocked login" + (" (account locked)" if user and user.is_locked else ""),
                status="failure",
            )
            db.session.commit()
            flash(generic, "danger")
            return render_template("auth/login.html"), 401

        # Successful login: rotate session to prevent fixation
        user.record_login(ip)
        db.session.commit()
        session.clear()
        session.permanent = True
        login_user(user, remember=remember)

        AuditLog.log(
            action=AuditLog.ACTION_AUTH_LOGIN,
            user_id=user.id,
            username=user.username,
            ip_address=ip,
            description=f"Successful login from {ip}",
        )
        db.session.commit()

        if user.must_change_password:
            flash("You must change your password before continuing.", "warning")
            return redirect(url_for("auth.change_password"))

        return redirect(safe_next())

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    AuditLog.log(
        action=AuditLog.ACTION_AUTH_LOGOUT,
        user_id=current_user.id,
        username=current_user.username,
        ip_address=request.remote_addr,
        description="User logged out",
    )
    db.session.commit()
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current_pw  = request.form.get("current_password", "")
        new_pw      = request.form.get("new_password", "")
        confirm_pw  = request.form.get("confirm_password", "")

        if not current_user.check_password(current_pw):
            flash("Current password is incorrect.", "danger")
            return render_template("auth/change_password.html")

        if new_pw != confirm_pw:
            flash("New passwords do not match.", "danger")
            return render_template("auth/change_password.html")

        if new_pw == current_pw:
            flash("New password must differ from the current password.", "danger")
            return render_template("auth/change_password.html")

        if len(new_pw) < 12:
            flash("Password must be at least 12 characters.", "danger")
            return render_template("auth/change_password.html")

        current_user.set_password(new_pw)
        current_user.must_change_password = False
        db.session.commit()

        AuditLog.log(
            action=AuditLog.ACTION_USER_PASSWD,
            user_id=current_user.id,
            username=current_user.username,
            ip_address=request.remote_addr,
            description="Password changed successfully",
        )
        db.session.commit()

        flash("Password changed successfully.", "success")
        return redirect(url_for("dashboard.index"))

    return render_template("auth/change_password.html")
