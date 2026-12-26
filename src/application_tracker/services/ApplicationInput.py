from dataclasses import dataclass, fields


@dataclass(frozen=True)
class ApplicationInput:
    company: str
    role: str
    status: str
    url: str
    summary: str
    hints: str
    files: tuple[str, ...] = ()
    field_of_work: str = ""
    contact_name: str = ""
    contact_email: str = ""
    contact_phone: str = ""
    location: str = ""


# Only these fields map directly to columns. Files use a separate relationship.
APPLICATION_COLUMNS = tuple(f.name for f in fields(ApplicationInput) if f.name != "files")
