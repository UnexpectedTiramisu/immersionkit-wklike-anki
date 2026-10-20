import threading
import time

from ..config.addon_config import (
    MNEMONIC_GENERATION_ALWAYS,
    MNEMONIC_GENERATION_LOCKED,
    normalize_mnemonic_generation_mode,
)
from ..system_ui.lock_detection import is_system_locked
from ..mnemonics.llm_handler import unload_llm_if_idle
from ..mnemonics.service import (
    find_kanji_notes_with_generatable_mnemonics,
    find_vocab_notes_with_generatable_mnemonics,
    process_kanji_cards_for_mnemonics,
    process_vocab_cards_for_mnemonics,
)
from ..card_processing.queue_processor import process_queued_notes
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

        should_generate_mnemonics = _should_generate_mnemonics()

        if should_generate_mnemonics:
            gen_mnemonics_note_ids = find_kanji_notes_with_generatable_mnemonics()
            process_kanji_cards_for_mnemonics(
                gen_mnemonics_note_ids,
                should_continue=_should_generate_mnemonics,
            )
            gen_vocab_mnemonics_note_ids = find_vocab_notes_with_generatable_mnemonics()
            process_vocab_cards_for_mnemonics(
                gen_vocab_mnemonics_note_ids,
                should_continue=_should_generate_mnemonics,
            )
            if _should_unload_llm_when_generation_disallowed():
                unload_llm_if_idle()
        elif mnemonic_generation_mode == MNEMONIC_GENERATION_LOCKED:
            unload_llm_if_idle()
        time.sleep(10)


def _should_generate_mnemonics():
    mnemonic_generation_mode = normalize_mnemonic_generation_mode(
        config.get("mnemonic_generation_mode")
    )

    return (
        mnemonic_generation_mode == MNEMONIC_GENERATION_ALWAYS
        or (mnemonic_generation_mode == MNEMONIC_GENERATION_LOCKED and is_system_locked())
    )


def _should_unload_llm_when_generation_disallowed():
    mnemonic_generation_mode = normalize_mnemonic_generation_mode(
        config.get("mnemonic_generation_mode")
    )

    return (
        mnemonic_generation_mode == MNEMONIC_GENERATION_LOCKED
        and not is_system_locked()
    )


def start_workers():
    threading.Thread(target=poll_queue, daemon=True).start()
    threading.Thread(target=deferred_editing_queue, daemon=True).start()
