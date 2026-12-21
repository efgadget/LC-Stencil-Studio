"""Artwork collection and independent, non-destructive stencil previews."""
import base64
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from PySide6.QtGui import QPixmap, QImage, QPainter, qRgb, qGray
from PySide6.QtCore import Qt, QBuffer, QIODevice, QByteArray

from ui.widgets.resize_pixmap_item import ResizablePixmapItem
from engine.bridge_engine import add_island_bridges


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

    def state(self):
        return {"mode": self.preview_mode, "threshold": self.threshold,
                "bridge": dict(self.bridge_settings)}


class ImageEngine:
    MAX_PREVIEW_PIXELS = 2_000_000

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
        rect = item.boundingRect()
        item.setPos(-rect.width() / 2, -rect.height() / 2)
        item.setTransformOriginPoint(rect.center())
        record = ImageRecord(item=item, original=QPixmap(pixmap), png=png,
                             asset_id=hashlib.sha256(png).hexdigest(),
                             source_name=source_name, source_path=source_path)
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
        if record is None:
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
        if record is None:
            return None
        clone = self._make_record(QPixmap(record.original), record.png,
                                  record.source_name, record.source_path)
        clone.item.setPixmap(QPixmap(item.pixmap()))
        clone.item.setTransform(item.transform())
        clone.item.setTransformOriginPoint(item.transformOriginPoint())
        clone.item.setRotation(item.rotation())
        clone.item.setPos(item.pos().x() + 10, item.pos().y() + 10)
        clone.threshold = record.threshold
        clone.preview_mode = record.preview_mode
        clone.bridge_settings = dict(record.bridge_settings)
        return self._append(clone)

    def snapshot(self, geometry_for):
        """Return unique source assets, all instances, and the active identity."""
        elements, assets = [], {}
        for record in self.records:
            elements.append({"id": record.id, "asset_id": record.asset_id,
                             "source_name": record.source_name,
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
        engine.active = next((r for r in engine.records if r.id == project.selected_element_id), None)
        return engine

    def adopt(self, prepared):
        """Attach already prepared elements to the empty owning scene."""
        self.records = prepared.records
        self.active = prepared.active
        self._sync_z()
        for record in self.records:
            self.scene.addItem(record.item)

    def _binary_image(self, threshold):
        if not self.has_image() or self.original_pixmap is None:
            raise ValueError("Seleziona un'immagine")
        original = self.original_pixmap.toImage()
        if original.isNull():
            raise ValueError("Immagine non valida")
        if original.width() * original.height() > self.MAX_PREVIEW_PIXELS:
            raise ValueError("Anteprima: immagine troppo grande (massimo 2 milioni di pixel)")
        result = QImage(original.size(), QImage.Format.Format_RGB32)
        result.fill(Qt.GlobalColor.white)
        painter = QPainter(result)
        try:
            painter.drawImage(0, 0, original)
        finally:
            painter.end()
        for y in range(result.height()):
            for x in range(result.width()):
                value = 0 if qGray(result.pixel(x, y)) < threshold else 255
                result.setPixel(x, y, qRgb(value, value, value))
        return result

    def apply_threshold(self, threshold=128):
        threshold = int(threshold)
        if not 0 <= threshold <= 255:
            raise ValueError("Soglia non valida")
        if not self.has_image():
            return False
        result = self._binary_image(threshold)
        self.image_item.setPixmap(QPixmap.fromImage(result))
        self.active.threshold = threshold
        self.active.preview_mode = "threshold"
        self.active.bridge_settings = {}
        return True

    def restore_original(self):
        if not self.has_image() or self.original_pixmap is None:
            return False
        self.image_item.setPixmap(self.original_pixmap)
        self.active.preview_mode = "original"
        self.active.bridge_settings = {}
        return True

    def preview_bridges(self, image_width_mm, bridge_width_mm, orientation="horizontal"):
        """Raster preview only. Physical dimensions refer to the unrotated image."""
        if not 0 < float(image_width_mm) < float("inf") or not 0 < float(bridge_width_mm) < float("inf"):
            raise ValueError("Dimensioni non valide")
        source = self._binary_image(self.threshold)
        bridge_px = max(1, round(bridge_width_mm * source.width() / image_width_mm))
        if bridge_px > min(source.width(), source.height()):
            raise ValueError("Ponticello troppo largo rispetto all'immagine")
        result, count = add_island_bridges(source, bridge_px, orientation)
        self.image_item.setPixmap(QPixmap.fromImage(result))
        self.active.preview_mode = "bridges"
        self.active.bridge_settings = {
            "image_width_mm": float(image_width_mm),
            "bridge_width_mm": float(bridge_width_mm),
            "orientation": orientation,
        }
        return count

    def preview_state(self):
        return self.active.state() if self.active is not None else {
            "mode": "original", "threshold": 128, "bridge": {}}

    def restore_preview(self, state):
        """Recreate a saved preview from the original, not from processed pixels."""
        if not state:
            return
        threshold = int(state.get("threshold", 128))
        if not 0 <= threshold <= 255:
            raise ValueError("Soglia salvata non valida")
        mode = state.get("mode", "original")
        if mode == "original":
            self.restore_original()
            self.active.threshold = threshold
        elif mode == "threshold":
            self.apply_threshold(threshold)
        elif mode == "bridges":
            bridge = state.get("bridge", {})
            old_threshold = self.threshold
            self.active.threshold = threshold
            try:
                self.preview_bridges(float(bridge["image_width_mm"]),
                                     float(bridge["bridge_width_mm"]),
                                     bridge["orientation"])
            except (KeyError, TypeError, ValueError):
                self.active.threshold = old_threshold
                raise
        else:
            raise ValueError("Anteprima salvata non riconosciuta")
