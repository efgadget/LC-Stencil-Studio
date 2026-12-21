"""Fail-closed geometric preflight of physical, rounded cutting paths."""
from dataclasses import dataclass
import math
import re
from core.kerf import compensate_design, normalize_kerf
from core.vector_export import prepare_design, write_export

MAX_RINGS = 5000
MAX_NODES = 150_000
MAX_PAIRS = 150_000
EPS = 1e-8


@dataclass(frozen=True)
class PreflightOptions:
    mode: str = "stencil"
    margin_mm: float = 0.0
    detail_mm: float = 0.0
    material_confirmed: bool = False


@dataclass(frozen=True)
class PreflightResult:
    design: object
    errors: tuple
    warnings: tuple
    retained_parts: int | None = None

    @property
    def passed(self):
        return self.design is not None and not self.errors


def material_error(material):
    if (not isinstance(material.name, str) or not material.name.strip()
            or not math.isfinite(material.thickness) or material.thickness < 0):
        return "Identificazione o spessore del materiale non valido."
    if re.search(r"pvc|vinil|vinyl|clorur|chlorin|chlorid|polivinil", material.name, re.I):
        return "Materiale dichiarato PVC, vinilico o clorurato: esportazione laser bloccata."
    return None


def _parts(shape):
    if shape.is_empty:
        return 0
    if shape.geom_type == "Polygon":
        return 1
    if hasattr(shape, "geoms"):
        return sum(_parts(g) for g in shape.geoms)
    return 0


