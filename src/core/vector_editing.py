"""Transactional polygon edits, bounded validation, and undo/redo.

Coordinates are local image pixels, quantized to 0.001 px for consistent
serialization and exact integer geometry predicates.
"""
import math
from collections import Counter

from core.raster_processing import MAX_PREVIEW_PIXELS
from core.vector_tracing import VectorResult, signed_area2

MAX_EDIT_VERTICES = 8000
MAX_VALIDATION_CHECKS = 2_000_000
MAX_HISTORY = 30
SCALE = 1000


def _cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def _on(a, b, p):
    return (_cross(a,b,p) == 0 and min(a[0],b[0]) <= p[0] <= max(a[0],b[0])
            and min(a[1],b[1]) <= p[1] <= max(a[1],b[1]))


def _invalid_intersection(a, b, c, d):
    """Allow a shared endpoint only; reject crossing, T junction and overlap."""
    ab_c, ab_d = _cross(a,b,c), _cross(a,b,d)
    cd_a, cd_b = _cross(c,d,a), _cross(c,d,b)
    if ab_c * ab_d < 0 and cd_a * cd_b < 0:
        return True
    touches = {p for p,u,v in ((a,c,d),(b,c,d),(c,a,b),(d,a,b)) if _on(u,v,p)}
    return bool(touches and (len(touches) != 1 or not touches <= ({a,b} & {c,d})))


def _contains(ring, x2, y2):
    """Point-in-polygon for a point represented by doubled coordinates."""
    inside = False
    for (x,y),(xx,yy) in zip(ring, ring[1:]+ring[:1]):
        if (2*y > y2) != (2*yy > y2):
            # Intersection with the horizontal ray, exact comparison.
            lhs = (x2-2*x)*(yy-y)
            rhs = (y2-2*y)*(xx-x)
            if (lhs < rhs) if yy > y else (lhs > rhs):
                inside = not inside
    return inside


def validate_edited(contours, width, height):
    """Validate persisted or proposed geometry; no intersection is guessed away."""
    if (type(width) is not int or type(height) is not int or width <= 0 or height <= 0
            or width * height > MAX_PREVIEW_PIXELS):
        raise ValueError("Dimensioni vettoriali non valide")
    if not isinstance(contours, (list, tuple)) or not contours or len(contours) > MAX_EDIT_VERTICES // 3:
        raise ValueError("Contorni modificati non validi")
    rings = []
    total = 0
    for contour in contours:
        if not isinstance(contour, (list, tuple)) or len(contour) < 3:
            raise ValueError("Un contorno deve avere almeno tre nodi")
        total += len(contour)
        if total > MAX_EDIT_VERTICES:
            raise ValueError(f"Editor: massimo {MAX_EDIT_VERTICES} nodi complessivi")
        ring = []
        for point in contour:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise ValueError("Nodo non valido")
            for v, limit in zip(point, (width, height)):
                if type(v) not in (int, float) or not 0 <= v <= limit or not math.isfinite(v):
                    raise ValueError("Nodo fuori dall'immagine o non valido")
            ring.append(tuple(round(v*SCALE) for v in point))
        ring = tuple(ring)
        if len(set(ring)) != len(ring) or not signed_area2(ring):
            raise ValueError("Contorno degenerato o nodi coincidenti")
        rings.append(ring)

    edges = []
    bounds = []
    for ri, ring in enumerate(rings):
        xs, ys = zip(*ring)
        bounds.append((min(xs), min(ys), max(xs), max(ys)))
        for a,b in zip(ring, ring[1:]+ring[:1]):
            edges.append((min(a[0],b[0]), max(a[0],b[0]), min(a[1],b[1]), max(a[1],b[1]), ri, a,b))
    # Sweep on the X axis, rejecting pathological validation workloads.
    active = []
    checks = 0
    for edge in sorted(edges):
        xmin,xmax,ymin,ymax,ri,a,b = edge
        next_active = []
        for other in active:
            checks += 1
            if checks > MAX_VALIDATION_CHECKS:
                raise ValueError("Geometria troppo complessa per una modifica sicura")
            if other[1] < xmin:
                continue
            next_active.append(other)
            if other[3] < ymin or other[2] > ymax:
                continue
            if _invalid_intersection(a,b,other[5],other[6]):
                raise ValueError("I tracciati si incrociano o si sovrappongono")
        next_active.append(edge)
        active = next_active

    # A hole must be inside an odd number of other boundaries. Using the
    # midpoint of a segment avoids permitted shared-endpoint ambiguities.
    for ri, ring in enumerate(rings):
        a,b = ring[:2]
        x2,y2 = a[0]+b[0], a[1]+b[1]
        nesting = 0
        for oi, other in enumerate(rings):
            if ri == oi:
                continue
            checks += 1
            if checks > MAX_VALIDATION_CHECKS:
                raise ValueError("Geometria troppo complessa per una modifica sicura")
            left,top,right,bottom = bounds[oi]
            if 2*left < x2 < 2*right and 2*top < y2 < 2*bottom:
                checks += len(other)
                if checks > MAX_VALIDATION_CHECKS:
                    raise ValueError("Geometria troppo complessa per una modifica sicura")
                nesting += _contains(other,x2,y2)
        if (signed_area2(ring) < 0) != bool(nesting % 2):
            raise ValueError("Un contorno interno è uscito dalla propria area o ha orientamento non valido")

    counts = Counter(point for ring in rings for point in ring)
    contacts = sum(n > 1 for n in counts.values())
    normalized = tuple(tuple((x/SCALE,y/SCALE) for x,y in ring) for ring in rings)
    return VectorResult(width,height,normalized,contacts,edited=True)


