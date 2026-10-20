import traceback
from typing import Callable, Optional

import aqt

from ..diagnostics.addon_logging import log_action
from ..resources.cache import resource_cache
from ..card_processing.suspension import suspend_note_cards, unsuspend_note_cards_if_ready
from .llm_handler import MissingReadingHomophoneError, get_reading_and_meaning_mnemonic, get_vocabulary_reading_mnemonic
from ..config.tag_config import get_anki_tag, get_autogeneration_exclude_tags
from ..japanese.text import extract_primary_meaning, first_reading, kata_to_hira
from .vocabulary import vocabulary_needs_reading_mnemonic


KANJI_NOTE_TYPE = "Encountered Kanji Model"
WORD_NOTE_TYPE = "Encountered Word Model"
MNEMONIC_FIELDS = ("meaning_mnemonic", "reading_mnemonic")


def is_kanji_note(note) -> bool:
    return note is not None and note.note_type()["name"] == KANJI_NOTE_TYPE and "kanji" in note


def is_word_note(note) -> bool:
    return note is not None and note.note_type()["name"] == WORD_NOTE_TYPE and "word" in note


def current_review_note_id() -> Optional[int]:
    if getattr(aqt.mw, "state", None) != "review":
        return None

    reviewer = getattr(aqt.mw, "reviewer", None)
    card = getattr(reviewer, "card", None)
    if card is None:
        return None

    try:
        return card.nid
    except AttributeError:
        return card.note().id


def mark_kanji_note_for_mnemonic_generation(note) -> bool:
    if not is_kanji_note(note):
        return False

    changed = False
    for field in MNEMONIC_FIELDS:
        if field in note and note[field]:
            note[field] = ""
            changed = True

    for tag in get_autogeneration_exclude_tags():
        if tag in note.tags:
            note.remove_tag(tag)
            changed = True

    if changed:
        note.flush()

    suspend_note_cards(note, "mnemonic generation pending")
    log_action(f"[QUEUE] Marked kanji note for mnemonic regeneration: {note.id}")

    return True


def mark_kanji_notes_for_mnemonic_generation(note_ids: list[int], skip_note_ids: Optional[set[int]] = None) -> list[int]:
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in mark_kanji_notes_for_mnemonic_generation, skipping.")
        return []

    skip_note_ids = skip_note_ids or set()
    marked_note_ids = []
    for note_id in note_ids:
        if note_id in skip_note_ids:
            log_action(f"[SKIP] Kanji note is currently under review, not marking for mnemonic regeneration: {note_id}")
            continue

        note = col.get_note(note_id)
        if mark_kanji_note_for_mnemonic_generation(note):
            marked_note_ids.append(note_id)

    return marked_note_ids


def mark_word_note_for_mnemonic_generation(note) -> bool:
    if not is_word_note(note):
        return False

    reading = first_reading(note["readings"]) if "readings" in note else ""
    if not vocabulary_needs_reading_mnemonic(note["word"], reading, col=note.col):
        return False

    changed = False
    if "reading_mnemonic" in note and note["reading_mnemonic"]:
        note["reading_mnemonic"] = ""
        changed = True

    tag = get_anki_tag("requires_vocabulary_reading_mnemonic")
    if tag not in note.tags:
        note.add_tag(tag)
        changed = True

    for exclude_tag in get_autogeneration_exclude_tags():
        if exclude_tag in note.tags:
            note.remove_tag(exclude_tag)
            changed = True

    if changed:
        note.flush()

    suspend_note_cards(note, "vocabulary reading mnemonic generation pending")
    log_action(f"[QUEUE] Marked vocabulary note for mnemonic regeneration: {note.id}")

    return True


def mark_word_notes_for_mnemonic_generation(note_ids: list[int], skip_note_ids: Optional[set[int]] = None) -> list[int]:
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in mark_word_notes_for_mnemonic_generation, skipping.")
        return []

    skip_note_ids = skip_note_ids or set()
    marked_note_ids = []
    for note_id in note_ids:
        if note_id in skip_note_ids:
            log_action(f"[SKIP] Vocabulary note is currently under review, not marking for mnemonic regeneration: {note_id}")
            continue

        note = col.get_note(note_id)
        if mark_word_note_for_mnemonic_generation(note):
            marked_note_ids.append(note_id)

    return marked_note_ids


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
    note_ids = col.find_notes(query)

    active_review_note_id = current_review_note_id()
    if active_review_note_id is not None:
        note_ids = [note_id for note_id in note_ids if note_id != active_review_note_id]

    return note_ids


