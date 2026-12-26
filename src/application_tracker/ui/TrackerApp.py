"""Small Kivy desktop UI for the local tracker."""

from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path

os.environ.setdefault("KIVY_DESKTOP_PATH_ID", "ApplicationTracker")
os.environ.setdefault("KIVY_CLIPBOARD", "sdl2")

from kivy.app import App  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from kivy.logger import Logger  # noqa: E402
from kivy.metrics import Metrics, dp  # noqa: E402
from kivy.uix.boxlayout import BoxLayout  # noqa: E402
from kivy.uix.label import Label  # noqa: E402
from kivy.uix.spinner import Spinner  # noqa: E402

from application_tracker.services.ApplicationData import ApplicationData  # noqa: E402
from application_tracker.services.ApplicationInput import ApplicationInput  # noqa: E402
from application_tracker.services.ApplicationService import ApplicationService  # noqa: E402
from application_tracker.storage.database import (  # noqa: E402
    backup_database,
    default_database_path,
    make_session_factory,
)
from application_tracker.ui.ApplicationEditor import ApplicationEditor  # noqa: E402
from application_tracker.ui.palette import BG, MUTED  # noqa: E402
from application_tracker.ui.scale_settings import SCALES, load_scale, save_scale  # noqa: E402
from application_tracker.ui.widgets import button as _button  # noqa: E402
from application_tracker.ui.widgets import dialog as _dialog  # noqa: E402
from application_tracker.ui.widgets import history_rows  # noqa: E402
from application_tracker.ui.widgets import label as _label  # noqa: E402
from application_tracker.ui.widgets import scroll_view as _scroll_view  # noqa: E402
from application_tracker.ui.widgets import spinner as _spinner  # noqa: E402
from application_tracker.ui.widgets import surface as _surface  # noqa: E402
from application_tracker.ui.widgets import text_field as _text_field  # noqa: E402


def _hide_optional_cutbuffer_warning(record: logging.LogRecord) -> bool:
    return not record.getMessage().startswith(
        "Cutbuffer: Unable to find any valuable Cutbuffer provider."
    )


