"""Per-printer and media corrections, expressed in print units."""

from dataclasses import asdict, dataclass, fields, replace
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from proxycraft.catalog import HOME, np

PRESETS = {
    # Text remains live on all supported cards. Only the image layer can be JPEG.
    "preview": dict(dpi=450, upscale="off", layered=False),
    "print": dict(dpi=1200, upscale="auto", layered=False),
    "maximum": dict(dpi=2400, upscale="auto", layered=True),
}
BOUNDS = {
    "scale_x": (98, 102),
    "scale_y": (98, 102),
    "back_x": (-3, 3),
    "back_y": (-3, 3),
    "brightness": (65, 135),
    "contrast": (65, 135),
    "saturation": (0, 170),
}


@dataclass(frozen=True)
class Calibration:
    scale_x: float = 100
    scale_y: float = 100
    back_x: float = 0
    back_y: float = 0
    brightness: float = 100
    contrast: float = 100
    saturation: float = 100

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            lower, upper = BOUNDS[f.name]
            if (
                type(value) not in (int, float)
                or not math.isfinite(value)
                or not lower <= value <= upper
            ):
                raise ValueError(f"{f.name} · {lower} – {upper}")

    def matrix(self, back=False):
        """PDF bottom-left origin. Positive displacements mean right and down on the back."""
        x, y = self.scale_x / 100, self.scale_y / 100
        return (
            x,
            y,
            (1 - x) * 105 + (self.back_x if back else 0),
            ((1 - y) * 148.5 - (self.back_y if back else 0)),
        )

    def colors(self, rgb):
        if self.brightness == self.contrast == self.saturation == 100:
            return rgb
        data = np.asarray(rgb, dtype=np.float32)
        if self.saturation != 100:
            gray = data @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
            data = gray[..., None] + (data - gray[..., None]) * (self.saturation / 100)
        data = (127.5 + (data - 127.5) * (self.contrast / 100)) * (
            self.brightness / 100
        )
        return np.clip(data + 0.5, 0, 255).astype(np.uint8)

    def measured(self, width, height):
        """Use measured 100 mm gauges. Repeating a test refines an existing profile."""
        if not (95 <= width <= 105 and 95 <= height <= 105):
            raise ValueError("Check actual size / 100 %")
        return replace(
            self,
            scale_x=round(100 * self.scale_x / width, 3),
            scale_y=round(100 * self.scale_y / height, 3),
        )


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), "utf-8"
        )
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read_json(path, fallback):
    try:
        return json.loads(Path(path).read_text("utf-8-sig"))
    except (OSError, ValueError):
        return fallback


def profiles(root=HOME):
    neutral = asdict(Calibration())
    presets = {
        key: dict(values=neutral, vinyl=key == "Vinyl", icc="")
        for key in ("Vinyl", "Photo", "Plain")
    }
    stored = read_json(root / "media.json", {})
    if isinstance(stored, dict):
        for key, spec in stored.items():
            try:
                Calibration(**spec["values"])
                if (
                    isinstance(spec["icc"], str)
                    and type(spec["vinyl"]) is bool
                    and key.strip()
                    and len(key) <= 80
                ):
                    presets[key] = spec
            except (TypeError, KeyError, ValueError):
                continue
    return presets


def save_profile(name, tuning, vinyl=False, icc=None, root=HOME):
    name = name.strip()
    if not name or len(name) > 80:
        raise ValueError("Profile name · 1 – 80")
    items = profiles(root)
    items[name] = dict(values=asdict(tuning), vinyl=bool(vinyl), icc=str(icc or ""))
    write_json(root / "media.json", items)
