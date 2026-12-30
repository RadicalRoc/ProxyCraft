from dataclasses import replace
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
from pypdf import PdfReader

from proxycraft.batch import Entry, Options
from proxycraft.calibration import target, patches
from proxycraft.catalog import face
from proxycraft.i18n import current, set_language
from proxycraft.library import (
    Choice,
    choose,
    apply_saved,
    preferred,
    low_quality,
    viewport,
)
from proxycraft.media import Calibration
from proxycraft.printing import printed_candidate
from proxycraft.proof import audit, trimmed, visible_box
from proxycraft.quality import remote


def face_data(number="1", name="A"):
    return dict(
        set="abc",
        collector_number=number,
        name=name,
        lang="en",
        id="id-" + number,
        illustration_id="art-" + number,
        layout="normal",
        type_line="Creature",
        frame="2015",
        artist="Artist",
        image_uris=dict(art_crop="https://cards.scryfall.io/example.jpg"),
    )


def block(lines, dy=0, height=14):
    image = Image.new("RGB", (744, 1040), "white")
    pen = ImageDraw.Draw(image)
    for n, width in enumerate(lines):
        y = 702 + n * 34 + dy
        pen.rectangle((72, y - height, 72 + width, y), fill="black")
    return image


class TestProofer(unittest.TestCase):
    def test_deliberate_mismatch(self):
        src = block([230, 360, 479])
        c = face_data()
        self.assertTrue(audit(src, src, c).clear)
        self.assertIn("size", audit(src, block([200, 312, 417], height=11), c).flags)
        self.assertIn("shift", audit(src, block([230, 360, 479], dy=16), c).flags)
        report = audit(src, block([230, 360]), c)
        self.assertIn("wrap", report.flags)
        self.assertIn("edge", report.flags)
        self.assertTrue(report.areas)
        self.assertIn("edge", audit(src, block([]), c).flags)
        self.assertIn("manual", audit(block([]), src, c).flags)

    def test_zoom_stays_inside_card(self):
        self.assertEqual(visible_box((0, 0), 1), (0, 0, 1, 1))
        self.assertEqual(visible_box((1, -1), 10), (0.875, 0, 1, 0.125))

    def test_short_capital_stems_do_not_add_a_second_line(self):
        source = Image.new("RGB", (744, 1040), "white")
        pen = ImageDraw.Draw(source)
        pen.rectangle((70, 666, 117, 671), fill="black")
        pen.rectangle((70, 675, 173, 692), fill="black")
        self.assertEqual(len(audit(source, source, face_data()).proof.rows), 2)
        pen.rectangle((70, 666, 73, 692), fill="black")
        self.assertEqual(len(audit(source, source, face_data()).proof.rows), 1)

    def test_token_scan_ignores_art_and_low_type_line(self):
        source = block([347, 221], dy=116)
        changed = source.copy()
        ImageDraw.Draw(changed).rectangle((63, 690, 680, 745), fill="black")
        card = dict(face_data(), layout="token", oracle_text="Sample")
        report = audit(source, changed, card)
        self.assertTrue(report.clear)
        self.assertEqual(len(report.proof.rows), 2)
        self.assertIn("empty", audit(source, changed, dict(card, oracle_text="")).flags)

    def test_trimmed_preview_removes_bleed(self):
        image = Image.new("RGB", (816, 1110))
        ImageDraw.Draw(image).rectangle((36, 36, 779, 1073), fill="white")
        result = trimmed(image)
        self.assertEqual(result.size, (744, 1040))
        self.assertEqual(result.getpixel((1, 1)), (255, 255, 255))

    @patch("proxycraft.printing.SETTINGS", dict(mtgjson="."))
    @patch("proxycraft.printing.Path.stat")
    @patch("proxycraft.printing._set_texts")
    def test_short_self_reference_must_have_exact_printing(self, index, stat):
        name = "Aria, Seeker"
        c = dict(face_data(name=name), type_line="Legendary Creature")
        key = (c["id"], name, c["collector_number"])
        rules = "Aria gets +1/+1 for each card."
        printed = "Aria, Seeker gets +1/+1 for each card."
        index.return_value = {key: printed}
        self.assertEqual(printed_candidate(c, rules), printed)
        self.assertEqual(printed_candidate(dict(c, _custom_text=True), rules), rules)
        index.return_value = {key: printed.replace("+1", "+2")}
        self.assertEqual(printed_candidate(c, rules), rules)

    @patch("proxycraft.printing.SETTINGS", dict(mtgjson="."))
    @patch("proxycraft.printing.Path.stat")
    @patch("proxycraft.printing._set_texts")
    def test_capitalized_self_reference_respects_complete_edition_wording(
        self, index, stat
    ):
        card = face_data(name="Cloud Navigator")
        key = (card["id"], card["name"], card["collector_number"])
        oracle = (
            "When this creature enters, draw a card.\n{T}: This creature gains flying."
        )
        original = oracle.replace("this creature", "Cloud Navigator").replace(
            "This creature", "Cloud Navigator"
        )
        index.return_value = {key: original}
        self.assertEqual(printed_candidate(card, oracle), original)
        self.assertEqual(
            printed_candidate(card, oracle + " Extra."), oracle + " Extra."
        )
        self.assertEqual(printed_candidate(dict(card, lang="de"), oracle), oracle)
        self.assertEqual(
            printed_candidate(dict(card, _custom_text=True), oracle), oracle
        )
        self.assertEqual(
            printed_candidate(dict(card, collector_number="2"), oracle), oracle
        )


