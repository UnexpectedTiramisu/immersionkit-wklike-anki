import threading

from ..cache import resource_cache


class HomophoneDialogCancelled(Exception):
    pass


def show_homophone_dialog(reading):
    from aqt.qt import (
        QDialog,
        QDialogButtonBox,
        QFormLayout,
        QLabel,
        QLineEdit,
        QVBoxLayout,
        Qt,
    )
    from aqt.utils import showWarning

    dialog = QDialog()
    dialog.setWindowTitle("Define Reading Homophone")

    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(f"Define a homophone for {reading}"))

    form_layout = QFormLayout()
    english_word_input = QLineEdit(dialog)
    homophone_part_input = QLineEdit(dialog)
    form_layout.addRow("Homophone word:", english_word_input)
    form_layout.addRow('Exact "homophone part":', homophone_part_input)
    layout.addLayout(form_layout)

    button_box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
        Qt.Orientation.Horizontal,
        dialog,
    )

    def accept_if_valid():
        if not english_word_input.text().strip() or not homophone_part_input.text().strip():
            showWarning("Both homophone fields are required.")
            return
        dialog.accept()

    button_box.accepted.connect(accept_if_valid)
    button_box.rejected.connect(dialog.reject)
    layout.addWidget(button_box)

    if not dialog.exec():
        raise HomophoneDialogCancelled()

    return english_word_input.text().strip(), homophone_part_input.text().strip()


def show_homophone_dialog_on_main(reading):
    try:
        import aqt
    except Exception:
        return show_homophone_dialog(reading)

    if threading.current_thread() is threading.main_thread():
        return show_homophone_dialog(reading)

    done = threading.Event()
    result = {}

    def run_dialog():
        try:
            result["value"] = show_homophone_dialog(reading)
        except Exception as e:
            result["error"] = e
        finally:
            done.set()

    aqt.mw.taskman.run_on_main(run_dialog)
    done.wait()

    if "error" in result:
        raise result["error"]
    return result["value"]


def define_custom_homophone(reading):
    english_word, homophone_part = show_homophone_dialog_on_main(reading)
    resource_cache.set_custom_reading_mnemonic(reading, english_word, homophone_part)
    return {
        "kanji": "",
        "reading_parts": [
            homophone_part,
            english_word,
            reading,
        ],
    }
