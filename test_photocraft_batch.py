"""Offline regression tests. No network, PhotoCraft, user files or printer needed."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader, PdfWriter

from photocraft_batch import Entry, Options, plan, run, scan
from photocraft_engine import dimensions
from photocraft_fullart import candidate, wrap
from photocraft_sheets import A4, MM, SheetWriter, cuts, geometry, pixel_block, slot


class FolderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.card = self.root / "2.png"
        Image.new("RGB", (126, 176), "blue").save(self.card)

    def test_scan(self):
        (self.root / "2.pcraft").touch()
        (self.root / "10.PnG").touch()
        (self.root / "1.jpg").touch()
        (self.root / "ignore.doc").touch()
        sub = self.root / "sub"
        sub.mkdir()
        (sub / "3.webp").touch()
        old = self.root / "Proxyshop-20261228-122300"
        old.mkdir()
        (old / "Bogen-001.pdf").touch()
        self.assertEqual([p.name for p in scan(self.root)], ["1.jpg", "2.png", "10.PnG"])
        self.assertEqual(len(scan(self.root, True)), 4)

    def test_zero_gap_and_unique_marks(self):
        self.assertEqual(slot(8), (136.5, 192.5))
        self.assertEqual(cuts(9, 0), ([10.5, 73.5, 136.5, 199.5], [16.5, 104.5, 192.5, 280.5]))
        self.assertEqual(slot(0, 2), (8.5, 14.5))
        self.assertEqual(len(cuts(9, 2.1)[0]), 6)
        for i in range(41):
            gap = i / 10
            a, b = slot(0, gap)
            x, y = slot(8, gap)
            self.assertAlmostEqual(210 - x - 63, a)
            self.assertAlmostEqual(297 - y - 88, b)
        with self.assertRaises(ValueError):
            SheetWriter(self.root, gap=5)

    def test_trim_bleed(self):
        self.assertEqual(dimensions(2400, False), (5953, 8315))
        self.assertEqual(dimensions(2400, True), (6528, 8880))
        for dpi in range(300, 2401, 50):
            for bleed in (True, False):
                w, h, _ = geometry(*dimensions(dpi, bleed))
                self.assertGreaterEqual(w, 62.999)
                self.assertGreaterEqual(h, 87.999)
                self.assertEqual(w > 64, bleed)

    def test_pages_and_failure(self):
        bad = self.root / "broken.jpg"
        bad.write_bytes(b"bad")
        before = self.card.read_bytes()
        job = run([self.card, bad] + [self.card] * 9, self.root, Options(gap=0, vinyl=False))
        self.assertEqual(job.count, 10)
        self.assertIn("Prüfen", job.records[1])
        self.assertIn("Bogen 2 · Platz 1", job.records[-1]["Platz"])
        self.assertEqual(self.card.read_bytes(), before)
        pages = PdfReader(str(job.pdfs[0])).pages
        self.assertEqual(len(pages), 2)
        for p, count in zip(pages, (9, 1)):
            self.assertAlmostEqual(float(p.mediabox.height), A4[1], places=4)
            self.assertEqual(len(p["/Resources"]["/XObject"]), count)
        self.assertEqual(pages[0].images[0].image.getpixel((0, 0)), (0, 0, 255))
        self.assertIn(b"10.50 16.50 63.00 88.00 re W n", pages[0].get_contents().get_data())
        self.assertFalse(any(job.folder.rglob("*.flate")))
        self.assertFalse(any(job.folder.rglob("*.part")))

    def test_cancel_and_split(self):
        event = Event()

        def notify(i, msg):
            if msg.startswith("Bogen 1"):
                event.set()

        first = run([self.card] * 10, self.root, notify=notify, cancel=event)
        self.assertTrue(first.stopped)
        self.assertFalse(first.pdfs)
        second = run([self.card] * 10, self.root, Options(split=True, gap=2))
        self.assertNotEqual(first.folder, second.folder)
        self.assertEqual(len(second.pdfs), 2)
        self.assertTrue(all(len(PdfReader(str(p)).pages) == 1 for p in second.pdfs))

    def test_single_pdf_only(self):
        p = self.root / "card.pdf"
        writer = PdfWriter()
        writer.add_blank_page(63 * MM, 88 * MM)
        writer.write(str(p))
        job = run([p, self.card], self.root)
        self.assertEqual(job.count, 2)
        self.assertEqual(run(job.pdfs, self.root).count, 0)

    @patch("photocraft_batch.printing")
    def test_edition_from_export(self, lookup):
        p = self.root / "abc 17 en My Card - 2400ppi (2).png"
        self.card.rename(p)
        lookup.return_value = {"name": "My Card"}
        self.assertIsNone(plan(p, Options()).card)
        selected = plan(p, Options(mode="render"))
        lookup.assert_called_once_with("abc", "17", "en")
        self.assertIsNone(selected.art)

    @patch("photocraft_batch.resolve")
    def test_ambiguous(self, resolve):
        resolve.return_value = ([{}, {}], 0, "Gleiches Artwork in 2 Drucken · Auswahl prüfen")
        with self.assertRaises(ValueError):
            plan(self.card, Options(mode="render"))

    @patch("photocraft_batch.render")
    def test_one_choice_per_copy(self, render):
        render.return_value = [self.card]
        selected = Entry(self.card, {"name": "Alternate", "set": "abc", "collector_number": "27"})
        result = run([self.card, selected, self.card], self.root)
        self.assertEqual(result.count, 3)
        self.assertEqual(render.call_count, 1)
        self.assertIn("Alternate", result.records[1]["Ausgabe"])
        self.assertNotIn("Ausgabe", result.records[2])

    @patch("photocraft_batch.resolve", side_effect=ValueError("Unknown illustration"))
    def test_keep_only_card_shaped_inputs(self, resolve):
        opt = Options(mode="render", keep_unmatched=True)
        result = run([self.card], self.root, opt)
        self.assertEqual(result.count, 1)
        self.assertEqual(result.records[0]["Verfahren"], "Original beibehalten")
        landscape = self.root / "art.png"
        Image.new("RGB", (200, 100), "blue").save(landscape)
        self.assertEqual(run([landscape], self.root, opt).count, 0)

    @patch("photocraft_batch.printing")
    def test_restore_selections(self, printing):
        from photocraft_batch import restore_choices

        printing.return_value = {
            "name": "Test",
            "set": "abc",
            "collector_number": "17",
            "lang": "en",
        }
        extra = self.root / "4.png"
        extra.write_bytes(self.card.read_bytes())
        log = self.root / "Protokoll.txt"
        log.write_text(
            f"Datei = {self.card}   |   Ausgabe = abc 17 en Test   |   Platz = Bogen 1\nDatei = {extra}   |   Prüfen = unbekannt\nDatei = other.png   |   Prüfen = test",
            "utf8",
        )
        with patch("photocraft_catalog.HOME", self.root):
            entries, failed = restore_choices(log, [extra, self.card], Event())
        self.assertFalse(failed)
        self.assertEqual(len(entries), 2)
        self.assertIsNone(entries[0].card)
        self.assertEqual(entries[1].card["collector_number"], "17")

    def test_vinyl_alpha(self):
        im = Image.new("RGBA", (1, 1), (40, 160, 240, 255))
        self.assertLess(pixel_block(im, True)[0, 0, 2], 240)
        im.putpixel((0, 0), (255, 255, 255, 0))
        self.assertFalse(pixel_block(im, False).any())

    def test_full_art_fit(self):
        self.assertTrue(
            candidate(dict(layout="normal", border_color="borderless", frame_effects=["inverted"]))
        )
        self.assertFalse(candidate(dict(full_art=True, textless=True)))
        self.assertIsNone(wrap([("A", False)], [(700, 600)]))
        result = wrap([("First line", False), ("Second", True)], [(704, 133), (740, 96)])
        self.assertIsNotNone(result)
        self.assertEqual([r.italic for r in result[1]], [-1, 0])


if __name__ == "__main__":
    unittest.main()
