"""Public illustration providers. Only send catalog identifiers and verified public titles."""

import html
import re
import time
import unicodedata
from http.client import HTTPException
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from proxycraft.catalog import USER_AGENT, api, face

PICS = "https://www.mtgpics.com/"
ART = "https://www.artofmtg.com/"
OMA = "https://www.originalmagicart.store/"
# Direct, artist-published images indexed by Scryfall illustration ID.
PORTFOLIOS = {
    # https://www.raoulvitaleart.com/commercialetc/
    "339c9ade-3ea9-41d2-b64e-89bf0bbcf89e": (
        "Raoul Vitale",
        "https://images.squarespace-cdn.com/content/v1/5862e16fd1758e0928090b39/"
        "1482887030300-EEGSDLQMSAEDOSOLLLGF/145427+%2Cdimir.png",
    ),
}
ALLOWED = {urlsplit(u).netloc for u in (PICS, ART, OMA)}
ALLOWED.update(urlsplit(u).netloc for _, u in PORTFOLIOS.values())
PROVIDERS = {"MTGPics", "Art of MTG", "Original Magic Art"}
PROVIDERS.update(artist for artist, _ in PORTFOLIOS.values())
_gate = Lock()
_next = {}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download(url, limit):
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc not in ALLOWED or ".." in u.path or "\\" in url:
        raise ValueError("Unbekannte Bildquelle")
    with _gate:
        now = time.monotonic()
        pause = _next.get(u.netloc, 0) - now
        if pause > 2:
            raise OSError("Bildquelle pausiert")
        time.sleep(max(0, pause))
        _next[u.netloc] = time.monotonic() + 1
        request = Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with build_opener(NoRedirect()).open(request, timeout=7) as reply:
                data = reply.read(limit + 1)
        except HTTPError as exc:
            if exc.code in (403, 429, 503):
                _next[u.netloc] = time.monotonic() + 900
            if exc.code in (404, 410):
                return b""
            raise
    if not data or len(data) > limit:
        raise ValueError("Bildquelle zu groß oder leer")
    return data


def normalized(value):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", value).lower())


def picture_paths(page, card):
    title = re.search(r"<title>(.*?)</title>", page, re.I | re.S)
    if not title:
        return []
    name = html.unescape(re.split(r"\s+-\s+mtgpics", title[1], flags=re.I)[0])
    names = [name]
    if card.get("_other"):
        names.extend(name.split("/"))
    if normalized(card["name"]) not in {normalized(x) for x in names}:
        return []
    artist = normalized(card.get("artist") or "")
    credits = re.findall(r"href=[^>]*illus\?art=[^>]*>([^<]+)", page, re.I)
    if not artist or artist not in {normalized(html.unescape(x)) for x in credits}:
        return []
    keys = re.findall(
        r"""pics/art_th/([a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+\.(?:jpg|jpeg|png|webp))(?=[\s'">])""",
        page,
        re.I,
    )
    return list(dict.fromkeys("pics/art/" + key for key in keys))[:4]


def mtgpics(card, ident):
    code, num = ident
    if code == "plst" and "-" in num:
        code, num = num.split("-", 1)
    if not num.isdigit() or not re.fullmatch("[a-z0-9]{2,8}", code):
        return []
    data = download(PICS + "card?ref=" + code + num.zfill(3), 1_500_000)
    try:
        page = data.decode("utf8")
    except UnicodeDecodeError:
        page = data.decode("cp1252", "replace")
    return [PICS + path for path in picture_paths(page, card)]


def public_title(card):
    # A user-supplied JSON file can contain private text. Never form a URL from that title.
    uid = card.get("id", "")
    if not isinstance(uid, str) or not re.fullmatch(
        r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", uid
    ):
        return None
    original = face(api("/cards/" + uid), card.get("_side", 0))
    fields = ("id", "set", "collector_number", "illustration_id", "name", "artist")
    if not all(original.get(k) and original[k] == card.get(k) for k in fields):
        return None
    title = (
        unicodedata.normalize("NFKD", original["name"])
        .encode("ascii", "ignore")
        .decode()
    )
    return re.sub("[^a-z0-9]+", "-", title.lower().replace("'", "")).strip("-")


def art_of_mtg(card, slug):
    try:
        raw = download(ART + "art/" + slug + "/", 1_500_000)
    except HTTPError as exc:
        # This gallery sometimes adds a set suffix to a canonical artwork URL.
        # Follow only one same-gallery slug. The title and artist still have to match.
        location = exc.headers.get("Location", "") if exc.headers else ""
        base = ART + "art/"
        if exc.code not in (301, 308) or not re.fullmatch(
            re.escape(base) + r"[a-z0-9-]+/", location
        ):
            raise
        if not location.startswith(base + slug + "-"):
            # A gallery suggestion for a different title is a miss, e.g. Perplexing Chimera for Perplex.
            return []
        raw = download(location, 1_500_000)
    page = raw.decode("utf8", "replace")
    heading = re.search(r"<h1\b[^>]*>(.*?)</h1>", page, re.I | re.S)
    if not heading:
        return []
    title = re.split(r"\s+MtG Art from", heading[1], flags=re.I)[0]
    artists = re.findall(r'/artist/[^"]+"[^>]*>([^<]+)', heading[1])
    if normalized(html.unescape(title)) != normalized(card["name"]) or normalized(
        card["artist"]
    ) not in {normalized(html.unescape(x)) for x in artists}:
        return []
    for tag in re.findall(r"<img\b[^>]+>", page, re.I):
        if "wp-post-image" in tag:
            url = re.search(
                r'\bsrc="(https://www\.artofmtg\.com/wp-content/uploads/'
                r'[0-9]{4}/[0-9]{2}/[\w%.-]+\.(?:jpg|jpeg|png|webp))"',
                tag,
                re.I,
            )
            if url:
                return [url[1]]
    return []


def original_magic_art(card, slug):
    page = download(OMA + "products/" + slug + "-print", 1_500_000).decode(
        "utf8", "replace"
    )
    desc = re.search(r'<meta name="description" content="([^"]+)"', page, re.I)
    expected = normalized(
        "Giclee Print of "
        + card["name"]
        + " illustrated by "
        + card["artist"]
        + " for "
    )
    if not desc or not normalized(html.unescape(desc[1])).startswith(expected):
        return []
    images = re.finditer(
        r'<img\s+src="(?:https:)?(//www\.originalmagicart\.store/cdn/shop/'
        r"(?:products|files)/[\w%.-]+\.(?:jpg|jpeg|png|webp)\?v=\d+)"
        r'(?:&amp;width=\d+)?"\s+alt="([^"]*)"',
        page,
        re.I,
    )
    for image in images:
        if normalized(html.unescape(image[2])).startswith(
            normalized(card["name"] + " Print")
        ):
            return ["https:" + image[1]]
    return []


def candidates(card, ident, errors):
    """One unavailable gallery must not suppress the other galleries."""
    portfolio = PORTFOLIOS.get(str(card.get("illustration_id")))
    if portfolio and portfolio[0] == card.get("artist"):
        yield portfolio
    try:
        slug = public_title(card)
    except (OSError, ValueError, HTTPException, IndexError, KeyError, TypeError):
        slug = None
        errors.append("Scryfall")
    sources = []
    if slug:
        sources.extend(
            [
                ("Art of MTG", art_of_mtg, slug),
                ("Original Magic Art", original_magic_art, slug),
            ]
        )
    sources.append(("MTGPics", mtgpics, ident))
    for label, lookup, arg in sources:
        try:
            for url in lookup(card, arg):
                yield label, url
        except (OSError, ValueError, HTTPException):
            errors.append(label)
