import traceback
from typing import Optional

import aqt

from ..addon_logging import log_action
from ..cache import resource_cache
from ..llm_handler import MissingReadingHomophoneError, get_reading_and_meaning_mnemonic
from ..tag_config import get_anki_tag, get_autogeneration_exclude_tags
from ..utils import kata_to_hira


def _autogeneration_exclusion_query():
    return " ".join(f"-tag:{tag}" for tag in get_autogeneration_exclude_tags())


def find_kanji_notes_with_generatable_mnemonics():
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in find_kanji_notes_with_generatable_mnemonics, skipping.")
        return []

    query = (
        'deck:"Encountered::Kanji" '
        "(reading_mnemonic: OR meaning_mnemonic:) "
        f"{_autogeneration_exclusion_query()}"
    )

    print(f"[DEBUG] Query: {query}")
    return col.find_notes(query)


def process_kanji_cards_for_mnemonics(note_ids: Optional[list[int]] = None):
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in process_kanji_cards_for_mnemonics, skipping.")
        return []

    if note_ids is None:
        note_ids = []

    for note_id in note_ids:
        note = col.get_note(note_id)

        print(f"[DEBUG] Generating mnemonics for {note['kanji']}")

        try:
            meanings = note["meanings"] if note["meanings"] else ""
            meaning = meanings
            if ";" in meanings:
                meaning = meanings.split(";")[0]

            reading_for_mnemonic = kata_to_hira(note["reading_on"]) if note["reading_on"] else note["reading_kun"]
            meaning_mnemonic, reading_mnemonic = get_reading_and_meaning_mnemonic(
                meaning,
                note["radicals_names"].split(", "),
                reading_for_mnemonic,
                resource_cache.known_kanji(),
            )

            note["meaning_mnemonic"] = meaning_mnemonic
            note["reading_mnemonic"] = reading_mnemonic
            note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
            note.remove_tag(get_anki_tag("mnemonic_failed"))

            col.update_note(note)
            log_action(f"[INFO] Mnemonics for note: {note.id} generated.")
        except MissingReadingHomophoneError as e:
            log_action(f"[INFO] Missing reading homophone for note: {note.id}, error: {e}")
            note.add_tag(get_anki_tag("requires_manual_homophone_config"))
            note.flush()
        except Exception as e:
            log_action(f"[ERROR] Failed to generate mnemonics for note: {note.id}, error: {e}")
            note.add_tag(get_anki_tag("mnemonic_failed"))
            note.flush()

    return note_ids
