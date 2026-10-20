import anki
import aqt
from anki import hooks
from aqt import gui_hooks

from ..anki_ui.browser import setup_browser_menu
from ..anki_ui.menu import setup_menu
from ..card_processing.queue_processor import on_note_added
from ..anki_ui.radical_assignment_dialog import install_radical_assignment_shutdown_hook
from ..anki_hooks.review import setup_review_hook
from ..anki_hooks.sync import after_sync, before_sync
from .workers import start_workers


def initialize():
    hooks.note_will_be_added.append(on_note_added)
    setup_menu(aqt.mw)
    install_radical_assignment_shutdown_hook()
    anki.hooks.addHook("browser.setupMenus", setup_browser_menu)
    gui_hooks.sync_will_start.append(before_sync)
    gui_hooks.sync_did_finish.append(after_sync)

    print("[DEBUG] Menu setup complete")

    start_workers()
    setup_review_hook()
