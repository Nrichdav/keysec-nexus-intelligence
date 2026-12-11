# routes/incidents.py: incident CRUD and narrative generation/approval
import json
import logging
from datetime import datetime, timezone
from flask import (Blueprint, render_template, redirect, url_for, flash,
                   request, abort, current_app)
from flask_login import login_required, current_user
from app import db
from models.incident import Incident, IncidentNarrative
from models.entity import Entity
from models.audit import AuditLog
from routes._helpers import require, parse_ids, load_ids

logger = logging.getLogger(__name__)
incidents_bp = Blueprint("incidents", __name__)

SEVERITIES = {"critical", "high", "medium", "low"}
STATUSES = {"open", "under_review", "pending_approval", "closed", "referred"}


def _get_incident(incident_id):
    inc = db.session.get(Incident, incident_id)
    if not inc or inc.is_deleted:
        abort(404)
    return inc


@incidents_bp.route("/")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    search = request.args.get("q", "").strip()
    severity = request.args.get("severity", "")
    status = request.args.get("status", "")
    q = Incident.query.filter_by(is_deleted=False)
    if search:
        like = f"%{search}%"
        q = q.filter(db.or_(Incident.title.ilike(like),
                            Incident.incident_number.ilike(like),
                            Incident.housing_unit.ilike(like)))
    if severity in SEVERITIES:
        q = q.filter_by(severity=severity)
    if status in STATUSES:
        q = q.filter_by(status=status)
    incidents = q.order_by(Incident.occurred_at.desc()).paginate(page=page, per_page=25, error_out=False)
    return render_template("incidents/index.html", incidents=incidents, search=search,
                           severity=severity, status=status)


@incidents_bp.route("/new", methods=["GET", "POST"])
@login_required
@require("can_edit")
def create():
    entities = Entity.query.filter_by(is_deleted=False).order_by(Entity.display_name).all()
    if request.method == "POST":
        f = request.form
        title = f.get("title", "").strip()[:256]
        itype = f.get("incident_type", "").strip()[:64]
        severity = f.get("severity", "medium")
        try:
            occurred = datetime.fromisoformat(f.get("occurred_at", ""))
        except ValueError:
            occurred = None
        if not title or not itype or not occurred or severity not in SEVERITIES:
            flash("Title, type, severity and a valid date/time are required.", "danger")
            return render_template("incidents/form.html", entities=entities), 400
        valid = {e.id for e in entities}
        subjects = [i for i in parse_ids(f.getlist("subject_entity_ids")) if i in valid]
        inc = Incident(
            incident_number=f"TMP-{datetime.now(timezone.utc).timestamp()}",
            incident_type=itype, severity=severity, title=title,
            description=f.get("description", "").strip()[:20000],
            housing_unit=f.get("housing_unit", "").strip()[:64] or None,
            location_detail=f.get("location_detail", "").strip()[:128] or None,
            occurred_at=occurred,
            facility_id=current_app.config.get("FACILITY_ID") or None,
            subject_entity_ids=json.dumps(subjects),
            is_prea=bool(f.get("is_prea")),
            is_use_of_force=bool(f.get("is_use_of_force")),
            is_gang_related=bool(f.get("is_gang_related")),
            created_by=current_user.id,
        )
        db.session.add(inc)
        db.session.flush()
        inc.generate_incident_number(current_app.config.get("FACILITY_ID") or "UNK")
        AuditLog.log(action=AuditLog.ACTION_INCIDENT_CREATE, user_id=current_user.id,
                     username=current_user.username, ip_address=request.remote_addr,
                     resource_type="incident", resource_id=inc.id,
                     resource_ref=inc.incident_number, description=f"Incident created: {title}")
        db.session.commit()
        flash("Incident created.", "success")
        return redirect(url_for("incidents.detail", incident_id=inc.id))
    return render_template("incidents/form.html", entities=entities)


