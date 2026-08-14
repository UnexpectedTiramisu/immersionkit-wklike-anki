import html
import re
from dataclasses import dataclass, field

from ..yomitan_sense_remapper import YOMITAN_TAG_DESCRIPTIONS, from_yomitan_tag


@dataclass
class MeaningFormat:
    html: str = ""
    lookup_candidates: list[str] = field(default_factory=list)


class VocabularyMeaningFormatter:
    def can_format(self, source, tags, meaning):
        return False

    def format(self, source, tags, meaning):
        return MeaningFormat()


def format_sense_tags(tags):
    if not tags:
        return ""

    formatted_tags = []
    for tag in tags:
        label = html.escape(tag)
        tooltip = from_yomitan_tag(tag)
        if tooltip == tag:
            formatted_tags.append(f'<span class="meaning-tag">{label}</span>')
            continue

        escaped_tooltip = html.escape(tooltip, quote=True)
        formatted_tags.append(
            f'<span class="meaning-tag" data-tooltip="{escaped_tooltip}" '
            f'tabindex="0">{label}</span>'
        )
    return " | ".join(formatted_tags)


def render_meaning_list(items):
    rendered_items = []
    for tags, gloss in items:
        gloss = " ".join(str(gloss).split()).strip()
        if not gloss:
            continue

        formatted_tags = format_sense_tags(tags)
        prefix = f"{formatted_tags} " if formatted_tags else ""
        rendered_items.append(f"<li>{prefix}{html.escape(gloss)}</li>")

    if not rendered_items:
        return ""

    return f'<ol class="meanings">{"".join(rendered_items)}</ol>'


def split_tag_text(raw_tags):
    tags = []
    for part in re.split(r"\s*\|\s*|,\s*", raw_tags or ""):
        part = " ".join(part.split()).strip()
        if not part:
            continue

        tokens = part.split()
        if tokens and all(token in YOMITAN_TAG_DESCRIPTIONS for token in tokens):
            candidates = tokens
        else:
            candidates = [part]

        for candidate in candidates:
            if candidate not in tags:
                tags.append(candidate)
    return tags


def split_parenthesized_tag_text(raw_tags):
    text = (raw_tags or "").strip()
    text = re.sub(r"^\(|\)$", "", text)
    tags = []
    for tag in split_tag_text(text):
        if tag.isdigit() or tag == "forms":
            continue
        tags.append(tag)
    return tags


def clean_lookup_candidate(candidate):
    candidate = html.unescape(candidate or "")
    candidate = re.sub(r"[（(][★⚠㊒\s]*[）)]", "", candidate)
    return candidate.strip()


def unique(values):
    result = []
    for value in values:
        value = clean_lookup_candidate(value)
        if value and value not in result:
            result.append(value)
    return result
