import re
from html import unescape
from html.parser import HTMLParser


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


class _PrimaryMeaningParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.li_depth = 0
        self.ignored_span_depth = 0
        self.completed_first_li = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if self.completed_first_li:
            return

        attrs_dict = dict(attrs)
        if tag == "li":
            self.li_depth += 1

        if self.li_depth and tag == "span":
            classes = set(attrs_dict.get("class", "").split())
            if "meaning-tag" in classes or "meaning-see" in classes:
                self.ignored_span_depth += 1

    def handle_endtag(self, tag):
        if self.completed_first_li:
            return

        if self.li_depth and tag == "span" and self.ignored_span_depth:
            self.ignored_span_depth -= 1

        if tag == "li" and self.li_depth:
            self.li_depth -= 1
            if self.li_depth == 0:
                self.completed_first_li = True

    def handle_data(self, data):
        if self.li_depth and not self.ignored_span_depth:
            self.parts.append(data)


def extract_primary_meaning(meanings_html: str) -> str:
    if not meanings_html:
        return ""

    parser = _PrimaryMeaningParser()
    parser.feed(meanings_html)
    text = " ".join(part.strip() for part in parser.parts if part.strip())

    if not text:
        text = re.sub(r"<[^>]+>", " ", meanings_html)
        text = unescape(text)

    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^\s*(?:\\|/|,|;|\||:|-)+\s*", "", text).strip()
    return text.split(";")[0].strip()


def first_reading(readings: str) -> str:
    if not readings:
        return ""

    return readings.splitlines()[0].strip()
