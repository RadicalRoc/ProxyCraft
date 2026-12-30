"""Verify the composition at print scale before accepting an external illustration."""

from PIL import Image
from proxycraft.catalog import cv2, np


def alias_crop(image):
    """Keep the original title bar out of art when a renamed card is set anew.

    Some Scryfall crops include a second title in a dark strip. Require white
    type in the centre, dark margins and a straight coloured frame rule under
    it. Leave ambiguous art alone. Coordinates refer to a 320 x 232 preview.
    """
    w, h = image.size
    if h < 232 or not 1.33 < w / h < 1.42:
        return image
    preview = image.resize((320, 232), Image.Resampling.BOX)
    top = np.asarray(preview, dtype=np.float32)[:26, 40:280]
    strip = top[1:12].mean(axis=2)
    margins = np.hstack((strip[:, :36], strip[:, -36:]))
    bright = strip[:, 36:-36] > 145
    if np.percentile(margins, 95) > 85 or not 0.02 < bright.mean() < 0.36:
        return image
    if not (bright[:, :84].any() and bright[:, 84:].any()):
        return image
    colors = top.mean(axis=1)
    rule = (top.std(axis=1).max(axis=1) < 20) & (np.ptp(colors, axis=1) > 78)
    lines = np.flatnonzero(rule)
    if not (
        2 <= len(lines) <= 5
        and lines[0] >= 12
        and lines[-1] <= 22
        and np.all(np.diff(lines) == 1)
    ):
        return image
    y = round((int(lines[-1]) + 3) * h / 232)
    x = round(w * y / (2 * h))
    return image.crop((x, y, w - x, h))


def png_crop(reference, scan):
    """Use the lossless printing only if the exact crop can be located with no resampling."""
    w, h = reference.size
    if w > scan.width or h > scan.height or scan.width > w * 2 or scan.height > h * 4:
        return None
    small = np.asarray(reference.convert("L"))
    if small.std() < 5:
        return None
    response = cv2.matchTemplate(
        np.asarray(scan.convert("L")), small, cv2.TM_CCOEFF_NORMED
    )
    _, score, _, (x, y) = cv2.minMaxLoc(response)
    if score < 0.94:
        return None
    patch = scan.crop((x, y, x + w, y + h))
    a, b = [cv2.GaussianBlur(np.asarray(im), (7, 7), 1.6) for im in (reference, patch)]
    if cv2.absdiff(a, b).mean() > 8:
        return None
    return patch


def features(im):
    x = cv2.GaussianBlur(np.asarray(im.convert("L")), (3, 3), 0.7)
    equ = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    det = cv2.SIFT_create(nfeatures=3200, contrastThreshold=0.015)
    points, d = det.detectAndCompute(equ.apply(x), None)
    if d is None:
        return [], None
    # RootSIFT reduces sensitivity to printing contrast and scan texture.
    return points, np.sqrt(d / (d.sum(axis=1, keepdims=True) + 1e-8))


def registration(ref, candidate):
    w, h = ref.size
    if candidate.width < w or candidate.height < h:
        return None
    factor = min(1.0, 820 / max(candidate.size))
    size = tuple(max(1, round(d * factor)) for d in candidate.size)
    thumb = candidate.convert("L").resize(size, Image.Resampling.LANCZOS)
    a, da = features(ref)
    b, db = features(thumb)
    if da is None or db is None or len(db) < 2:
        return None
    pairs = [
        p
        for p, q in cv2.BFMatcher().knnMatch(da, db, k=2)
        if p.distance < 0.79 * q.distance
    ]
    if len(pairs) < 25:
        return None
    src = np.float32([a[p.queryIdx].pt for p in pairs])
    dst = np.float32([b[p.trainIdx].pt for p in pairs]) * np.divide(
        candidate.size, size
    )
    m, ok = cv2.estimateAffine2D(src, dst, ransacReprojThreshold=3.0 / factor)
    if m is None or ok.sum() < max(24, len(pairs) * 0.55):
        return None
    points = src[ok.ravel() > 0]
    if cv2.contourArea(cv2.convexHull(points)) < w * h * 0.22:
        return None
    sx, sy = m[0, 0], m[1, 1]
    if (
        min(sx, sy) < 1.10
        or abs(sx / sy - 1) > 0.12
        or max(abs(m[0, 1]), abs(m[1, 0])) > 0.025 * sx
    ):
        return None
    return m


