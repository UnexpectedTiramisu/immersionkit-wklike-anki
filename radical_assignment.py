from dataclasses import dataclass
from typing import Iterable, Optional

from .tag_config import get_anki_tag


@dataclass(frozen=True)
class RadicalAssignment:
    key: Optional[str]
    name: str
    image_filename: Optional[str] = None


def radical_remapper(note, radicals: Iterable[RadicalAssignment]) -> None:
    deduped_radicals = _dedupe_radicals(radicals)

    if "radicals" in note:
        note["radicals"] = ", ".join(_radical_display_value(radical) for radical in deduped_radicals)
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


def _radical_display_value(radical: RadicalAssignment) -> str:
    if radical.key:
        return radical.key
    if radical.image_filename:
        return f'<img src="{radical.image_filename}">'
    return radical.name
