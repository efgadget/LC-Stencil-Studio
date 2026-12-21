"""Non-destructive, dependency-free stencil mask processing.

Input: tightly packed RGBA8 pixels. Output: grayscale binary mask (0=cut,
255=retained material). Processing always starts from the original pixels.
This module can run on a worker thread without Qt objects.
"""
from collections import deque

MAX_PREVIEW_PIXELS = 2_000_000
DEFAULT_SETTINGS = {
    "brightness": 0,
    "contrast": 0,
    "invert": False,
    "remove_background": False,
    "background_tolerance": 35,
    "min_black_area": 0,
    "min_white_area": 0,
}
INT_RANGES = {
    "brightness": (-100, 100),
    "contrast": (-100, 100),
    "background_tolerance": (0, 100),
    "min_black_area": (0, 10_000),
    "min_white_area": (0, 10_000),
}


def normalize_settings(settings=None):
    """Fill defaults for legacy projects, rejecting invalid known values."""
    if settings is None:
        settings = {}
    if not isinstance(settings, dict):
        raise ValueError("Impostazioni immagine non valide")
    result = dict(DEFAULT_SETTINGS)
    for name, (low, high) in INT_RANGES.items():
        value = settings.get(name, result[name])
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"Valore non valido: {name}")
        result[name] = value
    for name in ("invert", "remove_background"):
        value = settings.get(name, result[name])
        if not isinstance(value, bool):
            raise ValueError(f"Valore non valido: {name}")
        result[name] = value
    return result


def _border(width, height):
    for x in range(width):
        yield x
    if height > 1:
        for x in range(width):
            yield (height - 1) * width + x
    for y in range(1, height - 1):
        yield y * width
        if width > 1:
            yield y * width + width - 1


def _neighbours(p, width, n):
    x = p % width
    if x:
        yield p - 1
    if x + 1 < width:
        yield p + 1
    if p >= width:
        yield p - width
    if p + width < n:
        yield p + width


def _dominant_border_color(rgba, width, height):
    """Estimate a uniform edge background conservatively, not an AI cutout."""
    buckets = {}
    opaque = total = 0
    for p in _border(width, height):
        total += 1
        i = p * 4
        if rgba[i + 3] < 128:
            continue
        r, g, b = rgba[i], rgba[i + 1], rgba[i + 2]
        key = (r // 16, g // 16, b // 16)
        bucket = buckets.setdefault(key, [0, 0, 0, 0])
        bucket[0] += 1
        bucket[1] += r
        bucket[2] += g
        bucket[3] += b
        opaque += 1
    # Prefer transparency to a guessed foreground colour if the border
    # already contains transparent space. Avoid guessing very complex edges.
    if not buckets or opaque * 2 < total:
        return None
    count, red, green, blue = max(buckets.values(), key=lambda b: b[0])
    if count * 3 < opaque:
        return None
    return red // count, green // count, blue // count


def _protect_border_background(candidate, protected, width, height):
    """Flood only similar pixels connected to an external border."""
    queue = deque()
    for p in _border(width, height):
        if candidate[p]:
            candidate[p] = 0
            protected[p] = 1
            queue.append(p)
    n = width * height
    while queue:
        p = queue.popleft()
        for other in _neighbours(p, width, n):
            if candidate[other]:
                candidate[other] = 0
                protected[other] = 1
                queue.append(other)


def _clean_regions(mask, width, height, color, minimum, protected):
    """Remove small connected cut spots, or fill small enclosed white holes.

    Regions at least as large as minimum survive. White regions touching the
    exterior or a protected transparent/removed background are never filled.
    Only a bounded list of small-region pixels is kept.
    """
    if minimum <= 1:
        return
    n = width * height
    seen = bytearray(n)
    for start in range(n):
        if seen[start] or mask[start] != color:
            continue
        seen[start] = 1
        queue = deque([start])
        pixels = []
        size = 0
        exterior = False
        while queue:
            p = queue.popleft()
            size += 1
            if size < minimum:
                pixels.append(p)
            elif size == minimum:
                pixels.clear()
            if color == 255 and (
                p < width or p >= n - width or p % width == 0
                or p % width == width - 1 or protected[p]
            ):
                exterior = True
            for other in _neighbours(p, width, n):
                if not seen[other] and mask[other] == color:
                    seen[other] = 1
                    queue.append(other)
        if size < minimum and not exterior:
            for p in pixels:
                mask[p] = 255 - color


def process_rgba(rgba, width, height, threshold=128, settings=None):
    """Return one byte per pixel, applying all settings in deterministic order."""
    settings = normalize_settings(settings)
    if isinstance(threshold, bool) or not isinstance(threshold, int) or not 0 <= threshold <= 255:
        raise ValueError("Soglia non valida")
    if not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
        raise ValueError("Immagine non valida")
    n = width * height
    if n > MAX_PREVIEW_PIXELS:
        raise ValueError("Anteprima: immagine troppo grande (massimo 2 milioni di pixel)")
    if len(rgba) != n * 4:
        raise ValueError("Dati RGBA incompleti")

    factor = (100 + settings["contrast"]) / 100
    brightness = settings["brightness"]
    lut = [max(0, min(255, round((i - 128) * factor + 128 + brightness))) for i in range(256)]
    inverted = settings["invert"]
    reference = (_dominant_border_color(rgba, width, height)
                 if settings["remove_background"] else None)
    candidate = bytearray(n) if reference is not None else None
    tolerance = settings["background_tolerance"]
    if reference is not None:
        rr, gg, bb = reference
    mask = bytearray(n)
    protected = bytearray(n)
    for p in range(n):
        i = p * 4
        r, g, b, a = rgba[i], rgba[i + 1], rgba[i + 2], rgba[i + 3]
        if candidate is not None and (
            a == 0 or max(abs(r - rr), abs(g - gg), abs(b - bb)) <= tolerance
        ):
            candidate[p] = 1
        if not a:
            protected[p] = 1
            mask[p] = 255
            continue
        if a != 255:
            # Composite RGBA against white; transparent pixels remain material.
            r = (r * a + 255 * (255 - a) + 127) // 255
            g = (g * a + 255 * (255 - a) + 127) // 255
            b = (b * a + 255 * (255 - a) + 127) // 255
        gray = (11 * r + 16 * g + 5 * b) // 32
        black = lut[gray] < threshold
        mask[p] = 0 if black != inverted else 255
    if candidate is not None:
        _protect_border_background(candidate, protected, width, height)
        for p, keep in enumerate(protected):
            if keep:
                mask[p] = 255
    _clean_regions(mask, width, height, 0, settings["min_black_area"], protected)
    _clean_regions(mask, width, height, 255, settings["min_white_area"], protected)
    return bytes(mask)
