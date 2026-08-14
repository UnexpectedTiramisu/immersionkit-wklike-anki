from html import escape

from aqt import gui_hooks
from aqt.qt import (
    QAction,
    QActionGroup,
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QKeySequence,
    QMenu,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
)
from aqt.utils import showInfo, showWarning

from ..addon_config import (
    MNEMONIC_GENERATION_ALWAYS,
    MNEMONIC_GENERATION_LOCKED,
    MNEMONIC_GENERATION_NEVER,
    normalize_mnemonic_generation_mode,
)
from ..addon_logging import log_action
from ..cache import resource_cache
from ..events import HOMOPHONE_CREATED, RADICAL_ASSIGNMENT_COMPLETED, publish, subscribe
from ..card_suspension_handler import unsuspend_note_cards_if_ready
from ..llm_handler import (
    HomophoneSetupCancelled,
    HomophoneSetupSkipped,
    find_reading_homophone,
    find_vocabulary_reading_homophones,
)
from ..mnemonics.service import (
    is_kanji_note,
    is_word_note,
    mark_kanji_note_for_mnemonic_generation,
    mark_word_note_for_mnemonic_generation,
)
from ..paths import CUSTOM_READING_MNEMONICS_PATH, LOGFILE_PATH, RESOURCE_DATABASE_PATH
from ..state import config, get_mode, get_wk_level, set_mode
from ..system_ui.files import open_file
from ..tag_config import get_anki_tag, get_keyboard_shortcut
from ..utils import first_reading, kata_to_hira
from ..wk import change_wk_level
from .radical_assignment_dialog import open_radical_assignment_dialog


SHOW_MANUAL_WORK_ON_MAIN_SCREEN = "show_manual_work_on_main_screen"


