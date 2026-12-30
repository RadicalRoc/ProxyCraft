"""Small path icons for the print studio. Independent of system symbol fonts."""

from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageTk

# The paths share a 24 x 24 view box, including two units of breathing room.
PATHS = {
    "stack": "M12 3 2 8l10 5 10-5z M2 12l10 5 10-5 M2 16l10 5 10-5",
    "cards": "M6 17 4 16 2 6l12-3 1 3 M9 7h11q1 0 1 1v12q0 1-1 1H9q-1 0-1-1V8q0-1 1-1z M14.5 10l.9 3 2.6.9-2.6 1-.9 3-.9-3-2.6-1 2.6-.9z",
    "deck": "M4 5h2v2H4z M4 11h2v2H4z M4 17h2v2H4z M10 6h10M10 12h10M10 18h10",
    "file": "M5 3h9l5 5v13H5z M14 3v6h5 M9 13h6 M9 17h5",
    "folder": "M3 18V5q0-1 1-1h5l2 3h8q1 0 1 1v2 M3 19l2.8-8h16l-2.8 8z",
    "files": "M9 3h10q1 0 1 1v12H9q-1 0-1-1V4q0-1 1-1z M4 8v12q0 1 1 1h10 M9 13l3-3 3 3 2-2 3 3 M16 7h.1",
    "save": "M4 3h12l5 5v12q0 1-1 1H4q-1 0-1-1V4q0-1 1-1z M7 3v6h9V3 M7 21v-7h10v7",
    "history": "M3 4v5h5 M3.5 9A9 9 0 1 1 4 16 M12 7v5l3 2",
    "settings": "M3 6h4m4 0h10 M3 12h10m4 0h4 M3 18h6m4 0h8 M7 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M13 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M9 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    "sheet": "M4 3h16v18H4z M4 9h16M4 15h16 M9.3 3v18 M14.7 3v18",
    "layout": "M3 9V4q0-1 1-1h5 M15 3h5q1 0 1 1v5 M21 15v5q0 1-1 1h-5 M9 21H4q-1 0-1-1v-5 M9 7h6v10H9z",
    "ruler": "M2 16 16 2l6 6L8 22z M13 5l3 3 M10 8l2 2 M7 11l3 3 M4 14l2 2",
    "render": "M3 6q0-2 2-2h10 M20 11v7q0 2-2 2H5q-2 0-2-2V6 M3 16l5-5 5 5 3-3 4 4 M18 2l1.2 4 3.3 1.2-3.3 1.2L18 12l-1.2-3.6L13 7.2 16.8 6z",
    "art": "M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1z M3 17l7-7 6 6 2-2 3 3 M15.5 8.5a1 1 0 1 0 2 0 1 1 0 1 0-2 0",
    "type": "M3 7V4h18v3 M12 4v16 M8 20h8",
    "proof": "M9 4H5q-2 0-2 2v12q0 2 2 2h4 M15 4h4q2 0 2 2v12q0 2-2 2h-4 M12 2v20 M6 16l3-3 M15 12l6 6",
    "quality": "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14 M15 15l6 6 M7 10l2 2 4-4",
    "pen": "M4 16 16 4q1-1 2 0l2 2q1 1 0 2L8 20l-5 1z M14 6l4 4 M12 20h9",
    "print": "M6 8V3h12v5 M6 17H3V8h18v9h-3 M6 14h12v7H6z M17 11h1",
    "export": "M5 5v-2h14v9 M19 16v5H5v-5 M12 6v10 M8 12l4 4 4-4",
    "pdf": "M13 21H5V3h9l5 5v3 M14 3v6h5 M18 13v8 M14.5 17.5 18 21l3.5-3.5 M9 13h3 M9 17h2",
    "download": "M3 15v4q0 1 1 1h16q1 0 1-1v-4 M12 3v12 M7 10l5 5 5-5",
    "upload": "M3 15v4q0 1 1 1h16q1 0 1-1v-4 M12 15V3 M7 8l5-5 5 5",
    "open": "M11 5H5q-1 0-1 1v13q0 1 1 1h13q1 0 1-1v-6 M14 3h7v7 M21 3l-10 10",
    "swap": "M3 8h17l-4-4 M21 16H4l4 4",
    "flip": "M9 5 3 8v10l6 3z M15 5l6 3v10l-6 3z M12 3v18",
    "compare": "M3 6h9 M3 12h7 M3 18h7 M17 4v6 M14 7h6 M14 17h6",
    "copy": "M7 15H4q-1 0-1-1V4q0-1 1-1h10q1 0 1 1v3 M10 9h10q1 0 1 1v10q0 1-1 1H10q-1 0-1-1V10q0-1 1-1z",
    "bin": "M3 6h18 M9 6V3h6v3 M5 6l1 14h12l1-14 M10 10v6 M14 10v6",
    "search": "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14 M15.5 15.5l5 5",
    "plus": "M12 5v14 M5 12h14",
    "minus": "M5 12h14",
    "close": "M6 6l12 12M6 18 18 6",
    "stop": "M6 6h12v12H6z",
    "refresh": "M20 5v5h-5 M4 19v-5h5 M4 9a8.5 8.5 0 0 1 16-1 M20 15a8.5 8.5 0 0 1-16 1",
    "undo": "M8 4 3 9l5 5 M4 9h9c6 0 8 4 8 10",
    "redo": "M16 4l5 5-5 5 M20 9h-9c-6 0-8 4-8 10",
    "down": "m6 9 6 6 6-6",
    "up": "m6 15 6-6 6 6",
    "left": "m15 6-6 6 6 6",
    "right": "m9 6 6 6-6 6",
    "check": "m4 12 5 5L20 6",
    "fit": "M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6",
    "sidebar": "M3 4h18v16H3z M9 4v16 M14 9l3 3-3 3",
    "panel": "M3 4h18v16H3z M15 4v16 M10 9l-3 3 3 3",
    "globe": "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M12 3c-5 4-5 14 0 18 5-4 5-14 0-18 M3 12h18",
    "help": "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M9.5 9a2.5 2.5 0 1 1 3.7 2.3c-1 .6-1.2 1-1.2 2 M12 16.5h.02",
    "info": "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M12 11v5 M12 7.6h.02",
    "warning": "M12 3 2 20h20z M12 9v4 M12 16.4h.02",
    "star": "M12 2Q13 11 22 12 13 13 12 22 11 13 2 12 11 11 12 2Z",
    "dots": "M5 12h.2M12 12h.2M19 12h.2",
    "eye": "M2 12Q12 -2 22 12 12 26 2 12z M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0",
    "palette": "M12 3a9 9 0 1 0 0 18c2 0 2-1 2-2l-1-2q0-2 2-2h3Q22 15 21 10T12 3Z M6 12h.15 M9 8h.15 M14 7h.15 M17 11h.15",
}


