# routes/intelligence.py: Nexus link-analysis and slang dictionary
import logging
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from models.slang import SlangTerm
from models.audit import AuditLog
from routes._helpers import require

logger = logging.getLogger(__name__)
intel_bp = Blueprint("intel", __name__)

CATEGORIES = {"drug", "weapon", "contraband", "gang", "communication", "evasion", "violence", "financial", "other"}
RISKS = {"critical", "high", "medium", "low"}


def _engine():
    from services.nexus_engine import NexusEngine
    return NexusEngine(current_app.config).build_graph()


@intel_bp.route("/nexus")
@login_required
def nexus():
    return render_template("intel/nexus.html")


@intel_bp.route("/nexus/graph")
@login_required
def nexus_graph():
    eid = request.args.get("entity_id", type=int)
    depth = max(1, min(request.args.get("depth", 2, type=int), 4))
    eng = _engine()
    data = eng.to_vis_json([eid] if eid else None, depth=depth)
    data["stats"] = eng.get_stats()
    AuditLog.log(action=AuditLog.ACTION_NEXUS_QUERY, user_id=current_user.id, username=current_user.username,
                 ip_address=request.remote_addr, description=f"Graph query entity={eid} depth={depth}")
    db.session.commit()
    return jsonify(data)


@intel_bp.route("/nexus/paths")
@login_required
def nexus_paths():
    s, t = request.args.get("source", type=int), request.args.get("target", type=int)
    if s is None or t is None:
        return jsonify(error="source and target required"), 400
    eng = _engine()
    return jsonify(paths=eng.find_paths(s, t), degrees_of_separation=eng.degrees_of_separation(s, t))


@intel_bp.route("/nexus/clusters")
@login_required
def nexus_clusters():
    c = _engine().find_clusters()
    return jsonify(clusters=c, total=len(c))


@intel_bp.route("/nexus/centrality")
@login_required
def nexus_centrality():
    return jsonify(centrality=_engine().compute_centrality())


@intel_bp.route("/slang")
@login_required
def slang_index():
    page = request.args.get("page", 1, type=int)
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "")
    risk = request.args.get("risk", "")
    q = SlangTerm.query
    if search:
        like = f"%{search}%"
        q = q.filter(db.or_(SlangTerm.term.ilike(like), SlangTerm.meaning.ilike(like)))
    if category in CATEGORIES:
        q = q.filter_by(category=category)
    if risk in RISKS:
        q = q.filter_by(risk_level=risk)
    terms = q.order_by(SlangTerm.hit_count.desc(), SlangTerm.term).paginate(page=page, per_page=50, error_out=False)
    return render_template("intel/slang.html", terms=terms, search=search, category=category, risk=risk)


@intel_bp.route("/slang/add", methods=["POST"])
@login_required
@require("can_edit")
def slang_add():
    f = request.form
    term, meaning = f.get("term", "").strip()[:128], f.get("meaning", "").strip()[:256]
    category, risk = f.get("category", "other"), f.get("risk_level", "medium")
    if not term or not meaning or category not in CATEGORIES or risk not in RISKS:
        flash("Term, meaning, a valid category and risk level are required.", "danger")
    elif SlangTerm.query.filter_by(term=term).first():
        flash("That term already exists.", "warning")
    else:
        db.session.add(SlangTerm(term=term, meaning=meaning, category=category, risk_level=risk,
                                 context=f.get("context", "")[:2000] or None, confirmed=False,
                                 source="analyst", created_by=current_user.id))
        db.session.commit()
        try:
            from services.slang_service import SlangService
            SlangService(None).invalidate_cache()
        except Exception:
            logger.debug("slang cache invalidate skipped", exc_info=True)
        flash("Slang term added.", "success")
    return redirect(url_for("intel.slang_index"))
