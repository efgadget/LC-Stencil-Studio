"""Versioned LCS documents: legacy links (v1), self-contained artwork (v2)."""

import base64
import binascii
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path

from core.project import Project
from core.layers import normalize_layer
from core.kerf import normalize_kerf
from core.material import Material


class DocumentEngine:
    FORMAT_VERSION = 2
    KERF_FORMAT_VERSION = 3
    LEGACY_FORMAT_VERSION = 1

    def __init__(self):
        self.project = None

    def has_project(self):
        return self.project is not None

    def set_project(self, project: Project):
        self.project = project

    def get_project(self):
        return self.project

    def close_project(self):
        self.project = None

    def project_name(self):
        return "" if self.project is None else self.project.name

    def is_modified(self):
        return False if self.project is None else self.project.modified

    def set_modified(self, value=True):
        if self.project is not None:
            self.project.modified = value

    @staticmethod
    def _path(filename):
        path = Path(filename)
        return path if path.suffix.lower() == ".lcs" else path.with_suffix(".lcs")

    @staticmethod
    def _header(project, path):
        return {
            "id": project.id, "name": path.stem,
            "material": {
                "name": project.material.name, "width": project.material.width,
                "height": project.material.height, "thickness": project.material.thickness,
                "color": project.material.color,
            },
        }

    @staticmethod
    def _write_document(path, version, data):
        temp_path = None
        try:
            # Write beside the destination, then atomically replace it.
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=path.parent, delete=False) as handle:
                temp_path = Path(handle.name)
                json.dump({"format": "LC-Stencil-Studio", "version": version,
                           "project": data}, handle, ensure_ascii=False,
                          indent=2, allow_nan=False)
            os.replace(temp_path, path)
        except (OSError, ValueError, TypeError):
            return False
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
        return True

    def _finish(self, path, version):
        self.project.file_path = str(path)
        self.project.name = path.stem
        self.project.format_version = version
        self.project.modified = False

    def save_project(self, filename, image_path=None, image_geometry=None,
                     stencil_preview=None):
        """Retain the v1 API for legacy clients and migration tests.

        The desktop UI always calls save_scene_project for portable v2 files.
        With no legacy arguments, an opened v2 document is saved as v2.
        """
        p = self.project
        if p is None:
            return False
        if image_path is None and image_geometry is None and stencil_preview is None and p.format_version in (2,3):
            return self.save_scene_project(filename, p.elements, p.assets, p.selected_element_id)
        # Never silently down-convert a v2 scene that already contains artwork.
        if (p.format_version in (2,3) and p.elements) or p.kerf_mm:
            return False
        path = self._path(filename)
        source = p.image_path if image_path is None else image_path
        geometry = p.image_geometry if image_geometry is None else image_geometry
        preview = p.stencil_preview if stencil_preview is None else stencil_preview
        if not source:
            geometry, preview = {}, {}
        data = self._header(p, path)
        data.update(image_path=source, image_geometry=geometry or {},
                    stencil_preview=preview or {})
        if not self._write_document(path, self.LEGACY_FORMAT_VERSION, data):
            return False
        p.image_path, p.image_geometry, p.stencil_preview = source, geometry or {}, preview or {}
        self._finish(path, self.LEGACY_FORMAT_VERSION)
        return True

    @staticmethod
    def validate_scene(elements, assets, selected_id):
        """Validate references and hashes before changing any open project."""
        if not isinstance(elements, list) or not isinstance(assets, dict):
            raise ValueError("Struttura elementi non valida")
        ids = set()
        referenced_assets = set()
        for element in elements:
            if not isinstance(element, dict):
                raise ValueError("Elemento non valido")
            element_id = element.get("id")
            asset_id = element.get("asset_id")
            if not isinstance(element_id, str) or not element_id or element_id in ids:
                raise ValueError("Identificativo elemento duplicato o non valido")
            if not isinstance(asset_id, str) or asset_id not in assets:
                raise ValueError("Risorsa immagine mancante")
            if not isinstance(element.get("source_name", ""), str):
                raise ValueError("Nome immagine non valido")
            if "layer" in element:
                normalize_layer(element["layer"])
            geometry = element.get("geometry")
            if not isinstance(geometry, dict):
                raise ValueError("Geometria elemento non valida")
            for key in ("x", "y", "width", "height", "rotation"):
                value = geometry.get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError("Misura non valida")
                if key in ("width", "height") and value <= 0:
                    raise ValueError("Dimensione non valida")
            if not isinstance(element.get("stencil_preview", {}), dict):
                raise ValueError("Anteprima non valida")
            ids.add(element_id)
            referenced_assets.add(asset_id)
        if selected_id is not None and (not isinstance(selected_id, str) or selected_id not in ids):
            raise ValueError("Selezione non valida")
        # No orphan resources are kept in saved projects.
        if set(assets) != referenced_assets:
            raise ValueError("Risorse non corrispondenti agli elementi")
        for asset_id, encoded in assets.items():
            if not isinstance(asset_id, str) or not isinstance(encoded, str):
                raise ValueError("Risorsa immagine non valida")
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("Immagine incorporata danneggiata") from exc
            if (not raw.startswith(b"\x89PNG\r\n\x1a\n")
                    or hashlib.sha256(raw).hexdigest() != asset_id):
                raise ValueError("Immagine incorporata danneggiata")

    def save_scene_project(self, filename, elements, assets, selected_id=None):
        p = self.project
        if p is None:
            return False
        try:
            self.validate_scene(elements, assets, selected_id)
            kerf = normalize_kerf(p.kerf_mm)
        except (ValueError, TypeError, OverflowError):
            return False
        path = self._path(filename)
        data = self._header(p, path)
        data.update(elements=elements, assets=assets, selected_element_id=selected_id)
        version = self.KERF_FORMAT_VERSION if kerf else self.FORMAT_VERSION
        if kerf:
            data["kerf_mm"] = kerf
        if not self._write_document(path, version, data):
            return False
        p.elements, p.assets, p.selected_element_id = elements, assets, selected_id
        p.image_path, p.image_geometry, p.stencil_preview = "", {}, {}
        self._finish(path, version)
        return True

    def load_project(self, filename, *, commit=True):
        """Read a candidate; commit=False leaves the current document intact."""
        path = Path(filename)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            version = data.get("version")
            if data.get("format") != "LC-Stencil-Studio" or version not in (1, 2, 3):
                return None
            pdata = data["project"]
            mdata = pdata["material"]
            material = Material(
                name=mdata["name"], width=float(mdata["width"]),
                height=float(mdata["height"]),
                thickness=float(mdata.get("thickness", 0.0)),
                color=mdata.get("color", "white"),
            )
            if (not isinstance(material.name, str) or not material.name.strip()
                    or not math.isfinite(material.width) or not math.isfinite(material.height)
                    or not math.isfinite(material.thickness) or material.thickness < 0
                    or material.width <= 0 or material.height <= 0):
                return None
            project = Project(name=path.stem, material=material)
            project.id = pdata.get("id", project.id)
            project.file_path = str(path)
            project.format_version = version
            if version == self.KERF_FORMAT_VERSION:
                project.kerf_mm = normalize_kerf(pdata["kerf_mm"])
                if not project.kerf_mm:
                    return None
            elif "kerf_mm" in pdata:
                return None
            if version == self.LEGACY_FORMAT_VERSION:
                project.image_path = pdata.get("image_path", "")
                project.image_geometry = pdata.get("image_geometry", {})
                project.stencil_preview = pdata.get("stencil_preview", {})
                if (not isinstance(project.image_path, str)
                        or not isinstance(project.image_geometry, dict)
                        or not isinstance(project.stencil_preview, dict)):
                    return None
            else:
                project.elements = pdata["elements"]
                project.assets = pdata["assets"]
                project.selected_element_id = pdata.get("selected_element_id")
                self.validate_scene(project.elements, project.assets, project.selected_element_id)
            project.modified = False
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            return None
        if commit:
            self.project = project
        return project
