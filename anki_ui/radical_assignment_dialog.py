import html
import os
from dataclasses import dataclass, field
from typing import Optional

import aqt
from aqt.qt import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QLineEdit,
    QIcon,
    QPainter,
    QPixmap,
    QScrollArea,
    QSize,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
    Qt,
)
from aqt.utils import showInfo, showWarning

try:
    from aqt.qt import QSvgWidget
except ImportError:
    try:
        from PyQt6.QtSvgWidgets import QSvgWidget
    except ImportError:
        from PyQt5.QtSvg import QSvgWidget

from ..cache import resource_cache
from ..events import RADICAL_ASSIGNMENT_COMPLETED, publish
from ..radical_assignment import RadicalAssignment, radical_remapper
from ..radical_decomposition.path_adapter import KanjiRenderData, RadicalDisplay, RenderZone, get_kanji_render_data
from ..tag_config import get_anki_tag


_open_dialogs: list["RadicalAssignmentDialog"] = []


@dataclass
class KanjiReviewItem:
    note_id: int
    kanji: str
    meaning: str
    note: object
    render_data: Optional[KanjiRenderData] = None
    assigned_radicals_by_zone: dict[str, list[RadicalAssignment]] = field(default_factory=dict)
    ignored_zone_ids: set[str] = field(default_factory=set)


