"""Portable, closed cutting paths in physical millimetres, independent of Qt."""
from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from core.layers import OPERATION_COLORS, normalize_group

MAX_EXPORT_VERTICES = 1_000_000
PRECISION = 9
SVG_NS = "http://www.w3.org/2000/svg"


@dataclass(frozen=True)
class ExportLayer:
    name: str
    contours: tuple
    point_contacts: int = 0
    group: str = ""
    operation: str = "cut"


@dataclass(frozen=True)
class ExportDesign:
    width: float
    height: float
    layers: tuple
    kerf_mm: float = 0.0

    @property
    def contour_count(self):
        return sum(len(layer.contours) for layer in self.layers)

    @property
    def warnings(self):
        result = []
        if len(self.layers) > 1:
            result.append("I livelli sono esportati separatamente, senza unire o eliminare "
                          "sovrapposizioni: controlla eventuali tagli doppi.")
        if any(layer.point_contacts for layer in self.layers):
            result.append("Sono presenti contatti puntuali tra contorni: verifica la tenuta dello stencil.")
        if any(layer.operation == "engrave" for layer in self.layers):
            result.append("Incisione lineare (blu): imposta la lavorazione nel software laser. "
                          "Questo file non contiene potenza, velocità o modalità macchina.")
        if self.kerf_mm:
            result.append(f"Kerf già applicato al taglio: {self.kerf_mm:g} mm "
                          f"(offset {self.kerf_mm/2:g} mm). Non applicare una seconda compensazione "
                          "nel programma laser. Controlla dettagli sottili e angoli prima della lavorazione.")
        return result


def _number(value):
    # Fixed decimal output, no exponent notation or negative zero.
    return f"{round(value, PRECISION) + 0.0:.{PRECISION}f}".rstrip("0").rstrip(".")


def prepare_design(width, height, layers):
    """Validate a snapshot in material coordinates (+X right, +Y down)."""
    if not all(math.isfinite(v) and round(v, PRECISION) > 0 for v in (width, height)):
        raise ValueError("Dimensioni del materiale non valide")
    if not layers:
        raise ValueError("Nessun livello visibile da esportare")
    width, height = round(width, PRECISION), round(height, PRECISION)
    total = 0
    normalized = []
    for layer in layers:
        if layer.operation not in ("cut","engrave"):
            raise ValueError(f"{layer.name}: lavorazione non esportabile")
        group = normalize_group(layer.group)
        if not layer.contours:
            raise ValueError(f"{layer.name}: nessun contorno da esportare")
        rings = []
        for contour in layer.contours:
            total += len(contour)
            if total > MAX_EXPORT_VERTICES:
                raise ValueError("Troppi nodi complessivi da esportare")
            points = []
            for x, y in contour:
                if not math.isfinite(x) or not math.isfinite(y):
                    raise ValueError(f"{layer.name}: coordinate non valide")
                x, y = round(x, PRECISION), round(y, PRECISION)
                # Round only floating-point noise; never clip real geometry.
                if not (0 <= x <= width and 0 <= y <= height):
                    raise ValueError(f"{layer.name}: un tracciato esce dal materiale. Spostalo o ridimensionalo.")
                points.append((x + 0.0, y + 0.0))
            if len(points) < 3 or len(set(points)) != len(points):
                raise ValueError(f"{layer.name}: contorno degenerato")
            x0,y0 = points[0]
            area = math.fsum((x-x0)*(yy-y0)-(xx-x0)*(y-y0)
                             for (x,y),(xx,yy) in zip(points,points[1:]+points[:1]))
            if not math.isfinite(area) or area == 0:
                raise ValueError(f"{layer.name}: contorno senza area")
            rings.append(tuple(points))
        normalized.append(ExportLayer(layer.name, tuple(rings), layer.point_contacts, group, layer.operation))
    return ExportDesign(width, height, tuple(normalized))


