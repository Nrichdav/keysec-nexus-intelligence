# ============================================================
# KEYSEC Nexus Intelligence — Slang & Detection Models
# File: models/slang.py
# ============================================================
# Maintains the corrections slang / coded language dictionary.
# SlangDetection records each time a term is found in a comm.
# ============================================================

from datetime import datetime, timezone
from app import db


class SlangTerm(db.Model):
    """
    Corrections slang, coded language, and contraband terminology.
    The slang_service.py uses this dictionary for detection.
    Analysts can add, confirm, and manage terms through the UI.
    """
    __tablename__ = "slang_terms"

    id          = db.Column(db.Integer, primary_key=True)
    term        = db.Column(db.String(128), unique=True, nullable=False, index=True)
    term_lower  = db.Column(db.String(128), nullable=False, index=True)  # Normalized for search

    # --- Classification ---
    meaning     = db.Column(db.String(256), nullable=False)
    category    = db.Column(db.String(64), nullable=False)
    # Categories: drug | weapon | contraband | gang | communication |
    #             evasion | violence | financial | other

    risk_level  = db.Column(db.String(16), default="medium")
    # critical | high | medium | low | info

    # --- Context & Variations ---
    context     = db.Column(db.Text, nullable=True)     # Usage context / examples
    variations  = db.Column(db.Text, nullable=True)     # JSON list of alternate spellings
    related_terms = db.Column(db.Text, nullable=True)   # JSON list of related terms

    # --- Regional / Facility Specifics ---
    region      = db.Column(db.String(64), nullable=True)    # Geographic region
    facility_specific = db.Column(db.Boolean, default=False) # Local term only?
    gang_specific = db.Column(db.String(64), nullable=True)  # Specific gang context

    # --- Management ---
    confirmed   = db.Column(db.Boolean, default=False)   # Verified by analyst
    active      = db.Column(db.Boolean, default=True)
    source      = db.Column(db.String(64), nullable=True)
    # source: system_default | analyst | ai_suggested | import

    hit_count   = db.Column(db.Integer, default=0)        # Times detected across all comms
    last_seen   = db.Column(db.DateTime, nullable=True)

    # --- Audit ---
    created_by  = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                             onupdate=lambda: datetime.now(timezone.utc))

    # --- Relationships ---
    detections  = db.relationship("SlangDetection", back_populates="slang_term",
                                   lazy="dynamic", cascade="all, delete-orphan")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.term:
            self.term_lower = self.term.lower().strip()

    def increment_hit(self) -> None:
        """Increment detection counter and update last seen timestamp."""
        self.hit_count += 1
        self.last_seen = datetime.now(timezone.utc)

    @property
    def risk_color(self) -> str:
        """Return a Tailwind CSS color class for the risk level badge."""
        return {
            "critical": "bg-red-900 text-red-200",
            "high":     "bg-orange-900 text-orange-200",
            "medium":   "bg-yellow-900 text-yellow-200",
            "low":      "bg-blue-900 text-blue-200",
            "info":     "bg-gray-700 text-gray-300",
        }.get(self.risk_level, "bg-gray-700 text-gray-300")

    def __repr__(self) -> str:
        return f"<SlangTerm '{self.term}' [{self.category}/{self.risk_level}]>"


class SlangDetection(db.Model):
    """
    Records a single slang term detection within a communication.
    Provides chain-of-evidence trail for each detection event.
    """
    __tablename__ = "slang_detections"

    id               = db.Column(db.Integer, primary_key=True)
    communication_id = db.Column(db.Integer, db.ForeignKey("communications.id"),
                                  nullable=False, index=True)
    slang_term_id    = db.Column(db.Integer, db.ForeignKey("slang_terms.id"),
                                  nullable=False, index=True)

    # --- Detection Detail ---
    matched_text     = db.Column(db.String(256), nullable=False)   # Exact matched text
    context_snippet  = db.Column(db.Text, nullable=True)           # Surrounding text
    position         = db.Column(db.Integer, nullable=True)        # Character position
    confidence       = db.Column(db.Float, default=1.0)            # 0.0-1.0

    # --- Detection Method ---
    method           = db.Column(db.String(32), default="keyword")
    # keyword | ai | regex | phonetic

    # --- Review ---
    confirmed        = db.Column(db.Boolean, nullable=True)        # NULL=unreviewed
    false_positive   = db.Column(db.Boolean, default=False)
    reviewed_by      = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_at      = db.Column(db.DateTime, nullable=True)

    created_at       = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # --- Relationships ---
    slang_term    = db.relationship("SlangTerm", back_populates="detections")

    def __repr__(self) -> str:
        return (
            f"<Detection '{self.matched_text}' "
            f"in comm {self.communication_id} "
            f"[{self.method}]>"
        )
