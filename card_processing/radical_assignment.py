import os
from dataclasses import dataclass
from html import escape
from typing import Iterable, Optional

from ..resources.cache import resource_cache
from ..config.tag_config import get_anki_tag


@dataclass(frozen=True)
class RadicalAssignment:
    key: Optional[str]
    name: str
    image_filename: Optional[str] = None


def radical_remapper(note, radicals: Iterable[RadicalAssignment]) -> None:
    deduped_radicals = _dedupe_radicals(radicals)

    if "radicals" in note:
        note["radicals"] = ", ".join(_radical_display_value(note, radical) for radical in deduped_radicals)
    if "radicals_names" in note:
        note["radicals_names"] = ", ".join(radical.name for radical in deduped_radicals)

    manual_tag = get_anki_tag("requires_manual_radical_assignment")
    if hasattr(note, "remove_tag"):
        note.remove_tag(manual_tag)
    elif hasattr(note, "del_tag"):
        note.del_tag(manual_tag)

    if hasattr(note, "flush"):
        note.flush()


def _dedupe_radicals(radicals: Iterable[RadicalAssignment]) -> list[RadicalAssignment]:
    seen: set[tuple[Optional[str], str, Optional[str]]] = set()
    deduped: list[RadicalAssignment] = []

    for radical in radicals:
        identity = (radical.key, radical.name, radical.image_filename)
        if identity in seen:
            continue

        seen.add(identity)
        deduped.append(radical)

    return deduped


def _radical_display_value(note, radical: RadicalAssignment) -> str:
    if radical.key:
        return radical.key
    if radical.image_filename:
        media_filename = _add_radical_image_to_media(note, radical.image_filename)
        return f'<img src="{escape(media_filename, quote=True)}">'
    return radical.name


def _add_radical_image_to_media(note, image_filename: str) -> str:
    image_path = resource_cache.radical_image_path(image_filename)
    if not image_path or not os.path.exists(image_path):
        raise FileNotFoundError(f"Radical image not found: {image_filename}")

    collection = getattr(note, "col", None)
    if collection is None:
        try:
            from aqt import mw
        except ImportError:
            mw = None

        collection = getattr(mw, "col", None) if mw is not None else None

    media = getattr(collection, "media", None) if collection is not None else None
    if media is None or not hasattr(media, "addFile"):
        raise RuntimeError("Anki media collection is unavailable; cannot add radical image")

    return media.addFile(image_path)
