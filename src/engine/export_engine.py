"""Read-only conversion of committed vector paths from canvas to material mm."""
from PySide6.QtCore import QPointF

from core.vector_export import ExportLayer, prepare_design, MAX_EXPORT_VERTICES


def collect_design(canvas):
    material = canvas.material_rect()
    if material is None:
        raise ValueError("Nessun materiale attivo")
    records = [r for r in canvas.image_engine.records if r.layer.visible and r.layer.operation != "reference"]
    if not records:
        raise ValueError("Nessun livello visibile di taglio o incisione da esportare")
    missing = [r.layer.name for r in records
               if r.vector_result is None or not r.vector_result.contours]
    if missing:
        detail = ", ".join(missing[:5]) + ("…" if len(missing)>5 else "")
        raise ValueError("Vettorizza o nascondi prima i livelli senza tracciati: "+detail)
    if sum(r.vector_result.vertices for r in records) > MAX_EXPORT_VERTICES:
        raise ValueError("Troppi nodi complessivi da esportare")
    layers = []
    for record in records:
        # Use the actual scene matrix, not the view zoom or an approximation
        # of rotation about the item's transform origin.
        transform = record.item.sceneTransform()
        rings = []
        for ring in record.vector_result.contours:
            points = []
            for x,y in ring:
                mapped = transform.map(QPointF(x,y))
                points.append((mapped.x()-material.left(), mapped.y()-material.top()))
            rings.append(tuple(points))
        layers.append(ExportLayer(record.layer.name, tuple(rings),
                                  record.vector_result.point_contacts, record.layer.group, record.layer.operation))
    return prepare_design(material.width(), material.height(), layers)
