from html.parser import HTMLParser

from .base import MeaningFormat, VocabularyMeaningFormatter, render_meaning_list, split_tag_text, unique


class _KOReaderMeaningParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.li_depth = 0
        self.span_classes = []
        self.in_alts = False
        self.current_tags = []
        self.current_gloss = []
        self.items = []
        self.alts = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        classes = set(attrs_dict.get("class", "").split())

        if tag == "div" and "alts" in classes:
            self.in_alts = True

        if tag == "li":
            self.li_depth += 1
            if self.li_depth == 1:
                self.current_tags = []
                self.current_gloss = []

        if self.li_depth and tag == "span":
            self.span_classes.append(classes)

    def handle_endtag(self, tag):
        if tag == "div" and self.in_alts:
            self.in_alts = False

        if self.li_depth and tag == "span" and self.span_classes:
            self.span_classes.pop()

        if tag == "li" and self.li_depth:
            if self.li_depth == 1:
                tags = " ".join(self.current_tags).strip()
                gloss = " ".join(self.current_gloss).strip()
                if gloss:
                    self.items.append((split_tag_text(tags), gloss))
            self.li_depth -= 1

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text:
            return

        if self.in_alts:
            self.alts.append(text)
            return

        if not self.li_depth or not self.span_classes:
            return

        classes = self.span_classes[-1]
        if "tags" in classes:
            self.current_tags.append(text)
        elif "gloss" in classes:
            self.current_gloss.append(text)


class KOReaderMeaningFormatter(VocabularyMeaningFormatter):
    def can_format(self, source, tags, meaning):
        lowered_tags = {tag.casefold() for tag in tags or []}
        return "koreader" in lowered_tags or 'class="definition"' in meaning or "JMdict KOReader" in meaning

    def format(self, source, tags, meaning):
        parser = _KOReaderMeaningParser()
        parser.feed(meaning or "")

        lookup_candidates = []
        for alts in parser.alts:
            if alts.casefold().startswith("also written:"):
                alts = alts.split(":", 1)[1]
            lookup_candidates.extend(alts.split(","))

        return MeaningFormat(
            html=render_meaning_list(parser.items),
            lookup_candidates=unique(lookup_candidates),
        )
