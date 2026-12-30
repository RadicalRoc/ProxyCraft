"""Edition-locked illustration search and print preparation."""

import hashlib
import io
import os
import re
import time
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageCms, ImageOps
from PIL.PngImagePlugin import PngInfo
from proxycraft.catalog import HOME, cv2, np, fetch
from proxycraft.match import alias_crop, png_crop, registered_art
from proxycraft.sources import PICS, PORTFOLIOS, candidates, download

LIBRARY = HOME / "Artworks"
CACHE = HOME / "art-cache"


def rgb(file):
    with Image.open(file) as im:
        if im.width * im.height > 42000000 or max(im.size) > 14000:
            raise ValueError("Bild zu groß")
        im = ImageOps.exif_transpose(im)
        if im.info.get("icc_profile"):
            return ImageCms.profileToProfile(
                im,
                ImageCms.ImageCmsProfile(io.BytesIO(im.info["icc_profile"])),
                ImageCms.createProfile("sRGB"),
                outputMode="RGB",
            )
        return im.convert("RGB")


def align(reference, candidate):
    """Register matching features and sample only the original printed field of view."""
    w, h = reference.size
    if candidate.width < w * 1.14 or candidate.height < h * 1.14:
        return None
    detector = cv2.SIFT_create(nfeatures=2400, contrastThreshold=0.022)
    a = np.asarray(reference.convert("L"))
    factor = min(1, 1800 / max(candidate.size))
    thumb = candidate.resize(
        tuple(round(x * factor) for x in candidate.size), Image.Resampling.LANCZOS
    )
    b = np.asarray(thumb.convert("L"))
    ka, da = detector.detectAndCompute(a, None)
    kb, db = detector.detectAndCompute(b, None)
    if da is None or db is None or len(db) < 2:
        return None
    pairs = [
        p
        for p, q in cv2.BFMatcher().knnMatch(da, db, k=2)
        if p.distance < 0.73 * q.distance
    ]
    if len(pairs) < 18:
        return None
    src = np.float32([ka[p.queryIdx].pt for p in pairs])
    dst = np.float32([kb[p.trainIdx].pt for p in pairs]) / factor
    matrix, good = cv2.estimateAffine2D(src, dst, ransacReprojThreshold=3 / factor)
    if matrix is None or good.sum() < max(16, len(pairs) * 0.63):
        return None
    points = src[good.ravel() > 0]
    if cv2.contourArea(cv2.convexHull(points)) < w * h * 0.13:
        return None
    sx, sy = matrix[0, 0], matrix[1, 1]
    if (
        min(sx, sy) < 1.14
        or abs(sx / sy - 1) > 0.045
        or max(abs(matrix[0, 1]), abs(matrix[1, 0])) > 0.012 * sx
    ):
        return None
    # Ignore subpixel rotation estimates. Permit a tiny edge discrepancy, no missing content.
    left, top = np.median(dst[good.ravel() > 0] - points * [sx, sy], axis=0)
    if (
        left < -0.015 * w * sx
        or top < -0.015 * h * sy
        or left + w * sx > candidate.width + 0.015 * w * sx
        or top + h * sy > candidate.height + 0.015 * h * sy
    ):
        return None
    scale = min(sx, sy)
    size = round(w * scale), round(h * scale)
    mat = np.float64([[sx * w / size[0], 0, left], [0, sy * h / size[1], top]])
    aligned = Image.fromarray(
        cv2.warpAffine(
            np.asarray(candidate),
            mat,
            size,
            flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE,
        )
    )
    sample = aligned.resize((w, h), Image.Resampling.LANCZOS)
    blurred = [
        cv2.GaussianBlur(np.asarray(im), (9, 9), 2).astype(np.float32)
        for im in (reference, sample)
    ]
    delta = np.abs(blurred[0] - blurred[1])
    if delta.mean() > 27 or np.mean(delta.max(2) > 65) > 0.07:
        return None
    g1, g2 = [cv2.cvtColor(x, cv2.COLOR_RGB2GRAY) for x in blurred]
    if cv2.matchTemplate(g1, g2, cv2.TM_CCOEFF_NORMED)[0, 0] < 0.94:
        return None

    # Reject soft enlargements that already lose edges at reference size.
    def detail(img):
        return cv2.Laplacian(cv2.GaussianBlur(img, (5, 5), 1), cv2.CV_32F).std()

    if detail(np.asarray(sample.convert("L"))) < 0.70 * detail(a):
        return None
    return aligned


def identity(card):
    code = str(card.get("set", "")).lower()
    number = str(card.get("collector_number", "")).lower()
    if re.fullmatch("[a-z0-9]{2,8}", code) and re.fullmatch("[a-z0-9-]{1,14}", number):
        return code, number
    return None


