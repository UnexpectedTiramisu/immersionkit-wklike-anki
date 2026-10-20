import html
import re

from ..paths import ensure_vendor_path

ensure_vendor_path()

from jamdict import Jamdict

from ..diagnostics.addon_logging import log_action
from ..resources.cache import resource_cache
from .suspension import suspend_note_cards
from ..japanese.context_sentence_tokenization import target_word_spans
from ..japanese.most_common_reading import get_most_common_reading
from ..config.tag_config import get_anki_tag
from ..integrations.tts import generate_tts_with_preset
from ..radical_decomposition import decompose
from ..japanese.text import dedupe_pairs, first_reading, kata_to_hira
from ..vocabulary_meaning_formatter import format_vocabulary_meaning
from ..vocabulary_meaning_formatter.base import format_sense_tags
from ..mnemonics.vocabulary import vocabulary_needs_reading_mnemonic
from ..vocabulary_meaning_formatter.yomitan_sense_remapper import remap_sense_tag


_HTML_TAG_PATTERN = re.compile(r"(<[^>]+>)")
_PRE_HIGHLIGHTED_CONTEXT_PATTERN = re.compile(
    r"<(?:b|strong|vocabulary)\b|class=[\"'][^\"']*(?:target-word|vocabulary-highlight|vocab-highlight)",
    re.IGNORECASE,
)


def _highlight_text_spans(text, spans):
    highlighted = []
    cursor = 0

    for span in spans:
        start = span.start
        end = span.end
        highlighted.append(text[cursor:start])
        highlighted.append(f'<span class="target-word inline-target">{text[start:end]}</span>')
        cursor = end

    highlighted.append(text[cursor:])
    return "".join(highlighted)


def _highlight_exact_context_matches(word, context):
    escaped_word = re.escape(word)
    highlighted_parts = []

    for part in _HTML_TAG_PATTERN.split(context):
        if not part:
            continue

        if _HTML_TAG_PATTERN.fullmatch(part):
            highlighted_parts.append(part)
            continue

        highlighted_parts.append(
            re.sub(
                escaped_word,
                f'<span class="target-word inline-target">{word}</span>',
                part,
            )
        )

    return "".join(highlighted_parts)


def highlight_context_word(word, kana, context):
    if not word or not context or _PRE_HIGHLIGHTED_CONTEXT_PATTERN.search(context):
        return context

    highlighted_parts = []
    did_highlight = False

    try:
        for part in _HTML_TAG_PATTERN.split(context):
            if not part:
                continue

            if _HTML_TAG_PATTERN.fullmatch(part):
                highlighted_parts.append(part)
                continue

            spans = target_word_spans(part, word, kana)
            highlighted_part = _highlight_text_spans(part, spans) if spans else part
            highlighted_parts.append(highlighted_part)
            did_highlight = did_highlight or bool(spans)
    except ImportError:
        highlighted_parts = []

    if did_highlight:
        return "".join(highlighted_parts)

    return _highlight_exact_context_matches(word, context)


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


def _lookup_word_candidates(word, original_meaning, extra_candidates=None):
    candidates = []

    for candidate in (word, kata_to_hira(word), *(extra_candidates or [])):
        if candidate and candidate not in candidates:
            candidates.append(candidate)

    also_written_match = re.search(r"(?i)also written:\s*([^<\n]+)", original_meaning or "")
    if also_written_match:
        for candidate in re.split(r"[,;、]\s*", also_written_match.group(1)):
            candidate = candidate.strip()
            if candidate and candidate not in candidates:
                candidates.append(candidate)

    return candidates


def _best_word_entry(jam, word, original_meaning, extra_candidates=None):
    entries = []
    for candidate in _lookup_word_candidates(word, original_meaning, extra_candidates):
        result = jam.lookup(candidate)
        entries.extend(entry for entry in result.entries if entry not in entries)

    if not entries:
        return None

    if not original_meaning:
        return entries[0]

    return max(entries, key=lambda entry: _entry_match_score(entry, original_meaning))


def _sense_tags(sense):
    tags = []
    for values in (sense.pos, sense.field, sense.misc, sense.dialect):
        for value in values:
            label = remap_sense_tag(value)
            if label not in tags:
                tags.append(label)
    return tags


def _format_xref_meaning(xref):
    xref_word = str(xref).split("・", 1)[0]
    return html.escape(xref_word)


def _format_word_details(entry, original_meaning=""):
    if not entry or not entry.senses:
        return "", ""

    items = []
    for sense in entry.senses:
        tags = format_sense_tags(_sense_tags(sense))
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

    reading = "\n".join(str(kana_form) for kana_form in entry.kana_forms) if entry.kana_forms else ""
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
    return not resource_cache.kanji_exists(char)


def get_kanji_level(char):
    """Get the WK level for a kanji, returning None if the kanji is unknown."""
    return resource_cache.kanji_level(char)