def setup_menu(mw):
    def open_logfile():
        open_file(LOGFILE_PATH)

    def open_custom_reading_mnemonics_file():
        open_file(CUSTOM_READING_MNEMONICS_PATH)

    def build_resource_database():
        try:
            counts = resource_cache.build_sqlite_database()
        except Exception as e:
            log_action(f"[ERROR] Failed to build resource database: {e}")
            showWarning(f"Failed to build resource database:\n{e}", parent=mw)
            return

        log_action(
            "[INFO] Built resource database at "
            f"{RESOURCE_DATABASE_PATH} "
            f"({counts['kanji']} kanji, {counts['vocabulary']} vocabulary, "
            f"{counts['radicals']} radicals, {counts['custom_homophones']} custom homophones)."
        )
        showInfo(
            "Built resource database:\n"
            f"{counts['kanji']} kanji\n"
            f"{counts['vocabulary']} vocabulary\n"
            f"{counts['radicals']} radicals\n"
            f"{counts['custom_homophones']} custom homophones\n\n"
            f"{RESOURCE_DATABASE_PATH}",
            parent=mw,
        )

    def search_homophones():
        if not resource_cache.sqlite_available():
            showWarning(
                "The resource database is missing or outdated. Build it first with CardAutoGen > Build Resource Database.",
                parent=mw,
            )
            return

        reading, accepted = QInputDialog.getText(mw, "Search Homophones", "Kana reading:")
        if not accepted:
            return

        reading = kata_to_hira(reading.strip())
        if not reading:
            showWarning("Please enter a kana reading.", parent=mw)
            return

        matches = resource_cache.search_homophones(reading)
        dialog = QDialog(mw)
        dialog.setWindowTitle(f"Homophones for {reading}")

        layout = QVBoxLayout()
        results = QTextEdit(dialog)
        results.setReadOnly(True)

        if matches:
            lines = []
            for match in matches:
                source_word = f" [{match['source_word']}]" if match["source_word"] else ""
                lines.append(
                    f"{match['reading']} - {match['english_word']} "
                    f"({match['homophone_part']}) - {match['source']}{source_word}"
                )
            results.setPlainText("\n".join(lines))
        else:
            results.setPlainText(f"No homophones found for {reading}.")

        layout.addWidget(results)
        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dialog)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)
        dialog.setLayout(layout)
        dialog.resize(640, 420)
        dialog.exec()

    def manual_homophone_tag():
        return get_anki_tag("requires_manual_homophone_config")

    def manual_radical_assignment_tag():
        return get_anki_tag("requires_manual_radical_assignment")

    def missing_homophone_note_ids():
        if not mw.col:
            return []

        note_ids = mw.col.find_notes(f"tag:{manual_homophone_tag()}")
        return [
            note_id
            for note_id in note_ids
            if _is_note_missing_homophone_work(mw.col.get_note(note_id))
        ]

    def _is_note_missing_homophone_work(note):
        return is_kanji_note(note) or is_word_note(note)

    def pending_radical_assignment_note_ids():
        if not mw.col:
            return []
        return mw.col.find_notes(f'tag:{manual_radical_assignment_tag()} note:"Encountered Kanji Model"')

    def manual_work_counts():
        return {
            "missing_homophones": len(missing_homophone_note_ids()),
            "pending_radical_assignments": len(pending_radical_assignment_note_ids()),
        }

    def missing_homophone_action_text():
        return f"Define missing homophones ({len(missing_homophone_note_ids())})"

    def radical_assignment_action_text():
        return f"Review Radical Decompositions ({len(pending_radical_assignment_note_ids())})"

    def manual_work_summary_text():
        counts = manual_work_counts()
        return (
            "Manual work: "
            f"{counts['missing_homophones']} missing homophones, "
            f"{counts['pending_radical_assignments']} radical decomposition reviews"
        )

    def refresh_manual_work_summary():
        action_define_missing_homophones.setText(missing_homophone_action_text())
        action_radical_assignment.setText(radical_assignment_action_text())
        if (
            config.get(SHOW_MANUAL_WORK_ON_MAIN_SCREEN, False)
            and getattr(mw, "state", None) == "deckBrowser"
            and hasattr(mw, "reset")
        ):
            mw.reset()

    def define_missing_homophones():
        if not mw.col:
            return

        tag = manual_homophone_tag()
        for note_id in missing_homophone_note_ids():
            note = mw.col.get_note(note_id)
            if is_kanji_note(note):
                reading = kata_to_hira(note["reading_on"]) if note["reading_on"] else note["reading_kun"]
                find_homophone = lambda: find_reading_homophone(
                    reading,
                    resource_cache,
                    interactive=True,
                )
            elif is_word_note(note):
                reading = first_reading(note["readings"])
                find_homophone = lambda: find_vocabulary_reading_homophones(
                    note["word"],
                    reading,
                    resource_cache,
                    interactive=True,
                    col=mw.col,
                )
            else:
                continue

            try:
                homophone = find_homophone()
                confirmed_homophone = find_homophone()
            except HomophoneSetupCancelled:
                log_action("[INFO] Missing homophone definition cancelled.")
                break
            except HomophoneSetupSkipped:
                if is_word_note(note):
                    note.remove_tag(tag)
                    note.remove_tag(get_anki_tag("requires_vocabulary_reading_mnemonic"))
                    mw.col.update_note(note)
                    unsuspend_note_cards_if_ready(note)
                    log_action(f"[INFO] Skipped vocabulary homophone definition for note: {note.id}")
                    publish(HOMOPHONE_CREATED, note_id=note.id)
                continue

            if homophone and confirmed_homophone:
                note.remove_tag(tag)
                mw.col.update_note(note)
                log_action(f"[INFO] Defined missing homophone for note: {note.id}")
                publish(HOMOPHONE_CREATED, note_id=note.id)

    def set_client_mode():
        set_mode("client")
        log_action("[MODE] Switched to client mode")

    def set_server_mode():
        set_mode("server")
        log_action("[MODE] Switched to server mode")

    def show_wk_level_dialog():
        dialog = QDialog(mw)
        dialog.setWindowTitle("Modify WK Level")

        layout = QVBoxLayout()

        level_input = QSpinBox(dialog)
        level_input.setMinimum(1)
        level_input.setMaximum(60)
        level_input.setValue(get_wk_level())
        layout.addWidget(level_input)

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            dialog,
        )
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)

        dialog.setLayout(layout)

        if dialog.exec():
            new_level = level_input.value()
            change_wk_level(new_level)
            log_action(f"[LEVEL] Changed WK level to {new_level}")

    def current_review_kanji_note():
        if getattr(mw, "state", None) != "review":
            return None

        reviewer = getattr(mw, "reviewer", None)
        card = getattr(reviewer, "card", None)
        if card is None:
            return None

        note = card.note()
        return note if is_kanji_note(note) else None

    def current_review_mnemonic_note():
        if getattr(mw, "state", None) != "review":
            return None

        reviewer = getattr(mw, "reviewer", None)
        card = getattr(reviewer, "card", None)
        if card is None:
            return None

        note = card.note()
        return note if is_kanji_note(note) or is_word_note(note) else None

    def redraw_current_review_card(note_id):
        if getattr(mw, "state", None) != "review":
            return

        reviewer = getattr(mw, "reviewer", None)
        card = getattr(reviewer, "card", None)
        if reviewer is None or card is None:
            return

        current_note_id = getattr(card, "nid", None)
        if current_note_id is None:
            current_note_id = card.note().id

        if current_note_id == note_id:
            reviewer._redraw_current_card()

    def advance_review_after_current_card_removed():
        if getattr(mw, "state", None) != "review":
            return

        reviewer = getattr(mw, "reviewer", None)
        if reviewer is None:
            return

        reviewer.nextCard()
        if hasattr(mw, "fade_in_webview"):
            mw.fade_in_webview()

    def open_radical_assignment_for_context():
        if getattr(mw, "state", None) == "review":
            note = current_review_kanji_note()
            if note is None:
                from aqt.utils import showWarning

                showWarning("The current review card is not a kanji card.", parent=mw)
                return

            open_radical_assignment_dialog(parent=mw, note=note)
            return

        open_radical_assignment_dialog(parent=mw)

    def mark_current_review_card_for_mnemonics():
        note = current_review_mnemonic_note()
        if note is None:
            from aqt.utils import showWarning

            showWarning("The current review card is not a kanji or vocabulary card.", parent=mw)
            return

        if is_kanji_note(note):
            marked = mark_kanji_note_for_mnemonic_generation(note)
        else:
            marked = mark_word_note_for_mnemonic_generation(note)

        if marked:
            advance_review_after_current_card_removed()

    menu = QMenu("CardAutoGen", mw)

    action_log = QAction("Open Logfile", mw)
    action_log.triggered.connect(open_logfile)
    menu.addAction(action_log)

    action_custom_reading_mnemonics = QAction("Configure Custom Reading Mnemonics", mw)
    action_custom_reading_mnemonics.triggered.connect(open_custom_reading_mnemonics_file)
    menu.addAction(action_custom_reading_mnemonics)

    action_build_resource_database = QAction("Build Resource Database", mw)
    action_build_resource_database.triggered.connect(build_resource_database)
    menu.addAction(action_build_resource_database)

    action_search_homophones = QAction("Search Homophones by Reading", mw)
    action_search_homophones.triggered.connect(search_homophones)
    menu.addAction(action_search_homophones)

    action_define_missing_homophones = QAction(missing_homophone_action_text(), mw)
    action_define_missing_homophones.setShortcut(QKeySequence(get_keyboard_shortcut("define_missing_homophones")))
    action_define_missing_homophones.triggered.connect(define_missing_homophones)
    menu.addAction(action_define_missing_homophones)
    menu.aboutToShow.connect(lambda: action_define_missing_homophones.setText(missing_homophone_action_text()))

    action_radical_assignment = QAction(radical_assignment_action_text(), mw)
    action_radical_assignment.setShortcut(QKeySequence(get_keyboard_shortcut("review_radical_assignments")))
    action_radical_assignment.triggered.connect(open_radical_assignment_for_context)
    menu.addAction(action_radical_assignment)
    menu.aboutToShow.connect(lambda: action_radical_assignment.setText(radical_assignment_action_text()))

    action_generate_review_mnemonics = QAction("Generate Mnemonics for Current Review Card", mw)
    action_generate_review_mnemonics.setShortcut(QKeySequence(get_keyboard_shortcut("generate_mnemonics")))
    action_generate_review_mnemonics.triggered.connect(mark_current_review_card_for_mnemonics)
    menu.addAction(action_generate_review_mnemonics)

    action_wk = QAction("Modify WK Level", mw)
    action_wk.triggered.connect(show_wk_level_dialog)
    menu.addAction(action_wk)

    action_client = QAction("Is client mode", mw)
    action_client.setCheckable(True)
    action_server = QAction("Is server mode", mw)
    action_server.setCheckable(True)

    mode = get_mode()
    action_client.setChecked(mode == "client")
    action_server.setChecked(mode == "server")

    def toggle_client():
        if not action_client.isChecked():
            action_client.setChecked(True)
        action_server.setChecked(False)
        set_client_mode()

    def toggle_server():
        if not action_server.isChecked():
            action_server.setChecked(True)
        action_client.setChecked(False)
        set_server_mode()

    action_client.triggered.connect(toggle_client)
    action_server.triggered.connect(toggle_server)

    menu.addAction(action_client)
    menu.addAction(action_server)

    menu.addSeparator()

    mnemonic_generation_group = QActionGroup(mw)
    mnemonic_generation_group.setExclusive(True)
    mnemonic_generation_mode = normalize_mnemonic_generation_mode(
        config.get("mnemonic_generation_mode")
    )
    mnemonic_generation_actions = [
        (
            MNEMONIC_GENERATION_LOCKED,
            QAction("Generate mnemonics only while computer is locked", mw),
        ),
        (
            MNEMONIC_GENERATION_ALWAYS,
            QAction("Generate mnemonics anytime", mw),
        ),
        (
            MNEMONIC_GENERATION_NEVER,
            QAction("Never generate mnemonics automatically", mw),
        ),
    ]

    def set_mnemonic_generation_mode(mode):
        config.set("mnemonic_generation_mode", mode)
        log_action(f"[CONFIG] Mnemonic generation mode set to {mode}")

    for mode, action in mnemonic_generation_actions:
        action.setCheckable(True)
        action.setChecked(mode == mnemonic_generation_mode)
        action.triggered.connect(lambda checked, selected_mode=mode: set_mnemonic_generation_mode(selected_mode))
        mnemonic_generation_group.addAction(action)
        menu.addAction(action)

    menu.addSeparator()

    action_auto_generate_tts = QAction("Auto generate TTS", mw)
    action_auto_generate_tts.setCheckable(True)
    action_auto_generate_tts.setChecked(config.get("auto_generate_tts", True))

    def toggle_auto_generate_tts():
        config.set("auto_generate_tts", action_auto_generate_tts.isChecked())
        log_action(f"[CONFIG] Auto generate TTS set to {action_auto_generate_tts.isChecked()}")

    action_auto_generate_tts.triggered.connect(toggle_auto_generate_tts)
    menu.addAction(action_auto_generate_tts)

    action_show_manual_work = QAction("Show manual work on Anki home screen", mw)
    action_show_manual_work.setCheckable(True)
    action_show_manual_work.setChecked(config.get(SHOW_MANUAL_WORK_ON_MAIN_SCREEN, False))

    def toggle_show_manual_work():
        enabled = action_show_manual_work.isChecked()
        config.set(SHOW_MANUAL_WORK_ON_MAIN_SCREEN, enabled)
        log_action(f"[CONFIG] Show manual work on Anki home screen set to {enabled}")
        if hasattr(mw, "reset"):
            mw.reset()

    action_show_manual_work.triggered.connect(toggle_show_manual_work)
    menu.addAction(action_show_manual_work)

    def add_manual_work_to_deck_browser(first_arg, second_arg):
        if not config.get(SHOW_MANUAL_WORK_ON_MAIN_SCREEN, False):
            return

        content = first_arg if not hasattr(second_arg, "stats") else second_arg
        message = escape(manual_work_summary_text())
        manual_work_html = f"""
<div style="margin: 1.25em auto; max-width: 42em; padding: 0.75em 1em;
            border: 1px solid var(--border-subtle, #ddd); border-radius: 6px;">
  <strong>CardAutoGen</strong><br>
  {message}
</div>
"""
        if hasattr(content, "body"):
            content.body += manual_work_html
        elif hasattr(content, "stats"):
            content.stats += manual_work_html
        elif hasattr(content, "tree"):
            content.tree = manual_work_html + content.tree

    if (
        hasattr(gui_hooks, "deck_browser_will_render_content")
        and not getattr(setup_menu, "_manual_work_deck_browser_hook_installed", False)
    ):
        gui_hooks.deck_browser_will_render_content.append(add_manual_work_to_deck_browser)
        setup_menu._manual_work_deck_browser_hook_installed = True

    def handle_manual_work_event(**_payload):
        refresh_manual_work_summary()

    def handle_radical_assignment_completed(note_id, **_payload):
        refresh_manual_work_summary()
        redraw_current_review_card(note_id)

    if not getattr(setup_menu, "_manual_work_event_subscribers_installed", False):
        subscribe(HOMOPHONE_CREATED, handle_manual_work_event)
        subscribe(RADICAL_ASSIGNMENT_COMPLETED, handle_radical_assignment_completed)
        setup_menu._manual_work_event_subscribers_installed = True

    mw.form.menubar.addMenu(menu)
