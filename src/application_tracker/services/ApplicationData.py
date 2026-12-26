from dataclasses import dataclass
from datetime import datetime

from application_tracker.services.ApplicationInput import ApplicationInput


@dataclass(frozen=True, kw_only=True)
class ApplicationData(ApplicationInput):
    """Saved application with database-owned identity and timestamps."""

    id: int
    created_at: datetime
    updated_at: datetime
