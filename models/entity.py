# ============================================================
# KEYSEC Nexus Intelligence — Entity Model
# File: models/entity.py
# ============================================================
# Entities are the core objects of the intelligence system:
# persons (inmates, staff, visitors, associates),
# organizations (gangs, networks), and locations.
# ============================================================

from datetime import datetime, timezone
from app import db


class Entity(db.Model):
    """
    Core intelligence entity.
    Represents a person, organization, or location of interest.
    """
    __tablename__ = "entities"

    id          = db.Column(db.Integer, primary_key=True)
    entity_type = db.Column(db.String(32), nullable=False, index=True)
    # Types: "inmate" | "staff" | "visitor" | "associate" | "gang" | "location" | "unknown"

    # --- Identity ---
    first_name    = db.Column(db.String(64), nullable=True)
    last_name     = db.Column(db.String(64), nullable=True)
    middle_name   = db.Column(db.String(64), nullable=True)
    display_name  = db.Column(db.String(128), nullable=False)  # Full name or org name
    date_of_birth = db.Column(db.Date, nullable=True)
    gender        = db.Column(db.String(16), nullable=True)

    # --- Corrections-Specific ---
    doc_number      = db.Column(db.String(32), unique=True, nullable=True, index=True)
    booking_number  = db.Column(db.String(32), nullable=True)
    housing_unit    = db.Column(db.String(32), nullable=True)   # Cell / pod / unit
    facility_id     = db.Column(db.String(32), nullable=True)
    classification  = db.Column(db.String(32), nullable=True)  # Security level
    status          = db.Column(db.String(32), default="active")
    # Statuses: active | released | transferred | deceased | unknown

    # --- Risk Assessment ---
    risk_score      = db.Column(db.Float, default=0.0)          # 0.0 - 10.0
    risk_level      = db.Column(db.String(16), default="low")   # low|medium|high|critical
    gang_affiliation = db.Column(db.String(128), nullable=True)
    known_associates_count = db.Column(db.Integer, default=0)

    # --- Contact / Physical ---
    phone_numbers   = db.Column(db.Text, nullable=True)          # JSON array
    addresses       = db.Column(db.Text, nullable=True)          # JSON array
    physical_description = db.Column(db.Text, nullable=True)
    photo_path      = db.Column(db.String(256), nullable=True)

    # --- Intelligence Notes ---
    notes           = db.Column(db.Text, nullable=True)
    ai_summary      = db.Column(db.Text, nullable=True)          # AI-generated summary
    ai_summary_at   = db.Column(db.DateTime, nullable=True)

    # --- JMS Integration ---
    jms_source      = db.Column(db.String(32), nullable=True)    # guardian|spillman|premier1|tiburon
    jms_id          = db.Column(db.String(64), nullable=True)    # External system ID
    jms_synced_at   = db.Column(db.DateTime, nullable=True)

    # --- Timestamps & Audit ---
    created_by      = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    updated_by      = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at      = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at      = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                                onupdate=lambda: datetime.now(timezone.utc))
    is_deleted      = db.Column(db.Boolean, default=False)       # Soft delete

    # --- Relationships ---
    aliases        = db.relationship("EntityAlias", back_populates="entity",
                                      lazy="dynamic", cascade="all, delete-orphan")
    tags           = db.relationship("EntityTag", back_populates="entity",
                                      lazy="dynamic", cascade="all, delete-orphan")

    # Links where this entity is the source
    links_from     = db.relationship("NexusLink",
                                      foreign_keys="NexusLink.source_entity_id",
                                      back_populates="source_entity",
                                      lazy="dynamic", cascade="all, delete-orphan")
    # Links where this entity is the target
    links_to       = db.relationship("NexusLink",
                                      foreign_keys="NexusLink.target_entity_id",
                                      back_populates="target_entity",
                                      lazy="dynamic")

    communications = db.relationship("Communication",
                                      foreign_keys="Communication.entity_id",
                                      back_populates="entity",
                                      lazy="dynamic")

    # --- Risk Level Logic ---
    RISK_LEVELS = {
        (0.0, 3.0):  "low",
        (3.0, 6.0):  "medium",
        (6.0, 8.5):  "high",
        (8.5, 10.1): "critical",
    }

    def update_risk_level(self) -> None:
        """Recalculate risk_level string from risk_score float."""
        for (low, high), level in self.RISK_LEVELS.items():
            if low <= self.risk_score < high:
                self.risk_level = level
                return
        self.risk_level = "unknown"

    @property
    def full_name(self) -> str:
        if self.first_name and self.last_name:
            mid = f" {self.middle_name}" if self.middle_name else ""
            return f"{self.last_name}, {self.first_name}{mid}"
        return self.display_name

    def __repr__(self) -> str:
        return f"<Entity {self.entity_type}:{self.display_name} [{self.doc_number}]>"


class EntityAlias(db.Model):
    """Known aliases, nicknames, and street names for an entity."""
    __tablename__ = "entity_aliases"

    id          = db.Column(db.Integer, primary_key=True)
    entity_id   = db.Column(db.Integer, db.ForeignKey("entities.id"), nullable=False, index=True)
    alias       = db.Column(db.String(128), nullable=False)
    alias_type  = db.Column(db.String(32), default="nickname")
    # Types: nickname | maiden_name | aka | street_name | gang_name
    confirmed   = db.Column(db.Boolean, default=False)
    source      = db.Column(db.String(64), nullable=True)
    created_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    entity = db.relationship("Entity", back_populates="aliases")

    def __repr__(self) -> str:
        return f"<Alias '{self.alias}' -> entity {self.entity_id}>"


class EntityTag(db.Model):
    """Flexible tagging system for entities (gang, PREA risk, informant, etc.)."""
    __tablename__ = "entity_tags"

    id         = db.Column(db.Integer, primary_key=True)
    entity_id  = db.Column(db.Integer, db.ForeignKey("entities.id"), nullable=False, index=True)
    tag        = db.Column(db.String(64), nullable=False)
    tag_color  = db.Column(db.String(16), default="#6b7280")  # Tailwind gray-500 default
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    entity = db.relationship("Entity", back_populates="tags")

    def __repr__(self) -> str:
        return f"<Tag '{self.tag}' on entity {self.entity_id}>"
