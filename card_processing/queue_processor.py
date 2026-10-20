import aqt

from ..diagnostics.addon_logging import log_action
from ..resources.cache import ResourceDatabaseUnavailable, resource_cache
from .cards import create_kanji_card, create_word_card, get_kanji_level, should_create_kanji_card
from ..runtime.state import get_wk_level, notes_to_process
from ..config.tag_config import get_anki_tag, requires_kanji_tag, source_staging_tag, unlock_at_wk_tag
from ..japanese.text import get_kanji_chars


def on_note_added(col, note, deck_id):
    deck = col.decks.by_name("Encountered::Staging")
    if deck is None:
        return

    if deck["id"] != deck_id:
        return

    if len(note.keys()) == 0:
        print(f"[DEBUG] Note added: {note.keys()}")
        return

    print(f"[DEBUG] Note added: {note.keys()}")

    note_info = {
        "fields": {k: note[k] for k in note.keys()},
        "deck": "Encountered::Staging",
        "preserve_original": False,
    }

    notes_to_process.append(note_info)


def process_queued_notes():
    if not notes_to_process:
        return

    print(f"[DEBUG] Processing queued notes: {notes_to_process}")
    col = aqt.mw.col
    new_kanji = []

    try:
        resource_cache.require_sqlite_database()
    except ResourceDatabaseUnavailable as error:
        log_action(f"[ERROR] {error}")
        from aqt.utils import showWarning

        showWarning(str(error), parent=aqt.mw)
        return

    while notes_to_process:
        note_info = notes_to_process.pop(0)
        source_deck = note_info["deck"]
        preserve_original = note_info.get("preserve_original", False)

        processed_tag = get_anki_tag("processed")
        manual_radical_assignment_tag = get_anki_tag("requires_manual_radical_assignment")
        query = f'deck:"Encountered::Staging" -tag:{processed_tag} -tag:{manual_radical_assignment_tag}'
        for field, value in note_info["fields"].items():
            if value and value != "" and len(value) < 32:
                query += f' {field}:"{value}"'

        note_ids = col.find_notes(query)
        print(f"[DEBUG] Query: {query}, note_ids: {note_ids}")
        for nid in note_ids:
            note = col.get_note(nid)
            if processed_tag in note.tags:
                continue
            if manual_radical_assignment_tag in note.tags:
                continue

            kanji_field = ""
            kana_field = ""
            meaning_field = ""

            word_source = source_deck

            print(f"Note model: {note.note_type()['name']}")

            if note.note_type()["name"] == "Yomitan Encountered":
                word_source = note["SourceURL"]
                kanji_field = note["Japanese"]
                kana_field = note["Kana"]
                meaning_field = note["English"]
            elif note.note_type()["name"] == "DaKanji":
                word_source = "DaKanji"
                kanji_field = note["Kanji"]
                kana_field = note["Kana"]
                meaning_field = note["Translations"]
            else:
                kanji_field = note["kanji"]
                kana_field = note["kana"]
                meaning_field = note["meaning"]

            if not meaning_field:
                log_action(f"[ERROR] Missing meaning for note: {note.id}, skipping.")
                continue

            kanji_only = get_kanji_chars(kanji_field)

            # supplementary information
            context = note["Context"]

            suspend_for_wk_level = False
            suspend_due_to_unknown_kanji = False

            source_tag = source_staging_tag(nid)
            tags = [source_tag]

            max_level = 0
            for char in kanji_only:
                if should_create_kanji_card(char):
                    suspend_due_to_unknown_kanji = True
                    tags.append(requires_kanji_tag(char))
                    if create_kanji_card(char, col, tags=[source_tag]):
                        new_kanji.append(char)
                        print(f"[DEBUG] Kanji {char} created.")
                else:
                    level = get_kanji_level(char)
                    if level and level > get_wk_level():
                        suspend_for_wk_level = True
                        max_level = max(max_level, level)

            if suspend_for_wk_level: tags.append(unlock_at_wk_tag(max_level))

            suspend = suspend_for_wk_level or suspend_due_to_unknown_kanji

            create_word_card(
                kanji_field,
                kana_field,
                list(kanji_only),
                meaning_field,
                word_source,
                context,
                col,
                suspend=suspend,
                tags=tags,
                source_tags=note.tags,
            )

            # todo now that cards are no longer deleted from staging, preserve original is ignored
            # todo remove the preserve original option
            #if source_deck == "Encountered::Staging":
            note.add_tag(processed_tag)
            note.flush()
            log_action(f"[PROCESSED] Staging note: {kanji_field} / {kana_field} the note has the following id: {nid}")
            #else:
            #    log_action(f"[INFO] Source note: {kanji_field} not marked. preserve_original = {preserve_original}")

            print("I am HERE")