def find_vocab_notes_with_generatable_mnemonics():
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in find_vocab_notes_with_generatable_mnemonics, skipping.")
        return []

    query = (
        'deck:"Encountered::Vocabulary" '
        f'tag:{get_anki_tag("requires_vocabulary_reading_mnemonic")} '
        f"{_autogeneration_exclusion_query()}"
    )

    print(f"[DEBUG] Query: {query}")
    note_ids = col.find_notes(query)

    active_review_note_id = current_review_note_id()
    if active_review_note_id is not None:
        note_ids = [note_id for note_id in note_ids if note_id != active_review_note_id]

    return note_ids


def process_kanji_cards_for_mnemonics(
    note_ids: Optional[list[int]] = None,
    should_continue: Optional[Callable[[], bool]] = None,
):
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in process_kanji_cards_for_mnemonics, skipping.")
        return []

    if note_ids is None:
        note_ids = []

    processed_note_ids = []

    for note_id in note_ids:
        if should_continue is not None and not should_continue():
            log_action("[INFO] Stopping mnemonic generation because generation is no longer allowed.")
            return processed_note_ids

        note = col.get_note(note_id)
        processed_note_ids.append(note_id)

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
                resource_cache,
            )

            note["meaning_mnemonic"] = meaning_mnemonic
            note["reading_mnemonic"] = reading_mnemonic
            note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
            note.remove_tag(get_anki_tag("mnemonic_failed"))

            col.update_note(note)
            unsuspend_note_cards_if_ready(note)
            log_action(f"[INFO] Mnemonics for note: {note.id} generated.")
        except MissingReadingHomophoneError as e:
            log_action(f"[INFO] Missing reading homophone for note: {note.id}, error: {e}")
            note.add_tag(get_anki_tag("requires_manual_homophone_config"))
            note.flush()
            suspend_note_cards(note, "missing reading homophone")
        except Exception as e:
            log_action(f"[ERROR] Failed to generate mnemonics for note: {note.id}, error: {e}")
            note.add_tag(get_anki_tag("mnemonic_failed"))
            note.flush()
            suspend_note_cards(note, "mnemonic generation failed")

    return processed_note_ids


def process_vocab_cards_for_mnemonics(
    note_ids: Optional[list[int]] = None,
    should_continue: Optional[Callable[[], bool]] = None,
):
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in process_vocab_cards_for_mnemonics, skipping.")
        return []

    if note_ids is None:
        note_ids = []

    processed_note_ids = []

    for note_id in note_ids:
        if should_continue is not None and not should_continue():
            log_action("[INFO] Stopping mnemonic generation because generation is no longer allowed.")
            return processed_note_ids

        note = col.get_note(note_id)
        processed_note_ids.append(note_id)

        if not is_word_note(note):
            log_action(f"[SKIP] Note is not a vocabulary note: {note_id}")
            continue

        word = note["word"]
        reading_for_mnemonic = first_reading(note["readings"])

        print(f"[DEBUG] Generating vocabulary reading mnemonic for {word}")

        try:
            if not vocabulary_needs_reading_mnemonic(word, reading_for_mnemonic, col=col):
                note.remove_tag(get_anki_tag("requires_vocabulary_reading_mnemonic"))
                note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
                col.update_note(note)
                unsuspend_note_cards_if_ready(note)
                log_action(f"[INFO] Vocabulary note does not require reading mnemonic: {note.id}")
                continue

            vocabulary_meaning = extract_primary_meaning(note["meanings"])
            reading_mnemonic = get_vocabulary_reading_mnemonic(
                word,
                vocabulary_meaning,
                reading_for_mnemonic,
                resource_cache,
                col=col,
            )

            note["reading_mnemonic"] = reading_mnemonic
            note.remove_tag(get_anki_tag("requires_vocabulary_reading_mnemonic"))
            note.remove_tag(get_anki_tag("requires_manual_homophone_config"))
            note.remove_tag(get_anki_tag("mnemonic_failed"))

            col.update_note(note)
            unsuspend_note_cards_if_ready(note)
            log_action(f"[INFO] Vocabulary mnemonic for note: {note.id} generated.")
        except MissingReadingHomophoneError as e:
            log_action(f"[INFO] Missing vocabulary reading homophone for note: {note.id}, error: {e}")
            note.add_tag(get_anki_tag("requires_manual_homophone_config"))
            note.flush()
            suspend_note_cards(note, "missing vocabulary reading homophone")
        except Exception as e:
            log_action(f"[ERROR] Failed to generate vocabulary mnemonic for note: {note.id}, error: {e}")
            note.add_tag(get_anki_tag("mnemonic_failed"))
            note.flush()
            suspend_note_cards(note, "vocabulary mnemonic generation failed")

    return processed_note_ids
