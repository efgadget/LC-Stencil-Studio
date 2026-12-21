"""Per-element layer metadata and deterministic bottom-to-top ordering."""
from dataclasses import dataclass, asdict

MAX_LAYER_NAME = 128
OPERATIONS = {"cut": "Taglio", "engrave": "Incisione lineare", "reference": "Riferimento (non esportato)"}
OPERATION_COLORS = {"cut": "#ff0000", "engrave": "#0000ff", "reference": "#777777"}


@dataclass(frozen=True)
class Layer:
    name: str
    visible: bool = True
    locked: bool = False
    group: str = ""
    operation: str = "cut"

    @property
    def editable(self):
        return self.visible and not self.locked

    def state(self):
        result = asdict(self)
        # Default-only layers retain the old format exactly. Older readers
        # reject non-default metadata rather than exporting references as cuts.
        if not self.group:
            result.pop("group")
        if self.operation == "cut":
            result.pop("operation")
        return result


def default_layer(source_name=""):
    """Old projects have visible, unlocked layers named after the source."""
    name = "".join(c for c in source_name if c.isprintable()).strip()[:MAX_LAYER_NAME].strip()
    return Layer(name or "Immagine")


def normalize_layer(data):
    """Reject malformed metadata instead of accidentally unlocking an element."""
    if not isinstance(data, dict) or not {"name", "visible", "locked"} <= set(data) <= {"name", "visible", "locked", "group", "operation"}:
        raise ValueError("Impostazioni livello non valide")
    name = data["name"]
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_LAYER_NAME or not all(c.isprintable() for c in name):
        raise ValueError(f"Nome livello non valido (1–{MAX_LAYER_NAME} caratteri)")
    if type(data["visible"]) is not bool or type(data["locked"]) is not bool:
        raise ValueError("Visibilità o blocco livello non validi")
    group = normalize_group(data.get("group", ""))
    operation = data.get("operation", "cut")
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise ValueError("Tipo di lavorazione non valido")
    return Layer(name.strip(), data["visible"], data["locked"], group, operation)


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


def normalize_group(name):
    if not isinstance(name, str) or len(name.strip()) > MAX_LAYER_NAME or not all(c.isprintable() for c in name):
        raise ValueError("Nome gruppo non valido (massimo 128 caratteri)")
    return name.strip()


def configure_groups(layers, old_group, name, members):
    """Plan a flat group change without mutating any existing layer.

    Selection IDs are explicit; editing a group replaces its membership.
    Creating/adding to an existing group preserves its other members.
    """
    name = normalize_group(name)
    if not name or not members or not members <= layers.keys():
        raise ValueError("Inserisci un nome e seleziona almeno un livello")
    if old_group and name != old_group and any(l.group == name for l in layers.values()):
        raise ValueError("Esiste già un gruppo con questo nome")
    result = {}
    for identity, layer in layers.items():
        new = name if identity in members else ("" if old_group and layer.group == old_group else layer.group)
        if new != layer.group:
            result[identity] = normalize_layer(dict(layer.state(), group=new))
    return result