# Reviewed promotional images with extra website banners, logos, or a branded footer.
# Ignore the entire file. Do not edit the contributor's artwork or remove marks.
EXCLUDED_URLS = {
    PICS + "pics/art/spm/138_1.jpg",
    PICS + "pics/art/trk/298.jpg",
    PICS + "pics/art/tmt/089.jpg",
    PICS + "pics/art/mdd/296.jpg",
    PICS + "pics/art/rtr/184.jpg",
    PICS + "pics/art/ivg/017.jpg",
    PICS + "pics/art/fda/114_1.jpg",
    PICS + "pics/art/fvr/012_1.jpg",  # Two Sol Ring wallpapers, also served for SCD.
    PICS + "pics/art/fvr/012_2.jpg",
}
EXCLUDED_LEGACY = {
    # Legacy PNGs have no URL. These keys refer to the first three images above.
    "f19d9f15450b0d692a8aa8841f5ba57e18c77ef0100d68deec9216a438d2a5c2",
    "4683023380c7564dacfa17d47a3d4e0ffeca6c3c52d7dd52b6207e92b69ab677",
    "b4a14632fcf9bced8e594ef118b3c88b635739c962f46e6488b7655e7f6d6c47",
}
IMAGE_ERRORS = (
    OSError,
    ValueError,
    HTTPException,
    cv2.error,
    Image.DecompressionBombError,
    ImageCms.PyCMSError,
    SyntaxError,
)


def store_result(path, image=None, source=None, url=None):
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        if image is not None:
            info = PngInfo()
            info.add_text("Provider", source)
            info.add_text("SourceURL", url)
            image.save(temp, format="PNG", compress_level=2, pnginfo=info)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def remote(
    card,
    ref,
    reference_bytes,
    *,
    refresh=False,
    offer=None,
    cached_only=False,
    cancel=None,
):
    """Return one verified match or offer every verified result for explicit selection."""
    ident = identity(card)
    if not ident or not card.get("artist") or not card.get("name"):
        return None, "keine eindeutige Kennung"
    old_key = hashlib.sha256(
        reference_bytes + repr((*ident, card["artist"], card["name"])).encode()
    ).hexdigest()
    # Previous positive matches are usable. A previous miss only covered one source.
    legacy = CACHE / (old_key + ".png")
    if not refresh and old_key not in EXCLUDED_LEGACY and legacy.is_file():
        try:
            return rgb(legacy), "MTGPics"
        except IMAGE_ERRORS:
            pass
    context = old_key, card.get("illustration_id"), card.get("_side", 0), ref.size
    key = hashlib.sha256(repr(context).encode()).hexdigest()
    cached = CACHE / "v2" / (key + ".png")
    miss = cached.with_suffix(".miss")
    if not refresh and cached.is_file():
        try:
            img = rgb(cached)
            if (
                img.info.get("Provider")
                and img.info.get("SourceURL") not in EXCLUDED_URLS
            ):
                return img, img.info["Provider"]
        except IMAGE_ERRORS:
            pass
    if not refresh and miss.exists() and time.time() - miss.stat().st_mtime < 86400:
        return None, "kein sicherer Treffer"
    if cached_only:
        return None, "kein sicherer Treffer"
    errors = []
    best = None
    score = 0
    results = iter(candidates(card, ident, errors))
    while not (cancel and cancel.is_set()):
        try:
            provider, url = next(results)
        except StopIteration:
            break
        if cancel and cancel.is_set():
            return None, "Abgebrochen"
        if url in EXCLUDED_URLS:
            continue
        try:
            raw = download(url, 20_000_000)
            if not raw:
                continue
            verified = PORTFOLIOS.get(str(card.get("illustration_id"))) == (
                provider,
                url,
            )
            result = registered_art(ref, rgb(io.BytesIO(raw)), artist_original=verified)
        except IMAGE_ERRORS:
            errors.append(provider)
            continue
        if result is None:
            continue
        image, coverage = result
        if offer is not None:
            offer(image, provider, url, coverage)
        # Prefer coverage in a close race. Do not churn providers over rounding noise.
        value = image.width * coverage**0.5
        if value > score * 1.01:
            source = provider
            if coverage < 0.995:
                source += f" · Teilmotiv {coverage:.0%}"
            best, score, chosen = image, value, url
    if cancel and cancel.is_set():
        return None, "Abgebrochen"
    if best is not None:
        best.info.update(Provider=source, SourceURL=chosen)
        if not refresh:
            try:
                store_result(cached, best, source, chosen)
            except OSError:
                pass
        return best, source
    if errors:
        return None, "Suche unvollständig"
    if not refresh:
        store_result(miss)
    return None, "kein sicherer Treffer"


