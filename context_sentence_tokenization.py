import re
from dataclasses import dataclass

from .utils import kata_to_hira


_JANOME_TOKENIZER = None


@dataclass(frozen=True)
class TargetWordSpan:
    start: int
    end: int


def _janome_tokenizer():
    global _JANOME_TOKENIZER

    if _JANOME_TOKENIZER is None:
        from janome.tokenizer import Tokenizer

        _JANOME_TOKENIZER = Tokenizer()
    return _JANOME_TOKENIZER


def _word_match_values(word, kana):
    values = {word}
    if kana:
        values.update(part.strip() for part in re.split(r"[|,、\s]+", kana) if part.strip())

    normalized_values = set(values)
    normalized_values.update(kata_to_hira(value) for value in values)
    return normalized_values


def _token_matches_word(token, match_values):
    candidates = [
        token.surface,
        token.base_form,
        token.reading,
        kata_to_hira(token.reading),
    ]
    return any(candidate and candidate != "*" and candidate in match_values for candidate in candidates)


def _is_auxiliary_token(token):
    return token.part_of_speech.startswith("助動詞")


def _is_suru_compound_start(tokens, index, match_values):
    token = tokens[index]
    next_index = index + 1

    if next_index >= len(tokens):
        return False

    next_token = tokens[next_index]
    if next_token.base_form != "する":
        return False

    for value in match_values:
        if not value.endswith("する"):
            continue

        stem = value[:-2]
        if stem and token.surface == stem:
            return True

        token_reading = kata_to_hira(token.reading)
        if stem and token_reading == stem:
            return True

    return False


def _span_end(tokens, index):
    end_index = index + 1

    while end_index < len(tokens) and _is_auxiliary_token(tokens[end_index]["token"]):
        end_index += 1

    return tokens[end_index - 1]["end"]


def _token_infos(text):
    cursor = 0
    token_infos = []

    for token in _janome_tokenizer().tokenize(text):
        surface = token.surface
        index = text.find(surface, cursor)
        if index < 0:
            continue

        token_infos.append({
            "token": token,
            "start": index,
            "end": index + len(surface),
        })
        cursor = index + len(surface)

    return token_infos


def target_word_spans(text, word, kana):
    match_values = _word_match_values(word, kana)
    token_infos = _token_infos(text)
    tokens = [token_info["token"] for token_info in token_infos]
    spans = []
    index = 0

    while index < len(token_infos):
        token_info = token_infos[index]
        token = token_info["token"]
        is_match = _token_matches_word(token, match_values)
        is_suru_compound = _is_suru_compound_start(tokens, index, match_values)

        if not is_match and not is_suru_compound:
            index += 1
            continue

        start = token_info["start"]
        end = _span_end(token_infos, index + 1 if is_suru_compound else index)
        if is_suru_compound:
            end = max(end, token_info["end"])

        spans.append(TargetWordSpan(start, end))

        while index < len(token_infos) and token_infos[index]["end"] <= end:
            index += 1

    return spans
