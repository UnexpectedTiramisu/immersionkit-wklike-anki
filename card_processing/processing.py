import aqt

from .cards import create_kanji_card
from ..config.tag_config import get_anki_tag, source_staging_tag, tag_prefix


KANJI_DECK_QUERY = 'deck:"Encountered::Kanji"'
VOCABULARY_DECK_QUERY = 'deck:"Encountered::Vocabulary"'


def _collection(col=None):
    if col is not None:
        return col
    if aqt.mw and aqt.mw.col:
        return aqt.mw.col
    raise RuntimeError("Anki collection is not available")


def _source_tag_query(staging_note_id=None):
    if staging_note_id is not None:
        return f"tag:{source_staging_tag(staging_note_id)}"
    return f"tag:{tag_prefix('source_staging')}*"


def list_created_kanji_cards(staging_note_id=None, col=None):
    """
    Return note ids for kanji cards created by processing staging notes.
    If staging_note_id is provided, only cards created from that note are returned.
    """
    collection = _collection(col)
    return collection.find_notes(f"{KANJI_DECK_QUERY} {_source_tag_query(staging_note_id)}")


def list_created_vocabulary_cards(staging_note_id=None, col=None):
    """
    Return note ids for vocabulary cards created by processing staging notes.
    If staging_note_id is provided, only cards created from that note are returned.
    """
    collection = _collection(col)
    return collection.find_notes(f"{VOCABULARY_DECK_QUERY} {_source_tag_query(staging_note_id)}")


def unprocess(staging_note_id, col=None):
    """
    Delete vocabulary and kanji notes created from a staging note, then remove the
    processed tag from the staging note.
    """
    collection = _collection(col)
    created_note_ids = list_created_vocabulary_cards(staging_note_id, collection)
    created_note_ids += list_created_kanji_cards(staging_note_id, collection)

    if created_note_ids:
        collection.remove_notes(created_note_ids)

    staging_note = collection.get_note(staging_note_id)
    processed_tags = {get_anki_tag("processed"), "ac_processed"}
    for processed_tag in processed_tags:
        if processed_tag in staging_note.tags:
            staging_note.tags.remove(processed_tag)
    staging_note.flush()

    return created_note_ids


def reprocess_kanji(kanji_note_id, col=None):
    """
    Refresh an existing kanji note by re-running kanji card generation in update mode.
    Returns the updated note, or False when generation fails.
    """
    collection = _collection(col)
    note = collection.get_note(kanji_note_id)
    return create_kanji_card(note["kanji"], collection, update_note=note)
