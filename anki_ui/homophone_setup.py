import threading
from dataclasses import dataclass
from html import escape
from typing import Optional

import aqt
from aqt.qt import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFont,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextCharFormat,
    QTextEdit,
    QKeySequence,
    QShortcut,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
    Qt,
)
from aqt.utils import showInfo, showWarning

from ..diagnostics.addon_logging import log_action
from ..resources.cache import resource_cache
from ..card_processing.suspension import unsuspend_note_cards_if_ready
from ..runtime.events import HOMOPHONE_CREATED, publish
from ..mnemonics.llm_handler import (
    find_reading_homophone,
    find_vocabulary_reading_homophone,
    vocabulary_homophone_target_readings,
)
from ..mnemonics.service import is_kanji_note, is_word_note
from ..config.tag_config import get_anki_tag
from ..japanese.text import first_reading, kata_to_hira


class HomophoneDialogCancelled(Exception):
    pass


class HomophoneDialogSkipped(Exception):
    pass


@dataclass
class HomophoneReviewItem:
    note_id: int
    note: object
    reading: str
    label: str
    vocabulary: Optional[str] = None
    allow_skip: bool = False


_open_dialogs: list["HomophoneSetupDialog"] = []


class HomophoneSetupDialog(QDialog):
    def __init__(self, parent=None, note=None):
        super().__init__(parent)
        self.setWindowTitle("Define Reading Homophones")
        self.setModal(False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(980, 560)

        self.queue_items = _load_review_items(note=note)
        self.selected_index = 0

        self.homophone_list = QListWidget()
        self.title_label = QLabel()
        self.context_label = QLabel()
        self.editor = QTextEdit()
        self.mark_button = QPushButton("Mark Homophone Part")
        self.unmark_button = QPushButton("Unmark Selection")
        self.skip_button = QPushButton("Skip this word")
        self.save_button = QPushButton("Save and Continue")
        self.bold_shortcut = QShortcut(_bold_key_sequence(), self.editor)

        self._build_layout()
        self._connect_signals()
        self._select_initial_item()

    def _build_layout(self) -> None:
        root_layout = QHBoxLayout()
        splitter = QSplitter()
        splitter.addWidget(self._build_queue_panel())
        splitter.addWidget(self._build_editor_panel())
        splitter.setSizes([280, 700])
        root_layout.addWidget(splitter)
        self.setLayout(root_layout)

    def _build_queue_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Missing homophones"))
        self.homophone_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.homophone_list.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.homophone_list)
        panel.setLayout(layout)
        return panel

    def _build_editor_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout()
        layout.addWidget(self.title_label)
        layout.addWidget(self.context_label)
        self.editor.setPlaceholderText("Type the full phrase, select contributing letters, then mark them.")
        layout.addWidget(self.editor, 1)

        footer = QHBoxLayout()
        footer.addWidget(self.mark_button)
        footer.addWidget(self.unmark_button)
        footer.addWidget(self.skip_button)
        footer.addStretch()
        footer.addWidget(self.save_button)
        layout.addLayout(footer)
        panel.setLayout(layout)
        return panel

    def _connect_signals(self) -> None:
        self.homophone_list.currentRowChanged.connect(self._select_row)
        self.mark_button.clicked.connect(self._mark_selection)
        self.unmark_button.clicked.connect(self._unmark_selection)
        self.skip_button.clicked.connect(self._skip_current_word)
        self.save_button.clicked.connect(self._save_current)
        self.bold_shortcut.activated.connect(self._mark_selection)

    def _select_initial_item(self) -> None:
        self._render_queue()
        if not self.queue_items:
            self._render_empty()
            return
        self.homophone_list.setCurrentRow(0)

    def _select_row(self, row: int) -> None:
        if row < 0 or row >= len(self.queue_items):
            return
        self.selected_index = row
        self._render_item()

    def _mark_selection(self) -> None:
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            return
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Weight.Bold)
        cursor.mergeCharFormat(fmt)

    def _unmark_selection(self) -> None:
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            return
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Weight.Normal)
        cursor.mergeCharFormat(fmt)

    def _save_current(self) -> None:
        item = self._current_item()
        if item is None:
            return

        try:
            reading_mnemonic = _reading_mnemonic_from_editor(self.editor, item.reading)
        except ValueError as e:
            showWarning(str(e), parent=self)
            return

        resource_cache.set_custom_reading_mnemonic(item.reading, reading_mnemonic)
        self._remove_resolved_items()

    def _skip_current_word(self) -> None:
        item = self._current_item()
        if item is None or not item.allow_skip:
            return

        tag = get_anki_tag("requires_manual_homophone_config")
        item.note.remove_tag(tag)
        item.note.remove_tag(get_anki_tag("requires_vocabulary_reading_mnemonic"))
        aqt.mw.col.update_note(item.note)
        unsuspend_note_cards_if_ready(item.note)
        log_action(f"[INFO] Skipped vocabulary homophone definition for note: {item.note_id}")
        publish(HOMOPHONE_CREATED, note_id=item.note_id)

        self.queue_items = [queued for queued in self.queue_items if queued.note_id != item.note_id]
        self._after_queue_changed()

    def _update_note_after_save(self, item: HomophoneReviewItem) -> None:
        missing_readings = _missing_readings_for_note(item.note)
        if not missing_readings:
            item.note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
            aqt.mw.col.update_note(item.note)
            unsuspend_note_cards_if_ready(item.note)

        log_action(f"[INFO] Defined missing homophone for reading {item.reading} on note: {item.note_id}")
        publish(HOMOPHONE_CREATED, note_id=item.note_id)

    def _remove_resolved_items(self) -> None:
        remaining_items = []
        for item in self.queue_items:
            if _item_missing_homophone(item):
                remaining_items.append(item)
            else:
                self._update_note_after_save(item)
        self.queue_items = remaining_items
        self._after_queue_changed()

    def _after_queue_changed(self) -> None:
        self._render_queue()
        if not self.queue_items:
            showInfo("All missing homophones are complete.", parent=self)
            self.accept()
            return
        self.selected_index = min(self.selected_index, len(self.queue_items) - 1)
        self.homophone_list.setCurrentRow(self.selected_index)

    def _render_queue(self) -> None:
        self.homophone_list.blockSignals(True)
        self.homophone_list.clear()
        for item in self.queue_items:
            list_item = QListWidgetItem(item.label)
            list_item.setData(Qt.ItemDataRole.UserRole, item.note_id)
            self.homophone_list.addItem(list_item)
        self.homophone_list.blockSignals(False)

    def _render_item(self) -> None:
        item = self._current_item()
        if item is None:
            self._render_empty()
            return

        self.title_label.setText(f"<h2>{escape(item.reading)}</h2>")
        if item.vocabulary:
            self.context_label.setText(f"Vocabulary: {escape(item.vocabulary)}")
        else:
            self.context_label.setText("Kanji reading")
        self.editor.clear()
        self.skip_button.setEnabled(item.allow_skip)

    def _render_empty(self) -> None:
        self.title_label.setText("<h2>No homophones to define</h2>")
        self.context_label.setText("")
        self.editor.clear()
        self.save_button.setEnabled(False)
        self.skip_button.setEnabled(False)

    def _current_item(self) -> Optional[HomophoneReviewItem]:
        if not self.queue_items:
            return None
        return self.queue_items[self.selected_index]


