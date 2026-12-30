"""Artwork preparation, vector symbols and the reference-layout fallback."""

import io
import re
import subprocess
from pathlib import Path

from proxycraft.quality import auto_needed, select, source_line
from proxycraft.catalog import SETTINGS, api, cv2, fetch, np

import resvg_py
from PIL import Image, ImageDraw, ImageOps

UPSCALE_MODES = {
    "auto": "Upscayl · Auto 2×",
    "2x": "Upscayl · 2×",
    "4x": "Upscayl · 4×",
    "off": "KI aus",
}


def symbol(card, dest):
    code = card.get("set", "").lower()
    if not code:
        return None
    if code == "plst" and "-" in card.get("collector_number", ""):
        code = card["collector_number"].split("-", 1)[0].lower()
    if not re.fullmatch("[a-z0-9]{2,8}", code):
        raise ValueError("Ungültiges Set.")
    if code in {"lea", "leb", "2ed", "3ed", "4ed", "5ed"}:
        return None
    rarity = card.get("rarity", "common")
    letter = {"rare": "R", "mythic": "M", "uncommon": "U", "special": "T"}.get(
        rarity, "C"
    )
    path = (
        Path(SETTINGS.get("symbols", "src/img/symbols/set"))
        / code.upper()
        / (letter + ".svg")
    )
    if path.is_file():
        source = path.read_text("utf-8-sig")
    else:
        source = fetch(api("/sets/" + code)["icon_svg_uri"], "svg", 30 * 86400).decode(
            "utf-8-sig"
        )
    vector = resvg_py.svg_to_bytes(svg_string=source, width=660, skip_system_fonts=True)
    with Image.open(io.BytesIO(vector)) as im:
        icon = im.convert("RGBA")
    if not icon.getbbox():
        raise ValueError("Set-Symbol ist leer.")
    icon = icon.crop(icon.getbbox())
    if not path.is_file():
        # Scryfall supplies a monochrome silhouette. At print size an
        # inward stroke erases fine details, so build the keyline outwards.
        radius = max(1, round(min(icon.size) * 0.031))
        alpha = np.asarray(ImageOps.expand(icon.getchannel("A"), border=radius * 2))

        def stroke(mask, r):
            k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
            return cv2.dilate(mask, k)

        black = stroke(alpha, radius)
        fill = alpha
        if code in {"msh", "msc"} and letter != "C":
            # The comic-book logos have black ink inside metallic panels.
            # Only the enclosed pages get foil. Keep the M and panel bars dark.
            outside = (alpha < 128).astype(np.uint8)
            cv2.floodFill(outside, None, (0, 0), 2)
            inside = (outside == 1).astype(np.uint8) * 255
            if inside.any():
                black = stroke(np.maximum(inside, alpha), max(1, radius // 3))
                fill = inside
        ink = Image.fromarray(fill)
        icon = Image.new("RGBA", ink.size, "white")
        icon.putalpha(Image.fromarray(stroke(black, max(1, radius // 2))))
        icon.paste("#161417", mask=Image.fromarray(black))
        tones = {
            "R": ("#927042", "#ffedaa", "#b68b47"),
            "M": ("#ae3520", "#ffae43", "#cb4924"),
            "U": ("#526775", "#f1fbff", "#6d8896"),
            "T": ("#563f69", "#d4b8db", "#795483"),
        }
        if letter in tones:
            from PIL import ImageColor

            stops = np.array([ImageColor.getrgb(c) for c in tones[letter]])
            ramp = np.linspace(0, 2, ink.width)
            rgb = np.stack([np.interp(ramp, [0, 1, 2], v) for v in stops.T], axis=-1)
            metal = Image.fromarray(rgb[None].astype(np.uint8)).resize(ink.size)
            icon.paste(metal, mask=ink)
        icon = icon.crop(icon.getbbox())
    file = dest / (code.upper() + "-" + letter + ".png")
    icon.save(file)
    return file


def artwork(card, art, dest, mode, dpi, progress, *, online=True, extracted=None):
    if not art:
        progress("Illustration und Ausschnitt prüfen …")
        image, source = select(card, online, extracted)
        progress(source_line(image.size, source))
        art = dest / "artwork.png"
        image.save(art, compress_level=2)
    elif card.get("name"):
        with Image.open(art) as own:
            progress(source_line(ImageOps.exif_transpose(own).size, "Eigene Datei"))
    with Image.open(art) as im:
        oriented = im.getexif().get(274, 1) != 1
        if oriented or card.get("_crop") or im.format not in ("JPEG", "PNG", "WEBP"):
            art = dest / "input.png"
            im = ImageOps.exif_transpose(im).convert("RGB")
            if card.get("_crop"):
                from proxycraft.style import checked_crop

                crop = checked_crop(card["_crop"])
                im = im.crop(
                    tuple(round(size * x) for size, x in zip(im.size * 2, crop))
                )
                progress(source_line(im.size, "Ausschnitt"))
            im.save(art)
        w, h = im.size
    if mode == "off" or (mode == "auto" and not auto_needed((w, h), dpi)):
        return art
    resources = Path(SETTINGS.get("upscayl", "upscayl/resources"))
    exe = resources / "bin/upscayl-bin.exe"
    scale = 4 if mode == "4x" else 2
    # High Fidelity computes a native 4x intermediate even for 2x output.
    if not exe.is_file() or w * h * 16 > 85_000_000:
        if mode != "auto":
            raise ValueError(
                "Upscayl fehlt oder das interne 4×-Bild würde 85 Megapixel überschreiten."
            )
        progress("PhotoCraft skaliert das Artwork ohne KI.")
        return art
    progress(f"Upscayl · High Fidelity · Ausgabe {scale}× …")
    out = dest / f"artwork-{scale}x.png"
    try:
        job = subprocess.run(
            [
                exe,
                "-i",
                art,
                "-o",
                out,
                "-m",
                resources / "models",
                "-n",
                "high-fidelity-4x",
                "-z",
                "4",
                "-s",
                str(scale),
                "-t",
                "256",
                "-f",
                "png",
            ],
            capture_output=True,
            timeout=240,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if job.returncode or not out.is_file():
            raise ValueError("Upscayl konnte das Bild nicht vergrößern.")
        with Image.open(out) as im:
            if im.size != (scale * w, scale * h):
                raise ValueError("Upscayl hat eine unerwartete Größe geliefert.")
            im.verify()
        return out
    except (OSError, ValueError, subprocess.TimeoutExpired):
        if mode != "auto":
            raise
        progress("Upscayl war nicht verfügbar. PhotoCraft skaliert das Artwork.")
        return art


def reference(card, dest):
    """Preserve complex frame geometry using the exact printing. Never invent textbox positions."""
    urls = card.get("image_uris", {})
    url = urls.get("png") or urls.get("large")
    if not url:
        raise ValueError("Für dieses Sonderlayout fehlt ein Referenzbild der Ausgabe.")
    data = fetch(url, "png", 30 * 86400)
    with Image.open(io.BytesIO(data)) as im:
        rgba = im.convert("RGBA")
    # Keep square black bleed even if the source uses transparent/white rounded corners.
    mask = Image.new("L", rgba.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, rgba.width - 1, rgba.height - 1),
        radius=round(0.044 * rgba.width),
        fill=255,
    )
    matte = Image.new("RGBA", rgba.size, "black")
    matte.alpha_composite(rgba)
    image = Image.new("RGB", rgba.size, "black")
    image.paste(matte.convert("RGB"), mask=mask)
    file = dest / "Originalrahmen.png"
    image.save(file)
    return file


def art_window(card, ref):
    """Locate a rectangular art aperture by matching the set's art crop to its full scan."""
    url = card.get("image_uris", {}).get("art_crop")
    if not url or card.get("full_art") or card.get("border_color") == "borderless":
        return None
    small = cv2.imdecode(np.frombuffer(fetch(url, "jpg", 30 * 86400), np.uint8), 0)
    large = cv2.imdecode(np.frombuffer(ref.read_bytes(), np.uint8), 0)
    if small is None or large is None:
        return None
    sift = cv2.SIFT_create(nfeatures=1300)
    a, da = sift.detectAndCompute(small, None)
    b, db = sift.detectAndCompute(large, None)
    if da is None or db is None or len(db) < 2:
        return None
    pairs = [
        m
        for m, n in cv2.BFMatcher().knnMatch(da, db, k=2)
        if m.distance < 0.68 * n.distance
    ]
    if len(pairs) < 18:
        return None
    matrix, good = cv2.estimateAffinePartial2D(
        np.float32([a[m.queryIdx].pt for m in pairs]),
        np.float32([b[m.trainIdx].pt for m in pairs]),
    )
    if matrix is None or good.sum() < 16 or abs(matrix[1, 0]) > 0.01:
        return None
    h, w = large.shape
    x, y = matrix[0, 2] / w, matrix[1, 2] / h
    width, height = matrix[0, 0] * small.shape[1] / w, matrix[1, 1] * small.shape[0] / h
    if not (
        0.045 < x < 0.16
        and 0.075 < y < 0.18
        and 0.7 < width < 0.92
        and 0.29 < height < 0.55
        and 0.84 < x + width < 0.965
        and y + height < 0.67
    ):
        return None
    return tuple(map(float, (x, y, width, height)))