class Library(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        card = dict(
            face_data(),
            layout="modal_dfc",
            card_faces=[face_data(), face_data("2", "B")],
        )
        self.entry = Entry(self.root / "image.png", card)
        self.choice = Choice(Image.new("RGB", (240, 200), "red"), "test")

    def test_pins_are_print_and_face_specific(self):
        chosen = choose(
            self.entry,
            1,
            self.choice,
            self.root,
            remember=True,
            crop=[0, 0.05, 0.80, 0.85],
        )
        self.assertFalse(chosen.locked)
        self.assertTrue(chosen.second_locked)
        self.assertIsNone(preferred(chosen, 0, self.root))
        self.assertIsNone(chosen.art)
        self.assertEqual(apply_saved([self.entry], self.root), [chosen])
        new = replace(
            self.entry,
            card=dict(self.entry.card, card_faces=[face_data(), face_data("3", "B")]),
        )
        self.assertEqual(apply_saved([new], self.root), [new])
        self.assertNotIn("_crop", face(self.entry.card, 1))
        self.assertTrue(face(chosen.card, 1)["_crop"])
        reset = choose(chosen, 1, None, self.root, clear=True)
        self.assertFalse(reset.second_locked)
        self.assertIsNone(preferred(chosen, 1, self.root))
        self.assertEqual(apply_saved([self.entry], self.root), [self.entry])
        self.assertTrue(chosen.second_art.is_file())

    def test_reject_modified_files_and_preserve_local_edits(self):
        chosen = choose(self.entry, 0, self.choice, self.root, remember=True)
        override = replace(self.entry, art=Path("custom.jpg"))
        self.assertEqual(apply_saved([override], self.root), [override])
        chosen.art.write_bytes(b"corrupt")
        self.assertIsNone(preferred(chosen, 0, self.root))

    def test_cropped_image_is_constrained(self):
        for size in [(220, 356), (803, 307), (1024, 1024)]:
            x, y, r, b = viewport(size, (1, -0.8), zoom=2, ratio=1.5)
            self.assertAlmostEqual((r - x) * size[0] / ((b - y) * size[1]), 1.5)
            self.assertTrue(0 <= x < r <= 1 and 0 <= y < b <= 1)

    @patch("proxycraft.library.remote")
    @patch("proxycraft.library._reference", return_value=(None, 1.37))
    @patch("proxycraft.library._active")
    def test_high_resolution_and_locked_artwork_are_not_searched(
        self, active, source, search
    ):
        active.return_value = Choice(Image.new("RGB", (2000, 1500)), "local")
        self.assertEqual(low_quality(self.entry, 0, Options())[0], "good")
        self.assertEqual(
            low_quality(replace(self.entry, second_locked=True), 1, Options())[0],
            "skip",
        )
        self.assertEqual(
            low_quality(replace(self.entry, art=Path("own.jpg")), 0, Options())[0],
            "skip",
        )
        search.assert_not_called()
        self.assertEqual(active.call_count, 1)

    @patch("proxycraft.library.remote")
    @patch("proxycraft.library._reference", return_value=(None, 1.37))
    @patch("proxycraft.library._scan", return_value=(None, b"scan"))
    @patch("proxycraft.library._active")
    def test_improvement_is_only_a_proposal(self, active, scan, ref, search):
        def result(*args, **kwargs):
            offer = kwargs["offer"]
            offer(Image.new("RGB", (801, 600)), "full", "", 1)
            offer(Image.new("RGB", (1800, 1270)), "partial", "", 0.8)
            return None, ""

        search.side_effect = result
        active.return_value = self.choice
        status, current, proposal = low_quality(self.entry, 0, Options())
        self.assertEqual(status, "offer")
        self.assertEqual(proposal.source, "full")
        self.assertGreater(proposal.ppi, current.ppi)
        self.assertIsNone(self.entry.art)

    @patch("proxycraft.quality.candidates")
    @patch("proxycraft.quality.download")
    def test_lookup_without_extra_requests(self, download, index):
        cancelled = threading.Event()
        cancelled.set()
        image = self.choice.image
        remote(face_data(), image, b"x", cached_only=True)
        index.assert_not_called()
        remote(face_data(), image, b"x", refresh=True, cancel=cancelled)
        download.assert_not_called()


class PrinterCheck(unittest.TestCase):
    def test_targets_have_two_pages_and_correct_scale(self):
        self.addCleanup(set_language, current())
        set_language("en")
        tuning = Calibration(101, 99, 1, -1)
        pdf = PdfReader(BytesIO(target(tuning)))
        self.assertEqual(len(pdf.pages), 2)
        for i, page in enumerate(pdf.pages):
            self.assertAlmostEqual(
                float(page.mediabox.width) * 25.4 / 72, 210, places=3
            )
            self.assertAlmostEqual(
                float(page.mediabox.height) * 25.4 / 72, 297, places=3
            )
            self.assertIn("63 × 88 mm", page.extract_text())
            matrix = next(
                floatlist
                for floatlist, op in page.get_contents().operations
                if op == b"cm" and abs(floatlist[0] - 1.01) < 0.00001
            )
            _, _, x, y = tuning.matrix(bool(i))
            self.assertAlmostEqual(float(matrix[4]) * 25.4 / 72, x, places=4)
            self.assertAlmostEqual(float(matrix[5]) * 25.4 / 72, y, places=4)
        self.assertIn("BACK", pdf.pages[1].extract_text())

    def test_adjusted_gauges_and_color_patches(self):
        old = Calibration(101, 99)
        self.assertEqual(old.measured(101, 99), Calibration())
        with self.assertRaises(ValueError):
            old.measured(65, 100)
        self.assertNotEqual(patches(old, False, None), patches(old, True, None))
        mono = patches(Calibration(saturation=0), False, None)
        self.assertTrue(all(r == g == b for r, g, b in mono))
