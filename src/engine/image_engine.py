"""Artwork collection and independent, non-destructive stencil previews."""
import base64
import hashlib
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from PySide6.QtGui import QPixmap, QImage
from PySide6.QtCore import Qt, QBuffer, QIODevice, QByteArray
from PySide6.QtWidgets import QGraphicsItem

from ui.widgets.resize_pixmap_item import ResizablePixmapItem
from engine.bridge_engine import add_island_bridges
from core.bridge_editing import parse_bridges, render_bridges
from core.vector_tracing import VectorResult, trace_mask
from core.vector_editing import validate_edited
from core.layers import Layer, default_layer, normalize_layer, duplicate_name, move_layer, configure_groups
from core.raster_processing import (DEFAULT_SETTINGS, MAX_PREVIEW_PIXELS,
                                    normalize_settings, process_rgba)


@dataclass
class ImageRecord:
    """One editable instance; duplicates share immutable PNG source bytes."""
    item: ResizablePixmapItem
    original: QPixmap
    png: bytes
    asset_id: str
    source_name: str
    source_path: str = ""
    id: str = field(default_factory=lambda: str(uuid4()))
    threshold: int = 128
    preview_mode: str = "original"
    bridge_settings: dict = field(default_factory=dict)
    processing: dict = field(default_factory=lambda: dict(DEFAULT_SETTINGS))

    vector_result: VectorResult | None = None
    vector_only: bool = False
    raster_revision: int = 0
    layer: Layer = field(default_factory=default_layer)

    @property
    def editable(self):
        return self.layer.editable

    def state(self):
        state = {"mode": self.preview_mode, "threshold": self.threshold,
                 "bridge": deepcopy(self.bridge_settings),
                 "processing": dict(self.processing)}
        if self.vector_result is not None:
            state["vector"] = {"algorithm": 2 if self.vector_result.edited else 1, "only": self.vector_only}
            if self.vector_result.edited:
                # Store the user-edited geometry, never just a recipe to retrace.
                state["vector"]["edited_contours"] = [
                    [list(point) for point in ring] for ring in self.vector_result.contours]
        return state


