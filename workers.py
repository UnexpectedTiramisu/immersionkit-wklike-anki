import threading
import time

from .addon_config import (
    MNEMONIC_GENERATION_ALWAYS,
    MNEMONIC_GENERATION_LOCKED,
    normalize_mnemonic_generation_mode,
)
from .lock_detection import is_system_locked
from .mnemonics.service import find_kanji_notes_with_generatable_mnemonics, process_kanji_cards_for_mnemonics
from .queue_processor import process_queued_notes
from .state import config


def poll_queue():
    while True:
        process_queued_notes()
        time.sleep(5)


def deferred_editing_queue():
    while True:
        mnemonic_generation_mode = normalize_mnemonic_generation_mode(
            config.get("mnemonic_generation_mode")
        )

        should_generate_mnemonics = (
            mnemonic_generation_mode == MNEMONIC_GENERATION_ALWAYS
            or (mnemonic_generation_mode == MNEMONIC_GENERATION_LOCKED and is_system_locked())
        )

        if should_generate_mnemonics:
            gen_mnemonics_note_ids = find_kanji_notes_with_generatable_mnemonics()
            process_kanji_cards_for_mnemonics(gen_mnemonics_note_ids)
        time.sleep(10)


def start_workers():
    threading.Thread(target=poll_queue, daemon=True).start()
    threading.Thread(target=deferred_editing_queue, daemon=True).start()
