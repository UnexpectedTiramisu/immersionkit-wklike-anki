import re


def kata_to_hira(s: str) -> str:
    # Convert a katakana string to hiragana
    return ''.join(
        chr(ord(ch) - 0x60) if 'ァ' <= ch <= 'ン' else ch
        for ch in s
    )


def remove_kana(text: str) -> str:
    return re.sub(r"[\u3040-\u30ff]", "", text)


def get_kanji_chars(text: str) -> str:
    return re.sub(r"[^\u4e00-\u9faf]", "", text)


def dedupe_pairs(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return list(dict.fromkeys(pairs))