@lru_cache(maxsize=1)
def _masks():
    """Rasterize all paths together once, then recolor them per theme and state."""
    import resvg_py

    rows = (len(PATHS) + 7) // 8
    side = 96
    elements = []
    for i, (name, path) in enumerate(PATHS.items()):
        stroke = 3.4 if name == "dots" else 1.8
        fill = "white" if name == "star" else "none"
        elements.append(
            f'<path transform="translate({(i % 8) * 24} {(i // 8) * 24})" d="{path}" '
            f'stroke-width="{stroke}" fill="{fill}"/>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{8 * side}" height="{rows * side}" '
        f'viewBox="0 0 192 {rows * 24}" stroke="white" stroke-linejoin="round" stroke-linecap="round">'
        + "".join(elements)
        + "</svg>"
    )
    data = resvg_py.svg_to_bytes(svg_string=svg, skip_system_fonts=True)
    with Image.open(BytesIO(data)) as src:
        alpha = src.getchannel("A")
    result = {}
    for i, key in enumerate(PATHS):
        x, y = (i % 8) * side, (i // 8) * side
        result[key] = alpha.crop((x, y, x + side, y + side))
    return result


def icon(parent, name, color, size=17, gap=0):
    root = parent._root()
    images = root._studio_icons
    key = name, color, size, gap
    if key not in images:
        mask = _masks()[name].resize((size, size), Image.Resampling.LANCZOS)
        ink = Image.new("RGBA", (size, size), color)
        ink.putalpha(mask)
        if gap:
            ink = ink.crop((0, 0, size + gap, size))
        images[key] = ImageTk.PhotoImage(ink, master=root)
    return images[key]
