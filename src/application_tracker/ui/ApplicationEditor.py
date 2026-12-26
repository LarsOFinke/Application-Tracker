"""Tabbed application form, including unsaved links and file references."""

import webbrowser
from pathlib import Path

from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelItem
from kivy.uix.textinput import TextInput

from application_tracker.services.ApplicationInput import (
    APPLICATION_COLUMNS,
    ApplicationInput,
)
from application_tracker.services.ApplicationMapper import STATUSES, ApplicationMapper
from application_tracker.ui.palette import ACCENT, BG, MUTED, PANEL, PANEL_LIGHT, WHITE
from application_tracker.ui.widgets import button as _button
from application_tracker.ui.widgets import dialog as _dialog
from application_tracker.ui.widgets import label as _label
from application_tracker.ui.widgets import scroll_view as _scroll_view
from application_tracker.ui.widgets import spinner as _spinner
from application_tracker.ui.widgets import surface as _surface
from application_tracker.ui.widgets import text_field as _text_field

TEXT_FIELDS = tuple(name for name in APPLICATION_COLUMNS if name != "url")


class ApplicationEditor:
    def __init__(self, show_error):
        self.show_error = show_error
        self.files: list[str] = []
        self.links: list[str] = []
        self.tabs = TabbedPanel(
            do_default_tab=False,
            tab_height=dp(42),
            tab_width=dp(104),
            background_image="",
            background_color=PANEL,
        )
        self.tab_scrolls = {}
        self.overview_tab, overview = self.tab_content("Overview")
        self.info_tab, info = self.tab_content("Info")
        self.files_tab, files = self.tab_content("Files")
        self.history_tab, self.history_rows = self.tab_content("History")
        self.build_overview(overview)
        self.build_info(info)
        self.build_files(files)

        self.tabs.switch_to(self.overview_tab)

    def clear(self) -> None:
        self.populate_form(
            ApplicationInput(company="", role="", status=STATUSES[0], url="", summary="", hints="")
        )

    def restore_scroll(self, tab_y: dict[str, float], tab_name: str) -> None:
        self.tabs.switch_to(next(tab for tab in self.tabs.tab_list if tab.text == tab_name))
        for name, value in tab_y.items():
            self.tab_scrolls[name].scroll_y = value

    def tab_content(self, title: str) -> tuple[TabbedPanelItem, BoxLayout]:
        tab = TabbedPanelItem(
            text=title,
            background_normal="",
            background_down="",
            background_color=PANEL_LIGHT,
            color=WHITE,
            font_size=dp(14),
        )
        tab.bind(
            state=lambda item, state: setattr(
                item, "background_color", ACCENT if state == "down" else PANEL_LIGHT
            )
        )
        tab.bind(state=lambda item, state: setattr(item, "color", BG if state == "down" else WHITE))
        scroll = _surface(_scroll_view())
        content = BoxLayout(
            orientation="vertical", size_hint_y=None, spacing=dp(10), padding=dp(10)
        )
        content.bind(minimum_height=content.setter("height"))
        scroll.add_widget(content)
        tab.add_widget(scroll)
        self.tabs.add_widget(tab)
        self.tab_scrolls[title] = scroll
        return tab, content

    def build_overview(self, content: BoxLayout) -> None:
        content.add_widget(_label("The opportunity", height=30, size=16, bold=True))
        row = self.field_row(content)
        self.company = self.field(row, "Company", "Company name")
        self.role = self.field(row, "Role", "Position")
        row = self.field_row(content)
        self.field_of_work = self.field(row, "Field of work (optional)", "e.g. Engineering")
        self.location = self.field(row, "Location (optional)", "City or remote")
        status_group = BoxLayout(
            orientation="vertical", size_hint_y=None, height=dp(72), spacing=dp(4)
        )
        status_group.add_widget(_label("Status", height=24, color=MUTED))
        self.status = _spinner(STATUSES[0], STATUSES)
        status_group.add_widget(self.status)
        content.add_widget(status_group)

    def build_info(self, content: BoxLayout) -> None:
        content.add_widget(_label("Contact", height=30, size=16, bold=True))
        row = self.field_row(content)
        self.contact_name = self.field(row, "Name (optional)", "Recruiter or manager")
        self.contact_email = self.field(row, "Email (optional)", "name@example.org")
        self.contact_phone = self.field(content, "Phone (optional)", "+49 …")
        content.add_widget(_label("Notes and links", height=30, size=16, bold=True))
        self.summary = self.field(
            content, "Summary", "What is this opportunity?", multiline=True, height=108
        )
        self.hints = self.field(
            content,
            "Hints / next steps",
            "Deadlines, questions, follow-up…",
            multiline=True,
            height=108,
        )
        row = self.field_row(content)
        self.link_input = self.field(row, "Add a link", "https://…")
        self.link_input.bind(on_text_validate=lambda *_: self.add_link())
        row.add_widget(_button("Add link", self.add_link, width=100))
        content.add_widget(_label("Links", height=26, color=MUTED))
        self.links_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(5))
        self.links_box.bind(minimum_height=self.links_box.setter("height"))
        content.add_widget(self.links_box)

    def build_files(self, content: BoxLayout) -> None:
        content.add_widget(_label("Linked files", height=30, size=16, bold=True))
        content.add_widget(
            _label(
                "Files stay in their original location. Add or drop them onto the window.",
                height=50,
                color=MUTED,
            )
        )
        content.add_widget(_button("Add file", self.choose_file, kind="primary"))
        self.files_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(5))
        self.files_box.bind(minimum_height=self.files_box.setter("height"))
        content.add_widget(self.files_box)

    def field_row(self, content: BoxLayout) -> BoxLayout:
        row = BoxLayout(size_hint_y=None, height=dp(72), spacing=dp(8))

        def adapt_width(_row, width):
            compact = width < dp(520)
            row.orientation = "vertical" if compact else "horizontal"
            row.height = dp(152 if compact else 72)

        row.bind(width=adapt_width)
        content.add_widget(row)
        return row

    def configure_field_navigation(self, search: TextInput) -> None:
        overview = (self.company, self.role, self.field_of_work, self.location)
        information = (
            self.contact_name,
            self.contact_email,
            self.contact_phone,
            self.summary,
            self.hints,
            self.link_input,
        )
        fields = (search, *overview, *information)
        for current, next_field in zip(fields, (*fields[1:], fields[0]), strict=True):
            current.write_tab = False
            current.focus_next = next_field
            next_field.focus_previous = current
        for tab, tab_fields in ((self.overview_tab, overview), (self.info_tab, information)):
            for field in tab_fields:
                field.bind(
                    focus=lambda _field, focused, target=tab: self.focus_tab(target, focused)
                )

    def focus_tab(self, tab: TabbedPanelItem, focused: bool) -> None:
        if focused and self.tabs.current_tab is not tab:
            self.tabs.switch_to(tab)

    def field(
        self,
        parent: BoxLayout,
        title: str,
        hint: str,
        *,
        multiline: bool = False,
        height: int = 42,
    ) -> TextInput:
        group = BoxLayout(
            orientation="vertical", size_hint_y=None, height=dp(height + 30), spacing=dp(4)
        )
        group.add_widget(_label(title, height=24, color=MUTED))
        field = _text_field(hint, multiline=multiline, height=height)
        group.add_widget(field)
        parent.add_widget(group)
        return field

    def form_input(self) -> ApplicationInput:
        return ApplicationInput(
            **{name: getattr(self, name).text for name in TEXT_FIELDS},
            url="\n".join(self.links),
            files=tuple(self.files),
        )

    def current_values(self) -> tuple[ApplicationInput, str]:
        # Keep unfinished link text separate until Add or Save.
        return self.form_input(), self.link_input.text

    def populate_form(self, data: ApplicationInput, pending_link: str = "") -> None:
        for name in TEXT_FIELDS:
            getattr(self, name).text = getattr(data, name)
        self.links = [item.strip() for item in data.url.splitlines() if item.strip()]
        self.link_input.text = pending_link
        self.files = list(data.files)
        self.refresh_links()
        self.refresh_files()

    def refresh_files(self) -> None:
        self.files_box.clear_widgets()
        if not self.files:
            self.files_box.add_widget(_label("No files linked yet", height=42))
        for path in self.files:
            row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(5))
            row.add_widget(_button(Path(path).name, lambda item=path: self.open_file(item)))
            row.add_widget(_button("×", lambda item=path: self.remove_file(item), width=42))
            self.files_box.add_widget(row)

    def refresh_links(self) -> None:
        self.links_box.clear_widgets()
        if not self.links:
            self.links_box.add_widget(_label("No links added yet", height=42))
        for index, link in enumerate(self.links):
            row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(5))
            open_button = _button(link, lambda value=link: self.open_link(value))
            open_button.halign = "left"
            open_button.shorten = True
            open_button.bind(
                width=lambda button, width: setattr(button, "text_size", (width - dp(16), None))
            )
            row.add_widget(open_button)
            row.add_widget(
                _button("×", lambda position=index: self.remove_link(position), width=42)
            )
            self.links_box.add_widget(row)

    def add_link(self) -> bool:
        link = self.link_input.text.strip()
        if not link:
            return False
        try:
            ApplicationMapper.validate_new_link(self.links, link)
        except ValueError as exc:
            self.show_error(exc)
            return False
        self.links.append(link)
        self.link_input.text = ""
        self.refresh_links()
        return True

    def remove_link(self, index: int) -> None:
        self.links.pop(index)
        self.refresh_links()

    def choose_file(self) -> None:
        chooser = FileChooserListView(path=str(Path.home()), filters=[])
        layout = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
        layout.add_widget(chooser)
        buttons = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        popup = _dialog(title="Choose a file", content=layout, size_hint=(0.85, 0.85))
        buttons.add_widget(_button("Cancel", popup.dismiss))

        def add():
            if chooser.selection:
                selected = Path(chooser.selection[0]).resolve()
                if self.add_file(selected):
                    popup.dismiss()

        buttons.add_widget(_button("Add", add, kind="primary"))
        layout.add_widget(buttons)
        popup.open()

    def add_file(self, path: Path) -> bool:
        path = path.resolve()
        if not path.is_file() or str(path) in self.files:
            return False
        self.files.append(str(path))
        self.refresh_files()
        return True

    def remove_file(self, path: str) -> None:
        self.files.remove(path)
        self.refresh_files()

    def open_link(self, link: str) -> None:
        if not link.startswith(("https://", "http://")):
            self.show_error(ValueError("Links must begin with https:// or http://"))
            return
        webbrowser.open(link)

    def open_file(self, path: str) -> None:
        if not Path(path).is_file():
            self.show_error(FileNotFoundError(f"File is missing: {path}"))
            return
        webbrowser.open(Path(path).as_uri())
