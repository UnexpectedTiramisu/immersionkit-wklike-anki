import anki
import aqt
from anki import hooks
from aqt import gui_hooks

from .anki_ui.browser import setup_browser_menu
from .anki_ui.menu import setup_menu
from .cache import resource_cache
from .queue_processor import on_note_added
from .review import setup_review_hook
from .sync import before_sync
from .workers import start_workers


def initialize():
    hooks.note_will_be_added.append(on_note_added)
    setup_menu(aqt.mw)
    anki.hooks.addHook("browser.setupMenus", setup_browser_menu)
    gui_hooks.sync_will_start.append(before_sync)

    print("[DEBUG] Menu setup complete")

    resource_cache.known_kanji()
    start_workers()
    setup_review_hook()
