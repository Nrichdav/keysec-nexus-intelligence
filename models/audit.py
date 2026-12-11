# ============================================================
# KEYSEC Nexus Intelligence — Audit Log Model
# File: models/audit.py
# ============================================================
# CJIS-compliant audit trail. Every significant action in
# the system is logged here for accountability and compliance.
# Records are immutable — no updates, no deletes.
# ============================================================

from datetime import datetime, timezone
from app import db


class AuditLog(db.Model):
    """
    Immutable audit log entry.
    Written on every significant system action.
    CJIS requirement: retain for minimum 1 year.

    DO NOT add update/delete operations on this model.
    Audit records must be append-only.
    """
    __tablename__ = "audit_logs"

    id           = db.Column(db.Integer, primary_key=True)

    # --- Who ---
    user_id      = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    username     = db.Column(db.String(64), nullable=True)      # Denormalized — user may be deleted
    ip_address   = db.Column(db.String(45), nullable=True)
    user_agent   = db.Column(db.String(256), nullable=True)

    # --- What ---
    action       = db.Column(db.String(64), nullable=False, index=True)
    # Action constants (see ACTION_* below):
    # auth.login | auth.logout | auth.failed | auth.locked
    # entity.create | entity.update | entity.delete | entity.view
    # comm.create | comm.analyze | comm.flag | comm.review
    # incident.create | incident.update | incident.approve
    # narrative.generate | narrative.approve | narrative.export
    # nexus.query | slang.detect | admin.config_change
    # user.create | user.update | user.delete | user.password_change
    # export.pdf | export.docx | export.csv
    # system.startup | system.error | system.backup

    # --- Target Object ---
    resource_type = db.Column(db.String(32), nullable=True)      # entity|comm|incident|user|etc.
    resource_id   = db.Column(db.Integer, nullable=True)
    resource_ref  = db.Column(db.String(128), nullable=True)     # Human-readable ref

    # --- Detail ---
    description  = db.Column(db.Text, nullable=True)
    detail_json  = db.Column(db.Text, nullable=True)             # JSON: before/after states, params
    status       = db.Column(db.String(16), default="success")   # success | failure | warning

    # --- Timestamp (always UTC) ---
    created_at   = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                              nullable=False, index=True)

    # --- Relationships ---
    user = db.relationship("User", back_populates="audit_logs")

    # --------------------------------------------------------
    # Action Constants — use these everywhere, never raw strings
    # --------------------------------------------------------
    ACTION_AUTH_LOGIN        = "auth.login"
    ACTION_AUTH_LOGOUT       = "auth.logout"
    ACTION_AUTH_FAILED       = "auth.failed"
    ACTION_AUTH_LOCKED       = "auth.locked"

    ACTION_ENTITY_CREATE     = "entity.create"
    ACTION_ENTITY_UPDATE     = "entity.update"
    ACTION_ENTITY_DELETE     = "entity.delete"
    ACTION_ENTITY_VIEW       = "entity.view"

    ACTION_COMM_CREATE       = "comm.create"
    ACTION_COMM_ANALYZE      = "comm.analyze"
    ACTION_COMM_FLAG         = "comm.flag"
    ACTION_COMM_REVIEW       = "comm.review"

    ACTION_INCIDENT_CREATE   = "incident.create"
    ACTION_INCIDENT_UPDATE   = "incident.update"
    ACTION_INCIDENT_APPROVE  = "incident.approve"

    ACTION_NARRATIVE_GEN     = "narrative.generate"
    ACTION_NARRATIVE_APPROVE = "narrative.approve"
    ACTION_NARRATIVE_EXPORT  = "narrative.export"

    ACTION_NEXUS_QUERY       = "nexus.query"
    ACTION_SLANG_DETECT      = "slang.detect"

    ACTION_USER_CREATE       = "user.create"
    ACTION_USER_UPDATE       = "user.update"
    ACTION_USER_DELETE       = "user.delete"
    ACTION_USER_PASSWD       = "user.password_change"

    ACTION_EXPORT_PDF        = "export.pdf"
    ACTION_EXPORT_DOCX       = "export.docx"
    ACTION_EXPORT_CSV        = "export.csv"

    ACTION_SYSTEM_START      = "system.startup"
    ACTION_SYSTEM_ERROR      = "system.error"
    ACTION_CONFIG_CHANGE     = "admin.config_change"

    @classmethod
    def log(
        cls,
        action: str,
        user_id: int = None,
        username: str = None,
        ip_address: str = None,
        resource_type: str = None,
        resource_id: int = None,
        resource_ref: str = None,
        description: str = None,
        detail_json: str = None,
        status: str = "success",
    ) -> "AuditLog":
        """
        Factory method: create and flush an audit log entry.
        Call this from route handlers and services.

        Example:
            AuditLog.log(
                action=AuditLog.ACTION_ENTITY_CREATE,
                user_id=current_user.id,
                username=current_user.username,
                resource_type="entity",
                resource_id=entity.id,
                resource_ref=entity.display_name,
                description=f"Created entity {entity.display_name}",
            )
        """
        entry = cls(
            action=action,
            user_id=user_id,
            username=username,
            ip_address=ip_address,
            resource_type=resource_type,
            resource_id=resource_id,
            resource_ref=resource_ref,
            description=description,
            detail_json=detail_json,
            status=status,
        )
        db.session.add(entry)
        # Use flush (not commit) so the caller controls the transaction
        db.session.flush()
        return entry

    def __repr__(self) -> str:
        return (
            f"<AuditLog {self.action} | "
            f"user={self.username} | "
            f"{self.created_at.isoformat()}>"
        )
