from html.parser import HTMLParser

from .base import (
    MeaningFormat,
    VocabularyMeaningFormatter,
    render_meaning_list,
    split_parenthesized_tag_text,
    unique,
)


class _YomitanGlossaryParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.li_depth = 0
        self.in_i = False
        self.glossary_depth = 0
        self.current_tags = []
        self.current_glosses = []
        self.current_gloss = []
        self.current_is_forms = False
        self.form_text = []
        self.items = []
        self.forms = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag == "li":
            self.li_depth += 1
            if self.li_depth == 1:
                self.current_tags = []
                self.current_glosses = []
                self.current_is_forms = False
                self.form_text = []
            elif self.glossary_depth:
                self.current_gloss = []

        if self.li_depth == 1 and tag == "i":
            self.in_i = True

        if attrs_dict.get("data-sc-content") == "glossary":
            self.glossary_depth += 1

    def handle_endtag(self, tag):
        if tag == "i":
            self.in_i = False

        if tag in ("ul", "ol") and self.glossary_depth:
            self.glossary_depth -= 1

        if tag == "li" and self.li_depth:
            if self.li_depth > 1 and self.glossary_depth:
                gloss = " ".join(self.current_gloss).strip()
                if gloss:
                    self.current_glosses.append(gloss)

            if self.li_depth == 1:
                if self.current_is_forms:
                    self.forms.extend(" ".join(self.form_text).split("|"))
                elif self.current_glosses:
                    self.items.append((self.current_tags, "; ".join(self.current_glosses)))
            self.li_depth -= 1

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text or not self.li_depth:
            return

        if self.in_i:
            if "forms" in text:
                self.current_is_forms = True
            self.current_tags.extend(split_parenthesized_tag_text(text))
        elif self.glossary_depth and self.li_depth > 1:
            self.current_gloss.append(text)
        elif self.current_is_forms:
            self.form_text.append(text)


class YomitanMeaningFormatter(VocabularyMeaningFormatter):
    def can_format(self, source, tags, meaning):
        lowered_tags = {tag.casefold() for tag in tags or []}
        return "yomitan" in lowered_tags or "yomitan-glossary" in meaning

    def format(self, source, tags, meaning):
        parser = _YomitanGlossaryParser()
        parser.feed(meaning or "")
        return MeaningFormat(
            html=render_meaning_list(parser.items),
            lookup_candidates=unique(parser.forms),
        )
