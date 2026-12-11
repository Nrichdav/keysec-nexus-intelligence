# ============================================================
# KEYSEC Nexus Intelligence — Communications Routes
# File: routes/communications.py
# ============================================================

import os
import hashlib
import logging
from pathlib import Path
from datetime import datetime
from flask import (Blueprint, render_template, redirect, url_for,
                   flash, request, current_app, abort, jsonify)
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from app import db
from models.communication import Communication, CommunicationFlag
from models.entity import Entity
from models.audit import AuditLog

logger = logging.getLogger(__name__)
comms_bp = Blueprint("comms", __name__)


def _allowed_file(filename: str, allowed: set) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed


@comms_bp.route("/")
@login_required
def index():
    page     = request.args.get("page", 1, type=int)
    search   = request.args.get("q", "").strip()
    ctype    = request.args.get("type", "")
    risk     = request.args.get("risk", "")
    flagged  = request.args.get("flagged", "")
    per_page = current_app.config.get("ITEMS_PER_PAGE", 25)

    query = Communication.query.filter_by(is_deleted=False)

    if search:
        query = query.filter(
            db.or_(
                Communication.entity_name.ilike(f"%{search}%"),
                Communication.transcript.ilike(f"%{search}%"),
                Communication.raw_text.ilike(f"%{search}%"),
                Communication.counterparty.ilike(f"%{search}%"),
            )
        )
    if ctype:
        query = query.filter_by(comm_type=ctype)
    if risk:
        query = query.filter_by(risk_level=risk)
    if flagged == "1":
        query = query.filter_by(is_flagged=True)

    comms = query.order_by(Communication.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    return render_template(
        "comms/index.html",
        comms=comms,
        search=search,
        ctype=ctype,
        risk=risk,
        flagged=flagged,
    )


@comms_bp.route("/<int:comm_id>")
@login_required
def detail(comm_id):
    comm = Communication.query.filter_by(id=comm_id, is_deleted=False).first_or_404()
    flags = comm.flags.all()
    return render_template("comms/detail.html", comm=comm, flags=flags)


@comms_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    if not current_user.can_edit():
        abort(403)

    entities = Entity.query.filter_by(is_deleted=False).order_by(Entity.display_name).all()

    if request.method == "POST":
        entity_id = request.form.get("entity_id", type=int)
        entity = db.session.get(Entity, entity_id) if entity_id else None

        comm = Communication(
            comm_type       = request.form.get("comm_type", "phone"),
            direction       = request.form.get("direction", "outbound"),
            entity_id       = entity_id,
            entity_name     = entity.display_name if entity else request.form.get("entity_name", ""),
            counterparty    = request.form.get("counterparty", "").strip() or None,
            phone_number    = request.form.get("phone_number", "").strip() or None,
            raw_text        = request.form.get("raw_text", "").strip() or None,
            notes           = request.form.get("notes", "").strip() or None,
            occurred_at     = _parse_datetime(request.form.get("occurred_at")),
            facility_id     = current_app.config.get("FACILITY_ID"),
            housing_unit    = entity.housing_unit if entity else None,
            created_by      = current_user.id,
        )

        # Handle audio file upload
        audio_file = request.files.get("audio_file")
        if audio_file and audio_file.filename:
            allowed = current_app.config.get("ALLOWED_AUDIO_EXTENSIONS", set())
            if _allowed_file(audio_file.filename, allowed):
                filename  = secure_filename(audio_file.filename)
                timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
                filename  = f"{timestamp}_{filename}"
                save_path = Path(current_app.config["UPLOAD_FOLDER"]) / "audio" / filename
                audio_file.save(str(save_path))
                comm.audio_file_path = str(save_path)
                comm.file_hash = _hash_file(save_path)
            else:
                flash("Invalid audio file type.", "danger")
                return render_template("comms/form.html", entities=entities, comm=None)

        db.session.add(comm)
        db.session.flush()

        AuditLog.log(
            action=AuditLog.ACTION_COMM_CREATE,
            user_id=current_user.id,
            username=current_user.username,
            resource_type="communication",
            resource_id=comm.id,
            description=f"Created {comm.comm_type} communication for {comm.entity_name}",
        )
        db.session.commit()

        flash("Communication logged successfully.", "success")

        # Auto-trigger analysis if audio uploaded or text provided
        if comm.audio_file_path or comm.raw_text:
            return redirect(url_for("comms.analyze", comm_id=comm.id))

        return redirect(url_for("comms.detail", comm_id=comm.id))

    return render_template("comms/form.html", entities=entities, comm=None)


@comms_bp.route("/<int:comm_id>/analyze", methods=["GET", "POST"])
@login_required
def analyze(comm_id):
    """Trigger STT transcription and AI analysis for a communication."""
    if not current_user.can_edit():
        abort(403)

    comm = Communication.query.filter_by(id=comm_id, is_deleted=False).first_or_404()

    from services.ai_service import AIService
    from services.slang_service import SlangService
    from services.whisper_service import WhisperService

    ai      = AIService(current_app.config)
    slang   = SlangService(ai)
    whisper = WhisperService(current_app.config)

    # Step 1: Transcribe audio if present and not yet transcribed
    if comm.audio_file_path and not comm.transcript:
        try:
            result = whisper.transcribe(comm.audio_file_path)
            if result["success"]:
                comm.transcript = result["text"]
                comm.language   = result.get("language", "en")
                flash(f"Audio transcribed successfully ({result['word_count']} words).", "success")
            else:
                flash(f"Transcription error: {result.get('error', 'Unknown')}", "warning")
        except Exception as e:
            logger.error(f"Whisper error for comm {comm_id}: {e}")
            flash("Transcription service error.", "danger")

    # Step 2: Analyze text for slang
    text_to_analyze = comm.transcript or comm.raw_text or ""
    if text_to_analyze:
        slang_result = slang.analyze_text(
            text_to_analyze,
            use_ai=True,
            communication_id=comm.id,
        )
        comm.slang_detected = slang_result["detection_count"] > 0
        comm.slang_summary  = slang_result["summary"]

        if slang_result["detection_count"] > 0:
            comm.is_flagged   = True
            comm.flag_reason  = slang_result["summary"]
            comm.risk_score   = max(comm.risk_score, slang_result["risk_score"])
            comm.risk_level   = slang_result["risk_level"]

    # Step 3: AI summary and threat assessment
    if text_to_analyze:
        summary_prompt = f"""Analyze this corrections facility communication and provide:
1. A 2-3 sentence factual summary
2. Key persons/items mentioned
3. Any threats, plans, or concerning content

Communication type: {comm.comm_type}
Text: {text_to_analyze[:3000]}

Respond in JSON: {{"summary": "...", "key_items": ["..."], "threat_assessment": "...", "risk_level": "none|low|medium|high|critical"}}"""

        analysis = ai.generate_json(summary_prompt, temperature=0.1)
        if analysis:
            comm.ai_summary            = analysis.get("summary", "")
            comm.ai_threat_assessment  = analysis.get("threat_assessment", "")
            if analysis.get("risk_level") in ("high", "critical"):
                comm.is_flagged = True
                comm.risk_level = analysis["risk_level"]

    from datetime import datetime, timezone
    comm.ai_analyzed_at = datetime.now(timezone.utc)

    AuditLog.log(
        action=AuditLog.ACTION_COMM_ANALYZE,
        user_id=current_user.id,
        username=current_user.username,
        resource_type="communication",
        resource_id=comm.id,
        description=f"Analyzed communication {comm.id} — slang={comm.slang_detected}",
    )
    db.session.commit()

    flash("Analysis complete.", "success")
    return redirect(url_for("comms.detail", comm_id=comm.id))


@comms_bp.route("/<int:comm_id>/review", methods=["POST"])
@login_required
def review(comm_id):
    """Mark a communication as reviewed."""
    if not current_user.can_edit():
        abort(403)
    comm = Communication.query.filter_by(id=comm_id, is_deleted=False).first_or_404()
    from datetime import datetime, timezone
    comm.reviewed    = True
    comm.reviewed_by = current_user.id
    comm.reviewed_at = datetime.now(timezone.utc)

    AuditLog.log(
        action=AuditLog.ACTION_COMM_REVIEW,
        user_id=current_user.id,
        username=current_user.username,
        resource_type="communication",
        resource_id=comm.id,
        description=f"Marked communication {comm.id} as reviewed",
    )
    db.session.commit()

    flash("Communication marked as reviewed.", "success")
    return redirect(url_for("comms.detail", comm_id=comm.id))


def _parse_datetime(value: str):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def _hash_file(path: Path) -> str:
    sha256 = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


@comms_bp.route("/upload-audio", methods=["GET", "POST"])
@login_required
def upload_audio():
    """Upload audio file for Whisper transcription."""
    if not current_user.can_edit():
        abort(403)
    if request.method == "GET":
        return render_template("comms/upload.html")

    # POST — handle upload
    if "audio_file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["audio_file"]
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400

    allowed = current_app.config.get("ALLOWED_AUDIO_EXTENSIONS", {"mp3","wav","m4a","ogg","flac","mp4"})
    if not _allowed_file(file.filename, allowed):
        return jsonify({"error": f"File type not allowed"}), 400

    # Save file
    filename  = secure_filename(file.filename)
    ts        = int(datetime.now().timestamp())
    save_name = f"{ts}_{filename}"
    save_path = Path(current_app.config["UPLOAD_FOLDER"]) / "audio" / save_name
    save_path.parent.mkdir(parents=True, exist_ok=True)
    file.save(str(save_path))

    # Hash for chain of custody
    sha256 = hashlib.sha256()
    with open(save_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
    file_hash = sha256.hexdigest()

    # Transcribe
    whisper_model = request.form.get("whisper_model", "medium")
    transcript_text = ""
    duration = 0
    word_count = 0
    processing_time = 0
    language = "en"

    try:
        from services.whisper_service import WhisperService
        cfg = dict(current_app.config)
        cfg["WHISPER_MODEL_SIZE"] = whisper_model
        ws = WhisperService(cfg)
        result = ws.transcribe(str(save_path))
        if result["success"]:
            transcript_text = result["text"]
            duration        = result["duration"]
            word_count      = result["word_count"]
            processing_time = result["processing_time"]
            language        = result["language"]
    except Exception as e:
        logger.error(f"Whisper transcription failed: {e}")
        transcript_text = f"[Transcription failed: {e}]"

    # Slang detection
    slang_result = None
    run_slang = request.form.get("run_slang") == "1"
    if run_slang and transcript_text:
        try:
            from services.ai_service import AIService
            from services.slang_service import SlangService
            ai = AIService(current_app.config)
            slang_svc = SlangService(ai)
            slang_result = slang_svc.analyze_text(transcript_text, use_ai=False)
        except Exception as e:
            logger.error(f"Slang detection failed: {e}")

    # AI analysis
    ai_analysis = ""
    run_ai = request.form.get("run_ai") == "1"
    if run_ai and transcript_text:
        try:
            from services.ai_service import AIService
            ai = AIService(current_app.config)
            ai_analysis = ai.generate(
                prompt=f"Analyze this phone call transcript for threats, contraband, or suspicious activity:\n\n{transcript_text[:3000]}",
                system="You are a corrections intelligence analyst. Be concise and factual.",
                temperature=0.2,
            )
        except Exception as e:
            logger.error(f"AI analysis failed: {e}")

    # Save communication record
    entity_id = request.form.get("entity_id", type=int)
    entity_name = ""
    if entity_id:
        e = Entity.query.get(entity_id)
        if e:
            entity_name = e.display_name

    comm = Communication(
        comm_type       = "phone",
        direction       = request.form.get("direction", "outbound"),
        entity_id       = entity_id,
        entity_name     = entity_name,
        counterparty    = request.form.get("counterparty", "").strip() or None,
        phone_number    = request.form.get("phone_number", "").strip() or None,
        transcript      = transcript_text,
        call_duration   = int(duration) if duration else None,
        language        = language,
        audio_file_path = str(save_path),
        file_hash       = file_hash,
        ai_summary      = ai_analysis or None,
        slang_detected  = bool(slang_result and slang_result.get("detection_count", 0) > 0),
        slang_summary   = slang_result.get("summary") if slang_result else None,
        risk_level      = slang_result.get("risk_level", "low") if slang_result else "low",
        risk_score      = slang_result.get("risk_score", 0.0) if slang_result else 0.0,
        is_flagged      = bool(slang_result and slang_result.get("risk_level") in ("high", "critical")),
        occurred_at     = datetime.now(),
        created_by      = current_user.id,
    )
    db.session.add(comm)
    db.session.flush()

    AuditLog.log(
        action=AuditLog.ACTION_COMM_CREATE,
        user_id=current_user.id,
        username=current_user.username,
        resource_type="communication",
        resource_id=comm.id,
        description=f"Uploaded audio and transcribed: {filename}",
    )
    db.session.commit()

    return jsonify({
        "success":         True,
        "comm_id":         comm.id,
        "transcript":      transcript_text,
        "duration":        duration,
        "word_count":      word_count,
        "processing_time": processing_time,
        "language":        language,
        "model_used":      whisper_model,
        "file_hash":       file_hash,
        "slang":           slang_result,
        "ai_analysis":     ai_analysis,
    })
