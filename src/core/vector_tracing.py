"""Lossless polygon tracing of binary stencil masks, without Qt or dependencies.

Each exposed edge of a black (cut) pixel is traced once. Positive signed area
in screen coordinates denotes the outer cut boundary; negative area denotes
a retained island. Collinear vertices are removed without moving any edge.
"""
from dataclasses import dataclass
from functools import cached_property

from core.raster_processing import MAX_PREVIEW_PIXELS

# Stop extremely noisy masks before constructing unbounded vector geometry.
MAX_BOUNDARY_EDGES = 300_000
MAX_CONTOURS = 20_000
DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))


@dataclass(frozen=True)
class VectorResult:
    width: int
    height: int
    contours: tuple
    point_contacts: int = 0
    edited: bool = False

    @cached_property
    def vertices(self):
        return sum(len(contour) for contour in self.contours)

    @cached_property
    def outer_count(self):
        return sum(signed_area2(contour) > 0 for contour in self.contours)

    @cached_property
    def hole_count(self):
        return sum(signed_area2(contour) < 0 for contour in self.contours)


def signed_area2(points):
    """Twice the oriented area (integer pixel units), with implicit closure."""
    return sum(x * yy - xx * y for (x, y), (xx, yy) in
               zip(points, points[1:] + points[:1]))


def _corners(points):
    """Drop exactly collinear vertices of a closed orthogonal lattice walk."""
    n = len(points)
    return tuple(p for i, p in enumerate(points)
                 if not ((points[i - 1][0] == p[0] == points[(i + 1) % n][0])
                         or (points[i - 1][1] == p[1] == points[(i + 1) % n][1])))


def trace_mask(mask, width, height):
    """Return closed, oriented polygon rings from a strictly binary row-major mask.

    Black cells use 4-connectivity. Diagonal corner contacts are flagged
    explicitly: a physically zero-width connection needs operator review.
    No smoothing, resampling, offset, or kerf compensation is applied.
    """
    if (type(width) is not int or type(height) is not int or width <= 0 or height <= 0
            or width * height > MAX_PREVIEW_PIXELS):
        raise ValueError("Dimensioni non valide (massimo 2 milioni di pixel)")
    if not isinstance(mask, bytes) or len(mask) != width * height:
        raise ValueError("Maschera binaria incompleta")
    if len(mask) - mask.count(0) - mask.count(255):
        raise ValueError("Prima genera una maschera bianco e nero")

    stride = width + 1
    edges = set()
    outgoing = {}
    contacts = 0

    def add(x, y, d):
        nonlocal contacts
        vertex = y * stride + x
        edge = vertex * 4 + d
        edges.add(edge)
        prior = outgoing.get(vertex, 0)
        if prior and not prior & (1 << d):
            contacts += 1
        outgoing[vertex] = prior | (1 << d)
        if len(edges) > MAX_BOUNDARY_EDGES:
            raise ValueError("Troppi bordi: aumenta la pulizia dei dettagli prima di vettorizzare")

    for y in range(height):
        row = y * width
        for x in range(width):
            p = row + x
            if mask[p]:
                continue
            # Clockwise, with black on the right of each directed edge.
            if y == 0 or mask[p - width]:
                add(x, y, 0)
            if x == width - 1 or mask[p + 1]:
                add(x + 1, y, 1)
            if y == height - 1 or mask[p + width]:
                add(x + 1, y + 1, 2)
            if x == 0 or mask[p - 1]:
                add(x, y + 1, 3)

    rings = []

    def store_ring(points):
        corners = _corners(points)
        if len(corners) < 4 or signed_area2(corners) == 0:
            raise ValueError("Contorno degenerato")
        rings.append(corners)
        if len(rings) > MAX_CONTOURS:
            raise ValueError("Troppi contorni: aumenta la pulizia dei dettagli")

    # Deterministic traversal; split repeated vertices to avoid self-touching
    # polygons. At a diagonal junction prefer a right turn (4-connected cuts).
    for start in sorted(edges):
        if start not in edges:
            continue
        vertex, direction = divmod(start, 4)
        start_vertex = vertex
        walk = [vertex]
        positions = {vertex: 0}
        while True:
            edge = vertex * 4 + direction
            edges.remove(edge)
            outgoing[vertex] &= ~(1 << direction)
            dx, dy = DIRECTIONS[direction]
            vertex += dy * stride + dx
            if vertex in positions:
                at = positions[vertex]
                store_ring(tuple((v % stride, v // stride) for v in walk[at:]))
                for v in walk[at + 1:]:
                    del positions[v]
                del walk[at + 1:]
                if vertex == start_vertex:
                    break
            else:
                positions[vertex] = len(walk)
                walk.append(vertex)
            available = outgoing.get(vertex, 0)
            # A closed walk can never end at a non-start vertex.
            for next_direction in ((direction + 1) % 4, direction,
                                   (direction - 1) % 4, (direction + 2) % 4):
                if available & (1 << next_direction):
                    direction = next_direction
                    break
            else:
                raise ValueError("Impossibile chiudere un contorno")
    return VectorResult(width, height, tuple(rings), contacts)
