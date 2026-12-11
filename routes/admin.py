# ============================================================
# KEYSEC Nexus Intelligence — Admin Routes
# File: routes/admin.py
# ============================================================

import logging
from flask import (Blueprint, render_template, redirect, url_for,
                   flash, request, current_app, abort, jsonify)
from flask_login import login_required, current_user
from app import db
from models.user import User
from models.audit import AuditLog

logger = logging.getLogger(__name__)
admin_bp = Blueprint("admin", __name__)


VALID_ROLES = {"admin", "analyst", "supervisor", "read_only"}


def _require_admin():
    if not current_user.can_admin():
        abort(403)


@admin_bp.route("/")
@login_required
def index():
    _require_admin()
    user_count    = User.query.count()
    audit_count   = AuditLog.query.count()
    active_users  = User.query.filter_by(is_active=True).count()
    locked_users  = User.query.filter_by(is_locked=True).count()

    recent_audit = (
        AuditLog.query
        .order_by(AuditLog.created_at.desc())
        .limit(30)
        .all()
    )

    return render_template(
        "admin/index.html",
        user_count=user_count,
        audit_count=audit_count,
        active_users=active_users,
        locked_users=locked_users,
        recent_audit=recent_audit,
    )


@admin_bp.route("/users")
@login_required
def users():
    _require_admin()
    all_users = User.query.order_by(User.username).all()
    return render_template("admin/users.html", users=all_users)


@admin_bp.route("/users/new", methods=["GET", "POST"])
@login_required
def create_user():
    _require_admin()

    if request.method == "POST":
        username  = request.form.get("username", "").strip()
        email     = request.form.get("email", "").strip()
        full_name = request.form.get("full_name", "").strip()
        role      = request.form.get("role", "analyst")
        password  = request.form.get("password", "")

        if role not in VALID_ROLES or not username or not email:
            flash("Username, email and a valid role are required.", "danger")
            return render_template("admin/user_form.html", user=None), 400

        if User.query.filter_by(username=username).first():
            flash(f"Username '{username}' already exists.", "danger")
            return render_template("admin/user_form.html", user=None)

        if len(password) < 12:
            flash("Password must be at least 12 characters.", "danger")
            return render_template("admin/user_form.html", user=None)

        user = User(
            username  = username,
            email     = email,
            full_name = full_name,
            role      = role,
            badge_number = request.form.get("badge_number", "").strip() or None,
            department   = request.form.get("department", "").strip() or None,
            is_active    = True,
            must_change_password = True,   # admin-set passwords are always temporary
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        AuditLog.log(
            action=AuditLog.ACTION_USER_CREATE,
            user_id=current_user.id,
            username=current_user.username,
            resource_type="user",
            resource_id=user.id,
            resource_ref=username,
            description=f"Created user '{username}' with role '{role}'",
        )
        db.session.commit()

        flash(f"User '{username}' created.", "success")
        return redirect(url_for("admin.users"))

    return render_template("admin/user_form.html", user=None)


@admin_bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
def edit_user(user_id):
    _require_admin()
    user = User.query.get_or_404(user_id)

    if request.method == "POST":
        user.email       = request.form.get("email", user.email).strip()
        user.full_name   = request.form.get("full_name", user.full_name).strip()
        new_role = request.form.get("role", user.role)
        if new_role not in VALID_ROLES:
            flash("Invalid role.", "danger")
            return render_template("admin/user_form.html", user=user), 400
        if user.id == current_user.id and (new_role != "admin" or not request.form.get("is_active")):
            flash("You cannot demote or deactivate your own account.", "danger")
            return render_template("admin/user_form.html", user=user), 400
        user.role        = new_role
        user.badge_number = request.form.get("badge_number", "").strip() or None
        user.department  = request.form.get("department", "").strip() or None
        user.is_active   = bool(request.form.get("is_active"))

        # Unlock account if requested
        if request.form.get("unlock"):
            user.is_locked = False
            user.failed_login_count = 0
            user.locked_at = None

        # Reset password if provided
        new_pw = request.form.get("new_password", "").strip()
        if new_pw:
            if len(new_pw) < 12:
                flash("Password must be at least 12 characters.", "danger")
                return render_template("admin/user_form.html", user=user)
            user.set_password(new_pw)
            user.must_change_password = True

        AuditLog.log(
            action=AuditLog.ACTION_USER_UPDATE,
            user_id=current_user.id,
            username=current_user.username,
            resource_type="user",
            resource_id=user.id,
            resource_ref=user.username,
            description=f"Updated user '{user.username}'",
        )
        db.session.commit()

        flash(f"User '{user.username}' updated.", "success")
        return redirect(url_for("admin.users"))

    return render_template("admin/user_form.html", user=user)


@admin_bp.route("/config")
@login_required
def system_config():
    """System configuration and LLM model selection page."""
    _require_admin()

    from services.ai_service import AIService
    from services.whisper_service import WhisperService

    ai_health      = AIService(current_app.config).check_health()
    whisper_health = WhisperService(current_app.config).check_health()

    return render_template(
        "admin/config.html",
        ai_health=ai_health,
        whisper_health=whisper_health,
        model_profiles=current_app.config.get("MODEL_PROFILES", {}),
        active_profile=current_app.config.get("LLM_PROFILE_META", {}),
        llm_providers=current_app.config.get("LLM_PROVIDERS", {}),
        active_provider=current_app.config.get("LLM_PROVIDER_NAME", "ollama"),
    )


@admin_bp.route("/health")
@login_required
def health_check():
    """JSON health check endpoint for admin dashboard."""
    from services.ai_service import AIService
    from services.whisper_service import WhisperService

    ai_health      = AIService(current_app.config).check_health()
    whisper_health = WhisperService(current_app.config).check_health()

    from models.entity import Entity
    from models.communication import Communication
    from models.incident import Incident

    return jsonify({
        "status": "ok",
        "ai": ai_health,
        "whisper": whisper_health,
        "db": {
            "entities": Entity.query.filter_by(is_deleted=False).count(),
            "communications": Communication.query.filter_by(is_deleted=False).count(),
            "incidents": Incident.query.filter_by(is_deleted=False).count(),
        },
    })


@admin_bp.route("/audit")
@login_required
def audit_log():
    _require_admin()
    page     = request.args.get("page", 1, type=int)
    action   = request.args.get("action", "")
    username = request.args.get("username", "")
    per_page = 50

    query = AuditLog.query
    if action:
        query = query.filter(AuditLog.action.ilike(f"%{action}%"))
    if username:
        query = query.filter(AuditLog.username.ilike(f"%{username}%"))

    logs = query.order_by(AuditLog.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    return render_template("admin/audit.html", logs=logs, action=action, username=username)
