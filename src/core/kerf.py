"""Non-destructive millimetre compensation of the stencil's removed regions."""
from dataclasses import replace
import math

from core.vector_export import prepare_design, ExportLayer

MAX_KERF_MM = 5.0
MAX_KERF_VERTICES = 150_000
MAX_KERF_RINGS = 10_000
MAX_NESTING_CHECKS = 300_000
QUAD_SEGS = 16


def normalize_kerf(value):
    """The input is total cut width, not the offset radius."""
    if type(value) not in (int,float) or not math.isfinite(value) or not 0 <= value <= MAX_KERF_MM:
        raise ValueError(f"Kerf non valido (0–{MAX_KERF_MM:g} mm)")
    if value != round(value,3):
        raise ValueError("Kerf: massimo tre decimali in millimetri")
    return float(value)


def _signed_area(ring):
    x0,y0=ring[0]
    return math.fsum((x-x0)*(yy-y0)-(xx-x0)*(y-y0)
                     for (x,y),(xx,yy) in zip(ring,ring[1:]+ring[:1]))


def _ring(points, positive):
    ring=tuple((float(x),float(y)) for x,y in list(points)[:-1])
    if (_signed_area(ring)>0) != positive:
        ring=ring[::-1]
    # Stable starting point makes successive exports deterministic.
    index=min(range(len(ring)),key=ring.__getitem__)
    return ring[index:]+ring[:index]


def _layer_offset(layer, radius, Polygon, STRtree):
    if layer.point_contacts:
        raise ValueError("contatti puntuali: correggi i tracciati prima della compensazione")
    rings=layer.contours
    if len(rings)>MAX_KERF_RINGS:
        raise ValueError("troppi contorni per la compensazione")
    polygons=[Polygon(ring) for ring in rings]
    if any(p.is_empty or not p.is_valid or p.area <= 0 for p in polygons):
        raise ValueError("contorno non semplice o non valido")
    tree=STRtree(polygons)
    parents=[None]*len(polygons)
    checks=0
    areas=[p.area for p in polygons]
    # Identify the nearest containing ring, rejecting touching/crossing or
    # duplicate geometry before applying any offset. No inferred repair.
    for i,polygon in enumerate(polygons):
        candidates=tree.query(polygon)
        checks+=len(candidates)
        if checks>MAX_NESTING_CHECKS:
            raise ValueError("geometria troppo complessa per verificare la compensazione")
        for raw in candidates:
            j=int(raw)
            if i==j:
                continue
            other=polygons[j]
            if polygon.disjoint(other):
                continue
            if other.contains_properly(polygon):
                if parents[i] is None or areas[j]<areas[parents[i]]:
                    parents[i]=j
            elif not polygon.contains_properly(other):
                raise ValueError("contorni che si toccano, si sovrappongono o si incrociano")
    depth=[0]*len(polygons)
    for i in sorted(range(len(polygons)),key=areas.__getitem__,reverse=True):
        if parents[i] is not None:
            depth[i]=depth[parents[i]]+1
        if (_signed_area(rings[i])>0) != (depth[i]%2==0):
            raise ValueError("orientamento dei contorni non coerente con pieni e isole")
    children=[[] for _ in polygons]
    for i,p in enumerate(parents):
        if p is not None:
            children[p].append(i)

    result=[]
    count=0
    for i in range(len(rings)):
        if depth[i]%2:
            continue
        component=Polygon(rings[i],[rings[j] for j in children[i]])
        if not component.is_valid:
            raise ValueError("area rimossa o isole non valide")
        # Black = material removed. Erosion moves every boundary toward the
        # black region: outer rings contract and retained islands expand.
        offset=component.buffer(-radius,quad_segs=QUAD_SEGS,join_style="round")
        if (offset.is_empty or offset.geom_type!="Polygon" or not offset.is_valid
                or len(offset.interiors)!=len(component.interiors)):
            raise ValueError("il kerf farebbe scomparire o dividere un'area, oppure fondere/toccare isole; riduci il kerf o correggi il disegno")
        # Do not let coordinate rounding create a contact between vertices
        # or non-adjacent boundaries in otherwise valid GEOS output.
        if offset.minimum_clearance < 1e-8:
            raise ValueError("contorni compensati troppo ravvicinati per l'esportazione")
        new_rings=[_ring(offset.exterior.coords,True)]
        new_rings.extend(_ring(h.coords,False) for h in offset.interiors)
        count+=sum(map(len,new_rings))
        if count>MAX_KERF_VERTICES:
            raise ValueError("troppi nodi dopo la compensazione")
        result.extend(new_rings)
    if len(result)!=len(rings):
        raise ValueError("la compensazione cambierebbe la topologia del disegno")
    return ExportLayer(layer.name,tuple(result),0,layer.group,layer.operation)


def compensate_design(design, kerf_mm):
    """Return a new physical snapshot. Original artwork is never altered.

    Each layer is offset independently, only for cut paths. Reject topology
    changes rather than silently deleting narrow features or fusing holes.
    """
    kerf_mm=normalize_kerf(kerf_mm)
    if design.kerf_mm:
        raise ValueError("Il file di lavoro è già compensato")
    if not kerf_mm or not any(layer.operation=="cut" for layer in design.layers):
        return design
    if sum(len(ring) for layer in design.layers if layer.operation=="cut"
           for ring in layer.contours)>MAX_KERF_VERTICES:
        raise ValueError("Troppi nodi nei livelli di taglio per compensare il kerf")
    try:
        from shapely.geometry import Polygon
        from shapely.strtree import STRtree
        from shapely.errors import GEOSException
    except ImportError as exc:
        raise ValueError("Compensazione non disponibile: installa Shapely eseguendo setup.bat") from exc
    layers=[]
    total=0
    for layer in design.layers:
        if layer.operation!="cut":
            layers.append(layer)
            continue
        try:
            corrected=_layer_offset(layer,kerf_mm/2,Polygon,STRtree)
            total+=sum(map(len,corrected.contours))
            if total>MAX_KERF_VERTICES:
                raise ValueError("troppi nodi complessivi dopo la compensazione")
            layers.append(corrected)
        except (ValueError,GEOSException) as exc:
            raise ValueError(f"{layer.name}: {exc}") from exc
    # Re-run the ordinary export checks on the final, rounded coordinates.
    return replace(prepare_design(design.width,design.height,layers),kerf_mm=kerf_mm)
