# ============================================================
# KEYSEC Nexus Intelligence — Nexus Link Model
# File: models/nexus.py
# ============================================================
# NexusLink represents a directional relationship between
# two entities. The nexus_engine.py service uses these links
# to build the graph for network/link analysis.
# ============================================================

from datetime import datetime, timezone
from app import db


class NexusLink(db.Model):
    """
    Directional relationship between two entities.
    Powers the link/nexus analysis graph.

    Link types:
      associate   - known criminal associate
      family      - family member
      gang        - same gang / STG affiliation
      financial   - financial relationship (debt, transaction)
      communication - established communication pattern
      conflict    - known conflict / enemy
      witness     - witness relationship
      victim      - victim relationship
      co_defendant - shared criminal case
      unknown     - unclassified relationship
    """
    __tablename__ = "nexus_links"

    id               = db.Column(db.Integer, primary_key=True)
    source_entity_id = db.Column(db.Integer, db.ForeignKey("entities.id"),
                                  nullable=False, index=True)
    target_entity_id = db.Column(db.Integer, db.ForeignKey("entities.id"),
                                  nullable=False, index=True)

    # --- Link Properties ---
    link_type        = db.Column(db.String(32), nullable=False, default="associate")
    link_subtype     = db.Column(db.String(64), nullable=True)   # e.g. "Crips", "Bloods"
    strength         = db.Column(db.Float, default=1.0)          # 0.0 - 10.0 edge weight
    is_confirmed     = db.Column(db.Boolean, default=False)
    is_bidirectional = db.Column(db.Boolean, default=True)       # Two-way relationship

    # --- Intelligence Detail ---
    description      = db.Column(db.Text, nullable=True)
    evidence_refs    = db.Column(db.Text, nullable=True)          # JSON list of incident/comm IDs
    ai_generated     = db.Column(db.Boolean, default=False)      # Was this link auto-detected?
    confidence       = db.Column(db.Float, default=1.0)          # 0.0-1.0 confidence score

    # --- Date Range ---
    first_observed   = db.Column(db.DateTime, nullable=True)
    last_observed    = db.Column(db.DateTime, nullable=True)
    is_active        = db.Column(db.Boolean, default=True)

    # --- Audit ---
    created_by   = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at   = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at   = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                              onupdate=lambda: datetime.now(timezone.utc))

    # --- Relationships ---
    source_entity = db.relationship("Entity", foreign_keys=[source_entity_id],
                                     back_populates="links_from")
    target_entity = db.relationship("Entity", foreign_keys=[target_entity_id],
                                     back_populates="links_to")

    # Unique constraint: only one link of each type between two entities
    __table_args__ = (
        db.UniqueConstraint(
            "source_entity_id", "target_entity_id", "link_type",
            name="uq_nexus_link"
        ),
    )

    # --- Link Type Display Names ---
    LINK_TYPES = {
        "associate":      "Known Associate",
        "family":         "Family Member",
        "gang":           "Gang / STG Member",
        "financial":      "Financial Relationship",
        "communication":  "Communication Pattern",
        "conflict":       "Known Conflict / Enemy",
        "witness":        "Witness",
        "victim":         "Victim",
        "co_defendant":   "Co-Defendant",
        "unknown":        "Unclassified",
    }

    # Risk multipliers for each link type (used in scoring)
    RISK_MULTIPLIERS = {
        "gang":       2.0,
        "associate":  1.5,
        "financial":  1.3,
        "conflict":   1.8,
        "co_defendant": 1.4,
        "family":     1.0,
        "communication": 1.2,
        "witness":    0.8,
        "victim":     0.5,
        "unknown":    1.0,
    }

    @property
    def link_type_display(self) -> str:
        return self.LINK_TYPES.get(self.link_type, self.link_type)

    @property
    def risk_multiplier(self) -> float:
        return self.RISK_MULTIPLIERS.get(self.link_type, 1.0)

    def to_graph_edge(self) -> dict:
        """
        Return a dict suitable for passing to NetworkX graph.add_edge().
        """
        return {
            "source": self.source_entity_id,
            "target": self.target_entity_id,
            "link_type": self.link_type,
            "weight": self.strength * self.risk_multiplier,
            "is_confirmed": self.is_confirmed,
            "is_bidirectional": self.is_bidirectional,
        }

    def __repr__(self) -> str:
        return (
            f"<NexusLink {self.source_entity_id} -[{self.link_type}]-> "
            f"{self.target_entity_id} strength={self.strength}>"
        )