def _svg(design):
    root = ET.Element("svg", {"xmlns": SVG_NS, "version": "1.1",
                               "width": _number(design.width)+"mm",
                               "height": _number(design.height)+"mm",
                               "viewBox": f"0 0 {_number(design.width)} {_number(design.height)}"})
    if design.kerf_mm:
        root.set("data-kerf-mm",_number(design.kerf_mm))
    for index, layer in enumerate(design.layers, 1):
        group = ET.SubElement(root, "g", {"id": f"layer-{index}", "fill": "none",
                                        "stroke": OPERATION_COLORS[layer.operation], "stroke-width": "0.1",
                                        "data-operation": layer.operation, "data-group": layer.group})
        ET.SubElement(group, "title").text = layer.name
        for ring in layer.contours:
            coords = " L ".join(f"{_number(x)} {_number(y)}" for x,y in ring)
            ET.SubElement(group, "path", {"d": "M "+coords+" Z"})
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _dxf_layer_name(index, name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", ascii_name).strip("_")[:60] or "Livello"
    return f"L{index:04d}_{safe}"


def _dxf(design):
    # ASCII DXF R2000: millimetres, closed LWPOLYLINE entities, one per ring.
    # DXF's Cartesian Y points upward, unlike Qt/SVG. Preserve orientation
    # relative to the same material, using its bottom-left corner as origin.
    lines = []
    def add(*pairs):
        for code, value in pairs:
            lines.extend((str(code), str(value)))
    names = [_dxf_layer_name(i, ('TAGLIO' if layer.operation == 'cut' else 'INCISIONE') + '_' +
                             (layer.group+'_' if layer.group else '') + layer.name)
             for i,layer in enumerate(design.layers, 1)]
    if design.kerf_mm:
        add((999,"LC Stencil Studio: kerf compensated "+_number(design.kerf_mm)+" mm; do not compensate again"))
    add((0,"SECTION"),(2,"HEADER"),(9,"$ACADVER"),(1,"AC1015"),
        (9,"$INSUNITS"),(70,4),(9,"$MEASUREMENT"),(70,1),
        (9,"$LUNITS"),(70,2),(0,"ENDSEC"))
    add((0,"SECTION"),(2,"TABLES"),
        (0,"TABLE"),(2,"LTYPE"),(5,"10"),(330,"0"),(100,"AcDbSymbolTable"),(70,1),
        (0,"LTYPE"),(5,"11"),(330,"10"),(100,"AcDbSymbolTableRecord"),(100,"AcDbLinetypeTableRecord"),
        (2,"CONTINUOUS"),(70,0),(3,"Solid line"),(72,65),(73,0),(40,0),(0,"ENDTAB"),
        (0,"TABLE"),(2,"LAYER"),(5,"12"),(330,"0"),(100,"AcDbSymbolTable"),(70,len(names)+1))
    for index, name in enumerate(["0"]+names):
        color = 7 if index == 0 else (1 if design.layers[index-1].operation == "cut" else 5)
        add((0,"LAYER"),(5,f"{0x20+index:X}"),(330,"12"),(100,"AcDbSymbolTableRecord"),(100,"AcDbLayerTableRecord"),
            (2,name),(70,0),(62,color),(6,"CONTINUOUS"))
    add((0,"ENDTAB"),(0,"ENDSEC"),(0,"SECTION"),(2,"ENTITIES"))
    for name, layer in zip(names, design.layers):
        for ring in layer.contours:
            add((0,"LWPOLYLINE"),(100,"AcDbEntity"),(8,name),
                (100,"AcDbPolyline"),(90,len(ring)),(70,1))
            for x,y in ring:
                add((10,_number(x)),(20,_number(design.height-y)))
    add((0,"ENDSEC"),(0,"EOF"))
    return ("\r\n".join(lines)+"\r\n").encode("ascii")


def export_bytes(design, format):
    if format == "svg":
        return _svg(design)
    if format == "dxf":
        return _dxf(design)
    raise ValueError("Formato di esportazione non supportato")


def export_path(filename, format):
    if format not in ("svg","dxf"):
        raise ValueError("Formato di esportazione non supportato")
    path = Path(filename)
    if not path.suffix:
        return path.with_suffix("."+format)
    if path.suffix.lower() != "."+format:
        raise ValueError(f"Usa l'estensione .{format}")
    return path


def write_export(filename, design, format):
    """Serialize before touching the destination, then atomically replace it."""
    path = export_path(filename, format)
    data = export_bytes(design, format)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".lc-export-", delete=False) as handle:
            tmp = Path(handle.name)
            handle.write(data)
        os.replace(tmp, path)
        tmp = None
        return path
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