def _inspect(design, options, *, final):
    from shapely.geometry import Polygon, box
    from shapely.strtree import STRtree
    from shapely.ops import unary_union

    errors, warnings = [], []
    rings = [(i, n, layer, ring) for i, layer in enumerate(design.layers)
             for n, ring in enumerate(layer.contours, 1)]
    if len(rings) > MAX_RINGS or sum(len(r[-1]) for r in rings) > MAX_NODES:
        raise ValueError("Disegno troppo complesso per una verifica affidabile: dividi il lavoro.")
    for layer in design.layers:
        if layer.point_contacts:
            errors.append(f"{layer.name}: contatti puntuali rilevati nella vettorizzazione.")
    polygons = [Polygon(r[-1]) for r in rings]
    def label(i):
        _, n, layer, _ = rings[i]
        return f"{layer.name} (contorno {n})"
    for i, p in enumerate(polygons):
        if not p.is_valid or p.is_empty or not p.exterior.is_simple or p.area <= 0:
            errors.append(f"{label(i)}: contorno non semplice o autointersecante.")
    if errors:
        return errors, warnings, None

    boundaries = [p.boundary for p in polygons]
    tree = STRtree(polygons)
    parents = [None] * len(rings)
    areas = [p.area for p in polygons]
    checks = 0
    radius = design.kerf_mm / 2 if final else 0
    clearance = options.detail_mm + 2 * radius if final and options.detail_mm else 0
    # Without a configured spacing, still check physical cut footprints
    # when the measured kerf is known.
    clearance = max(clearance, 2 * radius)
    for i, p in enumerate(polygons):
        x1, y1, x2, y2 = p.bounds
        candidates = tree.query(box(x1-clearance, y1-clearance, x2+clearance, y2+clearance))
        checks += len(candidates)
        if checks > MAX_PAIRS:
            raise ValueError("Troppe interazioni tra contorni: suddividi il lavoro.")
        for raw in candidates:
            j = int(raw)
            if j <= i:
                continue
            q = polygons[j]
            a, b = rings[i][2], rings[j][2]
            both_cut = a.operation == b.operation == "cut"
            same_op = a.operation == b.operation
            distance = boundaries[i].distance(boundaries[j])
            if distance <= EPS:
                # Reject shared/duplicated segments for every operation.
                # A cut crossing an engraving is not automatically a double cut.
                overlap = boundaries[i].intersection(boundaries[j])
                if same_op or overlap.length > EPS:
                    errors.append(f"{label(i)} / {label(j)}: contorni coincidenti, incrociati o a contatto.")
                elif final:
                    warnings.append(f"{label(i)} / {label(j)}: incisione a contatto con un taglio; verifica l'ordine di lavorazione.")
            elif both_cut and final and clearance and distance + EPS < clearance:
                errors.append(f"{label(i)} / {label(j)}: distanza {distance:.3f} mm insufficiente (richiesti {clearance:.3f} mm tra i tracciati).")
            if both_cut and rings[i][0] == rings[j][0]:
                if p.contains_properly(q):
                    if parents[j] is None or areas[i] < areas[parents[j]]:
                        parents[j] = i
                elif q.contains_properly(p):
                    if parents[i] is None or areas[j] < areas[parents[i]]:
                        parents[i] = j
            if len(errors) >= 30:
                return errors + ["Ulteriori problemi possibili: correggi quelli elencati e ripeti."], warnings, None
            if len(warnings) >= 30:
                warnings = warnings[:29] + ["Ulteriori contatti incisione/taglio possibili."]
    if errors or not final:
        return errors, warnings, None

    stock = box(0, 0, design.width, design.height)
    for i, p in enumerate(polygons):
        if rings[i][2].operation != "cut":
            continue
        distance = p.distance(stock.boundary)
        needed = options.margin_mm + radius
        if distance <= EPS or distance + EPS < needed:
            errors.append(f"{label(i)}: margine dal bordo insufficiente ({distance:.3f} mm, richiesti {needed:.3f} mm più separazione dal bordo).")
    if errors:
        return errors[:30], warnings, None
    if options.mode == "cut":
        warnings.append("Ritaglio generico: la continuità del foglio residuo e le isole non sono verificate.")
        if options.detail_mm:
            warnings.append("La distanza impostata è verificata tra contorni distinti, non lungo ogni dettaglio del singolo contorno.")
        return errors, warnings, None

    # Even-odd nesting within each layer: an exterior is removed, an interior
    # is retained. Nested regions in separate layers are independent cuts.
    depths = [0] * len(rings)
    children = [[] for _ in rings]
    for i in sorted(range(len(rings)), key=areas.__getitem__, reverse=True):
        if parents[i] is not None:
            depths[i] = depths[parents[i]] + 1
            children[parents[i]].append(i)
    removed = []
    owners = []
    for i, p in enumerate(polygons):
        if rings[i][2].operation == "cut" and depths[i] % 2 == 0:
            shape = Polygon(p.exterior.coords, [polygons[j].exterior.coords for j in children[i]])
            if not shape.is_valid:
                raise ValueError(f"{label(i)}: area da rimuovere non valida.")
            removed.append(shape)
            owners.append(i)
    if not removed:
        warnings.append("Nessun contorno di taglio: verifica solo dell'incisione.")
        return errors, warnings, 1
    tree = STRtree(removed)
    checks = 0
    for i, p in enumerate(removed):
        candidates = tree.query(p)
        checks += len(candidates)
        if checks > MAX_PAIRS:
            raise ValueError("Troppe zone di taglio da confrontare.")
        for raw in candidates:
            j = int(raw)
            if j > i and p.intersects(removed[j]):
                errors.append(f"{label(owners[i])} / {label(owners[j])}: zone da asportare sovrapposte o annidate su livelli indipendenti.")
                if len(errors) >= 30:
                    return errors, warnings, None
    if errors:
        return errors, warnings, None
    # Physical footprint of each compensated path plus the measured cut width.
    # Do not silently repair invalid input or clip out-of-sheet shapes.
    physical = [p.buffer(radius, quad_segs=16) if radius else p for p in removed]
    if any(not p.is_valid or not stock.covers(p) for p in physical):
        raise ValueError("La larghezza di taglio crea una zona non valida o fuori dal foglio.")
    retained = stock.difference(unary_union(physical))
    count = _parts(retained)
    if count != 1:
        errors.append(f"Foglio residuo non continuo: {count} parti separate. Aggiungi o correggi i ponticelli.")
    if options.detail_mm > 0:
        half = options.detail_mm / 2
        if count == 1 and _parts(retained.buffer(-half)) != 1:
            errors.append(f"Ponticello o zona residua critica: il foglio perde continuità con la soglia {options.detail_mm:g} mm.")
        for i, p in enumerate(physical):
            if _parts(p.buffer(-half)) != 1:
                errors.append(f"{label(owners[i])}: zona da asportare troppo stretta o divisa alla soglia {options.detail_mm:g} mm.")
                if len(errors) >= 30:
                    break
        warnings.append("Controllo dettagli basato sulla continuità dopo erosione geometrica: non misura ogni punta, spigolo o ramo sottile.")
    return errors, warnings, count


