# ============================================================
# KEYSEC Nexus Intelligence — Entity Routes
# File: routes/entities.py
# ============================================================

import json
import logging
from datetime import datetime
from flask import (Blueprint, render_template, redirect, url_for,
                   flash, request, current_app, abort)
from flask_login import login_required, current_user
from app import db
from models.entity import Entity, EntityAlias, EntityTag
from models.audit import AuditLog

logger = logging.getLogger(__name__)
entities_bp = Blueprint("entities", __name__)


@entities_bp.route("/")
@login_required
def index():
    page     = request.args.get("page", 1, type=int)
    search   = request.args.get("q", "").strip()
    etype    = request.args.get("type", "")
    risk     = request.args.get("risk", "")
    per_page = current_app.config.get("ITEMS_PER_PAGE", 25)

    query = Entity.query.filter_by(is_deleted=False)

    if search:
        query = query.filter(
            db.or_(
                Entity.display_name.ilike(f"%{search}%"),
                Entity.doc_number.ilike(f"%{search}%"),
                Entity.housing_unit.ilike(f"%{search}%"),
                Entity.gang_affiliation.ilike(f"%{search}%"),
            )
        )
    if etype:
        query = query.filter_by(entity_type=etype)
    if risk:
        query = query.filter_by(risk_level=risk)

    entities = query.order_by(Entity.risk_score.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    return render_template(
        "entities/index.html",
        entities=entities,
        search=search,
        etype=etype,
        risk=risk,
    )


@entities_bp.route("/<int:entity_id>")
@login_required
def detail(entity_id):
    entity = Entity.query.filter_by(id=entity_id, is_deleted=False).first_or_404()

    # Log view
    AuditLog.log(
        action=AuditLog.ACTION_ENTITY_VIEW,
        user_id=current_user.id,
        username=current_user.username,
        resource_type="entity",
        resource_id=entity.id,
        resource_ref=entity.display_name,
        description=f"Viewed entity {entity.display_name} (DOC#{entity.doc_number})",
    )
    db.session.commit()

    # Recent communications
    recent_comms = (
        entity.communications
        .filter_by(is_deleted=False)
        .order_by(db.text("created_at DESC"))
        .limit(10)
        .all()
    )

    # Links
    links_from = entity.links_from.filter_by(is_active=True).all()
    links_to   = entity.links_to.filter_by(is_active=True).all()
    aliases    = entity.aliases.all()
    tags       = entity.tags.all()

    return render_template(
        "entities/detail.html",
        entity=entity,
        recent_comms=recent_comms,
        links_from=links_from,
        links_to=links_to,
        aliases=aliases,
        tags=tags,
    )


@entities_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    if not current_user.can_edit():
        abort(403)

    if request.method == "POST":
        entity = Entity(
            entity_type   = request.form.get("entity_type", "inmate"),
            first_name    = request.form.get("first_name", "").strip() or None,
            last_name     = request.form.get("last_name", "").strip() or None,
            middle_name   = request.form.get("middle_name", "").strip() or None,
            display_name  = request.form.get("display_name", "").strip(),
            doc_number    = request.form.get("doc_number", "").strip() or None,
            housing_unit  = request.form.get("housing_unit", "").strip() or None,
            facility_id   = request.form.get("facility_id", "").strip() or None,
            classification = request.form.get("classification", "").strip() or None,
            gang_affiliation = request.form.get("gang_affiliation", "").strip() or None,
            risk_score    = float(request.form.get("risk_score", 0.0)),
            notes         = request.form.get("notes", "").strip() or None,
            created_by    = current_user.id,
        )
        entity.update_risk_level()

        # Handle phone numbers (comma separated)
        phones = request.form.get("phone_numbers", "").strip()
        if phones:
            entity.phone_numbers = json.dumps(
                [p.strip() for p in phones.split(",") if p.strip()]
            )

        db.session.add(entity)
        db.session.flush()  # Get ID before aliases

        # Handle aliases
        alias_input = request.form.get("aliases", "").strip()
        if alias_input:
            for alias in alias_input.split(","):
                alias = alias.strip()
                if alias:
                    db.session.add(EntityAlias(
                        entity_id=entity.id,
                        alias=alias,
                        alias_type="nickname",
                        source="manual",
                    ))

        AuditLog.log(
            action=AuditLog.ACTION_ENTITY_CREATE,
            user_id=current_user.id,
            username=current_user.username,
            resource_type="entity",
            resource_id=entity.id,
            resource_ref=entity.display_name,
            description=f"Created entity: {entity.display_name} (DOC#{entity.doc_number})",
        )
        db.session.commit()

        flash(f"Entity '{entity.display_name}' created successfully.", "success")
        return redirect(url_for("entities.detail", entity_id=entity.id))

    return render_template("entities/form.html", entity=None, action="create")


@entities_bp.route("/<int:entity_id>/edit", methods=["GET", "POST"])
@login_required
def edit(entity_id):
    if not current_user.can_edit():
        abort(403)

    entity = Entity.query.filter_by(id=entity_id, is_deleted=False).first_or_404()

    if request.method == "POST":
        entity.entity_type    = request.form.get("entity_type", entity.entity_type)
        entity.first_name     = request.form.get("first_name", "").strip() or None
        entity.last_name      = request.form.get("last_name", "").strip() or None
        entity.middle_name    = request.form.get("middle_name", "").strip() or None
        entity.display_name   = request.form.get("display_name", "").strip()
        entity.doc_number     = request.form.get("doc_number", "").strip() or None
        entity.housing_unit   = request.form.get("housing_unit", "").strip() or None
        entity.facility_id    = request.form.get("facility_id", "").strip() or None
        entity.classification = request.form.get("classification", "").strip() or None
        entity.gang_affiliation = request.form.get("gang_affiliation", "").strip() or None
        entity.risk_score     = float(request.form.get("risk_score", entity.risk_score))
        entity.notes          = request.form.get("notes", "").strip() or None
        entity.updated_by     = current_user.id
        entity.update_risk_level()

        phones = request.form.get("phone_numbers", "").strip()
        if phones:
            entity.phone_numbers = json.dumps(
                [p.strip() for p in phones.split(",") if p.strip()]
            )

        AuditLog.log(
            action=AuditLog.ACTION_ENTITY_UPDATE,
            user_id=current_user.id,
            username=current_user.username,
            resource_type="entity",
            resource_id=entity.id,
            resource_ref=entity.display_name,
            description=f"Updated entity: {entity.display_name}",
        )
        db.session.commit()

        flash(f"Entity '{entity.display_name}' updated.", "success")
        return redirect(url_for("entities.detail", entity_id=entity.id))

    return render_template("entities/form.html", entity=entity, action="edit")


@entities_bp.route("/<int:entity_id>/delete", methods=["POST"])
@login_required
def delete(entity_id):
    if not current_user.can_admin():
        abort(403)

    entity = Entity.query.filter_by(id=entity_id, is_deleted=False).first_or_404()
    entity.is_deleted = True
    entity.updated_by = current_user.id

    AuditLog.log(
        action=AuditLog.ACTION_ENTITY_DELETE,
        user_id=current_user.id,
        username=current_user.username,
        resource_type="entity",
        resource_id=entity.id,
        resource_ref=entity.display_name,
        description=f"Soft-deleted entity: {entity.display_name}",
    )
    db.session.commit()

    flash(f"Entity '{entity.display_name}' deleted.", "warning")
    return redirect(url_for("entities.index"))


@entities_bp.route("/<int:entity_id>/timeline")
@login_required
def timeline(entity_id):
    """Intelligence timeline for a single entity."""
    entity = Entity.query.filter_by(id=entity_id, is_deleted=False).first_or_404()

    from models.communication import Communication
    from models.incident import Incident
    from flask import url_for

    events = []

    # Communications
    comms = (Communication.query
             .filter_by(entity_id=entity_id, is_deleted=False)
             .order_by(Communication.occurred_at.desc()).all())
    for c in comms:
        events.append({
            "type":        "communication",
            "title":       f"{c.comm_type.upper()} — {c.counterparty or c.phone_number or 'Unknown'}",
            "description": c.ai_summary or c.transcript[:120] if c.transcript else "",
            "date":        c.occurred_at or c.created_at,
            "severity":    c.risk_level,
            "link":        url_for("comms.detail", comm_id=c.id),
        })

    # Incidents — where entity is a subject
    import json as _json
    all_incidents = Incident.query.filter_by(is_deleted=False).all()
    for inc in all_incidents:
        subject_ids = []
        try:
            subject_ids = _json.loads(inc.subject_entity_ids or "[]")
        except Exception:
            pass
        if entity_id in subject_ids:
            events.append({
                "type":        "incident",
                "title":       f"{inc.incident_number} — {inc.title}",
                "description": inc.description[:120] if inc.description else "",
                "date":        inc.occurred_at,
                "severity":    inc.severity,
                "link":        url_for("incidents.detail", incident_id=inc.id),
            })

    # Sort by date descending
    events.sort(key=lambda x: x["date"] if x["date"] else datetime.min, reverse=True)

    return render_template("entities/timeline.html", entity=entity, events=events)


@entities_bp.route("/import", methods=["GET"])
@login_required
def import_page():
    return render_template("entities/import.html", result=None)


@entities_bp.route("/import/csv", methods=["POST"])
@login_required
def import_csv():
    """Import entities from a CSV file."""
    if not current_user.can_edit():
        abort(403)

    if "csv_file" not in request.files:
        flash("No file uploaded.", "danger")
        return render_template("entities/import.html", result=None)

    file = request.files["csv_file"]
    source_system = request.form.get("source_system", "generic")
    entity_type   = request.form.get("entity_type", "inmate")
    skip_dups     = bool(request.form.get("skip_duplicates"))

    import csv, io
    content = file.read().decode("utf-8-sig", errors="replace")
    reader  = csv.DictReader(io.StringIO(content))

    # Normalize headers to lowercase
    result = {"total": 0, "imported": 0, "skipped": 0, "errors": []}

    for i, row in enumerate(reader, start=2):
        result["total"] += 1
        row = {k.lower().strip(): v.strip() for k, v in row.items()}

        try:
            doc_num = row.get("doc_number") or row.get("doc#") or row.get("id") or ""

            if skip_dups and doc_num:
                existing = Entity.query.filter_by(doc_number=doc_num).first()
                if existing:
                    result["skipped"] += 1
                    continue

            last  = row.get("last_name", "")
            first = row.get("first_name", "")
            display = f"{last}, {first}".strip(", ") or row.get("name", "Unknown")

            dob = None
            dob_raw = row.get("dob") or row.get("date_of_birth", "")
            if dob_raw:
                from dateutil import parser as dparser
                try:
                    dob = dparser.parse(dob_raw).date()
                except Exception:
                    pass

            entity = Entity(
                entity_type  = entity_type,
                display_name = display,
                first_name   = first or None,
                last_name    = last or None,
                doc_number   = doc_num or None,
                booking_number = row.get("booking_number") or None,
                housing_unit = row.get("housing_unit") or row.get("unit") or None,
                date_of_birth = dob,
                gender       = (row.get("gender") or row.get("sex") or "")[:16] or None,
                status       = row.get("status", "active"),
                classification = row.get("classification") or None,
                gang_affiliation = row.get("gang_affiliation") or row.get("gang") or None,
                facility_id  = row.get("facility_id") or None,
                jms_source   = source_system,
                jms_id       = row.get("jms_id") or doc_num or None,
                created_by   = current_user.id,
            )
            db.session.add(entity)
            result["imported"] += 1

        except Exception as e:
            result["errors"].append({"row": i, "message": str(e)})

    try:
        db.session.commit()
        AuditLog.log(
            action="entity.bulk_import",
            user_id=current_user.id,
            username=current_user.username,
            description=f"Bulk import: {result['imported']} entities from {source_system}",
        )
        db.session.commit()
        flash(f"Import complete: {result['imported']} imported, {result['skipped']} skipped, {len(result['errors'])} errors.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Import failed: {e}", "danger")

    return render_template("entities/import.html", result=result)
