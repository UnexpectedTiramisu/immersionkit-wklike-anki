import re

from ..yomitan_sense_remapper import YOMITAN_TAG_DESCRIPTIONS
from .base import MeaningFormat, VocabularyMeaningFormatter, render_meaning_list, unique


class PlainTextMeaningFormatter(VocabularyMeaningFormatter):
    def can_format(self, source, tags, meaning):
        return True

    def format(self, source, tags, meaning):
        items = []
        lookup_candidates = []

        for line in (meaning or "").splitlines():
            line = line.strip()
            if not line:
                continue

            if re.match(r"(?i)^also written:", line):
                lookup_candidates.extend(line.split(":", 1)[1].split(","))
                continue

            tags, gloss = self._parse_line(line)
            if gloss:
                items.append((tags, gloss))

        return MeaningFormat(
            html=render_meaning_list(items),
            lookup_candidates=unique(lookup_candidates),
        )

    def _parse_line(self, line):
        tags = []
        gloss_parts = []

        for part in line.split("|"):
            part = part.strip()
            if not part:
                continue

            tokens = part.split()
            known_prefix = []
            while tokens and tokens[0] in YOMITAN_TAG_DESCRIPTIONS:
                known_prefix.append(tokens.pop(0))

            tags.extend(tag for tag in known_prefix if tag not in tags)
            gloss = " ".join(tokens).strip()
            if gloss:
                gloss_parts.append(gloss)

        return tags, " ".join(gloss_parts).strip()
