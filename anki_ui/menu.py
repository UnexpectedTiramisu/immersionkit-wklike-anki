from aqt.qt import QAction, QActionGroup, QDialog, QDialogButtonBox, QMenu, QSpinBox, QVBoxLayout

from ..addon_config import (
    MNEMONIC_GENERATION_ALWAYS,
    MNEMONIC_GENERATION_LOCKED,
    MNEMONIC_GENERATION_NEVER,
    normalize_mnemonic_generation_mode,
)
from ..addon_logging import log_action
from ..cache import resource_cache
from ..llm_handler import HomophoneSetupCancelled, find_reading_homophone
from ..paths import CUSTOM_READING_MNEMONICS_PATH, LOGFILE_PATH
from ..state import config, get_mode, get_wk_level, set_mode
from ..system_ui.files import open_file
from ..tag_config import get_anki_tag
from ..utils import kata_to_hira
from ..wk import change_wk_level
from .radical_assignment_dialog import open_radical_assignment_dialog


def setup_menu(mw):
    def open_logfile():
        open_file(LOGFILE_PATH)

    def open_custom_reading_mnemonics_file():
        open_file(CUSTOM_READING_MNEMONICS_PATH)

    def manual_homophone_tag():
        return get_anki_tag("requires_manual_homophone_config")

    def missing_homophone_note_ids():
        if not mw.col:
            return []
        return mw.col.find_notes(f'tag:{manual_homophone_tag()} note:"Encountered Kanji Model"')

    def missing_homophone_action_text():
        return f"Define missing homophones ({len(missing_homophone_note_ids())})"

    def define_missing_homophones():
        if not mw.col:
            return

        tag = manual_homophone_tag()
        for note_id in missing_homophone_note_ids():
            note = mw.col.get_note(note_id)
            reading = kata_to_hira(note["reading_on"]) if note["reading_on"] else note["reading_kun"]

            try:
                homophone = find_reading_homophone(reading, resource_cache.known_kanji(), interactive=True)
                confirmed_homophone = find_reading_homophone(
                    reading,
                    resource_cache.known_kanji(),
                    interactive=True,
                )
            except HomophoneSetupCancelled:
                log_action("[INFO] Missing homophone definition cancelled.")
                break

            if homophone and confirmed_homophone:
                note.remove_tag(tag)
                mw.col.update_note(note)
                log_action(f"[INFO] Defined missing homophone for note: {note.id}")

        action_define_missing_homophones.setText(missing_homophone_action_text())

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

    menu = QMenu("CardAutoGen", mw)

    action_log = QAction("Open Logfile", mw)
    action_log.triggered.connect(open_logfile)
    menu.addAction(action_log)

    action_custom_reading_mnemonics = QAction("Configure Custom Reading Mnemonics", mw)
    action_custom_reading_mnemonics.triggered.connect(open_custom_reading_mnemonics_file)
    menu.addAction(action_custom_reading_mnemonics)

    action_define_missing_homophones = QAction(missing_homophone_action_text(), mw)
    action_define_missing_homophones.triggered.connect(define_missing_homophones)
    menu.addAction(action_define_missing_homophones)
    menu.aboutToShow.connect(lambda: action_define_missing_homophones.setText(missing_homophone_action_text()))

    action_radical_assignment = QAction("Review Radical Assignments", mw)
    action_radical_assignment.triggered.connect(lambda: open_radical_assignment_dialog(parent=mw))
    menu.addAction(action_radical_assignment)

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

    mw.form.menubar.addMenu(menu)
