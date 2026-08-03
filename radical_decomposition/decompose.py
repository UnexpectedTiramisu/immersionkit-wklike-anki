from pathlib import Path
import xml.etree.ElementTree as ET

from ..cache import resource_cache
from ..paths import KANJIVG_BASE_PATH
from ..utils import dedupe_pairs

KVG = "{http://kanjivg.tagaini.net}"
SVG = "{http://www.w3.org/2000/svg}"

def kanjivg_filename(char: str) -> str:
    return f"{ord(char):05x}.svg"


def decompose_kanji(kanji: str) -> list[tuple[str, str]]:
    kanji_svg_filename = kanjivg_filename(kanji)
    # open the svg, traverse its tree and compare to wk db
    filepath = Path(KANJIVG_BASE_PATH).joinpath(kanji_svg_filename)
    print("Kanji filepath: " + str(filepath))
    # todo check if file even exists
    svg_root = ET.parse(filepath).getroot()

    radical_collection: list[tuple[str, str]] = []

    # get kanji composition root
    stroke_paths_group = find_stroke_paths_group(svg_root)
    for sp in stroke_paths_group:
        if local_name(sp.tag) == "g":
            radical_collection.extend(parse_kvg_group_for_db_match(sp))

    # deduplicate radical collection by first str
    unique_radical_list = dedupe_pairs(radical_collection)

    return unique_radical_list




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


# todo detect partial child radical resolving; if so, report, so that parent radicals can be created
def parse_kvg_group_for_db_match(group: ET.Element) -> list[tuple[str, str]]:
    cur_node_type = local_name(group.tag)

    curNode = {
        "id": group.attrib.get("id"),
        "element": group.attrib.get(KVG + "element")
    }

    cur_node_element = curNode.get("element")
    print("Inspecting id " + str(curNode.get("id")) + " with element " + str(cur_node_element))

    # We could match the elements contained in path to known radicals, but we cannot use string comparison.
    # A character containing a "㇐" type path does not map to "一", as they are different characters.
    # Visual matching will help with this.

    #if cur_node_type == "path" and cur_node_element is None:
    #    node_type = group.attrib.get(KVG + "type")
    #    if elementlike_type_only(node_type):
    #        cur_node_element = node_type

    if cur_node_element is not None:
        # check if curNode is in our radical db, if so, do not traverse further
        cur_node_radical_name = resource_cache.radical_name(curNode.get("element"))
        print(f"Retrieved name {cur_node_radical_name} from element {curNode.get('element')}")
        if cur_node_radical_name != "?":
            # found our radical
            return [(cur_node_element, cur_node_radical_name)]
        #

    radicals_in_children: list[tuple[str, str]] = []
    for child in group:
        child_name = local_name(child.tag)

        print("Currently inspected " + str(cur_node_element) + " has child " + str(child_name) + "")

        radicals_in_children.extend(parse_kvg_group_for_db_match(child))
        print("Radicals found in children is now " + str(radicals_in_children))

    return radicals_in_children


def has_latin_char(char: str) -> bool:
    for c in char:
        if ord("A") <= ord(c) <= ord("Z") or ord("a") <= ord(c) <= ord("z"):
            return True
    return False

def elementlike_type_only(element: str):
    return len(element) == 1 and not has_latin_char(element)
