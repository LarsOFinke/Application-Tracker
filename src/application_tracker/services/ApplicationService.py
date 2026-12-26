"""Explicit create/update operations and their audit transactions."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from application_tracker.models import Application, AuditEvent, FileReference
from application_tracker.services.ApplicationData import ApplicationData
from application_tracker.services.ApplicationInput import ApplicationInput
from application_tracker.services.ApplicationMapper import ApplicationMapper
from application_tracker.services.ApplicationSummary import ApplicationSummary
from application_tracker.services.AuditData import AuditData

LABELS = {
    "company": "Company",
    "role": "Role",
    "field_of_work": "Field of work",
    "status": "Status",
    "url": "Links",
    "summary": "Summary",
    "hints": "Hints",
    "contact_name": "Contact name",
    "contact_email": "Contact email",
    "contact_phone": "Contact phone",
    "location": "Location",
}


def _matches(record, needle: str) -> bool:
    # Preserve Unicode case folding and matches spanning adjacent fields.
    fields = (record.company, record.role, record.field_of_work, record.status, record.contact_name)
    return needle in " ".join(fields).casefold()


class ApplicationService:
    def __init__(self, sessions: sessionmaker):
        self.sessions = sessions

    def summaries(self, query: str = "", *, include_done: bool = True) -> list[ApplicationSummary]:
        needle = query.strip().casefold()
        stmt = select(Application.id, Application.company, Application.role, Application.status)
        if needle:
            stmt = stmt.add_columns(Application.field_of_work, Application.contact_name)
        if not include_done:
            stmt = stmt.where(Application.status != "Done")
        with self.sessions() as session:
            rows = session.execute(
                stmt.order_by(Application.updated_at.desc(), Application.id.desc())
            )
            return [
                ApplicationSummary(row.id, row.company, row.role, row.status)
                for row in rows
                if not needle or _matches(row, needle)
            ]

    def list(self, query: str = "") -> list[ApplicationData]:
        needle = query.strip().casefold()
        with self.sessions() as session:
            records = session.scalars(
                select(Application)
                .options(selectinload(Application.files))
                .order_by(Application.updated_at.desc(), Application.id.desc())
            )
            return [
                ApplicationMapper.to_data(record)
                for record in records
                if not needle or _matches(record, needle)
            ]

    @staticmethod
    def _require_record(session: Session, record_id: int) -> Application:
        record = session.get(Application, record_id, options=[selectinload(Application.files)])
        if record is None:
            raise ValueError("Application no longer exists")
        return record

    def get(self, record_id: int) -> ApplicationData:
        with self.sessions() as session:
            record = self._require_record(session, record_id)
            return ApplicationMapper.to_data(record)

    def history(self, record_id: int | None = None) -> list[AuditData]:
        with self.sessions() as session:
            query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(100)
            if record_id is not None:
                query = query.where(AuditEvent.application_id == record_id)
            return [
                AuditData(item.application_id, item.happened_at, item.action, item.detail)
                for item in session.scalars(query)
            ]

    def create(self, raw: ApplicationInput) -> ApplicationData:
        data = ApplicationMapper.normalize(raw)
        values = ApplicationMapper.column_values(data)
        paths = data.files
        now = datetime.now()
        with self.sessions.begin() as session:
            # Allocate inside INSERT. Deleted IDs still belong to retained history.
            live = select(func.max(Application.id)).scalar_subquery()
            audited = select(func.max(AuditEvent.application_id)).scalar_subquery()
            next_id = func.max(func.coalesce(live, 0), func.coalesce(audited, 0)) + 1
            record = Application(id=next_id, **values, created_at=now, updated_at=now)
            record.files = [FileReference(path=path) for path in paths]
            session.add(record)
            session.flush()
            events = [("created", f"{data.company} · {data.role}")]
            events.extend(("file_added", Path(path).name) for path in paths)
            self._add_events(session, record.id, now, events)
            return ApplicationMapper.to_data(record)

    def update(self, record_id: int, raw: ApplicationInput) -> ApplicationData:
        data = ApplicationMapper.normalize(raw)
        values = ApplicationMapper.column_values(data)
        paths = data.files
        now = datetime.now()
        with self.sessions.begin() as session:
            record = self._require_record(session, record_id)
            events = []
            for key, value in values.items():
                old = getattr(record, key)
                if old != value:
                    detail = (
                        f"{LABELS[key]}: {old} → {value}"
                        if key in {"company", "role", "status"}
                        else f"{LABELS[key]} updated"
                    )
                    events.append(("status_changed" if key == "status" else "changed", detail))
                    setattr(record, key, value)
            old_paths = {item.path for item in record.files}
            new_paths = set(paths)
            events.extend(("file_added", Path(path).name) for path in sorted(new_paths - old_paths))
            events.extend(
                ("file_removed", Path(path).name) for path in sorted(old_paths - new_paths)
            )
            if new_paths != old_paths:
                record.files = [FileReference(path=path) for path in paths]
            if events:
                record.updated_at = now
                self._add_events(session, record.id, now, events)
            session.flush()
            return ApplicationMapper.to_data(record)

    def mark_done(self, record_id: int) -> ApplicationData:
        with self.sessions.begin() as session:
            record = self._require_record(session, record_id)
            if record.status != "Done":
                now = datetime.now()
                old_status = record.status
                record.status = "Done"
                record.updated_at = now
                self._add_events(
                    session,
                    record_id,
                    now,
                    [("status_changed", f"Status: {old_status} → Done")],
                )
            session.flush()
            return ApplicationMapper.to_data(record)

    @staticmethod
    def _add_events(
        session: Session, record_id: int, now: datetime, events: list[tuple[str, str]]
    ) -> None:
        session.add_all(
            AuditEvent(application_id=record_id, happened_at=now, action=action, detail=detail)
            for action, detail in events
        )

    def delete(self, record_id: int) -> None:
        with self.sessions.begin() as session:
            record = self._require_record(session, record_id)
            self._add_events(
                session,
                record_id,
                datetime.now(),
                [("deleted", f"{record.company} · {record.role}")],
            )
            session.delete(record)
