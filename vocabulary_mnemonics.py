from .cache import resource_cache
from .utils import get_kanji_chars, kata_to_hira


KANJI_NOTE_TYPE = "Encountered Kanji Model"


def vocabulary_needs_reading_mnemonic(word: str, reading: str, col=None) -> bool:
    if not word or not reading:
        return False

    normalized_reading = kata_to_hira(reading)
    if not get_kanji_chars(word):
        return False

    return not _can_compose_reading_from_known_parts(word, normalized_reading, col=col)


def _can_compose_reading_from_known_parts(word: str, reading: str, col=None) -> bool:
    positions = {0}

    for char in word:
        next_positions = set()

        if _is_kana(char):
            normalized_char = kata_to_hira(char)
            for position in positions:
                if reading.startswith(normalized_char, position):
                    next_positions.add(position + len(normalized_char))
        elif _is_kanji(char):
            candidates = _known_readings_for_kanji(char, col=col)
            if not candidates:
                return False

            for position in positions:
                for candidate in candidates:
                    if reading.startswith(candidate, position):
                        next_positions.add(position + len(candidate))
        else:
            next_positions = positions

        if not next_positions:
            return False

        positions = next_positions

    return len(reading) in positions


def _known_readings_for_kanji(kanji: str, col=None) -> set[str]:
    readings = set()
    readings.update(_known_yaml_readings_for_kanji(kanji))
    readings.update(_learned_note_readings_for_kanji(kanji, col=col))
    return {reading for reading in readings if reading}


def _known_yaml_readings_for_kanji(kanji: str) -> set[str]:
    for _, data in resource_cache.known_kanji().items():
        if data.get("word") != kanji:
            continue

        readings = set()
        for reading in data.get("readings_on", []):
            readings.update(_reading_variants(reading))
        for reading in data.get("readings_kun", []):
            readings.update(_reading_variants(reading))
        return readings

    return set()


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

    return variants


def _is_kana(char: str) -> bool:
    return "\u3040" <= char <= "\u30ff"


def _is_kanji(char: str) -> bool:
    return "\u4e00" <= char <= "\u9faf"