def get_kanji_primary_meaning(char, jam=None):
    """Get the primary kanji meaning from the resource cache, falling back to Jamdict."""
    primary_meaning = resource_cache.kanji_primary_meaning(char)
    if primary_meaning:
        return primary_meaning

    jam = jam or Jamdict()
    kresult = jam.lookup(char)
    if not kresult.chars:
        return ""

    meanings_val = (
        kresult.chars[0].meanings(english_only=True)
        if callable(kresult.chars[0].meanings)
        else kresult.chars[0].meanings
    )
    return str(meanings_val[0]) if meanings_val else ""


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

    kanji_radical_decomposition = decompose.decompose_kanji_with_suggestions(kanji_char)
    radical_collection = dedupe_pairs([
        (candidate.radical_key, candidate.radical_name)
        for candidate in kanji_radical_decomposition.confirmed
        if candidate.radical_key is not None and candidate.radical_name is not None
    ])
    radicals, radical_names = zip(*radical_collection) if radical_collection else ([], [])
    radicals = ', '.join([str(s) for s in radicals])
    radical_names = ', '.join([str(s) for s in radical_names])

    return (
        [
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
        ],
        bool(kanji_radical_decomposition.suggestions),
    )


def create_kanji_card(kanji_char, col, tags=None, update_note=None):
    """
    Create or update an Anki card for the given kanji character using the
    Encountered Kanji Model. When update_note is provided, no new note is
    created; the existing note is refreshed with newly generated fields.
    """
    if update_note is None and card_exists(col, "Encountered Kanji Model", "kanji", kanji_char, subdeck_specifier="::Kanji"):
        log_action(f"[SKIP] Kanji card for '{kanji_char}' already exists.")
        return False

    kanji_fields = _build_kanji_fields(kanji_char)
    if kanji_fields is None:
        return False
    fields, requires_manual_radical_assignment = kanji_fields
    note_tags = list(tags) if tags else []
    if requires_manual_radical_assignment:
        note_tags.append(get_anki_tag("requires_manual_radical_assignment"))

    print("kanji card data: ", fields)

    if update_note is None:
        model = col.models.by_name("Encountered Kanji Model")
        note = col.new_note(model)
        _set_note_fields(note, fields)
        _add_tags(note, note_tags)

        deck = col.decks.by_name("Encountered::Kanji")
        col.add_note(note, deck["id"])
        suspend_note_cards(note, "kanji setup incomplete")
        log_action(f"[ADD] Kanji card: {fields}")
    else:
        note = update_note
        _set_note_fields(note, fields)
        _add_tags(note, note_tags)
        note.flush()
        suspend_note_cards(note, "kanji setup incomplete")
        log_action(f"[UPDATE] Kanji card: {fields}")

    reading_for_tts = fields[2] if fields[2] else fields[3]
    generate_tts_with_preset(note, reading_for_tts, "audio")

    return note


def create_word_card(
    word,
    kana,
    kanji_chars,
    original_meaning,
    source,
    context,
    col,
    suspend=False,
    tags=None,
    source_tags=None,
):
    """Create a new Anki card using the Encountered Word Model."""
    if card_exists(col, "Encountered Word Model", "word", word):
        log_action(f"[SKIP] Word card for '{word}' already exists.")
        return False

    jam = Jamdict()

    formatted_meaning = format_vocabulary_meaning(source, source_tags, original_meaning)
    entry = _best_word_entry(jam, word, original_meaning, formatted_meaning.lookup_candidates)
    dictionary_meanings, dictionary_kana = _format_word_details(entry, original_meaning)
    meanings = formatted_meaning.html or dictionary_meanings

    if not kana:
        kana = dictionary_kana

    kanji_names = []
    for char in kanji_chars:
        kanji_names.append(get_kanji_primary_meaning(char, jam=jam))
    kanji_names_str = ", ".join(kanji_names)
    highlighted_context = highlight_context_word(word, kana, context)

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
        highlighted_context, # context sentences
        "",
        "",
        source,
    ]

    _set_note_fields(note, fields)
    _add_tags(note, tags)

    deck = col.decks.by_name("Encountered::Vocabulary")
    col.add_note(note, deck["id"])

    if vocabulary_needs_reading_mnemonic(word, first_reading(kana), col=col):
        note.add_tag(get_anki_tag("requires_vocabulary_reading_mnemonic"))
        note.flush()
        suspend_note_cards(note, "vocabulary reading mnemonic pending")

    if suspend:
        suspend_note_cards(note, "vocabulary setup incomplete")

    log_action(f"[ADD] Word card: {fields} {'(suspended)' if suspend else ''}")
    generate_tts_with_preset(note, first_reading(kana), "audio")

    return note


def delete_note(note):
    log_action(f"[DELETE] Staging note: {note['Japanese']} the note has the following id: {note.id}")
    note.col.remove_notes([note.id])
