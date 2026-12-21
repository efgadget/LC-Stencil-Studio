"""
LC Stencil Studio
Document Engine
Release 0.9.0-dev
"""

import json
import os
import tempfile
from pathlib import Path

from core.project import Project
from core.material import Material


class DocumentEngine:

    FORMAT_VERSION = 1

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

    def save_project(self, filename, image_path=None, image_geometry=None,
                     stencil_preview=None):
        if self.project is None:
            return False
        path = Path(filename)
        if path.suffix.lower() != ".lcs":
            path = path.with_suffix(".lcs")
        p = self.project
        source = p.image_path if image_path is None else image_path
        geometry = p.image_geometry if image_geometry is None else image_geometry
        preview = p.stencil_preview if stencil_preview is None else stencil_preview
        if not source:
            geometry, preview = {}, {}
        data = {
            "format": "LC-Stencil-Studio",
            "version": self.FORMAT_VERSION,
            "project": {
                "id": p.id,
                "name": path.stem,
                "material": {
                    "name": p.material.name,
                    "width": p.material.width,
                    "height": p.material.height,
                    "thickness": p.material.thickness,
                    "color": p.material.color,
                },
                "image_path": source,
                "image_geometry": geometry or {},
                "stencil_preview": preview or {},
            },
        }
        temp_path = None
        try:
            # Write beside the destination, then atomically replace it.
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=path.parent, delete=False) as handle:
                temp_path = Path(handle.name)
                json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            os.replace(temp_path, path)
        except (OSError, ValueError, TypeError):
            return False
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
        p.file_path = str(path)
        p.name = path.stem
        p.image_path = source
        p.image_geometry = geometry or {}
        p.stencil_preview = preview or {}
        p.modified = False
        return True

    def load_project(self, filename):
        path = Path(filename)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("format") != "LC-Stencil-Studio" or data.get("version") != self.FORMAT_VERSION:
                return None
            pdata = data["project"]
            mdata = pdata["material"]
            material = Material(
                name=mdata["name"], width=float(mdata["width"]),
                height=float(mdata["height"]),
                thickness=float(mdata.get("thickness", 0.0)),
                color=mdata.get("color", "white"),
            )
            project = Project(name=path.stem, material=material)
            project.id = pdata.get("id", project.id)
            project.file_path = str(path)
            project.image_path = pdata.get("image_path", "")
            project.image_geometry = pdata.get("image_geometry", {})
            project.stencil_preview = pdata.get("stencil_preview", {})
            if not isinstance(project.image_geometry, dict) or not isinstance(project.stencil_preview, dict):
                return None
            project.modified = False
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
        self.project = project
        return project
