# models package: importing registers every table with SQLAlchemy
from models.user import User  # noqa
from models.audit import AuditLog  # noqa
from models.entity import Entity, EntityAlias, EntityTag  # noqa
from models.communication import Communication, CommunicationFlag  # noqa
from models.slang import SlangTerm, SlangDetection  # noqa
from models.nexus import NexusLink  # noqa
from models.incident import Incident, IncidentNarrative  # noqa
