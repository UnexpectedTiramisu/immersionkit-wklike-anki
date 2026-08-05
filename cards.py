import html
import re

from .paths import ensure_vendor_path

ensure_vendor_path()

from jamdict import Jamdict

from .addon_logging import log_action
from .cache import resource_cache
from .most_common_reading import get_most_common_reading
from .tts import generate_tts_with_preset
from .radical_decomposition import decompose


SENSE_TAG_LABELS = {
    "noun (common) (futsuumeishi)": "n",
    "noun, used as a suffix": "n-suf",
    "abbreviation": "abbr",
}


def _normalize_meaning_text(value):
    return re.sub(r"\W+", " ", value.casefold()).strip()


def _sense_gloss_text(sense):
    return " ".join(str(gloss) for gloss in sense.gloss)


def _entry_match_score(entry, original_meaning):
    if not original_meaning:
        return 0

    original_words = set(_normalize_meaning_text(original_meaning).split())
    if not original_words:
        return 0

    entry_text = " ".join(_sense_gloss_text(sense) for sense in entry.senses)
    entry_words = set(_normalize_meaning_text(entry_text).split())
    return len(original_words & entry_words)


def _best_word_entry(jam, word, original_meaning):
    result = jam.lookup(word)
    if not result.entries:
        return None

    if not original_meaning:
        return result.entries[0]

    return max(result.entries, key=lambda entry: _entry_match_score(entry, original_meaning))


def _sense_tags(sense):
    tags = []
    for values in (sense.pos, sense.field, sense.misc, sense.dialect):
        for value in values:
            label = SENSE_TAG_LABELS.get(str(value), str(value))
            if label not in tags:
                tags.append(label)
    return tags


def _format_sense_tags(tags):
    if not tags:
        return ""
    return " | ".join(f'<span class="meaning-tag">{html.escape(tag)}</span>' for tag in tags)


def _format_xref_meaning(xref):
    xref_word = str(xref).split("・", 1)[0]
    return html.escape(xref_word)


def _format_word_details(entry, original_meaning=""):
    if not entry or not entry.senses:
        return "", ""

    items = []
    for sense in entry.senses:
        tags = _format_sense_tags(_sense_tags(sense))
        glosses = "; ".join(html.escape(str(gloss)) for gloss in sense.gloss)
        xref_values = [
            xref
            for xref in sense.xref
            if not original_meaning or str(xref).split("・", 1)[0] in original_meaning
        ]
        xrefs = "".join(
            f' <span class="meaning-see">see {_format_xref_meaning(xref)}</span>' for xref in xref_values
        )
        prefix = f"{tags} " if tags else ""
        items.append(f"<li>{prefix}{glosses}{xrefs}</li>")

    reading = "|".join(str(kana_form) for kana_form in entry.kana_forms) if entry.kana_forms else ""
    return f'<ol class="meanings">{"".join(items)}</ol>', reading


def card_exists(col, model_name, field_name, value, subdeck_specifier=""):
    """Return True if a note with the given value exists in an Encountered subdeck."""
    model = col.models.by_name(model_name)
    if not model:
        return False

    idx = None
    for i, f in enumerate(model["flds"]):
        if f["name"] == field_name:
            idx = i
            break
    if idx is None:
        return False

    for _nid in col.find_notes(f'deck:Encountered{subdeck_specifier}* {field_name}:"{value}"'):
        return True
    return False


def should_create_kanji_card(char):
    """Determine if we should create a kanji card."""
    kanji_data = resource_cache.known_kanji()
    if char not in [entry["word"] for entry in kanji_data.values()]:
        return True
    return False


def get_kanji_level(char):
    """Get the WK level for a kanji, returning None if the kanji is unknown."""
    kanji_data = resource_cache.known_kanji()
    for entry in kanji_data.values():
        if entry["word"] == char:
            return entry.get("wk_level")
    return None


def _set_note_fields(note, fields):
    note.fields = []
    for value in fields:
        note.fields.append(value)


def _add_tags(note, tags):
    if not tags:
        return

    for tag in tags:
        note.add_tag(tag)