class RadicalAssignmentDialog(QDialog):
    def __init__(
        self,
        parent=None,
        kanji: Optional[str] = None,
        note=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Radical Assignment Review")
        self.setModal(False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMinimumWidth(1500)
        self.resize(1500, 760)

        self.specific_kanji_mode = kanji is not None or note is not None
        self.queue_items = _load_review_items(kanji=kanji, note=note)
        self.selected_index = 0
        self.selected_zone_id: Optional[str] = None
        self.selected_radical: Optional[RadicalAssignment] = None

        self.kanji_list = QListWidget()
        self.title_label = QLabel()
        self.summary_label = QLabel()
        self.svg_widget = QSvgWidget()
        self.zone_list = QListWidget()
        self.suggestions_container = QWidget()
        self.suggestions_layout = QVBoxLayout()
        self.manual_search_label = QLabel("Manual radical search")
        self.manual_search = QLineEdit()
        self.manual_results = QListWidget()
        self.finish_button = QPushButton("Finish kanji")
        self.assign_button = QPushButton("Add selected radical")
        self.no_radical_button = QPushButton("No radical for this zone")

        self._build_layout()
        self._configure_sizing()
        self._connect_signals()
        self._select_initial_item()

    def _configure_sizing(self) -> None:
        self.title_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.summary_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.kanji_list.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.zone_list.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.manual_results.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.manual_results.setIconSize(QSize(56, 56))
        self.manual_results.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.svg_widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _build_layout(self) -> None:
        root_layout = QHBoxLayout()
        splitter = QSplitter()
        splitter.addWidget(self._build_queue_panel())
        splitter.addWidget(self._build_workspace_panel())
        splitter.setSizes([260, 940])
        root_layout.addWidget(splitter)
        self.setLayout(root_layout)

    def _build_queue_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Kanji requiring radical review"))
        self.kanji_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(self.kanji_list)
        panel.setLayout(layout)
        return panel

    def _build_workspace_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout()

        layout.addWidget(self.title_label, 0)
        layout.addWidget(self.summary_label, 0)

        body = QSplitter()
        body.addWidget(self._build_visual_panel())
        body.addWidget(self._build_assignment_panel())
        body.setSizes([650, 420])
        layout.addWidget(body, 1)

        footer = QHBoxLayout()
        footer.addWidget(self.no_radical_button)
        footer.addWidget(self.assign_button)
        footer.addStretch()
        footer.addWidget(self.finish_button)
        layout.addLayout(footer, 0)

        panel.setLayout(layout)
        return panel

    def _build_visual_panel(self) -> QWidget:
        panel = QWidget()
        layout = QHBoxLayout()
        self.svg_widget.setFixedSize(360, 360)
        layout.addWidget(self.svg_widget, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.zone_list)
        panel.setLayout(layout)
        return panel

    def _build_assignment_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout()

        self.suggestions_container.setLayout(self.suggestions_layout)
        suggestions_scroll = QScrollArea()
        suggestions_scroll.setWidgetResizable(True)
        suggestions_scroll.setWidget(self.suggestions_container)

        layout.addWidget(QLabel("Suggested radicals"), 0)
        layout.addWidget(suggestions_scroll, 1)
        layout.addWidget(self.manual_search_label, 0)
        self.manual_search.setPlaceholderText("Search by radical, name, id, or image filename")
        layout.addWidget(self.manual_search, 0)
        layout.addWidget(self.manual_results, 1)
        panel.setLayout(layout)
        return panel

    def _connect_signals(self) -> None:
        self.kanji_list.currentRowChanged.connect(self._select_kanji_row)
        self.zone_list.currentRowChanged.connect(self._select_zone_row)
        self.manual_results.itemClicked.connect(self._select_manual_radical)
        self.manual_search.textChanged.connect(lambda _text: self._render_manual_results())
        self.assign_button.clicked.connect(self._assign_selected_radical)
        self.no_radical_button.clicked.connect(self._mark_zone_without_radical)
        self.finish_button.clicked.connect(self._finish_current_kanji)

    def _select_initial_item(self) -> None:
        self._render_queue()
        if not self.queue_items:
            self._render_empty()
            return
        self.kanji_list.setCurrentRow(0)

    def _select_kanji_row(self, row: int) -> None:
        if row < 0 or row >= len(self.queue_items):
            return

        self.selected_index = row
        self.selected_radical = None
        item = self._current_item()
        self._ensure_render_data(item)
        if item is None or item.render_data is None:
            self._render_empty()
            return
        self.selected_zone_id = self._first_reviewable_zone(item).zone_id
        self._render_workspace()

    def _select_zone_row(self, row: int) -> None:
        item = self._current_item()
        if item is None or item.render_data is None or row < 0 or row >= len(item.render_data.zones):
            return

        self.selected_zone_id = item.render_data.zones[row].zone_id
        self.selected_radical = None
        self._render_workspace()

    def _select_manual_radical(self, list_item: QListWidgetItem) -> None:
        self.selected_radical = list_item.data(Qt.ItemDataRole.UserRole)
        self._render_workspace()

    def _assign_selected_radical(self) -> None:
        item = self._current_item()
        zone = self._current_zone()
        if item is None or zone is None or self.selected_radical is None or zone.status == "exact":
            return

        radicals = item.assigned_radicals_by_zone.setdefault(zone.zone_id, [])
        if self.selected_radical not in radicals:
            radicals.append(self.selected_radical)
        item.ignored_zone_ids.discard(zone.zone_id)
        self.selected_radical = None
        self._render_workspace()

    def _mark_zone_without_radical(self) -> None:
        item = self._current_item()
        zone = self._current_zone()
        if item is None or zone is None or zone.status == "exact":
            return

        item.assigned_radicals_by_zone.pop(zone.zone_id, None)
        item.ignored_zone_ids.add(zone.zone_id)
        self.selected_radical = None
        self._render_workspace()

    def _remove_assigned_radical(self, zone_id: str, radical: RadicalAssignment) -> None:
        item = self._current_item()
        if item is None:
            return

        radicals = item.assigned_radicals_by_zone.get(zone_id, [])
        item.assigned_radicals_by_zone[zone_id] = [assigned for assigned in radicals if assigned != radical]
        if not item.assigned_radicals_by_zone[zone_id]:
            item.assigned_radicals_by_zone.pop(zone_id)
        self._render_workspace()

    def _finish_current_kanji(self) -> None:
        item = self._current_item()
        if item is None or not self._can_finish(item):
            return

        radical_remapper(item.note, self._final_radicals(item))
        if hasattr(aqt.mw.col, "update_note"):
            aqt.mw.col.update_note(item.note)
        publish(RADICAL_ASSIGNMENT_COMPLETED, note_id=item.note_id)

        if self.specific_kanji_mode:
            self.accept()
            return

        self.queue_items.pop(self.selected_index)
        self._render_queue()
        if not self.queue_items:
            showInfo("All kanji radical assignments are complete.", parent=self)
            self.accept()
            return

        self.selected_index = min(self.selected_index, len(self.queue_items) - 1)
        self.kanji_list.setCurrentRow(self.selected_index)

    def _render_queue(self) -> None:
        self.kanji_list.blockSignals(True)
        self.kanji_list.clear()
        for item in self.queue_items:
            list_item = QListWidgetItem(f"{item.kanji}  {item.meaning}")
            list_item.setData(Qt.ItemDataRole.UserRole, item.note_id)
            self.kanji_list.addItem(list_item)
        self.kanji_list.blockSignals(False)

    def _render_workspace(self) -> None:
        item = self._current_item()
        if item is None:
            self._render_empty()
            return

        self._ensure_render_data(item)
        if item.render_data is None:
            self._render_empty()
            return

        zone = self._current_zone()
        self.title_label.setText(f"<h2>{html.escape(item.kanji)} · {html.escape(item.meaning)}</h2>")
        self.summary_label.setText(self._summary_text(item))
        self.svg_widget.load(self._svg_markup(item.render_data, zone).encode("utf-8"))
        self._render_zones(item)
        self._render_suggestions(item, zone)
        self._render_manual_results()
        self.finish_button.setEnabled(self._can_finish(item))
        self.assign_button.setEnabled(self.selected_radical is not None and zone is not None and zone.status != "exact")
        self.no_radical_button.setEnabled(zone is not None and zone.status != "exact")

    def _render_empty(self) -> None:
        self.title_label.setText("<h2>No kanji to review</h2>")
        self.summary_label.setText("")
        self.zone_list.clear()
        self.manual_results.clear()
        self._clear_suggestions()
        self.finish_button.setEnabled(False)
        self.assign_button.setEnabled(False)
        self.no_radical_button.setEnabled(False)

    def _render_zones(self, item: KanjiReviewItem) -> None:
        self.zone_list.blockSignals(True)
        self.zone_list.clear()
        if item.render_data is None:
            return

        for zone in item.render_data.zones:
            label = self._zone_label(item, zone)
            list_item = QListWidgetItem(label)
            list_item.setData(Qt.ItemDataRole.UserRole, zone.zone_id)
            self.zone_list.addItem(list_item)
            if zone.zone_id == self.selected_zone_id:
                self.zone_list.setCurrentItem(list_item)

        self.zone_list.blockSignals(False)

    def _render_suggestions(self, item: KanjiReviewItem, zone: Optional[RenderZone]) -> None:
        self._clear_suggestions()
        if zone is None:
            return

        self.suggestions_layout.addWidget(QLabel(self._zone_detail_text(item, zone)))
        for radical in item.assigned_radicals_by_zone.get(zone.zone_id, []):
            row = QWidget()
            row_layout = QHBoxLayout()
            row_layout.addWidget(QLabel(f"Assigned: {_radical_label(radical)}"))
            remove_button = QPushButton("Remove")
            remove_button.clicked.connect(lambda _checked=False, zone_id=zone.zone_id, assigned=radical: self._remove_assigned_radical(zone_id, assigned))
            row_layout.addWidget(remove_button)
            row.setLayout(row_layout)
            self.suggestions_layout.addWidget(row)

        if zone.status == "exact":
            return

        for radical in zone.alternatives:
            button = QPushButton(_suggestion_button_text(radical))
            button.setCheckable(True)
            button.setChecked(self.selected_radical == _assignment_from_display(radical))
            button.setMinimumHeight(96)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setStyleSheet(
                "QPushButton { text-align: left; padding: 10px 12px; font-size: 14px; }"
                "QPushButton:checked { background-color: palette(highlight); color: palette(highlighted-text); }"
            )
            icon = _radical_icon(radical, self._is_dark_mode())
            if icon is not None:
                button.setIcon(icon)
                button.setIconSize(QSize(56, 56))
            button.clicked.connect(lambda _checked=False, selected=radical: self._select_suggested_radical(selected))
            self.suggestions_layout.addWidget(button)

    def _select_suggested_radical(self, radical: RadicalDisplay) -> None:
        self.selected_radical = _assignment_from_display(radical)
        self._render_workspace()

    def _render_manual_results(self) -> None:
        self.manual_results.clear()
        query = self.manual_search.text().casefold().strip()
        for radical in _all_manual_radicals(query):
            list_item = QListWidgetItem(_manual_radical_text(radical))
            icon = _assignment_icon(radical, self._is_dark_mode())
            if icon is not None:
                list_item.setIcon(icon)
            list_item.setSizeHint(QSize(0, 76))
            list_item.setData(Qt.ItemDataRole.UserRole, radical)
            self.manual_results.addItem(list_item)
            if radical == self.selected_radical:
                self.manual_results.setCurrentItem(list_item)
                list_item.setSelected(True)

    def _clear_suggestions(self) -> None:
        while self.suggestions_layout.count():
            layout_item = self.suggestions_layout.takeAt(0)
            widget = layout_item.widget()
            if widget is not None:
                widget.deleteLater()

    def _current_item(self) -> Optional[KanjiReviewItem]:
        if not self.queue_items:
            return None
        return self.queue_items[self.selected_index]

    def _current_zone(self) -> Optional[RenderZone]:
        item = self._current_item()
        if item is None or item.render_data is None:
            return None
        for zone in item.render_data.zones:
            if zone.zone_id == self.selected_zone_id:
                return zone
        return item.render_data.zones[0] if item.render_data.zones else None

    def _ensure_render_data(self, item: KanjiReviewItem) -> None:
        if item.render_data is not None:
            return
        try:
            item.render_data = get_kanji_render_data(item.kanji)
        except Exception as error:
            showWarning(f"Could not load decomposition data for {item.kanji}: {error}", parent=self)

    def _first_reviewable_zone(self, item: KanjiReviewItem) -> RenderZone:
        if item.render_data is None or not item.render_data.zones:
            raise ValueError("Kanji render data has no zones")

        for zone in item.render_data.zones:
            if zone.status != "exact":
                return zone
        return item.render_data.zones[0]

    def _summary_text(self, item: KanjiReviewItem) -> str:
        if item.render_data is None:
            return ""

        unresolved = len([zone for zone in item.render_data.zones if zone.status != "exact" and not self._zone_is_resolved(item, zone)])
        assigned = sum(len(radicals) for radicals in item.assigned_radicals_by_zone.values())
        ignored = len(item.ignored_zone_ids)
        return f"{unresolved} unresolved zones · {assigned} assigned radicals · {ignored} zones marked no radical"

    def _zone_label(self, item: KanjiReviewItem, zone: RenderZone) -> str:
        if zone.status == "exact" and zone.radical is not None:
            return f"{zone.title}: exact · {_display_radical_text(zone.radical)}"
        if zone.zone_id in item.ignored_zone_ids:
            return f"{zone.title}: no radical"

        assigned = item.assigned_radicals_by_zone.get(zone.zone_id, [])
        if assigned:
            return f"{zone.title}: assigned · {', '.join(_radical_label(radical) for radical in assigned)}"

        return f"{zone.title}: suggestions available · {len(zone.path_ids)} paths"

    def _zone_detail_text(self, item: KanjiReviewItem, zone: RenderZone) -> str:
        if zone.status == "exact" and zone.radical is not None:
            return f"{zone.title} is confirmed as {_display_radical_text(zone.radical)}."
        if zone.zone_id in item.ignored_zone_ids:
            return f"{zone.title} is marked as having no radical assignment."
        return f"{zone.title}: select a suggested radical, use manual assignment, or mark no radical."

    def _zone_is_resolved(self, item: KanjiReviewItem, zone: RenderZone) -> bool:
        return zone.status == "exact" or bool(item.assigned_radicals_by_zone.get(zone.zone_id)) or zone.zone_id in item.ignored_zone_ids

    def _can_finish(self, item: KanjiReviewItem) -> bool:
        return item.render_data is not None and all(self._zone_is_resolved(item, zone) for zone in item.render_data.zones)

    def _final_radicals(self, item: KanjiReviewItem) -> list[RadicalAssignment]:
        if item.render_data is None:
            return []

        radicals: list[RadicalAssignment] = []
        for zone in item.render_data.zones:
            if zone.status == "exact" and zone.radical is not None:
                radicals.append(_assignment_from_display(zone.radical))
            radicals.extend(item.assigned_radicals_by_zone.get(zone.zone_id, []))
        return radicals

    def _svg_markup(self, render_data: KanjiRenderData, active_zone: Optional[RenderZone]) -> str:
        active_path_ids = active_zone.path_ids if active_zone is not None else set()
        inactive_stroke = "#ffffff" if self._is_dark_mode() else "#111827"
        path_markup = []
        for render_path in render_data.paths:
            if render_path.path_id in active_path_ids:
                stroke = "#16a34a"
                opacity = "1"
                stroke_width = "5"
            else:
                stroke = inactive_stroke
                opacity = "0.25"
                stroke_width = "3"
            path_markup.append(
                f'<path d="{html.escape(render_path.path_data, quote=True)}" '
                f'fill="none" stroke="{stroke}" stroke-width="{stroke_width}" '
                f'stroke-linecap="round" stroke-linejoin="round" opacity="{opacity}" />'
            )

        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{html.escape(render_data.view_box, quote=True)}">'
            f'{"".join(path_markup)}</svg>'
        )

    def _is_dark_mode(self) -> bool:
        return self.palette().color(self.backgroundRole()).lightness() < 128


def open_radical_assignment_dialog(
    parent=None,
    kanji: Optional[str] = None,
    note=None,
) -> RadicalAssignmentDialog:
    dialog = RadicalAssignmentDialog(
        parent=parent or aqt.mw,
        kanji=kanji,
        note=note,
    )
    _open_dialogs.append(dialog)
    dialog.finished.connect(lambda _result, closed_dialog=dialog: _forget_dialog(closed_dialog))
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog


def close_radical_assignment_dialogs() -> None:
    for dialog in list(_open_dialogs):
        dialog.close()


def install_radical_assignment_shutdown_hook() -> None:
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(close_radical_assignment_dialogs)


def _forget_dialog(dialog: RadicalAssignmentDialog) -> None:
    if dialog in _open_dialogs:
        _open_dialogs.remove(dialog)


def _load_review_items(kanji: Optional[str] = None, note=None) -> list[KanjiReviewItem]:
    if note is not None:
        return [_review_item_from_note(note)]

    if kanji is not None:
        found_note = _find_kanji_note(kanji)
        if found_note is None:
            raise ValueError(f"No kanji note found for {kanji}")
        return [_review_item_from_note(found_note)]

    manual_tag = get_anki_tag("requires_manual_radical_assignment")
    note_ids = aqt.mw.col.find_notes(f'tag:{manual_tag} note:"Encountered Kanji Model"')
    return [_review_item_from_note(aqt.mw.col.get_note(note_id)) for note_id in note_ids]


def _find_kanji_note(kanji: str):
    note_ids = aqt.mw.col.find_notes(f'note:"Encountered Kanji Model" kanji:"{kanji}"')
    if not note_ids:
        return None
    return aqt.mw.col.get_note(note_ids[0])


def _review_item_from_note(note) -> KanjiReviewItem:
    kanji = note["kanji"] if "kanji" in note else ""
    meaning = note["meanings"] if "meanings" in note else ""
    if ";" in meaning:
        meaning = meaning.split(";", 1)[0]
    return KanjiReviewItem(note_id=note.id, kanji=kanji, meaning=meaning, note=note)


def _all_manual_radicals(query: str = "") -> list[RadicalAssignment]:
    radicals: list[RadicalAssignment] = []
    for radical_id, entry in resource_cache.radical_entries().items():
        meanings = entry.get("meanings") or []
        name = meanings[0] if meanings else "?"
        search_blob = " ".join(
            [
                str(radical_id),
                entry.get("word") or "",
                entry.get("image_filename") or "",
                " ".join(str(meaning) for meaning in meanings),
            ]
        ).casefold()
        if query and query not in search_blob:
            continue

        radicals.append(
            RadicalAssignment(
                key=entry.get("word"),
                name=name,
                image_filename=entry.get("image_filename"),
            )
        )
    return radicals


def _assignment_from_display(radical: RadicalDisplay) -> RadicalAssignment:
    return RadicalAssignment(
        key=radical.key,
        name=radical.name,
        image_filename=radical.image_filename,
    )


def _display_radical_text(radical: RadicalDisplay) -> str:
    label = radical.key or radical.image_filename or "?"
    confidence = f" · {round(radical.confidence * 100)}%" if radical.confidence is not None else ""
    return f"{label} · {radical.name}{confidence}"


def _suggestion_button_text(radical: RadicalDisplay) -> str:
    confidence = f"\n{round(radical.confidence * 100)}% visual match" if radical.confidence is not None else ""
    return f"{radical.name}{confidence}"


def _radical_icon(radical: RadicalDisplay, dark_mode: bool) -> Optional[QIcon]:
    return _icon_from_radical_parts(radical.key, radical.image_filename, dark_mode)


def _assignment_icon(radical: RadicalAssignment, dark_mode: bool) -> Optional[QIcon]:
    return _icon_from_radical_parts(radical.key, radical.image_filename, dark_mode)


def _icon_from_radical_parts(key: Optional[str], image_filename: Optional[str], dark_mode: bool) -> Optional[QIcon]:
    if key:
        return _text_radical_icon(key, dark_mode)

    if image_filename is None:
        return None

    image_path = resource_cache.radical_image_path(image_filename)
    if not image_path or not os.path.exists(image_path):
        return None

    pixmap = QPixmap(image_path)
    if pixmap.isNull():
        return None
    if dark_mode:
        pixmap = _tint_pixmap(pixmap, Qt.GlobalColor.white)
    return QIcon(pixmap)


def _text_radical_icon(radical_key: str, dark_mode: bool) -> QIcon:
    pixmap = QPixmap(56, 56)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    font = painter.font()
    font.setPointSize(34)
    painter.setFont(font)
    painter.setPen(Qt.GlobalColor.white if dark_mode else Qt.GlobalColor.black)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, radical_key)
    painter.end()
    return QIcon(pixmap)


def _tint_pixmap(pixmap: QPixmap, color: Qt.GlobalColor) -> QPixmap:
    tinted = QPixmap(pixmap)
    painter = QPainter(tinted)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(tinted.rect(), color)
    painter.end()
    return tinted


def _radical_label(radical: RadicalAssignment) -> str:
    return f"{radical.key or radical.image_filename or '?'} · {radical.name}"


def _manual_radical_text(radical: RadicalAssignment) -> str:
    return radical.name