class TrackerApp(App):
    title = "Application Tracker"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.database_path = default_database_path()
        self.service = ApplicationService(make_session_factory(self.database_path))
        self.selected: ApplicationData | None = None
        self.baseline: tuple[ApplicationInput, str] | None = None
        self.show_done = False
        self.scale_path = self.database_path.with_name("ui.ini")
        self.ui_scale = load_scale(self.scale_path)
        self.base_density = Metrics.density

    def build(self):
        Metrics.density = self.base_density * self.ui_scale
        Window.minimum_width = 860
        Window.minimum_height = 620
        Window.size = (1120, 780)
        Window.clearcolor = BG
        # Kivy probes optional X11 primary-selection tools when TextInput is first built.
        # Normal copy/paste uses SDL2; the missing cutbuffer needs no user action.
        Logger.addFilter(_hide_optional_cutbuffer_warning)
        try:
            root = self.build_shell()
        finally:
            Logger.removeFilter(_hide_optional_cutbuffer_warning)
        self.clear_form()
        Window.bind(on_drop_file=self.on_drop_file)
        return root

    def build_shell(self):
        root = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(12))
        root.add_widget(self.build_header())
        body = BoxLayout(spacing=dp(12))
        body.add_widget(self.build_sidebar())
        body.add_widget(self.build_editor())
        root.add_widget(body)
        return root

    def build_header(self) -> BoxLayout:
        header = _surface(
            BoxLayout(size_hint_y=None, height=dp(76), padding=dp(14), spacing=dp(12))
        )
        identity = BoxLayout(orientation="vertical", spacing=dp(2))
        identity.add_widget(_label("Application Tracker", height=35, size=22, bold=True))
        identity.add_widget(
            _label("Your opportunities, in one place", height=18, size=12, color=MUTED)
        )
        header.add_widget(identity)
        controls = BoxLayout(size_hint_x=None, width=dp(295), spacing=dp(7))
        controls.add_widget(_button("History", self.show_history, width=64))
        controls.add_widget(_button("Backup", self.backup, width=64))
        scale = _spinner(f"Scale {self.ui_scale:.0%}", [f"Scale {value:.0%}" for value in SCALES])
        scale.size_hint_x = None
        scale.width = dp(92)
        scale.bind(text=self.change_scale)
        controls.add_widget(scale)
        controls.add_widget(_button("Exit", lambda: self.guard_changes(self.stop), width=54))
        header.add_widget(controls)
        return header

    def build_sidebar(self) -> BoxLayout:
        left = _surface(
            BoxLayout(orientation="vertical", size_hint_x=0.36, padding=dp(12), spacing=dp(9))
        )
        self.list_heading = _label("Applications", height=32, size=18, bold=True)
        left.add_widget(self.list_heading)
        left.add_widget(_button("+  New application", self.new, kind="primary"))
        self.search = _text_field("Search company, role, status…")
        self.search.bind(text=lambda *_: self.refresh_list())
        left.add_widget(self.search)
        self.done_filter = _button("Show done", self.toggle_done)
        left.add_widget(self.done_filter)
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(5))
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        self.list_scroll = _scroll_view()
        self.list_scroll.add_widget(self.list_box)
        left.add_widget(self.list_scroll)
        return left

    def build_editor(self) -> BoxLayout:

        editor = _surface(
            BoxLayout(orientation="vertical", size_hint_x=0.64, padding=dp(12), spacing=dp(8))
        )
        self.heading = _label("New application", height=38, size=20, bold=True)
        editor.add_widget(self.heading)
        self.timestamps = _label("", height=26, size=12, color=MUTED)
        editor.add_widget(self.timestamps)

        self.editor = ApplicationEditor(self.show_error)
        self.editor.tabs.bind(current_tab=self.refresh_history)
        self.editor.configure_field_navigation(self.search)
        editor.add_widget(self.editor.tabs)

        actions = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        self.create_button = _button("Create application", self.create_application, kind="primary")
        actions.add_widget(self.create_button)
        self.update_button = _button("Update application", self.update_application, kind="primary")
        actions.add_widget(self.update_button)
        editor.add_widget(actions)
        return editor

    def change_scale(self, _spinner: Spinner, label: str) -> None:
        value = float(label.removeprefix("Scale ").removesuffix("%")) / 100
        if value == self.ui_scale:
            return
        try:
            save_scale(self.scale_path, value)
        except (OSError, ValueError) as exc:
            self.show_error(exc)
            return
        draft, pending_link = self.editor.current_values()
        search = self.search.text
        timestamps = self.timestamps.text
        list_y = self.list_scroll.scroll_y
        tab_name = self.editor.tabs.current_tab.text
        tab_y = {name: scroll.scroll_y for name, scroll in self.editor.tab_scrolls.items()}
        self.ui_scale = value
        Metrics.density = self.base_density * value
        replacement = self.build_shell()
        self.root.clear_widgets()
        self.root.padding = replacement.padding
        self.root.spacing = replacement.spacing
        for child in reversed(replacement.children[:]):
            replacement.remove_widget(child)
            self.root.add_widget(child)
        self.done_filter.text = "Hide done" if self.show_done else "Show done"
        self.search.text = search
        self.editor.populate_form(draft, pending_link)
        self.update_actions()
        self.timestamps.text = timestamps
        self.refresh_list()
        Clock.schedule_once(lambda _dt: self.restore_scroll(list_y, tab_y, tab_name), 0.05)

    def restore_scroll(self, list_y: float, tab_y: dict[str, float], tab_name: str) -> None:
        self.list_scroll.scroll_y = list_y
        self.editor.restore_scroll(tab_y, tab_name)

    def toggle_done(self) -> None:
        self.show_done = not self.show_done
        self.done_filter.text = "Hide done" if self.show_done else "Show done"
        self.refresh_list()

    def guard_changes(self, action) -> None:
        if self.editor.current_values() == self.baseline:
            action()
            return
        layout = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(12))
        layout.add_widget(Label(text="Discard unsaved changes?"))
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        popup = _dialog(
            title="Unsaved changes", content=layout, size_hint=(None, None), size=(dp(380), dp(180))
        )
        buttons.add_widget(_button("Keep editing", popup.dismiss))

        def discard():
            popup.dismiss()
            action()

        buttons.add_widget(_button("Discard", discard, kind="danger"))
        layout.add_widget(buttons)
        popup.open()

    def new(self) -> None:
        self.guard_changes(self.clear_form)

    def clear_form(self) -> None:
        self.open_form(None)

    def open_form(self, record: ApplicationData | None) -> None:
        self.selected = record
        self.update_actions()
        if record:
            self.editor.populate_form(record)
            self.show_timestamps(record)
        else:
            self.editor.clear()
            self.timestamps.text = ""
        self.editor.tabs.switch_to(self.editor.overview_tab)
        self.baseline = self.editor.current_values()
        self.refresh_list()

    def select(self, record_id: int) -> None:
        self.guard_changes(lambda: self.load(record_id))

    def load(self, record_id: int) -> None:
        try:
            record = self.service.get(record_id)
        except Exception as exc:
            self.show_error(exc)
            return
        self.open_form(record)

    def refresh_list(self) -> None:
        self.list_box.clear_widgets()
        try:
            records = self.service.summaries(self.search.text, include_done=self.show_done)
        except Exception as exc:
            self.show_error(exc)
            return
        self.list_heading.text = f"Applications  ·  {len(records)}"
        if not records:
            self.list_box.add_widget(_label("No applications to show", height=46, color=MUTED))
        for record in records:
            label = f"{record.company}  ·  {record.role}"
            row = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(96), spacing=dp(4))
            selected = self.selected is not None and self.selected.id == record.id
            select_button = _button(
                label,
                lambda record_id=record.id: self.select(record_id),
                height=52,
                kind="selected" if selected else "secondary",
            )
            select_button.halign = "left"
            select_button.valign = "middle"
            select_button.shorten = True
            select_button.shorten_from = "right"
            select_button.padding = (dp(10), 0)
            select_button.bind(
                size=lambda item, *_: setattr(item, "text_size", (item.width - dp(20), item.height))
            )
            row.add_widget(select_button)
            details = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(5))
            details.add_widget(_label(record.status, height=40, size=12, color=MUTED))
            done_button = _button(
                "Done",
                lambda record_id=record.id: self.mark_done(record_id),
                width=56,
                height=40,
                kind="success",
            )
            done_button.font_size = dp(12)
            done_button.disabled = record.status == "Done"
            details.add_widget(done_button)
            delete_button = _button(
                "Delete",
                lambda record_id=record.id: self.confirm_delete(record_id),
                width=56,
                height=40,
                kind="danger_outline",
            )
            delete_button.font_size = dp(12)
            details.add_widget(delete_button)
            row.add_widget(details)
            self.list_box.add_widget(row)

    def on_drop_file(self, _window, filename: bytes, *_args) -> None:
        if self.editor.add_file(Path(os.fsdecode(filename))):
            self.editor.tabs.switch_to(self.editor.files_tab)

    def update_actions(self) -> None:
        self.heading.text = (
            f"Application #{self.selected.id}" if self.selected else "New application"
        )
        self.create_button.disabled = self.selected is not None
        self.update_button.disabled = self.selected is None

    def create_application(self) -> None:
        if self.selected is None:
            self.save_record(self.service.create)

    def update_application(self) -> None:
        if self.selected is not None:
            record_id = self.selected.id
            self.save_record(lambda data: self.service.update(record_id, data))

    def save_record(self, operation) -> None:
        if self.editor.link_input.text.strip() and not self.editor.add_link():
            return
        self.editor.link_input.text = ""
        try:
            record = operation(self.editor.form_input())
        except Exception as exc:
            self.show_error(exc)
            return
        self.selected = record
        self.update_actions()
        self.show_timestamps(record)
        self.refresh_history()
        self.baseline = self.editor.current_values()
        self.refresh_list()

    def mark_done(self, record_id: int) -> None:
        if self.selected is not None and self.selected.id == record_id:
            self.guard_changes(lambda: self.finish_mark_done(record_id))
        else:
            self.finish_mark_done(record_id)

    def finish_mark_done(self, record_id: int) -> None:
        try:
            self.service.mark_done(record_id)
        except Exception as exc:
            self.show_error(exc)
            return
        if self.selected is not None and self.selected.id == record_id:
            self.clear_form()
        self.refresh_list()

    def show_timestamps(self, record: ApplicationData) -> None:
        self.timestamps.text = (
            f"Created {record.created_at:%Y-%m-%d %H:%M}  ·  "
            f"Updated {record.updated_at:%Y-%m-%d %H:%M}"
        )

    def refresh_history(self, *_args) -> None:
        if self.editor.tabs.current_tab is not self.editor.history_tab:
            return
        rows = self.editor.history_rows
        rows.clear_widgets()
        self.editor.tab_scrolls["History"].scroll_y = 1
        if self.selected is None:
            rows.add_widget(_label("Create this application to start its history.", height=42))
            return
        try:
            events = self.service.history(self.selected.id)
        except Exception as exc:
            self.show_error(exc)
            return
        history_rows(rows, events)

    def show_history(self) -> None:
        try:
            events = self.service.history(self.selected.id if self.selected else None)
        except Exception as exc:
            self.show_error(exc)
            return
        layout = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(6))
        rows = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        rows.bind(minimum_height=rows.setter("height"))
        history_rows(rows, events, show_id=True)
        scroll = _scroll_view()
        scroll.add_widget(rows)
        layout.add_widget(scroll)
        popup = _dialog(title="Change history", content=layout, size_hint=(0.82, 0.75))
        layout.add_widget(_button("Close", popup.dismiss))
        popup.open()

    def confirm_delete(self, record_id: int) -> None:
        try:
            record = self.service.get(record_id)
        except Exception as exc:
            self.show_error(exc)
            return
        layout = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(12))
        layout.add_widget(
            Label(text=f"Delete {record.company} · {record.role}?\nLinked files stay on disk.")
        )
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        popup = _dialog(
            title="Delete application",
            content=layout,
            size_hint=(None, None),
            size=(dp(460), dp(180)),
        )
        buttons.add_widget(_button("Cancel", popup.dismiss))

        def delete():
            popup.dismiss()

            def apply_delete():
                try:
                    self.service.delete(record_id)
                except Exception as exc:
                    self.show_error(exc)
                    return
                if self.selected is not None and self.selected.id == record_id:
                    self.clear_form()
                self.refresh_list()

            if self.selected is not None and self.selected.id == record_id:
                self.guard_changes(apply_delete)
            else:
                apply_delete()

        buttons.add_widget(_button("Delete", delete, kind="danger"))
        layout.add_widget(buttons)
        popup.open()

    def backup(self) -> None:
        destination = (
            self.database_path.parent
            / "backups"
            / f"applications-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
        )
        try:
            backup_database(self.database_path, destination)
        except Exception as exc:
            self.show_error(exc)
            return
        self.message("Backup created", str(destination))

    def show_error(self, exc: Exception) -> None:
        self.message("Could not complete action", str(exc))

    def message(self, title: str, body: str) -> None:
        label = Label(text=body, text_size=(dp(480), None), halign="center")
        layout = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        layout.add_widget(label)
        popup = _dialog(
            title=title, content=layout, size_hint=(None, None), size=(dp(540), dp(220))
        )
        layout.add_widget(_button("Close", popup.dismiss, kind="primary"))
        popup.open()
