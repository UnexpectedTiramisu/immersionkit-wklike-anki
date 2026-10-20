from dataclasses import dataclass
from itertools import product
from typing import Optional
import unicodedata

from ..resources.cache import resource_cache
from ..japanese.text import get_kanji_chars, kata_to_hira


KANJI_NOTE_TYPE = "Encountered Kanji Model"


@dataclass(frozen=True)
class VocabularyReadingPart:
    text: str
    reading: str
    kind: str
    needs_mnemonic: bool


def vocabulary_needs_reading_mnemonic(word: str, reading: str, col=None) -> bool:
    if not word or not reading:
        return False

    if not get_kanji_chars(word):
        return False

    return any(part.needs_mnemonic for part in segment_vocabulary_reading(word, reading, col=col))


def vocabulary_reading_mnemonic_parts(word: str, reading: str, col=None) -> list[VocabularyReadingPart]:
    return [
        part
        for part in segment_vocabulary_reading(word, reading, col=col)
        if part.needs_mnemonic and part.reading
    ]


def segment_vocabulary_reading(
    word: str,
    reading: str,
    col=None,
    kanji_readings_lookup=None,
) -> list[VocabularyReadingPart]:
    if not word or not reading:
        return []

    normalized_reading = kata_to_hira(reading)
    tokens = _word_reading_tokens(word)
    path = _segment_tokens(tokens, normalized_reading, col=col, kanji_readings_lookup=kanji_readings_lookup)
    if path is not None:
        return path

    kanji = get_kanji_chars(word)
    if not kanji:
        return []

    return [
        VocabularyReadingPart(
            text=kanji,
            reading=normalized_reading,
            kind="compound",
            needs_mnemonic=True,
        )
    ]