def open_homophone_setup_dialog(parent=None, note=None) -> Optional[HomophoneSetupDialog]:
    dialog = HomophoneSetupDialog(parent=parent or aqt.mw, note=note)
    if not dialog.queue_items:
        showInfo("There are no missing homophones to define.", parent=parent or aqt.mw)
        return None

    _open_dialogs.append(dialog)
    dialog.finished.connect(lambda _result, closed_dialog=dialog: _forget_dialog(closed_dialog))
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog


def _forget_dialog(dialog: HomophoneSetupDialog) -> None:
    if dialog in _open_dialogs:
        _open_dialogs.remove(dialog)


def show_homophone_dialog(reading, vocabulary=None, allow_skip=False):
    dialog = QDialog()
    dialog.setWindowTitle("Define Reading Homophone")

    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(f"Define a homophone for {reading}"))
    if vocabulary:
        layout.addWidget(QLabel(f"Vocabulary: {vocabulary}"))

    editor = QTextEdit(dialog)
    editor.setPlaceholderText("Type the full phrase, select contributing letters, then mark them.")
    layout.addWidget(editor)

    mark_button = QPushButton("Mark Homophone Part", dialog)
    unmark_button = QPushButton("Unmark Selection", dialog)
    tools = QHBoxLayout()
    tools.addWidget(mark_button)
    tools.addWidget(unmark_button)
    tools.addStretch()
    layout.addLayout(tools)

    button_box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
        Qt.Orientation.Horizontal,
        dialog,
    )

    skip_requested = {"value": False}

    def mark_selection():
        cursor = editor.textCursor()
        if not cursor.hasSelection():
            return
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Weight.Bold)
        cursor.mergeCharFormat(fmt)

    def unmark_selection():
        cursor = editor.textCursor()
        if not cursor.hasSelection():
            return
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Weight.Normal)
        cursor.mergeCharFormat(fmt)

    def accept_if_valid():
        try:
            _reading_mnemonic_from_editor(editor, reading)
        except ValueError as e:
            showWarning(str(e), parent=dialog)
            return
        dialog.accept()

    def skip_word():
        skip_requested["value"] = True
        dialog.accept()

    mark_button.clicked.connect(mark_selection)
    unmark_button.clicked.connect(unmark_selection)
    bold_shortcut = QShortcut(_bold_key_sequence(), editor)
    bold_shortcut.activated.connect(mark_selection)
    button_box.accepted.connect(accept_if_valid)
    button_box.rejected.connect(dialog.reject)
    if allow_skip:
        skip_button = button_box.addButton("Skip this word", QDialogButtonBox.ButtonRole.ActionRole)
        skip_button.clicked.connect(skip_word)
    layout.addWidget(button_box)

    if not dialog.exec():
        raise HomophoneDialogCancelled()

    if skip_requested["value"]:
        raise HomophoneDialogSkipped()

    return _reading_mnemonic_from_editor(editor, reading)


