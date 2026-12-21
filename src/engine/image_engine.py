"""Image import and non-destructive stencil raster previews (0.9.0-dev)."""
from PySide6.QtGui import QPixmap, QImage, QPainter, qRgb, qGray
from PySide6.QtCore import Qt

from ui.widgets.resize_pixmap_item import ResizablePixmapItem
from engine.bridge_engine import add_island_bridges


class ImageEngine:
    MAX_PREVIEW_PIXELS = 2_000_000

    def __init__(self, scene):
        self.scene = scene
        self.reset_state()

    def reset_state(self):
        """Forget references before the owner clears its graphics scene."""
        self.image_item = None
        self.image_path = ""
        self.original_pixmap = None
        self.threshold = 128
        self.preview_mode = "original"
        self.bridge_settings = {}

    def clear(self):
        if self.image_item is not None:
            self.scene.removeItem(self.image_item)
        self.reset_state()

    def load_image(self, filename):
        pixmap = QPixmap(str(filename))
        if pixmap.isNull():
            return False  # Do not destroy the currently open image.
        self.clear()
        self.original_pixmap = QPixmap(pixmap)
        self.image_item = ResizablePixmapItem(pixmap)
        self.image_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        rect = self.image_item.boundingRect()
        self.image_item.setPos(-rect.width() / 2, -rect.height() / 2)
        self.scene.addItem(self.image_item)
        self.image_path = str(filename)
        return True

    def has_image(self):
        return self.image_item is not None

    def get_image(self):
        return self.image_item

    def _binary_image(self, threshold):
        if not self.has_image() or self.original_pixmap is None:
            raise ValueError("Nessuna immagine importata")
        original = self.original_pixmap.toImage()
        if original.isNull():
            raise ValueError("Immagine non valida")
        if original.width() * original.height() > self.MAX_PREVIEW_PIXELS:
            raise ValueError("Anteprima: immagine troppo grande (massimo 2 milioni di pixel)")
        # Transparent areas must not become black cut areas.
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
        """Show a raster mask; never generate or claim to generate cut paths."""
        threshold = int(threshold)
        if not 0 <= threshold <= 255:
            raise ValueError("Soglia non valida")
        if not self.has_image():
            return False
        result = self._binary_image(threshold)
        self.image_item.setPixmap(QPixmap.fromImage(result))
        self.threshold = threshold
        self.preview_mode = "threshold"
        self.bridge_settings = {}
        return True

    def restore_original(self):
        if not self.has_image() or self.original_pixmap is None:
            return False
        self.image_item.setPixmap(self.original_pixmap)
        self.preview_mode = "original"
        self.bridge_settings = {}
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
        self.preview_mode = "bridges"
        self.bridge_settings = {
            "image_width_mm": float(image_width_mm),
            "bridge_width_mm": float(bridge_width_mm),
            "orientation": orientation,
        }
        return count

    def preview_state(self):
        return {
            "mode": self.preview_mode,
            "threshold": self.threshold,
            "bridge": dict(self.bridge_settings),
        }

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
            self.threshold = threshold
        elif mode == "threshold":
            self.apply_threshold(threshold)
        elif mode == "bridges":
            bridge = state.get("bridge", {})
            old_threshold = self.threshold
            self.threshold = threshold
            try:
                self.preview_bridges(float(bridge["image_width_mm"]),
                                     float(bridge["bridge_width_mm"]),
                                     bridge["orientation"])
            except (KeyError, TypeError, ValueError):
                self.threshold = old_threshold
                raise
        else:
            raise ValueError("Anteprima salvata non riconosciuta")
