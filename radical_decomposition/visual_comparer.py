import os
from dataclasses import dataclass
from io import BytesIO
from typing import Optional, Union, overload
from urllib.parse import urlparse
from urllib.request import urlopen

import imagehash
from PIL import Image, ImageDraw, ImageFont

from ..resources.cache import resource_cache


CANVAS_SIZE = 64
CANVAS_PADDING = 4
PHASH_BITS = 64
FONT_CANDIDATES = (
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/System/Library/Fonts/ヒラギノ明朝 ProN.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
)


@dataclass
class VisualRadicalMatch:
    confidence: float
    character_id: int


def _load_font(font_size):
    for font_path in FONT_CANDIDATES:
        if os.path.exists(font_path):
            return ImageFont.truetype(font_path, font_size)

    for font_name in ("NotoSansCJK-Regular.ttc", "Noto Sans CJK JP", "Hiragino Sans"):
        try:
            return ImageFont.truetype(font_name, font_size)
        except OSError:
            pass

    return ImageFont.load_default()


def _new_canvas():
    return Image.new("L", (CANVAS_SIZE, CANVAS_SIZE), 255)


def _resampling_filter():
    if hasattr(Image, "Resampling"):
        return Image.Resampling.LANCZOS
    return Image.LANCZOS

# support rendering radicals that define a character in the "word" property
def render_char_to_canvas(character):
    # render the given character (str) to a 64 x 64 canvas right in the center
    # return the canvas
    if not isinstance(character, str) or not character:
        raise ValueError("character must be a non-empty string")

    available_size = CANVAS_SIZE - (CANVAS_PADDING * 2)
    selected_font = _load_font(available_size)
    selected_bbox = None

    for font_size in range(available_size, 7, -1):
        font = _load_font(font_size)
        bbox = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), character, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]

        if text_width <= available_size and text_height <= available_size:
            selected_font = font
            selected_bbox = bbox
            break

    if selected_bbox is None:
        selected_bbox = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
            (0, 0),
            character,
            font=selected_font,
        )

    canvas = _new_canvas()
    draw = ImageDraw.Draw(canvas)

    text_width = selected_bbox[2] - selected_bbox[0]
    text_height = selected_bbox[3] - selected_bbox[1]
    x = ((CANVAS_SIZE - text_width) / 2) - selected_bbox[0]
    y = ((CANVAS_SIZE - text_height) / 2) - selected_bbox[1]

    draw.text((round(x), round(y)), character, font=selected_font, fill=0)
    return canvas

# support rendering wk "image_filename" radicals as well
def render_image_to_canvas(image_url):
    if not isinstance(image_url, str) or not image_url:
        raise ValueError("image_url must be a non-empty string")

    parsed_url = urlparse(image_url)
    if parsed_url.scheme in ("http", "https"):
        with urlopen(image_url) as response:
            image = Image.open(BytesIO(response.read()))
            image.load()
    else:
        image = Image.open(image_url)
        image.load()

    image = image.convert("RGBA")
    bbox = image.getchannel("A").getbbox()
    if bbox is None:
        bbox = image.convert("L").point(lambda pixel: 255 - pixel).getbbox()
    if bbox is None:
        return _new_canvas()

    image = image.crop(bbox)
    available_size = CANVAS_SIZE - (CANVAS_PADDING * 2)
    image.thumbnail((available_size, available_size), _resampling_filter())

    image_canvas = Image.new("RGBA", image.size, (255, 255, 255, 255))
    image_canvas.alpha_composite(image)

    canvas = _new_canvas()
    x = round((CANVAS_SIZE - image_canvas.width) / 2)
    y = round((CANVAS_SIZE - image_canvas.height) / 2)
    canvas.paste(image_canvas.convert("L"), (x, y))
    return canvas

# hide complexity of word / image decisions, render a radical using the wk item id
def render_radical_id(radical_id):
    entry = resource_cache.radical_entry(radical_id)
    if entry is None:
        raise ValueError(f"Unknown radical id: {radical_id}")

    word = entry.get("word")
    if word:
        return render_char_to_canvas(word)

    image_filename = entry.get("image_filename")
    if image_filename:
        image_path = resource_cache.radical_image_path(image_filename)
        return render_image_to_canvas(image_path)

    raise ValueError(f"Radical id has no word or image filename: {radical_id}")


@overload
def get_perceptual_hash(character: str):
    ...


@overload
def get_perceptual_hash(*, radical_id: Union[str, int]):
    ...


@overload
def get_perceptual_hash(*, canvas: Image.Image):
    ...


def get_perceptual_hash(
    character: Optional[str] = None,
    *,
    radical_id: Union[str, int, None] = None,
    canvas: Optional[Image.Image] = None,
):
    # call render_char_to_canvas for the given character
    # call imagehash.phash() on the canvas retrieved from it
    # return the perc hash
    if sum(value is not None for value in (character, radical_id, canvas)) != 1:
        raise ValueError("Provide exactly one of character, radical_id, or canvas")

    if canvas is None:
        if radical_id is not None:
            canvas = render_radical_id(radical_id)
        else:
            canvas = render_char_to_canvas(character)

    return imagehash.phash(canvas)

def build_reference_hash_db():
    # get all characters from cache.radicals_db
    # iterate, get_perceptual_hash for them
    # for characters that have an image_filename instead of a word, this means having to load the image,
    # and rendering it on the canvas
    # the images are transparent background pngs with only the character in black.
    # store them in cache, interact via cache.py, using self._radicals_perceptual_hashes
    reference_hashes = {}

    for radical_id, entry in resource_cache.radical_entries().items():
        if not entry.get("word") and not entry.get("image_filename"):
            continue

        reference_hashes[str(radical_id)] = get_perceptual_hash(radical_id=radical_id)

    resource_cache.set_radicals_perceptual_hashes(reference_hashes)
    return reference_hashes

@overload
def best_matches(char: str, limit=5):
    ...


@overload
def best_matches(*, canvas: Image.Image, limit=5):
    ...


def best_matches(char: Optional[str] = None, limit=5, *, canvas: Optional[Image.Image] = None):
    # get_perceptual_hash for char
    # for all reference_hashes in cache, compare distance
    # sort
    # retrieve the "limit" best ones
    # build visualradicalmatch for them such that confidence is between 0 and 1, 1 being exact match
    # such that character is the matching reference character from the cache by id
    # and that the id is the radical id from cache
    # return list of visualradicalmatch
    if limit < 1:
        return []

    if (char is None) == (canvas is None):
        raise ValueError("Provide exactly one of char or canvas")

    if canvas is not None:
        character_hash = get_perceptual_hash(canvas=canvas)
    else:
        character_hash = get_perceptual_hash(char)
    reference_hashes = resource_cache.radicals_perceptual_hashes()
    if reference_hashes is None:
        reference_hashes = build_reference_hash_db()

    matches = []
    for radical_id, reference_hash in reference_hashes.items():
        distance = character_hash - reference_hash
        confidence = max(0.0, min(1.0, 1.0 - (distance / PHASH_BITS)))
        matches.append((confidence, int(radical_id)))

    matches.sort(key=lambda match: (-match[0], match[1]))

    return [
        VisualRadicalMatch(confidence=confidence, character_id=radical_id)
        for confidence, radical_id in matches[:limit]
    ]
