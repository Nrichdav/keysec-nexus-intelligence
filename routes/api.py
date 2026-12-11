# ============================================================
# KEYSEC Nexus Intelligence — JSON API Routes
# File: routes/api.py
# ============================================================
# Lightweight JSON API for async frontend calls (HTMX / fetch).
# All endpoints require authentication.
# ============================================================

from flask import Blueprint, jsonify, request, current_app
from flask_login import login_required, current_user
from app import db

api_bp = Blueprint("api", __name__)


@api_bp.route("/status")
@login_required
def status():
    return jsonify({"status": "ok", "user": current_user.username})


@api_bp.route("/entities/search")
@login_required
def entities_search():
    """Quick entity search for autocomplete inputs."""
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify([])

    from models.entity import Entity
    results = (
        Entity.query
        .filter(
            db.or_(
                Entity.display_name.ilike(f"%{q}%"),
                Entity.doc_number.ilike(f"%{q}%"),
            ),
            Entity.is_deleted == False,
        )
        .limit(15)
        .all()
    )

    return jsonify([
        {
            "id":           e.id,
            "display_name": e.display_name,
            "doc_number":   e.doc_number or "",
            "entity_type":  e.entity_type,
            "risk_level":   e.risk_level,
            "housing_unit": e.housing_unit or "",
        }
        for e in results
    ])


@api_bp.route("/slang/analyze", methods=["POST"])
@login_required
def analyze_slang():
    """Quick slang analysis for a text snippet."""
    data = request.get_json()
    text = (data or {}).get("text", "").strip()

    if not text:
        return jsonify({"error": "No text provided"}), 400

    from services.ai_service import AIService
    from services.slang_service import SlangService

    ai    = AIService(current_app.config)
    slang = SlangService(ai)
    result = slang.analyze_text(text, use_ai=False)  # No AI for quick checks

    return jsonify(result)


@api_bp.route("/nexus/stats")
@login_required
def nexus_stats():
    """Return quick nexus graph statistics."""
    from services.nexus_engine import NexusEngine
    engine = NexusEngine(current_app.config).build_graph()
    return jsonify(engine.get_stats())


@api_bp.route("/dashboard/counts")
@login_required
def dashboard_counts():
    """Return live dashboard counts for polling."""
    from models.entity import Entity
    from models.communication import Communication
    from models.incident import Incident

    return jsonify({
        "high_risk_entities": Entity.query.filter(
            Entity.risk_level.in_(["high", "critical"]),
            Entity.is_deleted == False
        ).count(),
        "open_incidents": Incident.query.filter_by(status="open", is_deleted=False).count(),
        "flagged_unreviewed": Communication.query.filter_by(
            is_flagged=True, reviewed=False, is_deleted=False
        ).count(),
    })


@api_bp.route("/jobs/<job_id>")
@login_required
def job_status(job_id):
    """Poll background job status."""
    from services.job_queue import get
    job = get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job.to_dict())


@api_bp.route("/comms/<int:comm_id>/status")
@login_required
def comm_status(comm_id):
    """Poll transcription status for a communication record."""
    from models.communication import Communication
    comm = db.session.get(Communication, comm_id)
    if not comm:
        return jsonify({"error": "Not found"}), 404

    notes = comm.notes or ""

    if notes == "complete":
        return jsonify({
            "status":       "complete",
            "comm_id":      comm.id,
            "transcript":   comm.transcript,
            "ai_analysis":  comm.ai_summary or "",
            "language":     comm.language or "en",
            "duration":     comm.call_duration,
            "slang_detected": comm.slang_detected,
            "slang_summary":  comm.slang_summary,
            "risk_level":   comm.risk_level,
        })
    elif notes.startswith("error:"):
        return jsonify({"status": "error", "message": notes[6:]})
    elif notes.startswith("processing:"):
        step = notes.split(":")[1]
        steps = {"transcription": 30, "slang": 65, "ai": 80}
        return jsonify({
            "status":   "processing",
            "step":     step,
            "progress": steps.get(step, 20),
            "message":  f"Running {step}...",
        })
    else:
        return jsonify({"status": "processing", "progress": 10, "message": "Starting..."})
