from dataclasses import dataclass, field
from pathlib import Path
import xml.etree.ElementTree as ET
from typing import Optional

from ..resources.cache import resource_cache
from ..paths import KANJIVG_BASE_PATH
from .decompose import (
    DecompositionCandidate,
    decompose_kanji_with_suggestions,
    find_stroke_paths_group,
    kanjivg_filename,
    local_name,
)


@dataclass(frozen=True)
class RadicalDisplay:
    radical_id: Optional[int]
    key: Optional[str]
    name: str
    image_filename: Optional[str] = None
    confidence: Optional[float] = None


@dataclass(frozen=True)
class RenderPath:
    path_id: str
    path_data: str


@dataclass(frozen=True)
class RenderZone:
    zone_id: str
    title: str
    path_ids: set[str]
    status: str
    depth: int
    radical: Optional[RadicalDisplay] = None
    alternatives: list[RadicalDisplay] = field(default_factory=list)


@dataclass(frozen=True)
class KanjiRenderData:
    kanji: str
    view_box: str
    paths: list[RenderPath]
    zones: list[RenderZone]


def get_kanji_render_data(kanji: str) -> KanjiRenderData:
    decomposition = decompose_kanji_with_suggestions(kanji)
    svg_root = _load_kanji_svg_root(kanji)
    candidates = _dedupe_candidates_by_paths([
        *[(candidate, "exact") for candidate in decomposition.confirmed],
        *[(candidate, "suggestion") for candidate in decomposition.suggestions],
    ])

    return KanjiRenderData(
        kanji=kanji,
        view_box=svg_root.attrib.get("viewBox", "0 0 109 109"),
        paths=_extract_render_paths(svg_root),
        zones=[
            _candidate_to_zone(candidate, index, status)
            for index, (candidate, status) in enumerate(candidates, start=1)
        ],
    )


def path_by_id(render_data: KanjiRenderData, path_id: str) -> Optional[RenderPath]:
    for path in render_data.paths:
        if path.path_id == path_id:
            return path
    return None


def paths_for_ids(render_data: KanjiRenderData, path_ids: set[str]) -> list[RenderPath]:
    return [path for path in render_data.paths if path.path_id in path_ids]


def _dedupe_candidates_by_paths(
    candidates: list[tuple[DecompositionCandidate, str]],
) -> list[tuple[DecompositionCandidate, str]]:
    seen_path_sets: set[frozenset[str]] = set()
    deduped: list[tuple[DecompositionCandidate, str]] = []

    for candidate, status in candidates:
        path_set = frozenset(candidate.path_ids)
        if path_set in seen_path_sets:
            continue

        seen_path_sets.add(path_set)
        deduped.append((candidate, status))

    return deduped


def _load_kanji_svg_root(kanji: str) -> ET.Element:
    filepath = Path(KANJIVG_BASE_PATH).joinpath(kanjivg_filename(kanji))
    return ET.parse(filepath).getroot()


def _extract_render_paths(svg_root: ET.Element) -> list[RenderPath]:
    stroke_paths_group = find_stroke_paths_group(svg_root)
    paths: list[RenderPath] = []

    for elem in stroke_paths_group.iter():
        if local_name(elem.tag) != "path":
            continue

        path_id = elem.attrib.get("id")
        path_data = elem.attrib.get("d")
        if path_id and path_data:
            paths.append(RenderPath(path_id=path_id, path_data=path_data))

    return paths


def _candidate_to_zone(candidate: DecompositionCandidate, index: int, status: str) -> RenderZone:
    return RenderZone(
        zone_id=candidate.source_node_id or f"{status}-{index}",
        title=f"Zone {index}",
        path_ids=set(candidate.path_ids),
        status=status,
        depth=candidate.depth,
        radical=_candidate_radical(candidate),
        alternatives=[
            _radical_display(
                radical_id=match.character_id,
                confidence=match.confidence,
            )
            for match in candidate.alternatives
        ],
    )


def _candidate_radical(candidate: DecompositionCandidate) -> Optional[RadicalDisplay]:
    if candidate.radical_id is None and candidate.radical_key is None:
        return None

    return _radical_display(
        radical_id=candidate.radical_id,
        key=candidate.radical_key,
        name=candidate.radical_name,
        confidence=candidate.confidence,
    )


def _radical_display(
    *,
    radical_id: Optional[int],
    key: Optional[str] = None,
    name: Optional[str] = None,
    confidence: Optional[float] = None,
) -> RadicalDisplay:
    entry = resource_cache.radical_entry(radical_id) if radical_id is not None else None
    entry_key = entry.get("word") if entry else None
    image_filename = entry.get("image_filename") if entry else None

    resolved_key = key or entry_key
    resolved_name = name
    if resolved_name is None and radical_id is not None:
        resolved_name = resource_cache.radical_name(radical_id=radical_id)
    if resolved_name is None:
        resolved_name = "?"

    return RadicalDisplay(
        radical_id=radical_id,
        key=resolved_key,
        name=resolved_name,
        image_filename=image_filename,
        confidence=confidence,
    )