def show_homophone_dialog_on_main(reading, vocabulary=None, allow_skip=False):
    if threading.current_thread() is threading.main_thread():
        return show_homophone_dialog(reading, vocabulary=vocabulary, allow_skip=allow_skip)

    done = threading.Event()
    result = {}

    def run_dialog():
        try:
            result["value"] = show_homophone_dialog(reading, vocabulary=vocabulary, allow_skip=allow_skip)
        except Exception as e:
            result["error"] = e
        finally:
            done.set()

    aqt.mw.taskman.run_on_main(run_dialog)
    done.wait()

    if "error" in result:
        raise result["error"]
    return result["value"]


def define_custom_homophone(reading, vocabulary=None, allow_skip=False):
    reading_mnemonic = show_homophone_dialog_on_main(
        reading,
        vocabulary=vocabulary,
        allow_skip=allow_skip,
    )
    resource_cache.set_custom_reading_mnemonic(reading, reading_mnemonic)
    from ..resources.cache import extract_reading_mnemonic_entry

    return {"kanji": "", **extract_reading_mnemonic_entry(reading_mnemonic)}


def _load_review_items(note=None) -> list[HomophoneReviewItem]:
    if note is not None:
        notes = [note]
    else:
        tag = get_anki_tag("requires_manual_homophone_config")
        note_ids = aqt.mw.col.find_notes(f"tag:{tag}")
        notes = [aqt.mw.col.get_note(note_id) for note_id in note_ids]

    items: list[HomophoneReviewItem] = []
    for note in notes:
        items.extend(_review_items_for_note(note))
    return items


def _review_items_for_note(note) -> list[HomophoneReviewItem]:
    if is_kanji_note(note):
        reading = kata_to_hira(note["reading_on"]) if note["reading_on"] else note["reading_kun"]
        if not reading or find_reading_homophone(reading, resource_cache, interactive=False):
            return []
        meaning = note["meanings"] if "meanings" in note else ""
        kanji = note["kanji"] if "kanji" in note else ""
        return [
            HomophoneReviewItem(
                note_id=note.id,
                note=note,
                reading=reading,
                label=f"{reading}  {kanji}  {meaning}",
            )
        ]

    if is_word_note(note):
        word = note["word"]
        reading = first_reading(note["readings"])
        return [
            HomophoneReviewItem(
                note_id=note.id,
                note=note,
                reading=target_reading,
                label=f"{target_reading}  {word}",
                vocabulary=word,
                allow_skip=True,
            )
            for target_reading in vocabulary_homophone_target_readings(word, reading, col=aqt.mw.col)
            if not find_vocabulary_reading_homophone(word, target_reading, resource_cache, interactive=False)
        ]

    return []


def _missing_readings_for_note(note) -> list[str]:
    return [item.reading for item in _review_items_for_note(note)]


def _item_missing_homophone(item: HomophoneReviewItem) -> bool:
    if item.vocabulary:
        return not find_vocabulary_reading_homophone(item.vocabulary, item.reading, resource_cache, interactive=False)
    return not find_reading_homophone(item.reading, resource_cache, interactive=False)


def _reading_mnemonic_from_editor(editor: QTextEdit, reading: str) -> str:
    phrase = editor.toPlainText()
    if not phrase.strip():
        raise ValueError("Homophone phrase is required.")

    ranges = _bold_ranges(editor.document())
    ranges = [(start, end) for start, end in ranges if phrase[start:end].strip()]
    if not ranges:
        raise ValueError("Select and mark at least one homophone part.")

    parts = []
    cursor = 0
    for start, end in ranges:
        parts.append(escape(phrase[cursor:start]))
        parts.append(f"<reading>{escape(phrase[start:end])}</reading>")
        cursor = end
    parts.append(escape(phrase[cursor:]))
    return f"{''.join(parts)} ({escape(reading)})"


def _bold_ranges(document) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    plain_pos = 0
    block = document.begin()
    while block.isValid():
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            text = fragment.text()
            start = plain_pos
            end = start + len(text)
            if int(fragment.charFormat().fontWeight()) >= int(QFont.Weight.Bold):
                ranges.append((start, end))
            plain_pos = end
            iterator += 1
        block = block.next()
        if block.isValid():
            plain_pos += 1
    return _merge_ranges(ranges)


def _merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if start == end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _bold_key_sequence():
    standard_keys = getattr(QKeySequence, "StandardKey", None)
    if standard_keys is not None:
        return standard_keys.Bold
    return QKeySequence.Bold