class VectorEditSession:
    """Edit a working copy; reject an invalid operation atomically."""
    def __init__(self, result):
        if result.vertices > MAX_EDIT_VERTICES:
            raise ValueError(f"Editor: massimo {MAX_EDIT_VERTICES} nodi complessivi")
        self.base = result
        self.current = result
        self._undo = []
        self._redo = []

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def _replace(self, index, ring):
        if not 0 <= index < len(self.current.contours):
            raise ValueError("Contorno non valido")
        rings = list(self.current.contours)
        old = rings[index]
        rings[index] = tuple(ring)
        if tuple(ring) == old:
            return False
        proposed = validate_edited(rings, self.current.width, self.current.height)
        if (signed_area2(proposed.contours[index]) > 0) != (signed_area2(old) > 0):
            raise ValueError("La modifica invertirebbe il contorno")
        self._undo.append(self.current)
        self._undo = self._undo[-MAX_HISTORY:]
        self._redo.clear()
        self.current = proposed
        return True

    def _ring_node(self, ring_index, node_index):
        if not 0 <= ring_index < len(self.current.contours):
            raise ValueError("Contorno non valido")
        ring = self.current.contours[ring_index]
        if not 0 <= node_index < len(ring):
            raise ValueError("Nodo non valido")
        return list(ring)

    def move(self, ring_index, node_index, x, y):
        ring = self._ring_node(ring_index,node_index)
        ring[node_index] = (x,y)
        return self._replace(ring_index,ring)

    def insert(self, ring_index, node_index):
        ring = self._ring_node(ring_index,node_index)
        a,b = ring[node_index],ring[(node_index+1)%len(ring)]
        ring.insert(node_index+1, ((a[0]+b[0])/2,(a[1]+b[1])/2))
        return self._replace(ring_index,ring)

    def delete(self, ring_index, node_index):
        ring = self._ring_node(ring_index,node_index)
        if len(ring) <= 3:
            raise ValueError("Il contorno deve mantenere almeno tre nodi")
        del ring[node_index]
        return self._replace(ring_index,ring)

    def bevel(self, ring_index, fraction=0.15):
        if not 0 < fraction <= 0.25:
            raise ValueError("Smussatura non valida")
        if not 0 <= ring_index < len(self.current.contours):
            raise ValueError("Contorno non valido")
        ring = self.current.contours[ring_index]
        points = []
        for index,(x,y) in enumerate(ring):
            a,b = ring[index-1],ring[(index+1)%len(ring)]
            points.extend(((x+(a[0]-x)*fraction,y+(a[1]-y)*fraction),
                           (x+(b[0]-x)*fraction,y+(b[1]-y)*fraction)))
        return self._replace(ring_index,points)

    def undo(self):
        if not self._undo:
            return False
        self._redo.append(self.current)
        self.current = self._undo.pop()
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append(self.current)
        self.current = self._redo.pop()
        return True