def select(card, online=True, extracted=None, *, cached_only=False):
    urls = card.get("image_uris") or {}
    url = urls.get("art_crop")
    if not url and not extracted:
        raise ValueError("Für diese Ausgabe wird eine eigene Illustration benötigt.")
    data = extracted.read_bytes() if extracted else fetch(url, "jpg", 30 * 86400)
    ref = rgb(io.BytesIO(data))
    source = "Rahmenausschnitt" if extracted else "Scryfall"
    ident = identity(card)
    if not ident:
        return ref, source
    code, num = ident
    best = ref
    for suffix in (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"):
        path = LIBRARY / (
            code + "-" + num + ("-back" if card.get("_side") else "") + suffix
        )
        if path.is_file():
            try:
                local = align(ref, rgb(path))
                if local and local.width > best.width:
                    best, source = local, "Lokal"
            except IMAGE_ERRORS:
                continue
    if online:
        if not extracted and urls.get("png") and best is ref:
            try:
                scan = rgb(io.BytesIO(fetch(urls["png"], "png", 30 * 86400)))
                patch = png_crop(ref, scan)
                if patch is not None:
                    best = ref = patch
                    source = "Scryfall PNG"
            except IMAGE_ERRORS:
                pass
        try:
            found, reason = (
                remote(card, ref, data, cached_only=True)
                if cached_only
                else remote(card, ref, data)
            )
            if found and found.width > best.width:
                best, source = found, reason
            elif not found and best is ref and reason == "Suche unvollständig":
                source += " · " + reason
        except IMAGE_ERRORS:
            if best is ref:
                source += " · Suche unvollständig"
    if card.get("flavor_name") and not extracted and source.startswith("Scryfall"):
        best = alias_crop(best)
    return best, source


def native_ppi(size, frame=(2552, 1856)):
    return round(1200 * min(p / (edge + 8) for p, edge in zip(size, frame)))


def auto_needed(size, dpi):
    return native_ppi(size) < min(600, dpi)


def source_line(size, source):
    return f"Motiv · {source} · {size[0]} × {size[1]} px"


def sharpen_image(image, dpi):
    """Small, bounded changes to luminance at print scale, in overlapping strips."""
    if image.mode != "RGB":
        return image
    a = np.asarray(image)
    out = np.empty_like(a)
    sigma = max(0.65, dpi / 1100)
    pad = round(5 * sigma) + 1
    for top in range(0, image.height, 192):
        end = min(top + 192, image.height)
        start = max(0, top - pad)
        strip = a[start : end + pad]
        luma, cr, cb = cv2.split(cv2.cvtColor(strip, cv2.COLOR_RGB2YCrCb))
        y = luma.astype(np.float32)
        diff = y - cv2.GaussianBlur(y, (0, 0), sigma)
        strength = (
            np.clip((np.abs(diff) - 1.4) / 4, 0, 1)
            * np.clip((y - 20) / 42, 0, 1)
            * np.clip((247 - y) / 22, 0, 1)
        )
        strength[(cr >= 132) & (cr <= 178) & (cb >= 75) & (cb <= 126)] *= 0.35
        delta = np.rint(np.clip(diff * strength * 0.48, -7, 7)).astype(np.int16)
        result = np.clip(strip.astype(np.int16) + delta[:, :, None], 0, 255).astype(
            np.uint8
        )
        out[top:end] = result[top - start : end - start]
    return Image.fromarray(out)


def finish_art(path, dest, dpi, size, sharpen):
    with Image.open(path) as im:
        patch = ImageOps.fit(im.convert("RGB"), size, Image.Resampling.LANCZOS)
    if sharpen:
        patch = sharpen_image(patch, dpi)
    file = dest / "Illustration.png"
    patch.save(file, compress_level=2)
    return file


def printer_transform(path):
    if not path:
        return None
    try:
        profile = ImageCms.getOpenProfile(str(path))
        if (
            profile.profile.device_class.strip() != "prtr"
            or profile.profile.xcolor_space.strip() != "RGB"
        ):
            raise ValueError(
                "Ein gemessenes RGB-Druckerprofil für das verwendete Papier wählen."
            )
        return ImageCms.buildTransformFromOpenProfiles(
            ImageCms.createProfile("sRGB"),
            profile,
            "RGB",
            "RGB",
            renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
            flags=ImageCms.Flags.BLACKPOINTCOMPENSATION,
        )
    except (OSError, ImageCms.PyCMSError) as exc:
        raise ValueError("Das RGB-Druckerprofil kann nicht gelesen werden.") from exc