class ImageEngine:
    MAX_PREVIEW_PIXELS = MAX_PREVIEW_PIXELS

    def __init__(self, scene):
        self.scene = scene
        self.reset_state()

    def reset_state(self):
        """Forget references before the owner clears its graphics scene."""
        self.records = []
        self.active = None

    @property
    def image_item(self):
        return None if self.active is None else self.active.item

    @property
    def image_path(self):
        return "" if self.active is None else (self.active.source_path or self.active.source_name)

    @property
    def original_pixmap(self):
        return None if self.active is None else self.active.original

    @property
    def threshold(self):
        return 128 if self.active is None else self.active.threshold

    @property
    def preview_mode(self):
        return "original" if self.active is None else self.active.preview_mode

    @property
    def bridge_settings(self):
        return {} if self.active is None else self.active.bridge_settings

    def record_for(self, item):
        return next((r for r in self.records if r.item is item), None)

    def set_active(self, item):
        self.active = self.record_for(item)

    def _sync_z(self):
        for index, record in enumerate(self.records, start=1):
            record.item.setZValue(index)

    @staticmethod
    def _apply_layer(record, layer):
        if (record.layer.visible, record.layer.locked) != (layer.visible, layer.locked):
            # Invalidate outstanding calculations without discarding committed data.
            record.raster_revision += 1
        record.layer = layer
        record.item.set_operation_color(layer.operation)
        record.item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, layer.editable)
        record.item.setVisible(layer.visible)

    def set_layer(self, record, **changes):
        if not self.contains_record(record):
            return False
        state = record.layer.state()
        state.update(changes)
        layer = normalize_layer(state)
        if layer == record.layer:
            return False
        if layer.operation != record.layer.operation and record.layer.locked:
            raise ValueError("Sblocca il livello prima di cambiare lavorazione")
        self._apply_layer(record, layer)
        return True

    def group_records(self, name):
        return [r for r in self.records if name and r.layer.group == name]

    def configure_group(self, old_group, name, member_ids):
        changes = configure_groups({r.id:r.layer for r in self.records},
                                   old_group, name, set(member_ids))
        return self._apply_group_changes(changes)

    def _apply_group_changes(self, changes):
        # All proposed metadata is validated before any graphics mutation.
        changed = [(r, changes[r.id]) for r in self.records
                   if r.id in changes and r.layer != changes[r.id]]
        for record, layer in changed:
            self._apply_layer(record, layer)
        return bool(changed)

    def change_group(self, name, **changes):
        members = self.group_records(name)
        if not set(changes) <= {"visible", "locked", "group"}:
            raise ValueError("Modifica collettiva non valida")
        planned = {r.id:normalize_layer(dict(r.layer.state(), **changes)) for r in members}
        return self._apply_group_changes(planned)

    def order_group(self, name, top):
        members = self.group_records(name)
        if not members:
            return False
        rest = [r for r in self.records if r.layer.group != name]
        ordered = rest + members if top else members + rest
        if [r.id for r in ordered] == [r.id for r in self.records]:
            return False
        self.records = ordered
        self._sync_z()
        return True

    def reorder_layer(self, record, destination):
        if not self.contains_record(record):
            return False
        index = next(i for i, candidate in enumerate(self.records) if candidate is record)
        if type(destination) is not int or not 0 <= destination < len(self.records) or index == destination:
            return False
        self.records = move_layer(self.records, index, destination)
        self._sync_z()
        return True

    def can_edit(self, record):
        return self.contains_record(record) and record.editable

    def _append(self, record):
        self.records.append(record)
        self._sync_z()
        if self.scene is not None:
            self.scene.addItem(record.item)
        self.active = record
        return record

    @staticmethod
    def _encode_pixmap(pixmap):
        buffer = QBuffer()
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
            raise ValueError("Impossibile incorporare l'immagine")
        try:
            if not pixmap.save(buffer, "PNG"):
                raise ValueError("Impossibile incorporare l'immagine")
            return bytes(buffer.data())
        finally:
            buffer.close()

    @staticmethod
    def _decode_pixmap(raw):
        pixmap = QPixmap()
        if not pixmap.loadFromData(QByteArray(raw), "PNG") or pixmap.isNull():
            raise ValueError("Immagine incorporata non leggibile")
        pixmap.setDevicePixelRatio(1.0)
        return pixmap

    @staticmethod
    def _make_record(pixmap, png, source_name, source_path="", element_id=None):
        pixmap.setDevicePixelRatio(1.0)
        item = ResizablePixmapItem(QPixmap(pixmap))
        rect = item.artwork_rect()
        item.setPos(-rect.width() / 2, -rect.height() / 2)
        item.setTransformOriginPoint(rect.center())
        record = ImageRecord(item=item, original=QPixmap(pixmap), png=png,
                             asset_id=hashlib.sha256(png).hexdigest(),
                             source_name=source_name, source_path=source_path, layer=default_layer(source_name))
        if element_id is not None:
            record.id = element_id
        return record

    def load_image(self, filename):
        pixmap = QPixmap(str(filename))
        if pixmap.isNull():
            return False
        pixmap.setDevicePixelRatio(1.0)
        try:
            raw = self._encode_pixmap(pixmap)
        except ValueError:
            return False
        self._append(self._make_record(pixmap, raw, Path(filename).name, str(filename)))
        return True

    def has_image(self):
        return self.active is not None

    def get_image(self):
        return self.image_item

    def clear(self):
        records = list(self.records)
        self.reset_state()
        if self.scene is not None:
            for record in records:
                self.scene.removeItem(record.item)

    def remove(self, item):
        record = self.record_for(item)
        if not self.can_edit(record):
            return False
        self.records.remove(record)
        if self.active is record:
            self.active = None
        if self.scene is not None:
            self.scene.removeItem(item)
        self._sync_z()
        return True

    def duplicate(self, item):
        record = self.record_for(item)
        if not self.can_edit(record):
            return None
        clone = self._make_record(QPixmap(record.original), record.png,
                                  record.source_name, record.source_path)
        clone.item.setPixmap(QPixmap(item.pixmap()))
        clone.item.setTransform(item.transform())
        clone.item.setTransformOriginPoint(item.transformOriginPoint())
        clone.item.setRotation(item.rotation())
        clone.item.setPos(item.pos().x() + 10, item.pos().y() + 10)
        self._apply_layer(clone, Layer(duplicate_name(record.layer.name),
                                      group=record.layer.group, operation=record.layer.operation))
        clone.threshold = record.threshold
        clone.preview_mode = record.preview_mode
        clone.bridge_settings = deepcopy(record.bridge_settings)
        clone.processing = dict(record.processing)
        self._append(clone)
        if record.vector_result is not None:
            self.apply_vector_result(clone, record.vector_result, clone.raster_revision,
                                     only=record.vector_only)
        return clone

    def snapshot(self, geometry_for):
        """Return unique source assets, all instances, and the active identity."""
        elements, assets = [], {}
        for record in self.records:
            elements.append({"id": record.id, "asset_id": record.asset_id,
                             "source_name": record.source_name,
                             "layer": record.layer.state(),
                             "geometry": geometry_for(record.item),
                             "stencil_preview": record.state()})
            if record.asset_id not in assets:
                assets[record.asset_id] = base64.b64encode(record.png).decode("ascii")
        selected = self.active.id if self.active is not None else None
        return elements, assets, selected

    @classmethod
    def prepare_project(cls, project, geometry_apply, legacy_filename=None):
        """Decode and reconstruct off-scene so a bad file cannot wipe the canvas."""
        engine = cls(None)
        if project.format_version == 1:
            if project.image_path:
                if not engine.load_image(legacy_filename or project.image_path):
                    raise ValueError("Impossibile leggere l'immagine originale del progetto")
                geometry_apply(engine.image_item, project.image_geometry or {})
                engine.restore_preview(project.stencil_preview)
            return engine
        decoded = {}
        for element in project.elements:
            asset_id = element["asset_id"]
            if asset_id not in decoded:
                raw = base64.b64decode(project.assets[asset_id], validate=True)
                decoded[asset_id] = (raw, cls._decode_pixmap(raw))
            raw, pixmap = decoded[asset_id]
            record = cls._make_record(QPixmap(pixmap), raw, element.get("source_name", ""),
                                      element_id=element["id"])
            engine._append(record)
            geometry_apply(record.item, element["geometry"])
            engine.restore_preview(element.get("stencil_preview", {}))
            if "layer" in element:
                engine._apply_layer(record, normalize_layer(element["layer"]))
        engine.active = next((r for r in engine.records if r.id == project.selected_element_id), None)
        return engine

    def adopt(self, prepared):
        """Attach already prepared elements to the empty owning scene."""
        self.records = prepared.records
        self.active = prepared.active
        self._sync_z()
        for record in self.records:
            self.scene.addItem(record.item)

    def contains_record(self, record):
        return any(candidate is record for candidate in self.records)

    @staticmethod
    def mask_pixels(record):
        """Read the actual committed black/white mask, including bridge strokes."""
        if record is None or record.preview_mode not in ("threshold", "bridges"):
            raise ValueError("Genera prima l’anteprima bianco e nero o con ponticelli")
        pixmap = record.item.pixmap()
        width, height = pixmap.width(), pixmap.height()
        if width * height > MAX_PREVIEW_PIXELS:
            raise ValueError("Maschera troppo grande")
        image = pixmap.toImage().convertToFormat(QImage.Format.Format_Grayscale8)
        raw = bytes(image.constBits())
        stride = image.bytesPerLine()
        if stride != width:
            raw = b"".join(raw[y * stride:y * stride + width] for y in range(height))
        return raw, width, height

    @staticmethod
    def _invalidate_vector(record):
        record.raster_revision += 1
        record.vector_result = None
        record.vector_only = False
        record.item.clear_vector_path()

    def clear_vector(self, record):
        if not self.can_edit(record):
            return False
        had_vector = record.vector_result is not None
        self._invalidate_vector(record)
        return had_vector

    def apply_vector_result(self, record, result, revision, only=False):
        """A result can only attach to the same unchanged, committed mask."""
        if (not self.can_edit(record) or revision != record.raster_revision
                or record.preview_mode not in ("threshold", "bridges")):
            return False
        if not isinstance(result, VectorResult) or (result.width, result.height) != (
                record.original.width(), record.original.height()):
            raise ValueError("Dimensioni dei tracciati non valide")
        if not result.contours:
            raise ValueError("Nessuna area nera da vettorizzare")
        record.item.show_vector_path(result.contours, only)
        record.vector_result = result
        record.vector_only = bool(only)
        return True

    def commit_vector_edit(self, record, result, revision, previous):
        """Apply an editor transaction only to the same unchanged vector source."""
        if (not self.can_edit(record) or record.raster_revision != revision
                or record.vector_result is not previous or not result.edited):
            return False
        normalized = validate_edited(result.contours, result.width, result.height)
        if not self.apply_vector_result(record, normalized, revision, only=record.vector_only):
            return False
        # An in-flight trace based on the old vector revision cannot replace edits.
        record.raster_revision += 1
        return True

    def set_vector_only(self, record, only):
        if not self.can_edit(record) or record.vector_result is None:
            return False
        record.item.set_vector_only(only)
        record.vector_only = bool(only)
        return True

    @staticmethod
    def source_rgba(record):
        """Copy original pixels on the GUI thread; workers receive only bytes."""
        if record is None:
            raise ValueError("Seleziona un'immagine")
        image = record.original.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        width, height = image.width(), image.height()
        if image.isNull():
            raise ValueError("Immagine non valida")
        if width * height > MAX_PREVIEW_PIXELS:
            raise ValueError("Anteprima: immagine troppo grande (massimo 2 milioni di pixel)")
        raw = bytes(image.constBits())
        stride = image.bytesPerLine()
        if stride != width * 4:
            raw = b"".join(raw[y * stride:y * stride + width * 4] for y in range(height))
        return raw, width, height

    @staticmethod
    def mask_image(mask, width, height):
        """Own the grayscale buffer, including Qt-aligned row padding."""
        if len(mask) != width * height:
            raise ValueError("Anteprima incompleta")
        image = QImage(width, height, QImage.Format.Format_Grayscale8)
        if image.isNull():
            raise ValueError("Impossibile creare l'anteprima")
        image.fill(255)
        data = image.bits()
        stride = image.bytesPerLine()
        if stride == width:
            data[:len(mask)] = mask
        else:
            for y in range(height):
                data[y * stride:y * stride + width] = mask[y * width:(y + 1) * width]
        return image

    def apply_processed_mask(self, record, mask, width, height, threshold, settings):
        """Commit a worker result to the original record, never another selection."""
        if not self.can_edit(record):
            return False
        if (width, height) != (record.original.width(), record.original.height()):
            raise ValueError("Dimensioni anteprima non valide")
        settings = normalize_settings(settings)
        image = self.mask_image(mask, width, height)
        pixmap = QPixmap.fromImage(image)
        if pixmap.isNull():
            raise ValueError("Impossibile mostrare l'anteprima")
        self._invalidate_vector(record)
        record.item.setPixmap(pixmap)
        record.threshold = threshold
        record.processing = settings
        record.preview_mode = "threshold"
        record.bridge_settings = {}
        return True

    def _binary_image(self, threshold):
        record = self.active
        raw, width, height = self.source_rgba(record)
        mask = process_rgba(raw, width, height, threshold, record.processing)
        return self.mask_image(mask, width, height)

    def apply_threshold(self, threshold=128, settings=None):
        threshold = int(threshold)
        if not self.can_edit(self.active):
            return False
        record = self.active
        settings = normalize_settings(record.processing if settings is None else settings)
        raw, width, height = self.source_rgba(record)
        mask = process_rgba(raw, width, height, threshold, settings)
        return self.apply_processed_mask(record, mask, width, height, threshold, settings)

    def restore_original(self):
        if not self.can_edit(self.active) or self.original_pixmap is None:
            return False
        self._invalidate_vector(self.active)
        self.image_item.setPixmap(self.original_pixmap)
        self.active.preview_mode = "original"
        self.active.bridge_settings = {}
        return True

    def advanced_bridge_source(self, record):
        if not self.contains_record(record):
            raise ValueError("Seleziona un'immagine")
        raw, width, height = self.source_rgba(record)
        return process_rgba(raw, width, height, record.threshold, record.processing), width, height

    def commit_advanced_bridges(self, record, bridges, revision, base=None):
        """Rebuild from the threshold mask; preserve immutable original pixels."""
        if (not self.can_edit(record) or revision != record.raster_revision
                or (record.vector_result is not None and record.vector_result.edited)):
            return False
        raw, width, height = self.advanced_bridge_source(record) if base is None else base
        mask = render_bridges(raw, width, height, bridges)
        if (width, height) != (record.original.width(), record.original.height()):
            raise ValueError("Dimensioni ponticelli non valide")
        pixmap = QPixmap.fromImage(self.mask_image(mask,width,height))
        if pixmap.isNull():
            raise ValueError("Impossibile mostrare i ponticelli")
        self._invalidate_vector(record)
        record.item.setPixmap(pixmap)
        record.preview_mode = "bridges"
        record.bridge_settings = {"algorithm": 2, "bridges": [b.state() for b in bridges]}
        return True

    def preview_bridges(self, image_width_mm, bridge_width_mm, orientation="horizontal"):
        """Raster preview only. Physical dimensions refer to the unrotated image."""
        if not self.can_edit(self.active):
            raise ValueError("Livello nascosto o bloccato")
        if not 0 < float(image_width_mm) < float("inf") or not 0 < float(bridge_width_mm) < float("inf"):
            raise ValueError("Dimensioni non valide")
        source = self._binary_image(self.threshold)
        bridge_px = max(1, round(bridge_width_mm * source.width() / image_width_mm))
        if bridge_px > min(source.width(), source.height()):
            raise ValueError("Ponticello troppo largo rispetto all'immagine")
        result, count = add_island_bridges(source, bridge_px, orientation)
        pixmap = QPixmap.fromImage(result)
        if pixmap.isNull():
            raise ValueError("Impossibile mostrare i ponticelli")
        self._invalidate_vector(self.active)
        self.image_item.setPixmap(pixmap)
        self.active.preview_mode = "bridges"
        self.active.bridge_settings = {
            "image_width_mm": float(image_width_mm),
            "bridge_width_mm": float(bridge_width_mm),
            "orientation": orientation,
        }
        return count

    def preview_state(self):
        return self.active.state() if self.active is not None else {
            "mode": "original", "threshold": 128, "bridge": {},
            "processing": dict(DEFAULT_SETTINGS)}

    def restore_preview(self, state):
        """Recreate a saved preview from the original, not from processed pixels."""
        if not state:
            return
        threshold = int(state.get("threshold", 128))
        if not 0 <= threshold <= 255:
            raise ValueError("Soglia salvata non valida")
        settings = normalize_settings(state.get("processing"))
        mode = state.get("mode", "original")
        if mode == "original":
            self.restore_original()
            self.active.threshold = threshold
            self.active.processing = settings
        elif mode == "threshold":
            self.apply_threshold(threshold, settings)
        elif mode == "bridges":
            bridge = state.get("bridge", {})
            old_threshold = self.threshold
            old_settings = self.active.processing
            self.active.threshold = threshold
            self.active.processing = settings
            try:
                if not isinstance(bridge, dict):
                    raise ValueError("Impostazioni ponticelli non valide")
                algorithm = bridge.get("algorithm", 1)
                if type(algorithm) is not int or algorithm not in (1, 2):
                    raise ValueError("Algoritmo ponticelli non valido")
                if algorithm == 2:
                    bridges = parse_bridges(bridge["bridges"])
                    if not self.commit_advanced_bridges(self.active, bridges, self.active.raster_revision):
                        raise ValueError("Impossibile ripristinare i ponticelli")
                else:
                    self.preview_bridges(float(bridge["image_width_mm"]),
                                         float(bridge["bridge_width_mm"]),
                                         bridge["orientation"])
            except (KeyError, TypeError, ValueError):
                self.active.threshold = old_threshold
                self.active.processing = old_settings
                raise
        else:
            raise ValueError("Anteprima salvata non riconosciuta")

        vector = state.get("vector")
        if vector is not None:
            if (not isinstance(vector, dict) or type(vector.get("algorithm")) is not int
                    or vector["algorithm"] not in (1, 2) or type(vector.get("only")) is not bool
                    or (vector["algorithm"] == 2) != ("edited_contours" in vector)):
                raise ValueError("Impostazioni vettoriali non valide")
            raw, width, height = self.mask_pixels(self.active)
            if "edited_contours" in vector:
                result = validate_edited(vector["edited_contours"], width, height)
            else:
                result = trace_mask(raw, width, height)
            self.apply_vector_result(self.active, result, self.active.raster_revision,
                                     only=vector["only"])
