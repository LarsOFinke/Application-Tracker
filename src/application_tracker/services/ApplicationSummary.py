from dataclasses import dataclass


@dataclass(frozen=True)
class ApplicationSummary:
    """Sidebar data with an ID for loading the full application on demand."""

    id: int
    company: str
    role: str
    status: str