def corr(a, b, mask):
    x, y = a[mask], b[mask]
    x, y = x - x.mean(), y - y.mean()
    return float(np.mean(x * y) / max(float(x.std() * y.std()), 1e-6))


def registered_art(ref, candidate, *, artist_original=False):
    """Preserve the printed field of view, including areas absent from a closer crop."""
    m = registration(ref, candidate)
    if m is None:
        return None
    w, h = ref.size
    flags = cv2.WARP_INVERSE_MAP
    pixels = np.asarray(candidate)
    covered = cv2.warpAffine(
        np.ones(pixels.shape[:2], np.uint8),
        m,
        ref.size,
        flags=flags | cv2.INTER_NEAREST,
    )
    mask = cv2.erode(covered, np.ones((13, 13), np.uint8)) > 0
    if mask.mean() < 0.67:
        return None
    sample = cv2.warpAffine(
        pixels,
        m,
        ref.size,
        flags=flags | cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    )
    images = [
        cv2.GaussianBlur(np.asarray(x), (13, 13), 2.5).astype("float32")
        for x in (ref, sample)
    ]
    g1, g2 = [cv2.cvtColor(x, cv2.COLOR_RGB2GRAY) for x in images]
    edges = [g - cv2.GaussianBlur(g, (0, 0), 6) for g in (g1, g2)]
    ncc, edge_score = corr(g1, g2, mask), corr(*edges, mask)
    delta = np.abs(images[0] - images[1])[mask]
    # Two faces can have nearly identical backgrounds. Check all matched pixels,
    # including areas without keypoints, and reject promotional overlays.
    if not (
        (
            ncc >= 0.965
            and edge_score >= 0.89
            and delta.mean() < 22
            and np.mean(delta.max(1) > 65) < 0.012
        )
        or (
            artist_original
            and ncc >= 0.88
            and edge_score >= 0.95
            and delta.mean() < 38
            and mask.all()
        )
    ):
        return None
    if edges[1][mask].std() < 0.65 * edges[0][mask].std():
        return None
    scale = min(m[0, 0], m[1, 1], 4.0, 4000 / max(w, h))
    size = round(w * scale), round(h * scale)
    # SIFT measures point centres. Account for each half-pixel when resampling.
    transform = m.copy()
    transform[:, :2] *= np.divide(ref.size, size)
    transform[:, 2] += (transform[:, :2] - m[:, :2]).sum(1) * 0.5
    aligned = cv2.warpAffine(
        pixels,
        transform,
        size,
        flags=flags | cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    )
    partial = not bool(covered.all())
    # Match broad color/lighting to the print while keeping finer texture.
    # Feather only the overlap. There is no extrapolated or mirrored border.
    bias = cv2.GaussianBlur(images[0] - images[1], (0, 0), 5)
    opacity = None
    if partial:
        distance = cv2.distanceTransform(covered, cv2.DIST_L2, 5)
        opacity = cv2.resize(np.clip((distance - 3) / 18, 0, 1), size)
        base = np.asarray(ref.resize(size, Image.Resampling.LANCZOS))
    delta_rgb = cv2.resize(bias, size, interpolation=cv2.INTER_CUBIC)
    for start in range(0, size[1], 256):
        band = slice(start, start + 256)
        patch = aligned[band] + delta_rgb[band]
        if partial:
            a = opacity[band, :, None]
            patch = a * patch + (1 - a) * base[band]
        aligned[band] = np.clip(np.rint(patch), 0, 255).astype(np.uint8)
    return Image.fromarray(aligned), float(covered.mean())
