from dataclasses import dataclass, field
from pathlib import Path
import xml.etree.ElementTree as ET
from typing import Optional

from PIL import Image, ImageDraw
from svgpathtools import parse_path

from ..resources.cache import resource_cache
from ..paths import KANJIVG_BASE_PATH
from ..japanese.text import dedupe_pairs
from .visual_comparer import CANVAS_PADDING, CANVAS_SIZE, VisualRadicalMatch, best_matches

KVG = "{http://kanjivg.tagaini.net}"
SVG = "{http://www.w3.org/2000/svg}"
VISUAL_MATCH_LIMIT = 5
SVG_PATH_SEGMENT_SAMPLES = 12


@dataclass
class KvgNode:
    node_id: str
    element: Optional[str]
    position: Optional[str]
    xml_element: ET.Element
    children: list["KvgNode"] = field(default_factory=list)
    path_elements: list[ET.Element] = field(default_factory=list)
    path_ids: set[str] = field(default_factory=set)
    depth: int = 0


@dataclass
class DecompositionCandidate:
    source_node_id: str
    path_ids: set[str]
    match_type: str
    radical_id: Optional[int]
    radical_key: Optional[str]
    radical_name: Optional[str]
    confidence: float
    alternatives: list[VisualRadicalMatch] = field(default_factory=list)
    depth: int = 0


@dataclass
class DecompositionResult:
    confirmed: list[DecompositionCandidate]
    suggestions: list[DecompositionCandidate]
    unassigned_path_ids: set[str]


def kanjivg_filename(char: str) -> str:
    return f"{ord(char):05x}.svg"


def decompose_kanji(kanji: str) -> list[tuple[str, str]]:
    decomposition = decompose_kanji_with_suggestions(kanji)
    radical_collection = [
        (candidate.radical_key, candidate.radical_name)
        for candidate in decomposition.confirmed
        if candidate.radical_key is not None and candidate.radical_name is not None
    ]
    return dedupe_pairs(radical_collection)


def decompose_kanji_with_suggestions(kanji: str) -> DecompositionResult:
    kanji_svg_filename = kanjivg_filename(kanji)
    filepath = Path(KANJIVG_BASE_PATH).joinpath(kanji_svg_filename)
    print("Kanji filepath: " + str(filepath))

    svg_root = ET.parse(filepath).getroot()
    stroke_paths_group = find_stroke_paths_group(svg_root)

    confirmed: list[DecompositionCandidate] = []
    suggestions: list[DecompositionCandidate] = []
    consumed_path_ids: set[str] = set()
    all_path_ids: set[str] = set()

    for child in stroke_paths_group:
        if local_name(child.tag) != "g":
            continue

        kvg_tree = build_kvg_tree(child)
        all_path_ids.update(kvg_tree.path_ids)
        confirmed.extend(collect_exact_matches(kvg_tree, consumed_path_ids))
        suggestions.extend(collect_visual_suggestions(kvg_tree, consumed_path_ids, skip_current=True))

    suggestions.sort(
        key=lambda candidate: (
            -len(candidate.path_ids),
            -candidate.confidence,
            candidate.depth,
            candidate.radical_id if candidate.radical_id is not None else 0,
        )
    )

    return DecompositionResult(
        confirmed=confirmed,
        suggestions=suggestions,
        unassigned_path_ids=all_path_ids - consumed_path_ids,
    )


def local_name(tag: str) -> str:
    """Return the local tag name without XML namespace."""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def find_stroke_paths_group(root: ET.Element) -> ET.Element:
    for elem in root.iter():
        if local_name(elem.tag) == "g":
            elem_id = elem.attrib.get("id", "")
            if elem_id.startswith("kvg:StrokePaths_"):
                return elem

    raise ValueError("Could not find KanjiVG StrokePaths group")


def build_kvg_tree(group: ET.Element, depth: int = 0) -> KvgNode:
    node = KvgNode(
        node_id=group.attrib.get("id", ""),
        element=group.attrib.get(KVG + "element"),
        position=group.attrib.get(KVG + "position"),
        xml_element=group,
        depth=depth,
    )

    for child in group:
        child_name = local_name(child.tag)
        if child_name == "g":
            child_node = build_kvg_tree(child, depth + 1)
            node.children.append(child_node)
            node.path_elements.extend(child_node.path_elements)
            node.path_ids.update(child_node.path_ids)
        elif child_name == "path":
            path_id = child.attrib.get("id")
            if path_id is None:
                path_id = f"{node.node_id}:path:{len(node.path_elements)}"
                child.attrib["id"] = path_id
            node.path_elements.append(child)
            node.path_ids.add(path_id)

    return node


