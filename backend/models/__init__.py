"""Register all ORM models so importing backend.models registers classes with SQLAlchemy.

Importing this package ensures all model modules are loaded and their
declarative classes are placed into the SQLAlchemy registry before mapper
configuration happens.
"""
# Import each model module so their classes are registered with the Base
from . import recruiter  # noqa: F401
from . import job  # noqa: F401
from . import job_event  # noqa: F401
from . import resume  # noqa: F401
from . import resume_event  # noqa: F401
from . import apply_log  # noqa: F401
from . import screenshot  # noqa: F401
from . import config as config_model  # noqa: F401

__all__ = [
    "recruiter",
    "job",
    "job_event",
    "resume",
    "resume_event",
    "apply_log",
    "screenshot",
    "config_model",
]