def _word_reading_tokens(word: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    index = 0
    while index < len(word):
        char = word[index]
        if _is_kanji(char):
            start = index
            while index < len(word) and _is_kanji(word[index]):
                index += 1
            tokens.append(("kanji", word[start:index]))
        elif _is_kana(char):
            start = index
            while index < len(word) and _is_kana(word[index]):
                index += 1
            tokens.append(("kana", word[start:index]))
        else:
            tokens.append(("other", char))
            index += 1
    return tokens


def _segment_tokens(
    tokens: list[tuple[str, str]],
    reading: str,
    *,
    col=None,
    kanji_readings_lookup=None,
) -> Optional[list[VocabularyReadingPart]]:
    def parse(token_index: int, reading_position: int) -> Optional[list[VocabularyReadingPart]]:
        if token_index == len(tokens):
            return [] if reading_position == len(reading) else None

        token_kind, token_text = tokens[token_index]
        if token_kind == "other":
            return parse(token_index + 1, reading_position)

        if token_kind == "kana":
            token_reading = kata_to_hira(token_text)
            if not reading.startswith(token_reading, reading_position):
                return None

            rest = parse(token_index + 1, reading_position + len(token_reading))
            if rest is None:
                return None

            return [
                VocabularyReadingPart(
                    text=token_text,
                    reading=token_reading,
                    kind="kana",
                    needs_mnemonic=False,
                ),
                *rest,
            ]

        candidates: list[list[VocabularyReadingPart]] = []
        min_end = reading_position + 1
        for end_position in range(min_end, len(reading) + 1):
            span = reading[reading_position:end_position]
            token_parts = _kanji_token_reading_parts(
                token_text,
                span,
                col=col,
                kanji_readings_lookup=kanji_readings_lookup,
            )
            rest = parse(token_index + 1, end_position)
            if token_parts is not None and rest is not None:
                candidates.append([*token_parts, *rest])

        if not candidates:
            return None

        return min(candidates, key=_segmentation_score)

    return parse(0, 0)


def _kanji_token_reading_parts(
    token: str,
    reading: str,
    col=None,
    kanji_readings_lookup=None,
) -> Optional[list[VocabularyReadingPart]]:
    if not reading:
        return None

    if len(token) == 1:
        is_known = reading in _known_readings_for_kanji(
            token,
            col=col,
            kanji_readings_lookup=kanji_readings_lookup,
        )
        return [
            VocabularyReadingPart(
                text=token,
                reading=reading,
                kind="kanji",
                needs_mnemonic=not is_known,
            )
        ]

    known_parts = _compose_kanji_run_reading_parts(
        token,
        reading,
        col=col,
        kanji_readings_lookup=kanji_readings_lookup,
    )
    if known_parts is not None:
        if any(not part.needs_mnemonic for part in known_parts):
            return known_parts

    return [
        VocabularyReadingPart(
            text=token,
            reading=reading,
            kind="compound",
            needs_mnemonic=True,
        )
    ]


def _compose_kanji_run_reading_parts(
    token: str,
    reading: str,
    *,
    col=None,
    kanji_readings_lookup=None,
) -> Optional[list[VocabularyReadingPart]]:
    def parse(char_index: int, reading_position: int) -> Optional[list[VocabularyReadingPart]]:
        if char_index == len(token):
            return [] if reading_position == len(reading) else None

        char = token[char_index]
        remaining_chars = len(token) - char_index - 1
        candidates = sorted(
            _known_readings_for_kanji(char, col=col, kanji_readings_lookup=kanji_readings_lookup),
            key=lambda item: (-len(item), item),
        )
        paths: list[list[VocabularyReadingPart]] = []
        for candidate in candidates:
            if not reading.startswith(candidate, reading_position):
                continue

            rest = parse(char_index + 1, reading_position + len(candidate))
            if rest is None:
                continue

            paths.append([
                VocabularyReadingPart(
                    text=char,
                    reading=candidate,
                    kind="kanji",
                    needs_mnemonic=False,
                ),
                *rest,
            ])

        max_unknown_end = len(reading) - remaining_chars
        for end_position in range(reading_position + 1, max_unknown_end + 1):
            span = reading[reading_position:end_position]
            rest = parse(char_index + 1, end_position)
            if rest is None:
                continue

            paths.append([
                VocabularyReadingPart(
                    text=char,
                    reading=span,
                    kind="kanji",
                    needs_mnemonic=True,
                ),
                *rest,
            ])

        if paths:
            return min(paths, key=_segmentation_score)

        return None

    return parse(0, 0)


def _segmentation_score(parts: list[VocabularyReadingPart]) -> tuple[int, int, int]:
    mnemonic_parts = [part for part in parts if part.needs_mnemonic]
    return (
        len(mnemonic_parts),
        sum(len(part.reading) for part in mnemonic_parts),
        len(parts),
    )


def _known_readings_for_kanji(kanji: str, col=None, kanji_readings_lookup=None) -> set[str]:
    readings = set()
    if kanji_readings_lookup is None:
        readings.update(_known_yaml_readings_for_kanji(kanji))
    else:
        for reading in kanji_readings_lookup(kanji) or ():
            readings.update(_reading_variants(reading))
    readings.update(_learned_note_readings_for_kanji(kanji, col=col))
    return {reading for reading in readings if reading}


def _known_yaml_readings_for_kanji(kanji: str) -> set[str]:
    readings = set()
    for reading in resource_cache.kanji_readings(kanji):
        readings.update(_reading_variants(reading))
    for reading in resource_cache.vocabulary_kanji_readings(kanji):
        readings.update(_reading_variants(reading))
    return readings


def _learned_note_readings_for_kanji(kanji: str, col=None) -> set[str]:
    if col is None:
        return set()

    readings = set()
    try:
        note_ids = col.find_notes(f'note:"{KANJI_NOTE_TYPE}" kanji:"{kanji}"')
    except Exception:
        return readings

    for note_id in note_ids:
        note = col.get_note(note_id)
        for field in ("reading_on", "reading_kun"):
            if field in note and note[field]:
                readings.update(_reading_variants(note[field]))

    return readings


def _reading_variants(reading: str) -> set[str]:
    normalized = kata_to_hira(str(reading).strip())
    if not normalized:
        return set()

    variants = {normalized}
    if "." in normalized:
        variants.add(normalized.split(".", 1)[0])
        variants.add(normalized.replace(".", ""))

    for variant in tuple(variants):
        variants.update(_kana_voice_variants(variant))

    return variants


def _kana_voice_variants(reading: str) -> set[str]:
    char_variants = [_kana_char_voice_variants(char) for char in reading]
    return {"".join(chars) for chars in product(*char_variants)}


def _kana_char_voice_variants(char: str) -> set[str]:
    variants = {char}
    decomposed = unicodedata.normalize("NFD", char)
    base = decomposed[0]
    if base != char:
        variants.add(base)

    for mark in ("\u3099", "\u309a"):
        voiced = unicodedata.normalize("NFC", base + mark)
        if voiced != base and len(voiced) == 1 and _is_kana(voiced):
            variants.add(voiced)

    return variants


def _is_kana(char: str) -> bool:
    return "\u3040" <= char <= "\u30ff"


def _is_kanji(char: str) -> bool:
    return "\u4e00" <= char <= "\u9faf"
