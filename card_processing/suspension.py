from ..diagnostics.addon_logging import log_action
from ..runtime.state import get_wk_level
from ..config.tag_config import get_anki_tag, get_autogeneration_exclude_tags, tag_prefix


KANJI_NOTE_TYPE = "Encountered Kanji Model"
WORD_NOTE_TYPE = "Encountered Word Model"
MNEMONIC_FIELDS = ("meaning_mnemonic", "reading_mnemonic")


def suspend_note_cards(note, reason: str) -> None:
    card_ids = _note_card_ids(note)
    if not card_ids:
        return

    note.col.sched.suspend_cards(card_ids)
    log_action(f"[SUSPEND] Suspended note {note.id}: {reason}")


def unsuspend_note_cards_if_ready(note) -> bool:
    reasons = blocking_reasons(note)
    if reasons:
        log_action(f"[SKIP] Note {note.id} remains suspended: {', '.join(reasons)}")
        return False

    card_ids = _note_card_ids(note)
    if not card_ids:
        return False

    note.col.sched.unsuspend_cards(card_ids)
    log_action(f"[UNSUSPEND] Unsuspended note {note.id}")
    return True


def is_note_reviewable(note) -> bool:
    return not blocking_reasons(note)


def blocking_reasons(note) -> list[str]:
    reasons = []
    tags = note.tags

    if any(tag.startswith(tag_prefix("requires_kanji")) for tag in tags):
        reasons.append("requires kanji")

    if not is_note_available_for_current_level(tags):
        reasons.append("wk level")

    for tag in get_autogeneration_exclude_tags():
        if tag in tags:
            reasons.append(tag)

    if _is_kanji_note(note):
        for field in MNEMONIC_FIELDS:
            if field in note and not note[field]:
                reasons.append(f"missing {field}")

    if _is_word_note(note) and get_anki_tag("requires_vocabulary_reading_mnemonic") in tags:
        if "reading_mnemonic" in note and not note["reading_mnemonic"]:
            reasons.append("missing vocabulary reading_mnemonic")

    return reasons


def _is_kanji_note(note) -> bool:
    return note is not None and note.note_type()["name"] == KANJI_NOTE_TYPE and "kanji" in note


def _is_word_note(note) -> bool:
    return note is not None and note.note_type()["name"] == WORD_NOTE_TYPE and "word" in note


def is_note_available_for_current_level(tags) -> bool:
    unlock_prefix = tag_prefix("unlock_at_wk")
    wk_tags = [tag for tag in tags if tag.startswith(unlock_prefix)]
    if not wk_tags:
        return True

    current_level = get_wk_level()
    for wk_tag in wk_tags:
        required_level = int(wk_tag.split(unlock_prefix, 1)[1])
        if required_level > current_level:
            return False

    return True


def _note_card_ids(note) -> list[int]:
    return [card.id for card in note.cards()]