@incidents_bp.route("/<int:incident_id>")
@login_required
def detail(incident_id):
    from services.narrative_service import NARRATIVE_TEMPLATES
    inc = _get_incident(incident_id)
    ids = load_ids(inc.subject_entity_ids)
    subjects = Entity.query.filter(Entity.id.in_(ids)).all() if ids else []
    narratives = inc.narratives.order_by(IncidentNarrative.created_at.desc()).all()
    return render_template("incidents/detail.html", incident=inc, subjects=subjects,
                           narratives=narratives, templates=list(NARRATIVE_TEMPLATES.items()))


@incidents_bp.route("/<int:incident_id>/narrative", methods=["POST"])
@login_required
@require("can_edit")
def generate_narrative(incident_id):
    from services.ai_service import AIService
    from services.narrative_service import NarrativeService, NARRATIVE_TEMPLATES
    from models.communication import Communication
    inc = _get_incident(incident_id)
    tname = request.form.get("template_name", "initial_report")
    if tname not in NARRATIVE_TEMPLATES:
        flash("Unknown narrative template.", "danger")
        return redirect(url_for("incidents.detail", incident_id=inc.id))
    ids = load_ids(inc.subject_entity_ids)
    entities = Entity.query.filter(Entity.id.in_(ids)).all() if ids else []
    cids = load_ids(inc.related_comm_ids)
    comms = Communication.query.filter(Communication.id.in_(cids)).all() if cids else []
    svc = NarrativeService(AIService(current_app.config))
    res = svc.generate(inc, template_name=tname,
                       additional_context=request.form.get("additional_context", "")[:4000] or None,
                       communications=comms, entities=entities)
    if not res.get("success"):
        flash(f"Narrative generation failed: {res.get('error', 'unknown error')}", "danger")
        return redirect(url_for("incidents.detail", incident_id=inc.id))
    n = IncidentNarrative(
        incident_id=inc.id, narrative_type=tname, narrative_template=tname,
        title=res["template_display"], content=res["content"],
        ai_model_used=res["model_used"], ai_prompt_hash=res["prompt_hash"],
        generation_time=res["generation_time"], status="draft", generated_by=current_user.id)
    db.session.add(n)
    db.session.flush()
    AuditLog.log(action=AuditLog.ACTION_NARRATIVE_GEN, user_id=current_user.id,
                 username=current_user.username, ip_address=request.remote_addr,
                 resource_type="narrative", resource_id=n.id, resource_ref=inc.incident_number,
                 description=f"Narrative generated ({tname}) by {res['model_used']}")
    db.session.commit()
    return redirect(url_for("incidents.view_narrative", narrative_id=n.id))


@incidents_bp.route("/narrative/<int:narrative_id>")
@login_required
def view_narrative(narrative_id):
    n = db.session.get(IncidentNarrative, narrative_id) or abort(404)
    return render_template("incidents/narrative.html", narrative=n, incident=n.incident)


@incidents_bp.route("/narrative/<int:narrative_id>/approve", methods=["POST"])
@login_required
@require("can_approve")
def approve_narrative(narrative_id):
    n = db.session.get(IncidentNarrative, narrative_id) or abort(404)
    if n.status == "approved":
        flash("Narrative is already approved.", "info")
        return redirect(url_for("incidents.view_narrative", narrative_id=n.id))
    edited = request.form.get("edited_content", "").strip()
    if edited and edited != n.content:
        n.content_edited = edited[:100000]
    n.status = "approved"
    n.approved_by = current_user.id
    n.approved_at = datetime.now(timezone.utc)
    AuditLog.log(action=AuditLog.ACTION_NARRATIVE_APPROVE, user_id=current_user.id,
                 username=current_user.username, ip_address=request.remote_addr,
                 resource_type="narrative", resource_id=n.id, description="Narrative approved")
    db.session.commit()
    flash("Narrative approved.", "success")
    return redirect(url_for("incidents.view_narrative", narrative_id=n.id))