def verify_design(design, material, kerf_mm, options):
    """Check original geometry and final centerlines; never change artwork."""
    errors, warnings, retained = [], [], None
    try:
        from shapely.errors import GEOSException
    except ImportError:
        return PreflightResult(None, ("Verifica non disponibile: installa Shapely con setup.bat.",), ())
    try:
        if options.mode not in ("stencil", "cut"):
            raise ValueError("Modalità di verifica non valida.")
        if any(not math.isfinite(v) or v < 0 for v in (options.margin_mm, options.detail_mm)):
            raise ValueError("Margine e dettagli devono essere valori non negativi in mm.")
        problem = material_error(material)
        if problem:
            errors.append(problem)
        if not options.material_confirmed:
            errors.append("Conferma la compatibilità documentata del materiale con il laser utilizzato.")
        original = prepare_design(design.width, design.height, design.layers)
        if original.width != round(material.width, 9) or original.height != round(material.height, 9):
            raise ValueError("Dimensioni del foglio non coerenti con il materiale.")
        if design.kerf_mm:
            raise ValueError("Il disegno di partenza è già compensato.")
        kerf_mm = normalize_kerf(kerf_mm)
        cut = any(l.operation == "cut" for l in original.layers)
        if cut and not kerf_mm:
            warnings.append("Kerf non misurato/impostato: il controllo considera il taglio ideale, senza larghezza del fascio.")
        if cut and not options.margin_mm:
            warnings.append("Nessun margine minimo impostato: controllato solo il bordo e l'eventuale kerf.")
        if cut and not options.detail_mm:
            warnings.append("Nessuna soglia minima impostata per spazi e dettagli sottili.")
        if options.mode == "stencil" and cut and (not options.margin_mm or not options.detail_mm):
            errors.append("Per lo stencil imposta margine e dettaglio minimo verificati sul tuo materiale (maggiori di zero).")
        initial_errors, _, _ = _inspect(original, options, final=False)
        if initial_errors:
            return PreflightResult(None, tuple(errors + initial_errors), tuple(warnings))
        final = compensate_design(original, kerf_mm)
        found, notes, retained = _inspect(final, options, final=True)
        errors.extend(found)
        warnings.extend(notes)
        if final.kerf_mm:
            warnings.append(f"Kerf già applicato: {final.kerf_mm:g} mm. Non compensare una seconda volta nel software laser.")
        if any(l.operation == "engrave" for l in final.layers):
            warnings.append("Incisione lineare blu; imposta lavorazioni, velocità e potenza nel programma laser.")
        return PreflightResult(final, tuple(errors), tuple(warnings), retained)
    except (ValueError, TypeError, OverflowError, GEOSException, AttributeError) as exc:
        return PreflightResult(None, tuple(errors + [str(exc)]), tuple(warnings))


def write_verified_export(filename, result, format):
    """Only the exact immutable, successful snapshot may be saved by the editor."""
    if not result.passed:
        raise ValueError("Verifica del taglio non superata: esportazione bloccata.")
    return write_export(filename, result.design, format)
