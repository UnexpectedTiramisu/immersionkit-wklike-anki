import threading
import traceback

import aqt

from ..addon_logging import log_action
from ..cache import resource_cache
from ..llm_handler import (
    HomophoneSetupCancelled,
    find_reading_homophone,
    find_vocabulary_reading_homophones,
    get_reading_and_meaning_mnemonic,
    get_vocabulary_reading_mnemonic,
)
from ..mnemonics.service import (
    current_review_note_id,
    is_kanji_note,
    is_word_note,
    mark_kanji_notes_for_mnemonic_generation,
    mark_word_notes_for_mnemonic_generation,
)
from ..queue_processor import process_queued_notes
from ..state import notes_to_process
from ..system_ui.notifications import send_notification
from ..tag_config import get_anki_tag, get_keyboard_shortcut
from ..utils import extract_primary_meaning, first_reading, kata_to_hira
from .radical_assignment_dialog import open_radical_assignment_dialog


def setup_browser_menu(browser: aqt.browser.Browser):
    def on_process_selected():
        selected_notes = browser.selectedNotes()
        if not selected_notes:
            from aqt.utils import showWarning

            showWarning("Please select some notes first.")
            return

        for note_id in selected_notes:
            note = browser.mw.col.get_note(note_id)

            deck_id = note.cards()[0].current_deck_id() if note.cards() else None
            deck_name = ""
            if deck_id:
                deck_name = aqt.mw.col.decks.get(deck_id)["name"]

            note_info = {
                "fields": {k: note[k] for k in note.keys()},
                "deck": deck_name,
                "preserve_original": True,
            }
            notes_to_process.append(note_info)
            log_action(f"[QUEUE] Manual queue of note from {note_info['deck']}")

        process_queued_notes()
        browser.model.reset()

    menu = aqt.qt.QMenu("AutoCard", browser.form.menubar)
    browser.form.menubar.addMenu(menu)

    gen_from_cards_action = aqt.qt.QAction("&Create Kanji/Vocab Cards from selection", browser.form.menubar)
    gen_from_cards_action.setStatusTip("Fetches")
    gen_from_cards_action.triggered.connect(on_process_selected)
    menu.addAction(gen_from_cards_action)

    def on_generate_mnemonics():
        selected_notes = browser.selectedNotes()
        if not selected_notes:
            from aqt.utils import showWarning

            showWarning("Please select some notes first.")
            return

        active_review_note_id = current_review_note_id()
        skip_note_ids = {active_review_note_id} if active_review_note_id is not None else set()
        marked_kanji_notes = mark_kanji_notes_for_mnemonic_generation(selected_notes, skip_note_ids=skip_note_ids)
        marked_word_notes = mark_word_notes_for_mnemonic_generation(selected_notes, skip_note_ids=skip_note_ids)
        marked_notes = marked_kanji_notes + marked_word_notes
        if not marked_notes:
            from aqt.utils import showWarning

            showWarning("No selected kanji or vocabulary notes were marked for mnemonic generation.")
            return

        browser.model.reset()
        send_notification(
            "Mnemonic Generation Queued",
            f"Marked {len(marked_kanji_notes)} kanji and {len(marked_word_notes)} vocabulary cards for mnemonic generation",
        )

    gen_mnemonics_action = aqt.qt.QAction("Generate &Mnemonics for selected cards", browser.form.menubar)
    gen_mnemonics_action.setShortcut(aqt.qt.QKeySequence(get_keyboard_shortcut("generate_mnemonics")))
    gen_mnemonics_action.setStatusTip("Generates mnemonics for selected kanji and vocabulary cards")
    gen_mnemonics_action.triggered.connect(on_generate_mnemonics)
    menu.addAction(gen_mnemonics_action)

    def on_review_radicals():
        dialog = open_radical_assignment_dialog(parent=browser)
        dialog.finished.connect(lambda _result: browser.model.reset())

    review_radicals_action = aqt.qt.QAction("Review &Radical Assignments", browser.form.menubar)
    review_radicals_action.setStatusTip("Review kanji cards tagged for manual radical assignment")
    review_radicals_action.triggered.connect(on_review_radicals)
    menu.addAction(review_radicals_action)

    def on_review_selected_radicals():
        selected_notes = browser.selectedNotes()
        if not selected_notes:
            from aqt.utils import showWarning

            showWarning("Please select one kanji note first.")
            return

        if len(selected_notes) > 1:
            from aqt.utils import showWarning

            showWarning("Please select only one kanji note.")
            return

        note = browser.mw.col.get_note(selected_notes[0])
        if not is_kanji_note(note):
            from aqt.utils import showWarning

            showWarning("The selected note is not a kanji card.")
            return

        dialog = open_radical_assignment_dialog(parent=browser, note=note)
        dialog.finished.connect(lambda _result: browser.model.reset())

    review_selected_radicals_action = aqt.qt.QAction("Review Radical Assignment for &Selected Kanji", browser.form.menubar)
    review_selected_radicals_action.setShortcut(aqt.qt.QKeySequence(get_keyboard_shortcut("review_radical_assignments")))
    review_selected_radicals_action.setStatusTip("Open radical assignment review for one selected kanji note")
    review_selected_radicals_action.triggered.connect(on_review_selected_radicals)
    menu.addAction(review_selected_radicals_action)

    def on_generate_single_mnemonic():
        selected_notes = browser.selectedNotes()
        if not selected_notes:
            from aqt.utils import showWarning

            showWarning("Please select a note first.")
            return

        if len(selected_notes) > 1:
            from aqt.utils import showWarning

            showWarning("Please select only one note.")
            return

        note_id = selected_notes[0]
        note = browser.mw.col.get_note(note_id)

        if is_kanji_note(note):
            _open_single_kanji_mnemonic_dialog(note)
            return

        if is_word_note(note):
            _open_single_vocabulary_mnemonic_dialog(note)
            return

        from aqt.utils import showWarning

        showWarning("The selected note is not a kanji or vocabulary card.")

    def _homophone_fields_for_reading(note, reading):
        if not reading:
            return "", ""

        homophone = None
        if is_kanji_note(note):
            homophone = find_reading_homophone(reading, resource_cache, interactive=False)
        elif is_word_note(note):
            homophones = find_vocabulary_reading_homophones(
                note["word"],
                reading,
                resource_cache,
                interactive=False,
                col=getattr(note, "col", None),
            )
            homophone = homophones[0] if homophones else None

        if not homophone:
            return "", ""

        reading_parts = homophone["reading_parts"]
        return reading_parts[1], reading_parts[0]

    def _store_custom_homophone_if_present(reading, homophone_word, homophone_part):
        homophone_word = homophone_word.strip()
        homophone_part = homophone_part.strip()
        if not homophone_word and not homophone_part:
            return

        resource_cache.set_custom_reading_mnemonic(reading, homophone_word, homophone_part)

    def _open_single_kanji_mnemonic_dialog(note):
        from aqt.qt import QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QTextEdit, QVBoxLayout, Qt
        from aqt.utils import showWarning

        dialog = QDialog(browser)
        dialog.setWindowTitle("Edit Kanji Mnemonic Generation")

        layout = QVBoxLayout()

        meaning = note["meanings"] if "meanings" in note else ""
        if ";" in meaning:
            meaning = meaning.split(";")[0]

        reading_for_mnemonic = kata_to_hira(note["reading_on"]) if note["reading_on"] else note["reading_kun"]
        radicals = note["radicals_names"].split(", ") if "radicals_names" in note else []
        homophone_word, homophone_part = _homophone_fields_for_reading(note, reading_for_mnemonic)

        layout.addWidget(QLabel("Meaning:"))
        meaning_edit = QTextEdit()
        meaning_edit.setText(meaning)
        layout.addWidget(meaning_edit)

        layout.addWidget(QLabel("Reading:"))
        reading_edit = QTextEdit()
        reading_edit.setText(reading_for_mnemonic)
        layout.addWidget(reading_edit)

        layout.addWidget(QLabel("Radicals (comma separated):"))
        radicals_edit = QTextEdit()
        radicals_edit.setText(", ".join(radicals))
        layout.addWidget(radicals_edit)

        form_layout = QFormLayout()
        homophone_word_input = QLineEdit(dialog)
        homophone_word_input.setText(homophone_word)
        homophone_part_input = QLineEdit(dialog)
        homophone_part_input.setText(homophone_part)
        form_layout.addRow("Homophone word:", homophone_word_input)
        form_layout.addRow('Exact "homophone part":', homophone_part_input)
        layout.addLayout(form_layout)

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Horizontal,
            dialog,
        )

        def accept_if_valid():
            if bool(homophone_word_input.text().strip()) != bool(homophone_part_input.text().strip()):
                showWarning("Either provide both homophone fields, or leave both empty.")
                return
            dialog.accept()

        button_box.accepted.connect(accept_if_valid)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)

        dialog.setLayout(layout)

        if dialog.exec():
            edited_meaning = meaning_edit.toPlainText()
            edited_reading = reading_edit.toPlainText()
            edited_radicals = [r.strip() for r in radicals_edit.toPlainText().split(",")]
            edited_homophone_word = homophone_word_input.text()
            edited_homophone_part = homophone_part_input.text()

            def process_single_mnemonic():
                try:
                    _store_custom_homophone_if_present(
                        edited_reading,
                        edited_homophone_word,
                        edited_homophone_part,
                    )
                    meaning_mnemonic, reading_mnemonic = get_reading_and_meaning_mnemonic(
                        edited_meaning,
                        edited_radicals,
                        edited_reading,
                        resource_cache,
                        interactive=True,
                    )

                    note["meaning_mnemonic"] = meaning_mnemonic
                    note["reading_mnemonic"] = reading_mnemonic
                    note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
                    note.remove_tag(get_anki_tag("mnemonic_failed"))
                    browser.mw.col.update_note(note)

                    aqt.mw.taskman.run_on_main(browser.model.reset)

                    log_action(f"[INFO] Mnemonics for note: {note.id} generated with edited text.")

                    kanji = note["kanji"] if "kanji" in note else ""
                    send_notification("Mnemonic Generation Complete", f"Generated mnemonics for kanji: {kanji}")
                except HomophoneSetupCancelled:
                    log_action(f"[INFO] Mnemonic generation cancelled for note: {note.id}")
                except Exception as e:
                    if edited_reading in resource_cache.custom_reading_mnemonics():
                        note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
                        browser.mw.col.update_note(note)
                    log_action(f"[ERROR] Failed to generate mnemonics for note: {note.id}, error: {e}")
                    traceback.print_exc()
                    from aqt.utils import showWarning

                    aqt.mw.taskman.run_on_main(lambda: showWarning(f"Error generating mnemonics: {e}"))

            threading.Thread(target=process_single_mnemonic, daemon=True).start()

    def _open_single_vocabulary_mnemonic_dialog(note):
        from aqt.qt import QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QTextEdit, QVBoxLayout, Qt
        from aqt.utils import showWarning

        dialog = QDialog(browser)
        dialog.setWindowTitle("Edit Vocabulary Mnemonic Generation")

        layout = QVBoxLayout()

        word = note["word"]
        primary_meaning = extract_primary_meaning(note["meanings"])
        reading_for_mnemonic = first_reading(note["readings"])
        homophone_word, homophone_part = _homophone_fields_for_reading(note, reading_for_mnemonic)

        layout.addWidget(QLabel("Meaning for LLM prompt:"))
        meaning_edit = QTextEdit()
        meaning_edit.setText(primary_meaning)
        layout.addWidget(meaning_edit)

        layout.addWidget(QLabel("Full meanings field for reference/copying:"))
        meanings_reference = QTextEdit()
        meanings_reference.setText(note["meanings"])
        meanings_reference.setReadOnly(True)
        layout.addWidget(meanings_reference)

        layout.addWidget(QLabel("Reading:"))
        reading_edit = QTextEdit()
        reading_edit.setText(reading_for_mnemonic)
        layout.addWidget(reading_edit)

        form_layout = QFormLayout()
        homophone_word_input = QLineEdit(dialog)
        homophone_word_input.setText(homophone_word)
        homophone_part_input = QLineEdit(dialog)
        homophone_part_input.setText(homophone_part)
        form_layout.addRow("Homophone word:", homophone_word_input)
        form_layout.addRow('Exact "homophone part":', homophone_part_input)
        layout.addLayout(form_layout)

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Horizontal,
            dialog,
        )

        def accept_if_valid():
            if bool(homophone_word_input.text().strip()) != bool(homophone_part_input.text().strip()):
                showWarning("Either provide both homophone fields, or leave both empty.")
                return
            dialog.accept()

        button_box.accepted.connect(accept_if_valid)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)

        dialog.setLayout(layout)

        if dialog.exec():
            edited_meaning = meaning_edit.toPlainText()
            edited_reading = reading_edit.toPlainText()
            edited_homophone_word = homophone_word_input.text()
            edited_homophone_part = homophone_part_input.text()

            def process_single_vocabulary_mnemonic():
                try:
                    _store_custom_homophone_if_present(
                        edited_reading,
                        edited_homophone_word,
                        edited_homophone_part,
                    )
                    reading_mnemonic = get_vocabulary_reading_mnemonic(
                        word,
                        edited_meaning,
                        edited_reading,
                        resource_cache,
                        interactive=True,
                        col=browser.mw.col,
                    )

                    note["reading_mnemonic"] = reading_mnemonic
                    note.remove_tag(get_anki_tag("requires_vocabulary_reading_mnemonic"))
                    note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
                    note.remove_tag(get_anki_tag("mnemonic_failed"))
                    browser.mw.col.update_note(note)

                    aqt.mw.taskman.run_on_main(browser.model.reset)

                    log_action(f"[INFO] Vocabulary mnemonic for note: {note.id} generated with edited text.")
                    send_notification("Mnemonic Generation Complete", f"Generated mnemonic for vocabulary: {word}")
                except HomophoneSetupCancelled:
                    log_action(f"[INFO] Vocabulary mnemonic generation cancelled for note: {note.id}")
                except Exception as e:
                    if edited_reading in resource_cache.custom_reading_mnemonics():
                        note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
                        browser.mw.col.update_note(note)
                    log_action(f"[ERROR] Failed to generate vocabulary mnemonic for note: {note.id}, error: {e}")
                    traceback.print_exc()
                    from aqt.utils import showWarning

                    aqt.mw.taskman.run_on_main(lambda: showWarning(f"Error generating vocabulary mnemonic: {e}"))

            threading.Thread(target=process_single_vocabulary_mnemonic, daemon=True).start()

    gen_single_mnemonic_action = aqt.qt.QAction(
        "Generate Mnemonic for &Single Card (with editing)",
        browser.form.menubar,
    )
    gen_single_mnemonic_action.setStatusTip("Generates mnemonics for a single selected kanji or vocabulary card with text editing")
    gen_single_mnemonic_action.triggered.connect(on_generate_single_mnemonic)
    menu.addAction(gen_single_mnemonic_action)
