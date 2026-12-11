# ============================================================
# KEYSEC Nexus Intelligence — Incident & Narrative Models
# File: models/incident.py
# ============================================================
# Incidents are security events. Each incident can have
# one or more AI-generated DOC narratives, which analysts
# can review, edit, and approve before export.
# ============================================================

from datetime import datetime, timezone
from app import db


class Incident(db.Model):
    """
    A corrections security incident or intelligence event.
    Links to entities, communications, and generated narratives.
    """
    __tablename__ = "incidents"

    id              = db.Column(db.Integer, primary_key=True)
    incident_number = db.Column(db.String(64), unique=True, nullable=False, index=True)

    # --- Classification ---
    incident_type   = db.Column(db.String(64), nullable=False)
    # e.g. "assault", "contraband", "escape_attempt", "gang_activity",
    #       "PREA", "self_harm", "threat", "disturbance", "other"

    severity        = db.Column(db.String(16), default="medium")
    # critical | high | medium | low

    status          = db.Column(db.String(32), default="open")
    # open | under_review | pending_approval | closed | referred

    # --- Location & Timing ---
    facility_id     = db.Column(db.String(32), nullable=True)
    housing_unit    = db.Column(db.String(64), nullable=True)
    location_detail = db.Column(db.String(128), nullable=True)   # Specific location
    occurred_at     = db.Column(db.DateTime, nullable=False)
    reported_at     = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # --- Core Content ---
    title           = db.Column(db.String(256), nullable=False)
    description     = db.Column(db.Text, nullable=True)          # Raw notes / initial report
    resolution      = db.Column(db.Text, nullable=True)

    # --- Involved Entities (JSON arrays of entity IDs) ---
    subject_entity_ids  = db.Column(db.Text, nullable=True)      # Primary subjects
    victim_entity_ids   = db.Column(db.Text, nullable=True)
    witness_entity_ids  = db.Column(db.Text, nullable=True)
    staff_entity_ids    = db.Column(db.Text, nullable=True)

    # --- Related Records ---
    related_comm_ids    = db.Column(db.Text, nullable=True)       # JSON list of comm IDs
    evidence_refs       = db.Column(db.Text, nullable=True)       # File paths / refs

    # --- Flags ---
    is_prea             = db.Column(db.Boolean, default=False)
    is_use_of_force     = db.Column(db.Boolean, default=False)
    is_gang_related     = db.Column(db.Boolean, default=False)
    requires_notification = db.Column(db.Boolean, default=False)  # Admin/external notification

    # --- JMS Integration ---
    jms_source          = db.Column(db.String(32), nullable=True)
    jms_id              = db.Column(db.String(64), nullable=True)
    jms_synced_at       = db.Column(db.DateTime, nullable=True)

    # --- Audit ---
    created_by          = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    assigned_to         = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_by         = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at         = db.Column(db.DateTime, nullable=True)
    created_at          = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at          = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                                    onupdate=lambda: datetime.now(timezone.utc))
    is_deleted          = db.Column(db.Boolean, default=False)

    # --- Relationships ---
    narratives = db.relationship("IncidentNarrative", back_populates="incident",
                                  lazy="dynamic", cascade="all, delete-orphan")

    def generate_incident_number(self, facility_id: str = "UNK") -> str:
        """Generate a sequential incident number: FAC-YYYYMMDD-NNNN."""
        date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
        seq = str(self.id).zfill(4)
        self.incident_number = f"{facility_id}-{date_str}-{seq}"
        return self.incident_number

    def __repr__(self) -> str:
        return f"<Incident {self.incident_number} [{self.incident_type}/{self.severity}]>"


class IncidentNarrative(db.Model):
    """
    AI-generated DOC narrative for an incident.
    Multiple narrative types can be generated per incident
    (initial report, supplemental, PREA, chain of custody, etc.).
    Analysts review, edit, and approve before export.
    """
    __tablename__ = "incident_narratives"

    id              = db.Column(db.Integer, primary_key=True)
    incident_id     = db.Column(db.Integer, db.ForeignKey("incidents.id"),
                                 nullable=False, index=True)

    # --- Narrative Type ---
    narrative_type  = db.Column(db.String(64), nullable=False)
    # e.g. "initial_report" | "supplemental" | "PREA" | "use_of_force"
    #       "chain_of_custody" | "intelligence_summary" | "custom"

    narrative_template = db.Column(db.String(64), nullable=True)   # Template used

    # --- Content ---
    title           = db.Column(db.String(256), nullable=True)
    content         = db.Column(db.Text, nullable=False)             # The narrative text
    content_edited  = db.Column(db.Text, nullable=True)             # Analyst-edited version

    # --- AI Metadata ---
    ai_model_used   = db.Column(db.String(64), nullable=True)       # Model that generated it
    ai_prompt_hash  = db.Column(db.String(64), nullable=True)       # SHA of prompt (audit)
    generation_time = db.Column(db.Float, nullable=True)            # Seconds to generate

    # --- Workflow Status ---
    status          = db.Column(db.String(32), default="draft")
    # draft | pending_review | approved | rejected | exported

    # --- Approval Chain ---
    generated_by    = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    reviewed_by     = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_at     = db.Column(db.DateTime, nullable=True)
    approved_by     = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at     = db.Column(db.DateTime, nullable=True)
    rejection_reason = db.Column(db.Text, nullable=True)

    # --- Export Tracking ---
    exported_at     = db.Column(db.DateTime, nullable=True)
    export_format   = db.Column(db.String(16), nullable=True)       # pdf | docx | txt
    export_path     = db.Column(db.String(512), nullable=True)

    # --- Timestamps ---
    created_at      = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at      = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                                 onupdate=lambda: datetime.now(timezone.utc))

    # --- Relationships ---
    incident = db.relationship("Incident", back_populates="narratives")

    @property
    def prompt_hash(self) -> str:
        return self.ai_prompt_hash or ""

    @property
    def word_count(self) -> int:
        return len((self.final_content or "").split())

    @property
    def final_content(self) -> str:
        """Return edited content if available, otherwise AI-generated content."""
        return self.content_edited or self.content

    def __repr__(self) -> str:
        return (
            f"<Narrative [{self.narrative_type}] "
            f"incident={self.incident_id} status={self.status}>"
        )
