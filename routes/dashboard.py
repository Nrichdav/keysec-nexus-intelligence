# ============================================================
# KEYSEC Nexus Intelligence — Dashboard Routes
# File: routes/dashboard.py
# ============================================================

from flask import Blueprint, render_template
from flask_login import login_required, current_user
from app import db
from models.entity import Entity
from models.communication import Communication
from models.incident import Incident
from models.audit import AuditLog

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
@login_required
def index():
    # Summary counts
    stats = {
        "total_entities":       Entity.query.filter_by(is_deleted=False).count(),
        "high_risk_entities":   Entity.query.filter(
                                    Entity.risk_level.in_(["high", "critical"]),
                                    Entity.is_deleted == False
                                ).count(),
        "open_incidents":       Incident.query.filter_by(status="open", is_deleted=False).count(),
        "flagged_comms":        Communication.query.filter_by(is_flagged=True, is_deleted=False).count(),
        "unreviewed_comms":     Communication.query.filter_by(reviewed=False, is_deleted=False).count(),
    }

    # Recent incidents
    recent_incidents = (
        Incident.query
        .filter_by(is_deleted=False)
        .order_by(Incident.created_at.desc())
        .limit(8)
        .all()
    )

    # Recent flagged communications
    flagged_comms = (
        Communication.query
        .filter_by(is_flagged=True, reviewed=False, is_deleted=False)
        .order_by(Communication.created_at.desc())
        .limit(8)
        .all()
    )

    # High-risk entities
    high_risk = (
        Entity.query
        .filter(
            Entity.risk_level.in_(["high", "critical"]),
            Entity.is_deleted == False
        )
        .order_by(Entity.risk_score.desc())
        .limit(10)
        .all()
    )

    # Recent audit log (for admin/supervisor)
    recent_audit = []
    if current_user.has_role("admin", "supervisor"):
        recent_audit = (
            AuditLog.query
            .order_by(AuditLog.created_at.desc())
            .limit(15)
            .all()
        )

    return render_template(
        "dashboard/index.html",
        stats=stats,
        recent_incidents=recent_incidents,
        flagged_comms=flagged_comms,
        high_risk=high_risk,
        recent_audit=recent_audit,
    )
