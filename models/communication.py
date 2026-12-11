# ============================================================
# KEYSEC Nexus Intelligence — Communication Model
# File: models/communication.py
# ============================================================
# Tracks all monitored communications: phone calls, written
# notes (kites), mail, visits, and electronic messages.
# Includes AI-generated transcripts, analysis, and flagging.
# ============================================================

from datetime import datetime, timezone
from app import db


class Communication(db.Model):
    """
    A monitored communication event.
    Supports phone calls (with Whisper STT), written comms,
    mail, visitation notes, and electronic messaging.
    """
    __tablename__ = "communications"

    id             = db.Column(db.Integer, primary_key=True)

    # --- Classification ---
    comm_type      = db.Column(db.String(32), nullable=False, index=True)
    # Types: phone | written | mail | visit | electronic | intercept | unknown

    direction      = db.Column(db.String(16), default="outbound")
    # Directions: inbound | outbound | internal (inmate-to-inmate)

    # --- Participants ---
    entity_id      = db.Column(db.Integer, db.ForeignKey("entities.id"),
                                nullable=True, index=True)  # Primary inmate/entity
    entity_name    = db.Column(db.String(128), nullable=True)   # Denormalized for speed
    counterparty   = db.Column(db.String(256), nullable=True)   # Other party (name/phone/address)
    counterparty_entity_id = db.Column(db.Integer, db.ForeignKey("entities.id"), nullable=True)

    # --- Contact Info ---
    phone_number   = db.Column(db.String(32), nullable=True)
    call_duration  = db.Column(db.Integer, nullable=True)         # Seconds

    # --- Content ---
    raw_text       = db.Column(db.Text, nullable=True)            # Original written content
    transcript     = db.Column(db.Text, nullable=True)            # Whisper STT transcript
    translation    = db.Column(db.Text, nullable=True)            # If non-English
    language       = db.Column(db.String(8), default="en")

    # --- AI Analysis ---
    ai_summary     = db.Column(db.Text, nullable=True)            # AI-generated summary
    ai_threat_assessment = db.Column(db.Text, nullable=True)      # AI threat analysis
    ai_analyzed_at = db.Column(db.DateTime, nullable=True)
    slang_detected = db.Column(db.Boolean, default=False)
    slang_summary  = db.Column(db.Text, nullable=True)            # JSON: detected slang terms

    # --- Risk / Priority ---
    risk_score     = db.Column(db.Float, default=0.0)
    risk_level     = db.Column(db.String(16), default="low")      # low|medium|high|critical
    priority       = db.Column(db.String(16), default="normal")   # low|normal|high|urgent
    is_flagged     = db.Column(db.Boolean, default=False, index=True)
    flag_reason    = db.Column(db.String(256), nullable=True)
    reviewed       = db.Column(db.Boolean, default=False)
    reviewed_by    = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_at    = db.Column(db.DateTime, nullable=True)

    # --- File Attachments ---
    audio_file_path  = db.Column(db.String(512), nullable=True)   # Uploaded audio
    document_path    = db.Column(db.String(512), nullable=True)   # Scanned doc
    file_hash        = db.Column(db.String(64), nullable=True)    # SHA-256 for chain of custody

    # --- Metadata ---
    occurred_at    = db.Column(db.DateTime, nullable=True)         # When comm happened
    facility_id    = db.Column(db.String(32), nullable=True)
    housing_unit   = db.Column(db.String(32), nullable=True)
    notes          = db.Column(db.Text, nullable=True)

    # --- JMS / System Source ---
    jms_source     = db.Column(db.String(32), nullable=True)
    jms_id         = db.Column(db.String(64), nullable=True)
    source_system  = db.Column(db.String(64), nullable=True)      # e.g. "GTL", "Securus"

    # --- Audit ---
    created_by     = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at     = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at     = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                                onupdate=lambda: datetime.now(timezone.utc))
    is_deleted     = db.Column(db.Boolean, default=False)

    # --- Relationships ---
    entity  = db.relationship("Entity", foreign_keys=[entity_id],
                               back_populates="communications")
    flags   = db.relationship("CommunicationFlag", back_populates="communication",
                               lazy="dynamic", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return (
            f"<Communication {self.comm_type} | "
            f"entity={self.entity_name} | "
            f"risk={self.risk_level}>"
        )


class CommunicationFlag(db.Model):
    """
    Individual flags raised against a communication.
    Multiple flags can exist per communication (slang, threat, PREA, etc.).
    """
    __tablename__ = "communication_flags"

    id               = db.Column(db.Integer, primary_key=True)
    communication_id = db.Column(db.Integer, db.ForeignKey("communications.id"),
                                  nullable=False, index=True)

    flag_type        = db.Column(db.String(32), nullable=False)
    # Types: slang | threat | contraband | gang | escape | PREA | self_harm | other

    severity         = db.Column(db.String(16), default="medium")
    # Severities: info | low | medium | high | critical

    description      = db.Column(db.Text, nullable=True)
    evidence_text    = db.Column(db.Text, nullable=True)   # Quote from comm that triggered flag
    auto_detected    = db.Column(db.Boolean, default=True) # True = AI flagged; False = manual

    resolved         = db.Column(db.Boolean, default=False)
    resolved_by      = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    resolved_at      = db.Column(db.DateTime, nullable=True)
    resolution_notes = db.Column(db.Text, nullable=True)

    created_by       = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at       = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    communication = db.relationship("Communication", back_populates="flags")

    def __repr__(self) -> str:
        return (
            f"<Flag [{self.flag_type}/{self.severity}] "
            f"on comm {self.communication_id}>"
        )