def collect_exact_matches(node: KvgNode, consumed_path_ids: set[str]) -> list[DecompositionCandidate]:
    if not node.path_ids:
        return []

    if node.element is not None:
        radical_name = resource_cache.radical_name(node.element)
        if radical_name != "?":
            consumed_path_ids.update(node.path_ids)
            return [
                DecompositionCandidate(
                    source_node_id=node.node_id,
                    path_ids=set(node.path_ids),
                    match_type="exact",
                    radical_id=resource_cache.radical_id_for_char(node.element),
                    radical_key=node.element,
                    radical_name=radical_name,
                    confidence=1.0,
                    depth=node.depth,
                )
            ]

    exact_matches: list[DecompositionCandidate] = []
    for child in node.children:
        exact_matches.extend(collect_exact_matches(child, consumed_path_ids))
    return exact_matches


def collect_visual_suggestions(
    node: KvgNode,
    consumed_path_ids: set[str],
    *,
    skip_current: bool = False,
) -> list[DecompositionCandidate]:
    remaining_path_ids = node.path_ids - consumed_path_ids
    if not remaining_path_ids:
        return []

    suggestions: list[DecompositionCandidate] = []
    if not skip_current:
        candidate_canvas = render_kvg_paths_to_canvas(node.path_elements, remaining_path_ids)
        visual_matches = best_matches(canvas=candidate_canvas, limit=VISUAL_MATCH_LIMIT)
        if visual_matches:
            best_match = visual_matches[0]
            suggestions.append(
                DecompositionCandidate(
                    source_node_id=node.node_id,
                    path_ids=set(remaining_path_ids),
                    match_type="visual",
                    radical_id=best_match.character_id,
                    radical_key=None,
                    radical_name=resource_cache.radical_name(radical_id=best_match.character_id),
                    confidence=best_match.confidence,
                    alternatives=visual_matches,
                    depth=node.depth,
                )
            )

    for child in node.children:
        suggestions.extend(collect_visual_suggestions(child, consumed_path_ids))

    return suggestions


def parse_kvg_group_for_db_match(group: ET.Element) -> list[tuple[str, str]]:
    kvg_tree = build_kvg_tree(group)
    consumed_path_ids: set[str] = set()
    exact_matches = collect_exact_matches(kvg_tree, consumed_path_ids)
    radical_collection = [
        (candidate.radical_key, candidate.radical_name)
        for candidate in exact_matches
        if candidate.radical_key is not None and candidate.radical_name is not None
    ]
    return dedupe_pairs(radical_collection)


def render_kvg_paths_to_canvas(path_elements: list[ET.Element], path_ids: set[str]) -> Image.Image:
    raw_subpaths: list[list[tuple[float, float]]] = []

    for path_element in path_elements:
        path_id = path_element.attrib.get("id")
        if path_id not in path_ids:
            continue

        path_data = path_element.attrib.get("d")
        if not path_data:
            continue

        raw_subpaths.extend(sample_svg_path_points(path_data))

    all_points = [point for subpath in raw_subpaths for point in subpath]
    canvas = Image.new("L", (CANVAS_SIZE, CANVAS_SIZE), 255)
    if not all_points:
        return canvas

    min_x = min(point[0] for point in all_points)
    max_x = max(point[0] for point in all_points)
    min_y = min(point[1] for point in all_points)
    max_y = max(point[1] for point in all_points)

    width = max(max_x - min_x, 1)
    height = max(max_y - min_y, 1)
    available_size = CANVAS_SIZE - (CANVAS_PADDING * 2)
    scale = min(available_size / width, available_size / height)
    offset_x = (CANVAS_SIZE - (width * scale)) / 2
    offset_y = (CANVAS_SIZE - (height * scale)) / 2

    draw = ImageDraw.Draw(canvas)
    stroke_width = max(1, round(3 * scale))

    for subpath in raw_subpaths:
        if len(subpath) < 2:
            continue

        scaled_points = [
            (
                round(offset_x + ((point[0] - min_x) * scale)),
                round(offset_y + ((point[1] - min_y) * scale)),
            )
            for point in subpath
        ]
        draw.line(scaled_points, fill=0, width=stroke_width, joint="curve")

    return canvas


def sample_svg_path_points(path_data: str) -> list[list[tuple[float, float]]]:
    svg_path = parse_path(path_data)
    subpaths: list[list[tuple[float, float]]] = []
    current_subpath: list[tuple[float, float]] = []

    for segment in svg_path:
        segment_start = complex_to_point(segment.start)
        if not current_subpath or current_subpath[-1] != segment_start:
            if current_subpath:
                subpaths.append(current_subpath)
            current_subpath = [segment_start]

        for step in range(1, SVG_PATH_SEGMENT_SAMPLES + 1):
            point = segment.point(step / SVG_PATH_SEGMENT_SAMPLES)
            current_subpath.append(complex_to_point(point))

    if current_subpath:
        subpaths.append(current_subpath)

    return subpaths


def complex_to_point(point: complex) -> tuple[float, float]:
    return point.real, point.imag


def has_latin_char(char: str) -> bool:
    for letter in char:
        if ord("A") <= ord(letter) <= ord("Z") or ord("a") <= ord(letter) <= ord("z"):
            return True
    return False


def elementlike_type_only(element: str):
    return len(element) == 1 and not has_latin_char(element)
