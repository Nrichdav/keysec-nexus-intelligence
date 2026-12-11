# routes/reports.py: narrative composer, review, export
import logging
from datetime import datetime, timezone
from flask import (Blueprint, render_template, redirect, url_for, flash, request,
                   abort, jsonify, current_app, Response)
from flask_login import login_required, current_user
from app import db
from models.incident import Incident, IncidentNarrative
from models.audit import AuditLog
from routes._helpers import require

logger = logging.getLogger(__name__)
reports_bp = Blueprint("reports", __name__)


def _svc():
    from services.ai_service import AIService
    from services.narrative_service import NarrativeService
    return NarrativeService(AIService(current_app.config))


@reports_bp.route("/")
@login_required
def index():
    from services.narrative_service import NarrativeService
    recent = IncidentNarrative.query.order_by(IncidentNarrative.created_at.desc()).limit(25).all()
    return render_template("reports/index.html", recent=recent, templates=NarrativeService.get_templates())


@reports_bp.route("/compose")
@login_required
@require("can_edit")
def compose():
    from services.narrative_service import NarrativeService
    incidents = Incident.query.filter_by(is_deleted=False).order_by(Incident.occurred_at.desc()).limit(200).all()
    incident = db.session.get(Incident, request.args.get("incident_id", type=int)) if request.args.get("incident_id") else None
    return render_template("reports/compose.html", incidents=incidents, incident=incident,
                           templates=NarrativeService.get_templates(),
                           selected_template=request.args.get("template", "initial_report"))


@reports_bp.route("/generate", methods=["POST"])
@login_required
@require("can_edit")
def generate():
    from services.narrative_service import NARRATIVE_TEMPLATES
    d = request.get_json(silent=True) or {}
    inc = db.session.get(Incident, d.get("incident_id")) if str(d.get("incident_id", "")).isdigit() else None
    if not inc or inc.is_deleted:
        return jsonify(error="Incident not found"), 404
    tname = d.get("template", "initial_report")
    if tname not in NARRATIVE_TEMPLATES:
        return jsonify(error="Unknown template"), 400
    res = _svc().generate(inc, template_name=tname, additional_context=(d.get("context") or "")[:4000] or None)
    if not res.get("success"):
        return jsonify(error=res.get("error", "Generation failed")), 502
    n = IncidentNarrative(incident_id=inc.id, narrative_type=tname, narrative_template=tname,
                          title=res["template_display"], content=res["content"],
                          ai_model_used=res["model_used"], ai_prompt_hash=res["prompt_hash"],
                          generation_time=res["generation_time"], status="draft",
                          generated_by=current_user.id)
    db.session.add(n)
    db.session.flush()
    AuditLog.log(action=AuditLog.ACTION_NARRATIVE_GEN, user_id=current_user.id,
                 username=current_user.username, ip_address=request.remote_addr,
                 resource_type="narrative", resource_id=n.id, description=f"Narrative generated ({tname})")
    db.session.commit()
    return jsonify(success=True, narrative_id=n.id, content=res["content"], model_used=res["model_used"],
                   generation_time=res["generation_time"], word_count=res["word_count"])


@reports_bp.route("/improve", methods=["POST"])
@login_required
@require("can_edit")
def improve():
    d = request.get_json(silent=True) or {}
    content, feedback = (d.get("content") or "")[:50000], (d.get("feedback") or "")[:4000]
    if not content or not feedback:
        return jsonify(success=False, error="content and feedback are required"), 400
    try:
        out = _svc().improve_narrative(content, feedback, d.get("template"))
    except TypeError:
        out = _svc().improve_narrative(content, feedback)
    except Exception as e:
        logger.error("improve failed: %s", e)
        return jsonify(success=False, error="AI service unavailable"), 502
    return jsonify(success=True, content=out)


@reports_bp.route("/save", methods=["POST"])
@login_required
@require("can_edit")
def save():
    d = request.get_json(silent=True) or {}
    n = db.session.get(IncidentNarrative, d.get("narrative_id")) if str(d.get("narrative_id", "")).isdigit() else None
    if not n:
        return jsonify(success=False, error="Narrative not found"), 404
    if n.status == "approved":
        return jsonify(success=False, error="Approved narratives are locked"), 409
    n.content_edited = (d.get("content") or "")[:100000]
    n.status = "pending_review"
    db.session.commit()
    return jsonify(success=True)


@reports_bp.route("/narrative/<int:narrative_id>")
@login_required
def view_narrative(narrative_id):
    n = db.session.get(IncidentNarrative, narrative_id) or abort(404)
    return render_template("reports/narrative_view.html", narrative=n)


@reports_bp.route("/narrative/<int:narrative_id>/approve", methods=["POST"])
@login_required
@require("can_approve")
def approve_narrative(narrative_id):
    n = db.session.get(IncidentNarrative, narrative_id) or abort(404)
    n.status = "approved"
    n.approved_by = current_user.id
    n.approved_at = datetime.now(timezone.utc)
    AuditLog.log(action=AuditLog.ACTION_NARRATIVE_APPROVE, user_id=current_user.id,
                 username=current_user.username, ip_address=request.remote_addr,
                 resource_type="narrative", resource_id=n.id, description="Narrative approved")
    db.session.commit()
    flash("Narrative approved.", "success")
    return redirect(url_for("reports.view_narrative", narrative_id=n.id))


@reports_bp.route("/narrative/<int:narrative_id>/export/<fmt>")
@login_required
def export_narrative(narrative_id, fmt):
    from services.export_service import ExportService
    n = db.session.get(IncidentNarrative, narrative_id) or abort(404)
    if n.status != "approved":
        abort(403)
    svc = ExportService(current_app.config)
    ref = f"narrative-{n.id}"
    if fmt == "pdf":
        data, mime = svc.narrative_to_pdf(n), "application/pdf"
    elif fmt == "docx":
        data, mime = svc.narrative_to_docx(n), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif fmt == "txt":
        data, mime = svc.narrative_to_txt(n), "text/plain; charset=utf-8"
    else:
        abort(404)
    n.exported_at, n.export_format = datetime.now(timezone.utc), fmt
    AuditLog.log(action=AuditLog.ACTION_NARRATIVE_EXPORT, user_id=current_user.id,
                 username=current_user.username, ip_address=request.remote_addr,
                 resource_type="narrative", resource_id=n.id, description=f"Exported as {fmt}")
    db.session.commit()
    return Response(data, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{ref}.{fmt}"'})
