"""Per-element layer metadata and deterministic bottom-to-top ordering."""
from dataclasses import dataclass, asdict

MAX_LAYER_NAME = 128


@dataclass(frozen=True)
class Layer:
    name: str
    visible: bool = True
    locked: bool = False

    @property
    def editable(self):
        return self.visible and not self.locked

    def state(self):
        return asdict(self)


def default_layer(source_name=""):
    """Old projects have visible, unlocked layers named after the source."""
    name = "".join(c for c in source_name if c.isprintable()).strip()[:MAX_LAYER_NAME].strip()
    return Layer(name or "Immagine")


def normalize_layer(data):
    """Reject malformed metadata instead of accidentally unlocking an element."""
    if not isinstance(data, dict) or set(data) != {"name", "visible", "locked"}:
        raise ValueError("Impostazioni livello non valide")
    name = data["name"]
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_LAYER_NAME or not all(c.isprintable() for c in name):
        raise ValueError(f"Nome livello non valido (1–{MAX_LAYER_NAME} caratteri)")
    if type(data["visible"]) is not bool or type(data["locked"]) is not bool:
        raise ValueError("Visibilità o blocco livello non validi")
    return Layer(name.strip(), data["visible"], data["locked"])


def duplicate_name(name):
    suffix = " (copia)"
    return name[:MAX_LAYER_NAME-len(suffix)].rstrip()+suffix


def move_layer(items, index, destination):
    """Return a reordered copy; first is bottom, last top."""
    if (type(index) is not int or type(destination) is not int
            or not 0 <= index < len(items) or not 0 <= destination < len(items)):
        raise ValueError("Posizione livello non valida")
    result = list(items)
    result.insert(destination, result.pop(index))
    return result
