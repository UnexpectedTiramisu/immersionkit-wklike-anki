import threading

from ..cache import resource_cache


class HomophoneDialogCancelled(Exception):
    pass


class HomophoneDialogSkipped(Exception):
    pass


def show_homophone_dialog(reading, vocabulary=None, allow_skip=False):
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
    if vocabulary:
        layout.addWidget(QLabel(f"Vocabulary: {vocabulary}"))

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

    skip_requested = {"value": False}

    def accept_if_valid():
        if not english_word_input.text().strip() or not homophone_part_input.text().strip():
            showWarning("Both homophone fields are required.")
            return
        dialog.accept()

    def skip_word():
        skip_requested["value"] = True
        dialog.accept()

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

    return english_word_input.text().strip(), homophone_part_input.text().strip()


def show_homophone_dialog_on_main(reading, vocabulary=None, allow_skip=False):
    try:
        import aqt
    except Exception:
        return show_homophone_dialog(reading, vocabulary=vocabulary, allow_skip=allow_skip)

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
    english_word, homophone_part = show_homophone_dialog_on_main(
        reading,
        vocabulary=vocabulary,
        allow_skip=allow_skip,
    )
    resource_cache.set_custom_reading_mnemonic(reading, english_word, homophone_part)
    return {
        "kanji": "",
        "reading_parts": [
            homophone_part,
            english_word,
            reading,
        ],
    }
