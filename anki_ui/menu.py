from aqt.qt import QAction, QDialog, QDialogButtonBox, QMenu, QSpinBox, QVBoxLayout

from ..addon_logging import log_action
from ..paths import CUSTOM_READING_MNEMONICS_PATH, LOGFILE_PATH
from ..state import config, get_mode, get_wk_level, set_mode
from ..system_ui.files import open_file
from ..wk import change_wk_level
from .radical_assignment_dialog import open_radical_assignment_dialog


def setup_menu(mw):
    def open_logfile():
        open_file(LOGFILE_PATH)

    def open_custom_reading_mnemonics_file():
        open_file(CUSTOM_READING_MNEMONICS_PATH)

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

    action_auto_mnemonic = QAction("Automatic mnemonic generation", mw)
    action_auto_mnemonic.setCheckable(True)
    action_auto_mnemonic.setChecked(config.get("auto_mnemonic_generation", True))

    def toggle_auto_mnemonic():
        config.set("auto_mnemonic_generation", action_auto_mnemonic.isChecked())
        log_action(f"[CONFIG] Automatic mnemonic generation set to {action_auto_mnemonic.isChecked()}")

    action_auto_mnemonic.triggered.connect(toggle_auto_mnemonic)
    menu.addAction(action_auto_mnemonic)

    action_auto_generate_tts = QAction("Auto generate TTS", mw)
    action_auto_generate_tts.setCheckable(True)
    action_auto_generate_tts.setChecked(config.get("auto_generate_tts", True))

    def toggle_auto_generate_tts():
        config.set("auto_generate_tts", action_auto_generate_tts.isChecked())
        log_action(f"[CONFIG] Auto generate TTS set to {action_auto_generate_tts.isChecked()}")

    action_auto_generate_tts.triggered.connect(toggle_auto_generate_tts)
    menu.addAction(action_auto_generate_tts)

    mw.form.menubar.addMenu(menu)
