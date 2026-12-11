# ============================================================
# KEYSEC Nexus Intelligence — User Model
# File: models/user.py
# ============================================================
# CJIS-compliant user accounts with role-based access control.
# Roles: admin | analyst | supervisor | read_only
# ============================================================

from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db


class User(UserMixin, db.Model):
    """
    Platform user account.
    Supports CJIS-required audit fields: last login, failed attempts,
    account lock, and password change tracking.
    """
    __tablename__ = "users"

    id            = db.Column(db.Integer, primary_key=True)
    username      = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email         = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name     = db.Column(db.String(128), nullable=False)
    badge_number  = db.Column(db.String(32), nullable=True)
    department    = db.Column(db.String(64), nullable=True)

    # --- Role-Based Access Control ---
    # admin      : full access including user management
    # analyst    : full intel access, no user management
    # supervisor : read + approve narratives
    # read_only  : view only, no edits
    role          = db.Column(db.String(32), default="analyst", nullable=False)

    # --- Account State ---
    is_active         = db.Column(db.Boolean, default=True, nullable=False)
    is_locked         = db.Column(db.Boolean, default=False, nullable=False)
    failed_login_count = db.Column(db.Integer, default=0)
    locked_at         = db.Column(db.DateTime, nullable=True)

    # --- CJIS Compliance Fields ---
    last_login_at       = db.Column(db.DateTime, nullable=True)
    last_login_ip       = db.Column(db.String(45), nullable=True)
    password_changed_at = db.Column(db.DateTime, nullable=True)
    must_change_password = db.Column(db.Boolean, default=True)  # Force on first login

    # --- Timestamps ---
    created_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                            onupdate=lambda: datetime.now(timezone.utc))

    # --- Relationships ---
    # foreign_keys must be explicit — AuditLog has multiple FK columns pointing to users
    audit_logs    = db.relationship("AuditLog", back_populates="user",
                                    lazy="dynamic", cascade="all, delete-orphan",
                                    foreign_keys="[AuditLog.user_id]")

    # --- Role Constants ---
    ROLES = {
        "admin":     "Administrator",
        "analyst":   "Intelligence Analyst",
        "supervisor": "Supervisor",
        "read_only": "Read Only",
    }

    def set_password(self, password: str) -> None:
        """Hash and store password. Uses Werkzeug's scrypt by default."""
        self.password_hash = generate_password_hash(password)
        self.password_changed_at = datetime.now(timezone.utc)
        # NOTE: callers decide must_change_password (a change-password flow clears it;
        # admin-created and seeded accounts keep it set).

    def check_password(self, password: str) -> bool:
        """Verify password against stored hash."""
        return check_password_hash(self.password_hash, password)

    def record_login(self, ip: str) -> None:
        """Update login tracking fields after successful auth."""
        self.last_login_at = datetime.now(timezone.utc)
        self.last_login_ip = ip
        self.failed_login_count = 0
        self.is_locked = False

    def record_failed_login(self, max_attempts: int = 5) -> None:
        """Increment failed login counter and lock if threshold reached."""
        self.failed_login_count += 1
        if self.failed_login_count >= max_attempts:
            self.is_locked = True
            self.locked_at = datetime.now(timezone.utc)

    def has_role(self, *roles) -> bool:
        """Check if user has any of the specified roles."""
        return self.role in roles

    def can_edit(self) -> bool:
        return self.role in ("admin", "analyst")

    def can_admin(self) -> bool:
        return self.role == "admin"

    def can_approve(self) -> bool:
        return self.role in ("admin", "supervisor")

    @property
    def role_display(self) -> str:
        return self.ROLES.get(self.role, self.role)

    def __repr__(self) -> str:
        return f"<User {self.username} [{self.role}]>"
