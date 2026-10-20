from dataclasses import dataclass

from PIL import Image


MASK_SIZE = 64
MASK_PADDING = 4
BLACK_THRESHOLD = 220
PHASH_WEIGHT = 0.25
SHAPE_WEIGHT = 0.75
IOU_WEIGHT = 0.35
CHAMFER_WEIGHT = 0.65


@dataclass
class VisualProfile:
    canvas: Image.Image
    mask: set[tuple[int, int]]
    distance_map: dict[tuple[int, int], int]


@dataclass
class VisualReference(VisualProfile):
    perceptual_hash: object


def build_visual_profile(canvas: Image.Image) -> VisualProfile:
    mask = normalize_glyph_mask(canvas)
    return VisualProfile(canvas=canvas, mask=mask, distance_map=build_distance_map(mask))


def build_visual_reference(canvas: Image.Image, perceptual_hash) -> VisualReference:
    mask = normalize_glyph_mask(canvas)
    return VisualReference(
        canvas=canvas,
        mask=mask,
        distance_map=build_distance_map(mask),
        perceptual_hash=perceptual_hash,
    )


def normalize_glyph_mask(image: Image.Image) -> set[tuple[int, int]]:
    grayscale = image.convert("L")
    black_pixels = {
        (x_coord, y_coord)
        for y_coord in range(grayscale.height)
        for x_coord in range(grayscale.width)
        if grayscale.getpixel((x_coord, y_coord)) < BLACK_THRESHOLD
    }

    if not black_pixels:
        return set()

    min_x = min(point[0] for point in black_pixels)
    max_x = max(point[0] for point in black_pixels)
    min_y = min(point[1] for point in black_pixels)
    max_y = max(point[1] for point in black_pixels)

    cropped = grayscale.crop((min_x, min_y, max_x + 1, max_y + 1))
    available_size = MASK_SIZE - (MASK_PADDING * 2)
    scale = min(available_size / cropped.width, available_size / cropped.height)
    target_size = (
        max(1, round(cropped.width * scale)),
        max(1, round(cropped.height * scale)),
    )

    resampling_filter = Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS
    resized = cropped.resize(target_size, resampling_filter)
    normalized = Image.new("L", (MASK_SIZE, MASK_SIZE), 255)
    normalized.paste(
        resized,
        (
            round((MASK_SIZE - resized.width) / 2),
            round((MASK_SIZE - resized.height) / 2),
        ),
    )

    return {
        (x_coord, y_coord)
        for y_coord in range(normalized.height)
        for x_coord in range(normalized.width)
        if normalized.getpixel((x_coord, y_coord)) < BLACK_THRESHOLD
    }


def visual_similarity_confidence(
    query_profile: VisualProfile,
    reference: VisualReference,
    query_hash,
    *,
    phash_bits: int,
) -> float:
    phash_distance = query_hash - reference.perceptual_hash
    phash_confidence = clamp01(1.0 - (phash_distance / phash_bits))

    shape_confidence = shape_similarity(query_profile, reference)

    return clamp01((PHASH_WEIGHT * phash_confidence) + (SHAPE_WEIGHT * shape_confidence))


def shape_similarity(query_profile: VisualProfile, reference: VisualReference) -> float:
    if not query_profile.mask and not reference.mask:
        return 1.0
    if not query_profile.mask or not reference.mask:
        return 0.0

    iou_confidence = intersection_over_union(query_profile.mask, reference.mask)
    chamfer_confidence = chamfer_similarity(query_profile, reference)
    return clamp01((IOU_WEIGHT * iou_confidence) + (CHAMFER_WEIGHT * chamfer_confidence))


def intersection_over_union(
    query_mask: set[tuple[int, int]],
    reference_mask: set[tuple[int, int]],
) -> float:
    intersection_size = len(query_mask & reference_mask)
    union_size = len(query_mask | reference_mask)
    if union_size == 0:
        return 1.0
    return intersection_size / union_size


def chamfer_similarity(query_profile: VisualProfile, reference: VisualReference) -> float:
    average_distance = (
        average_distance_from_map(query_profile.mask, reference.distance_map)
        + average_distance_from_map(reference.mask, query_profile.distance_map)
    ) / 2
    return 1.0 / (1.0 + average_distance)


def average_distance_from_map(
    source_mask: set[tuple[int, int]],
    distance_map: dict[tuple[int, int], int],
) -> float:
    total_distance = 0.0
    for source_point in source_mask:
        total_distance += distance_map[source_point]

    return total_distance / len(source_mask)


def build_distance_map(mask: set[tuple[int, int]]) -> dict[tuple[int, int], int]:
    max_distance = MASK_SIZE * 2
    distance_map = {
        (x_coord, y_coord): 0 if (x_coord, y_coord) in mask else max_distance
        for y_coord in range(MASK_SIZE)
        for x_coord in range(MASK_SIZE)
    }

    for y_coord in range(MASK_SIZE):
        for x_coord in range(MASK_SIZE):
            point = (x_coord, y_coord)
            if x_coord > 0:
                distance_map[point] = min(distance_map[point], distance_map[(x_coord - 1, y_coord)] + 1)
            if y_coord > 0:
                distance_map[point] = min(distance_map[point], distance_map[(x_coord, y_coord - 1)] + 1)

    for y_coord in range(MASK_SIZE - 1, -1, -1):
        for x_coord in range(MASK_SIZE - 1, -1, -1):
            point = (x_coord, y_coord)
            if x_coord < MASK_SIZE - 1:
                distance_map[point] = min(distance_map[point], distance_map[(x_coord + 1, y_coord)] + 1)
            if y_coord < MASK_SIZE - 1:
                distance_map[point] = min(distance_map[point], distance_map[(x_coord, y_coord + 1)] + 1)

    return distance_map


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))
