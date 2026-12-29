"""Offline checks for print-specific illustration matching and fallbacks."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image, ImageDraw

import proxycraft.quality as quality
import proxycraft.sources as sources
from proxycraft.batch import Entry, Options
from proxycraft.catalog import face, np
from proxycraft.match import png_crop, registered_art
from proxycraft.review import inspect_face


def catalog_card(**changes):
    return {
        "id": "0a000000-0000-0000-0000-000000000001",
        "illustration_id": "0a000000-0000-0000-0000-000000000002",
        "name": "Pier's End",
        "artist": "Renée Painter",
        "set": "tst",
        "collector_number": "12",
        "image_uris": {"art_crop": "crop.jpg", "png": "scan.png"},
        **changes,
    }


def texture(seed=8):
    """Make reproducible, non-repeating features without third party artwork."""
    rng = np.random.default_rng(seed)
    image = Image.new("RGB", (640, 464), "#254956")
    draw = ImageDraw.Draw(image)
    for _ in range(780):
        x, y = rng.integers([0, 0], [640, 464])
        r = rng.integers(3, 23)
        rgb = tuple(int(z) for z in rng.integers(30, 230, size=3))
        draw.ellipse((x - r, y - r, x + r, y + r), fill=rgb)
    return image


def encoded(image, kind="PNG"):
    blob = io.BytesIO()
    image.save(blob, format=kind, quality=94)
    return blob.getvalue()


class MatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.large = texture()
        cls.ref = cls.large.resize((320, 232), Image.Resampling.LANCZOS)

    def test_lossless_printing_crop_is_exact(self):
        canvas = Image.new("RGB", (372, 520), "#173545")
        canvas.paste(self.ref, (25, 50))
        jpeg = quality.rgb(io.BytesIO(encoded(self.ref, "JPEG")))
        patch_image = png_crop(jpeg, canvas)
        self.assertEqual(patch_image.tobytes(), self.ref.tobytes())
        self.assertIsNone(png_crop(jpeg, Image.new("RGB", canvas.size)))
        self.assertIsNone(png_crop(jpeg, self.ref.crop((0, 0, 230, 120))))
        self.assertIsNone(png_crop(Image.new("RGB", self.ref.size), canvas))

    def test_padding_is_not_part_of_the_print(self):
        candidate = Image.new("RGB", (720, 720), "white")
        candidate.paste(self.large, (40, 128))
        image, coverage = registered_art(self.ref, candidate)
        self.assertGreater(coverage, .995)
        self.assertAlmostEqual(image.width, self.large.width, delta=3)
        self.assertAlmostEqual(image.height, self.large.height, delta=3)
        small = image.resize(self.ref.size, Image.Resampling.LANCZOS)
        delta = np.abs(np.asarray(small, dtype=float) - np.asarray(self.ref))
        self.assertLess(float(delta.mean()), 6.)

    def test_close_crop_keeps_the_reference_edges(self):
        crop = self.large.crop((0, 48, 640, 416))
        image, coverage = registered_art(self.ref, crop)
        self.assertAlmostEqual(coverage, 368 / 464, delta=.01)
        base = self.ref.resize(image.size, Image.Resampling.LANCZOS)
        for y in (0, image.height - 20):
            bar = (0, y, image.width, y + 20)
            self.assertEqual(image.crop(bar).tobytes(), base.crop(bar).tobytes())

    def test_reject_other_face_small_rotated_and_insufficient_images(self):
        for other in (texture(9), self.ref, self.large.rotate(12),
                      self.large.crop((0, 100, 640, 364)), Image.new("RGB", self.large.size)):
            with self.subTest(size=other.size):
                self.assertIsNone(registered_art(self.ref, other))

    def test_reject_promotional_block_and_wrong_colors(self):
        banner = self.large.copy()
        ImageDraw.Draw(banner).rectangle((0, 384, 640, 464), fill="#ffffff")
        self.assertIsNone(registered_art(self.ref, banner))
        self.assertIsNone(registered_art(self.ref, self.large.point(lambda v: v * .55)))


class SourceTests(unittest.TestCase):
    def test_both_cli_switches_control_the_same_setting(self):
        from proxycraft import app as photocraft
        for args, enabled in (([], True), (["--no-art-search"], False), (["--no-mtgpics"], False)):
            with patch("sys.argv", ["photocraft.py", *args]), patch.object(photocraft, "gui") as gui:
                photocraft.main()
                self.assertEqual(gui.call_args.args[-2], enabled)

    def test_catalog_title_verified_on_the_correct_face(self):
        front = catalog_card()
        back = catalog_card(name="Voyage à l’Ouest", artist="Ann Other")
        card = catalog_card(card_faces=[front, back])
        with patch.object(sources, "api", return_value=card) as api:
            self.assertEqual(sources.public_title(face(card, 0)), "piers-end")
            self.assertEqual(sources.public_title(face(card, 1)), "voyage-a-louest")
            self.assertIsNone(sources.public_title(dict(face(card, 0), name="local filename")))
            self.assertIsNone(sources.public_title(dict(face(card, 1), illustration_id="other")))
            api.assert_called_with("/cards/" + card["id"])

    def test_no_private_title_in_remote_requests(self):
        private = catalog_card(name="Confidential user input", id="../invalid")
        with patch.object(sources, "api") as api, patch.object(sources, "download", return_value=b"") as get:
            self.assertEqual(list(sources.candidates(private, ("tst", "12"), [])), [])
            api.assert_not_called()
            get.assert_called_once_with(sources.PICS + "card?ref=tst012", 1_500_000)

    def test_mtgpics_list_number_and_double_faced_title(self):
        card = catalog_card(_other={"name": "Bright Water"})
        document = (
            "<title>Bright Water / Pier's End - MTGPics</title>"
            '<a href="illus?art=1">Renée Painter</a>'
            '<img src="pics/art_th/drC/012_1.jpg">'
            '<img src="pics/art_th/drC/012_1.jpg">'
            '<img src="pics/art_th/../invalid.jpg">'
        )
        with patch.object(sources, "download", return_value=document.encode("cp1252")) as get:
            self.assertEqual(sources.mtgpics(card, ("plst", "drc-12")),
                             [sources.PICS + "pics/art/drC/012_1.jpg"])
            get.assert_called_once_with(sources.PICS + "card?ref=drc012", 1_500_000)
        for mismatch in ({"artist": "Other"}, {"name": "Wrong"}, {"_other": None}):
            self.assertEqual(sources.picture_paths(document, dict(card, **mismatch)), [])

    def test_unknown_hosts_and_unsafe_paths_never_open(self):
        with patch.object(sources, "build_opener") as opener:
            for url in ("http://www.mtgpics.com/a", "https://evil.example/a",
                        sources.ART + "../other", "https://www.artofmtg.com@host.invalid/site"):
                with self.assertRaises(ValueError):
                    sources.download(url, 20)
            opener.assert_not_called()
        self.assertIsNone(quality.identity(catalog_card(set="../folder")))
        self.assertIsNone(quality.identity(catalog_card(collector_number="../12")))

    def test_art_of_mtg_matches_title_artist_and_featured_image_host(self):
        url = sources.ART + "wp-content/uploads/2026/01/pier.jpg"
        html = ('<h1>Pier&#39;s End MtG Art from Example <a href="/artist/renee/">Renée Painter</a></h1>'
                '<img class="wp-post-image" src="https://other.invalid/img.jpg">'
                f'<img src="{url}" class="wp-post-image">')
        with patch.object(sources, "download", return_value=html.encode()):
            self.assertEqual(sources.art_of_mtg(catalog_card(), "piers-end"), [url])
            self.assertEqual(sources.art_of_mtg(catalog_card(artist="Else"), "piers-end"), [])
            self.assertEqual(sources.art_of_mtg(catalog_card(name="Else"), "piers-end"), [])

    def test_print_shop_ignores_logo_before_matching_product(self):
        path = "//www.originalmagicart.store/cdn/shop/products/pier.jpg?v=132"
        html = (
            '<meta name="description" content="Giclee Print of Pier&#39;s End illustrated by Renée Painter for the set">'
            '<img src="//www.originalmagicart.store/cdn/shop/files/shop.png?v=123" alt="Site Logo">'
            f'<img src="{path}&amp;width=1200" alt="Pier&#39;s End Print">'
        )
        with patch.object(sources, "download", return_value=html.encode()):
            self.assertEqual(sources.original_magic_art(catalog_card(), "piers-end"), ["https:" + path])
            self.assertEqual(sources.original_magic_art(catalog_card(artist="Else"), "piers-end"), [])

    def test_gallery_canonical_redirect_rechecks_the_artist(self):
        original = sources.ART + "art/piers-end/"
        redirect = sources.ART + "art/piers-end-example-set/"
        moved = HTTPError(original, 301, "Moved", {"Location": redirect}, None)
        document = b'<h1>Pier&#39;s End MtG Art from Set <a href="/artist/name/">Other Artist</a></h1>'
        with patch.object(sources, "download", side_effect=[moved, document]) as get:
            self.assertEqual(sources.art_of_mtg(catalog_card(), "piers-end"), [])
            get.assert_called_with(redirect, 1_500_000)
        suggestion = HTTPError(original, 301, "Moved", {"Location": sources.ART + "art/piers-endless/"}, None)
        with patch.object(sources, "download", side_effect=suggestion) as get:
            self.assertEqual(sources.art_of_mtg(catalog_card(), "piers-end"), [])
            get.assert_called_once()
        for new_location in ("https://other.invalid/art/piers-end-set/", sources.ART + "other/elsewhere/"):
            bad = HTTPError(original, 301, "Moved", {"Location": new_location}, None)
            with patch.object(sources, "download", side_effect=bad) as get, self.assertRaises(HTTPError):
                sources.art_of_mtg(catalog_card(), "piers-end")
            get.assert_called_once()

    def test_portfolio_requires_both_illustration_and_artist(self):
        uid, (artist, url) = next(iter(sources.PORTFOLIOS.items()))
        with patch.object(sources, "public_title", return_value=None), patch.object(sources, "mtgpics", return_value=[]):
            for value, name, expected in ((uid, artist, [(artist, url)]), (uid, "Wrong", []), ("Other", artist, [])):
                card = catalog_card(illustration_id=value, artist=name)
                self.assertEqual(list(sources.candidates(card, ("tst", "12"), [])), expected)

    def test_one_provider_failure_does_not_skip_the_others(self):
        errors = []
        with patch.object(sources, "public_title", return_value="piers-end"), \
             patch.object(sources, "art_of_mtg", side_effect=TimeoutError), \
             patch.object(sources, "original_magic_art", return_value=["art"]), \
             patch.object(sources, "mtgpics", return_value=["pic"]):
            result = list(sources.candidates(catalog_card(), ("tst", "12"), errors))
        self.assertEqual(result, [("Original Magic Art", "art"), ("MTGPics", "pic")])
        self.assertEqual(errors, ["Art of MTG"])


class SelectionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cache = self.root / "cache"
        self.enterContext(patch.object(quality, "CACHE", self.cache))
        self.enterContext(patch.object(quality, "LIBRARY", self.root / "local"))
        self.card = catalog_card()
        self.ref = texture().resize((320, 232), Image.Resampling.LANCZOS)
        self.raw = encoded(self.ref)
        self.fetch = self.enterContext(patch.object(quality, "fetch", return_value=self.raw))
        self.candidates = self.enterContext(patch.object(quality, "candidates", return_value=[]))
        self.download = self.enterContext(patch.object(quality, "download"))

    def test_disabled_search_reads_only_reference(self):
        img, source = quality.select(self.card, online=False)
        self.assertEqual(source, "Scryfall")
        self.assertEqual(img.size, self.ref.size)
        self.fetch.assert_called_once_with("crop.jpg", "jpg", 30 * 86400)
        self.candidates.assert_not_called()
        self.download.assert_not_called()

    def test_explicit_local_library_is_available_without_online_search(self):
        quality.LIBRARY.mkdir()
        texture().save(quality.LIBRARY / "tst-12-back.png")
        image, source = quality.select(dict(self.card, _side=1), online=False)
        self.assertEqual(source, "Lokal")
        self.assertGreater(image.width, self.ref.width)
        self.assertEqual(quality.select(self.card, online=False)[1], "Scryfall")
        self.candidates.assert_not_called()

    def test_prefer_complete_art_over_similarly_sized_partial(self):
        self.candidates.return_value = [("Art of MTG", "partial"), ("MTGPics", "complete")]
        self.download.side_effect = [
            encoded(texture().crop((0, 48, 640, 416))),
            encoded(texture().resize((620, 450), Image.Resampling.LANCZOS)),
        ]
        image, source = quality.remote(self.card, self.ref, self.raw)
        self.assertEqual(source, "MTGPics")
        self.assertEqual(image.info["SourceURL"], "complete")

    def test_wrong_edition_cannot_reuse_a_cached_match(self):
        self.candidates.return_value = [("MTGPics", "candidate")]
        self.download.return_value = encoded(texture())
        self.assertEqual(quality.remote(self.card, self.ref, self.raw)[1], "MTGPics")
        self.candidates.return_value = []
        other = dict(self.card, set="xyz")
        self.assertIsNone(quality.remote(other, self.ref, self.raw)[0])
        self.assertIsNone(quality.remote(dict(self.card, illustration_id="other"), self.ref, self.raw)[0])
        self.assertEqual(self.candidates.call_count, 3)

    def test_promotional_sol_ring_is_ignored_even_after_an_earlier_cache_hit(self):
        promotional = quality.PICS + "pics/art/fvr/012_1.jpg"
        wallpaper = quality.PICS + "pics/art/fvr/012_2.jpg"
        self.assertIn(promotional, quality.EXCLUDED_URLS)
        self.assertIn(wallpaper, quality.EXCLUDED_URLS)
        self.candidates.return_value = [("MTGPics", promotional)]
        self.download.return_value = encoded(texture())
        with patch.object(quality, "EXCLUDED_URLS", set()):
            previous, _ = quality.remote(self.card, self.ref, self.raw)
            self.assertEqual(previous.info["SourceURL"], promotional)
        self.download.reset_mock()
        self.candidates.return_value = [
            ("MTGPics", promotional), ("MTGPics", wallpaper), ("Original Magic Art", "clean")
        ]
        current, source = quality.remote(self.card, self.ref, self.raw)
        self.assertEqual((source, current.info["SourceURL"]), ("Original Magic Art", "clean"))
        self.download.assert_called_once_with("clean", 20_000_000)

    def test_special_frame_reference_is_local(self):
        path = self.root / "ref.png"
        path.write_bytes(self.raw)
        image, source = quality.select(self.card, extracted=path)
        self.assertEqual((image.size, source), (self.ref.size, "Rahmenausschnitt"))
        self.fetch.assert_not_called()

    def test_safe_png_improves_compression_without_claiming_more_pixels(self):
        self.fetch.side_effect = [encoded(self.ref, "JPEG"), self.raw]
        img, source = quality.select(self.card)
        self.assertEqual(source, "Scryfall PNG")
        self.assertEqual(img.tobytes(), self.ref.tobytes())

    def test_only_crop_duplicate_alias_strip_in_a_reference(self):
        image = texture()
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 639, 35), fill="#171019")
        for x in range(225, 415, 11):
            draw.rectangle((x, 6, x + 3, 19), fill="white")
        self.fetch.return_value = encoded(image)
        renamed = dict(self.card, flavor_name="Alternate title")
        self.assertEqual(quality.select(renamed, False)[0].size, image.size)
        draw.rectangle((25, 30, 615, 33), fill="#de3533")
        self.fetch.return_value = encoded(image)
        self.assertEqual(quality.select(self.card, False)[0].size, image.size)
        cropped, source = quality.select(renamed, False)
        self.assertEqual(source, "Scryfall")
        self.assertEqual(cropped.height, 426)
        self.assertAlmostEqual(cropped.width / cropped.height, image.width / image.height, places=2)

    def test_corrupt_png_still_allows_valid_gallery(self):
        self.fetch.side_effect = [self.raw, b"not a png"]
        self.candidates.return_value = [("Art of MTG", "good")]
        self.download.return_value = encoded(texture())
        img, source = quality.select(self.card)
        self.assertEqual(source, "Art of MTG")
        self.assertGreater(img.width, self.ref.width)

    def test_positive_cache_keeps_provider_and_partial_coverage(self):
        self.candidates.return_value = [("MTGPics", "candidate")]
        self.download.return_value = encoded(texture().crop((0, 48, 640, 416)))
        img, source = quality.remote(self.card, self.ref, self.raw)
        self.assertIn("Teilmotiv", source)
        cached, label = quality.remote(self.card, self.ref, self.raw)
        self.assertEqual(label, source)
        self.assertEqual(cached.info["SourceURL"], "candidate")
        self.assertEqual(cached.tobytes(), img.tobytes())
        self.download.assert_called_once()
        self.candidates.return_value = []
        back, _ = quality.remote(dict(self.card, _side=1), self.ref, self.raw)
        self.assertIsNone(back)

    def test_no_negative_cache_for_errors_or_damaged_images(self):
        self.candidates.return_value = [("MTGPics", "offline"), ("Art of MTG", "corrupt")]
        self.download.side_effect = [TimeoutError(), b"broken"]
        img, source = quality.select(self.card)
        self.assertIn("Suche unvollständig", source)
        self.assertEqual(img.size, self.ref.size)
        self.assertFalse(list(self.cache.rglob("*.miss")))

    def test_known_bad_urls_are_skipped_and_miss_expires(self):
        self.candidates.return_value = [("MTGPics", next(iter(quality.EXCLUDED_URLS)))]
        for _ in range(2):
            self.assertIsNone(quality.remote(self.card, self.ref, self.raw)[0])
        self.download.assert_not_called()
        self.candidates.assert_called_once()
        with patch.object(quality.time, "time", return_value=2**35):
            self.assertIsNone(quality.remote(self.card, self.ref, self.raw)[0])
        self.assertEqual(self.candidates.call_count, 2)

    def test_review_marks_partial_composite_separately(self):
        entry = Entry(self.root / "sample.png", card=self.card)
        source = "MTGPics · Teilmotiv 77%"
        with patch("proxycraft.review.locate", return_value=True), \
             patch("proxycraft.review.select", return_value=(texture(), source)):
            rating, _, label, *_ = inspect_face(entry, Options())
        self.assertEqual((rating, label), ("Teil", source))


if __name__ == "__main__":
    unittest.main()