def _build_kanji_fields(kanji_char):
    """
    Build field values for an Encountered Kanji Model note.
    """
    jam = Jamdict()
    k_result = jam.lookup(kanji_char)
    k_entry = None
    if k_result and k_result.chars:
        for entry in k_result.chars:
            if entry.literal == kanji_char:
                k_entry = entry
                break
    if not k_entry:
        log_action(f"[WARN] No jamdict entry for kanji: {kanji_char}")
        return None

    meanings_val = k_entry.meanings(english_only=True) if callable(k_entry.meanings) else k_entry.meanings
    meanings = "; ".join(str(m) for m in meanings_val) if meanings_val else ""
    reading_on, reading_kun = get_most_common_reading(kanji_char)

    def filter_redundant_components(components):
        """Remove components that are already contained in other components."""
        if not components:
            return []

        component_dict = {}
        for comp in components:
            comp_result = jam.lookup(comp)
            if comp_result and comp_result.chars:
                for entry in comp_result.chars:
                    if entry.literal == comp:
                        component_dict[comp] = entry.components if hasattr(entry, "components") else []
                        break
            else:
                component_dict[comp] = []

        filtered_components = []
        for comp in components:
            is_redundant = False
            for other_comp in components:
                if comp != other_comp and comp in component_dict.get(other_comp, []):
                    print(f"[DEBUG] Removed redundant component {comp}, already contained in {other_comp}")
                    is_redundant = True
                    break
            if not is_redundant:
                filtered_components.append(comp)

        return filtered_components

    kanji_radical_decomposition = decompose.decompose_kanji(kanji_char)
    # result is a list of pairs (tuple) (component, name)
    # split into radicals and radical_names, which are lists; then spit into strings
    radicals, radical_names = zip(*kanji_radical_decomposition)
    radicals = ', '.join([str(s) for s in radicals])
    radical_names = ', '.join([str(s) for s in radical_names])

    return [
        kanji_char,
        meanings,
        reading_on,
        reading_kun,
        "",
        "",
        radicals,
        radical_names,
        "",
        "",
        "",
    ]


def create_kanji_card(kanji_char, col, tags=None, update_note=None):
    """
    Create or update an Anki card for the given kanji character using the
    Encountered Kanji Model. When update_note is provided, no new note is
    created; the existing note is refreshed with newly generated fields.
    """
    if update_note is None and card_exists(col, "Encountered Kanji Model", "kanji", kanji_char, subdeck_specifier="::Kanji"):
        log_action(f"[SKIP] Kanji card for '{kanji_char}' already exists.")
        return False

    fields = _build_kanji_fields(kanji_char)
    if fields is None:
        return False

    print("kanji card data: ", fields)

    if update_note is None:
        model = col.models.by_name("Encountered Kanji Model")
        note = col.new_note(model)
        _set_note_fields(note, fields)
        _add_tags(note, tags)

        deck = col.decks.by_name("Encountered::Kanji")
        col.add_note(note, deck["id"])
        log_action(f"[ADD] Kanji card: {fields}")
    else:
        note = update_note
        _set_note_fields(note, fields)
        _add_tags(note, tags)
        note.flush()
        log_action(f"[UPDATE] Kanji card: {fields}")

    reading_for_tts = fields[2] if fields[2] else fields[3]
    generate_tts_with_preset(note, reading_for_tts, "audio")

    return note


def create_word_card(word, kana, kanji_chars, original_meaning, source, context, col, suspend=False, tags=None):
    """Create a new Anki card using the Encountered Word Model."""
    if card_exists(col, "Encountered Word Model", "word", word):
        log_action(f"[SKIP] Word card for '{word}' already exists.")
        return False

    jam = Jamdict()

    entry = _best_word_entry(jam, word, original_meaning)
    meanings, dictionary_kana = _format_word_details(entry, original_meaning)

    if not kana:
        kana = dictionary_kana

    kanji_names = []
    for char in kanji_chars:
        kresult = jam.lookup(char)
        if kresult.chars:
            meanings_val = (
                kresult.chars[0].meanings(english_only=True)
                if callable(kresult.chars[0].meanings)
                else kresult.chars[0].meanings
            )
            kanji_names.append(str(meanings_val[0]) if meanings_val else "")
        else:
            kanji_names.append("")
    kanji_names_str = ", ".join(kanji_names)

    model = col.models.by_name("Encountered Word Model")
    note = col.new_note(model)
    print(f"[DEBUG] Word: {word}, Kana: {kana}, Kanji: {kanji_chars}, Meaning: {meanings}")
    fields = [
        word,
        meanings,
        kana,
        "",
        "",
        ", ".join(kanji_chars),
        kanji_names_str,
        "",
        context, # context sentecnes
        "",
        "",
        source,
    ]

    _set_note_fields(note, fields)
    _add_tags(note, tags)

    deck = col.decks.by_name("Encountered::Vocabulary")
    col.add_note(note, deck["id"])

    if suspend:
        for card in note.cards():
            card.queue = -1
            card.flush()

    log_action(f"[ADD] Word card: {fields} {'(suspended)' if suspend else ''}")
    generate_tts_with_preset(note, kana, "audio")

    return note


def delete_note(note):
    log_action(f"[DELETE] Staging note: {note['Japanese']} the note has the following id: {note.id}")
    note.col.remove_notes([note.id])
