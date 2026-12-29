"""Offline regression tests. No network, PhotoCraft, user files or printer needed."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader, PdfWriter

from proxycraft.batch import Entry, Options, plan, run, scan
from proxycraft.engine import dimensions
from proxycraft.fullart import candidate, wrap
from proxycraft.sheets import (
    inner_ticks,
    outer_ticks,
    marks,
    white_marks,
    A4,
    MM,
    SheetWriter,
    cuts,
    geometry,
    pixel_block,
    slot,
)


class TrimTests(unittest.TestCase):
    def test_partial_sheets_get_marks_immediately_outside_the_occupied_rows(self):
        for gap in (0, 0.1, 2, 4):
            for count in range(1, 10):
                with self.subTest(count=count, gap=gap):
                    ticks = list(outer_ticks(count, gap))
                    xs, ys = cuts(count, gap)
                    self.assertEqual(len(ticks), 2 * (len(xs) + len(ys)))
                    self.assertEqual(len(marks(count, gap)), 2 + len(ticks))
                    for x, y, x1, y1 in ticks:
                        if x == x1:
                            self.assertIn(x, xs)
                            self.assertAlmostEqual(y1 - y, 1.3)
                            self.assertAlmostEqual(min(abs(y1 - ys[0]), abs(y - ys[-1])), 1.6)
                        else:
                            self.assertEqual(y, y1)
                            self.assertIn(y, ys)
                            self.assertAlmostEqual(x1 - x, 1.3)
                            self.assertAlmostEqual(min(abs(x1 - xs[0]), abs(x - xs[-1])), 1.6)

    def test_one_and_three_do_not_mark_empty_rows(self):
        self.assertEqual(list(outer_ticks(0, 0)), [])
        self.assertEqual(len(list(outer_ticks(1, 0))), 8)
        self.assertEqual(len(list(outer_ticks(3, 0))), 12)
        for n in (1, 3):
            self.assertLess(max(y1 for _, _, _, y1 in outer_ticks(n, 0)), 108)
        self.assertLess(max(x1 for _, _, x1, _ in outer_ticks(1, 0)), 77)
        self.assertEqual(white_marks(1, 0), b"")
        self.assertTrue(white_marks(3, 0))


class FolderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.card = self.root / "2.png"
        Image.new("RGB", (126, 176), "blue").save(self.card)

    @patch("proxycraft.batch.render")
    def test_default_rebuilds_every_copy_even_with_old_raster_override(self, render):
        self.assertEqual((Options().mode, Options().dpi), ("force", 2400))
        render.return_value = [self.card]
        selected = Entry(self.card, dict(name="Card", _raster=True), direct=True)
        job = run([selected, selected], self.root)
        self.assertEqual((job.count, render.call_count), (2, 2))
        for call in render.call_args_list:
            self.assertEqual(call.kwargs["dpi"], 2400)
            self.assertFalse(call.args[0].get("_raster"))
        self.assertTrue(selected.card["_raster"])

    def test_token_rebuild_separates_art_and_removes_old_labels(self):
        from PIL import ImageDraw
        from proxycraft.special import rebuild
        from proxycraft.engine import styled_rules

        reference = Image.new("RGB", (744, 1040), "white")
        draw = ImageDraw.Draw(reference)
        draw.rectangle((31, 122, 712, 838), fill="blue")
        for box in ((310, 65, 425, 93), (65, 865, 355, 889), (613, 941, 666, 966)):
            draw.rectangle(box, fill="black")
        reference.save(self.card)
        card = dict(
            layout="token",
            name="Robot",
            type_line="Token Creature — Robot",
            power="2",
            toughness="2",
        )
        (frame, lines, _), art, _ = rebuild(card, self.card, self.root, styled_rules)
        self.assertEqual([x.text for x in lines], ["Robot", card["type_line"], "2/2"])
        with Image.open(frame) as clean, Image.open(art) as crop:
            self.assertGreater(min(clean.getpixel((330, 72))), 190)
            self.assertEqual(clean.getpixel((330, 355)), (0, 0, 0))
            self.assertEqual(crop.getpixel((50, 50)), (0, 0, 255))

    @patch("proxycraft.engine.reference")
    def test_no_unmodified_raster_fallback(self, reference):
        from unittest.mock import Mock
        from proxycraft.engine import fallback

        rpc = Mock()
        reference.return_value = self.card
        card = dict(layout="unknown", name="Card", type_line="Artifact")
        with self.assertRaisesRegex(ValueError, "Neusatz"):
            fallback(rpc, card, None, self.root, 300, "off", lambda _: None)
        rpc.assert_not_called()
        fallback(rpc, dict(card, _raster=True), None, self.root, 300, "off", lambda _: None)
        self.assertEqual(rpc.call_args.kwargs["path"], str(self.card))

    @patch("proxycraft.batch.render")
    @patch("proxycraft.batch.resolve")
    def test_force_resolves_old_direct_and_unassigned_entries(self, resolve, render):
        card = dict(name="Card", set="abc", collector_number="1", lang="en")
        resolve.return_value = ([card], 0, "Artwork zugeordnet")
        render.return_value = [self.card]
        items = [
            Entry(self.card, card, direct=True),
            Entry(self.card, reason="Original beibehalten"),
            self.card,
        ]
        result = run(items, self.root, Options(mode="force", keep_unmatched=True))
        self.assertEqual((render.call_count, result.count, resolve.call_count), (3, 3, 2))
        self.assertTrue(
            all("Direkt" not in r and r["Ausgabe"] == "abc 1 en Card" for r in result.records)
        )

    @patch("proxycraft.batch.render")
    @patch("proxycraft.batch.resolve")
    def test_force_reviews_whole_job_before_rendering(self, resolve, render):
        from proxycraft.batch import EditionsRequired

        resolve.return_value = ([{}, {}], 0, "Gleiches Artwork in 2 Drucken")
        items = [
            Entry(self.card, dict(name="Known")),
            self.card,
            self.root / "card.pdf",
            self.root / "project.pcraft",
        ]
        with self.assertRaises(EditionsRequired) as raised:
            run(items, self.root, Options(mode="force", keep_unmatched=True))
        self.assertEqual(raised.exception.missing, [1, 2, 3])
        self.assertFalse(any(self.root.glob("ProxyCraft-*")))
        render.assert_not_called()

    @patch("proxycraft.batch.render")
    def test_force_no_incomplete_sheet_after_error(self, render):
        render.side_effect = [[self.card], RuntimeError("test error")]
        item = Entry(self.card, dict(name="Card"))
        job = run([item, item], self.root, Options(mode="force"))
        self.assertEqual(job.count, 1)
        self.assertEqual(job.records[-1]["Prüfen"], "test error")
        self.assertEqual(job.pdfs, [])
        self.assertTrue((job.folder / "Protokoll.txt").is_file())

    @patch("proxycraft.batch.resolve")
    @patch("proxycraft.catalog.fetch")
    def test_force_reprints_use_footer_and_reject_identical_images(self, fetch, resolve):
        from io import BytesIO

        cards = [
            dict(name="Card", illustration_id="art", image_uris=dict(normal=str(i)))
            for i in range(2)
        ]
        resolve.return_value = (cards, 0, "Gleiches Artwork in 2 Drucken")
        other = Image.open(self.card).convert("RGB")
        other.paste("white", (5, 163, 14, 169))
        buffer = BytesIO()
        other.save(buffer, "PNG")
        original = self.card.read_bytes()
        fetch.side_effect = [buffer.getvalue(), original, original, original]
        opt = Options(mode="force")
        self.assertIs(plan(self.card, opt).card, cards[1])
        self.assertIsNone(plan(self.card, opt).card)
        self.assertIsNone(plan(self.card, Options(mode="render", keep_unmatched=True)).card)

    @patch("proxycraft.batch.printing")
    def test_force_restore_explicit_only(self, printing):
        from proxycraft.batch import restore_choices

        second = self.root / "3.png"
        printing.return_value = dict(name="Test")
        log = self.root / "log.txt"
        log.write_text(
            f"Datei = {self.card}   |   Ausgabe = abc 123 en Test   |   Direkt = ja   |   Platz = Bogen 1\nDatei = {second}   |   Verfahren = Original beibehalten\n",
            "utf8",
        )
        with patch("proxycraft.catalog.HOME", self.root):
            entries, failed = restore_choices(
                log, [self.card, second], Event(), Options(mode="force")
            )
        self.assertFalse(failed)
        self.assertEqual(list(entries), [0])
        self.assertFalse(entries[0].direct)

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

    def test_internal_cuts_are_on_shared_edges_only(self):
        self.assertEqual(white_marks(1, 0), b"")
        self.assertEqual(
            list(inner_ticks(2, 0)), [(73.5, 16.5, 73.5, 17.65), (73.5, 103.35, 73.5, 104.5)]
        )
        self.assertEqual(len(list(inner_ticks(4, 0))), 6)
        ticks = list(inner_ticks(9, 0))
        self.assertEqual(len(ticks), 24)
        self.assertEqual(
            sum((x, y) == (73.5, 104.5) or (a, b) == (73.5, 104.5) for x, y, a, b in ticks), 4
        )
        for step in range(1, 41):
            gap = step / 10
            ticks = list(inner_ticks(9, gap))
            self.assertEqual(len(set(ticks)), 48)
            self.assertEqual({x for x, y, a, b in ticks if x == a}, set(cuts(9, gap)[0][1:-1]))
            self.assertEqual({y for x, y, a, b in ticks if y == b}, set(cuts(9, gap)[1][1:-1]))
            for x, y, a, b in ticks:
                self.assertAlmostEqual(abs(x - a) + abs(y - b), 1.15)

    def test_white_overlay_above_imported_pdf(self):
        p = self.root / "import.pdf"
        writer = PdfWriter()
        writer.add_blank_page(63 * MM, 88 * MM)
        writer.write(str(p))
        result = run([p, self.card], self.root, Options(mode="auto", gap=0.3))
        data = PdfReader(result.pdfs[0]).pages[0].get_contents().get_data()
        self.assertTrue(data.endswith(white_marks(2, 0.3)))
        self.assertIn(b"1 G 0.10 w", data)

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
        job = run(
            [self.card, bad] + [self.card] * 9, self.root, Options(mode="auto", gap=0, vinyl=False)
        )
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

        first = run([self.card] * 10, self.root, Options(mode="auto"), notify=notify, cancel=event)
        self.assertTrue(first.stopped)
        self.assertFalse(first.pdfs)
        second = run([self.card] * 10, self.root, Options(mode="auto", split=True, gap=2))
        self.assertNotEqual(first.folder, second.folder)
        self.assertEqual(len(second.pdfs), 2)
        self.assertTrue(all(len(PdfReader(str(p)).pages) == 1 for p in second.pdfs))

    def test_single_pdf_only(self):
        p = self.root / "card.pdf"
        writer = PdfWriter()
        writer.add_blank_page(63 * MM, 88 * MM)
        writer.write(str(p))
        job = run([p, self.card], self.root, Options(mode="auto"))
        self.assertEqual(job.count, 2)
        self.assertEqual(run(job.pdfs, self.root, Options(mode="auto")).count, 0)

    @patch("proxycraft.batch.printing")
    def test_edition_from_export(self, lookup):
        p = self.root / "abc 17 en My Card - 2400ppi (2).png"
        self.card.rename(p)
        lookup.return_value = {"name": "My Card"}
        self.assertIsNone(plan(p, Options(mode="auto", duplex=False)).card)
        selected = plan(p, Options(mode="render"))
        lookup.assert_called_once_with("abc", "17", "en")
        self.assertIsNone(selected.art)

    @patch("proxycraft.batch.resolve")
    def test_ambiguous(self, resolve):
        resolve.return_value = ([{}, {}], 0, "Gleiches Artwork in 2 Drucken · Auswahl prüfen")
        with self.assertRaises(ValueError):
            plan(self.card, Options(mode="render"))

    @patch("proxycraft.batch.render")
    def test_one_choice_per_copy(self, render):
        render.return_value = [self.card]
        selected = Entry(self.card, {"name": "Alternate", "set": "abc", "collector_number": "27"})
        result = run([self.card, selected, self.card], self.root, Options(mode="auto"))
        self.assertEqual(result.count, 3)
        self.assertEqual(render.call_count, 1)
        self.assertIn("Alternate", result.records[1]["Ausgabe"])
        self.assertNotIn("Ausgabe", result.records[2])

    @patch("proxycraft.batch.resolve", side_effect=ValueError("Unknown illustration"))
    def test_keep_only_card_shaped_inputs(self, resolve):
        opt = Options(mode="render", keep_unmatched=True)
        result = run([self.card], self.root, opt)
        self.assertEqual(result.count, 1)
        self.assertEqual(result.records[0]["Verfahren"], "Original beibehalten")
        landscape = self.root / "art.png"
        Image.new("RGB", (200, 100), "blue").save(landscape)
        self.assertEqual(run([landscape], self.root, opt).count, 0)

    @patch("proxycraft.batch.printing")
    def test_restore_selections(self, printing):
        from proxycraft.batch import restore_choices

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
        with patch("proxycraft.catalog.HOME", self.root):
            entries, failed = restore_choices(log, [extra, self.card], Event())
        self.assertFalse(failed)
        self.assertEqual(len(entries), 2)
        self.assertIsNone(entries[0].card)
        self.assertEqual(entries[1].card["collector_number"], "17")

    def modal_entry(self, side=0):
        return Entry(
            self.card,
            dict(
                layout="modal_dfc",
                set="abc",
                collector_number="2",
                lang="en",
                card_faces=[
                    dict(name=name, image_uris={"normal": "ref"}) for name in ("Front", "Back")
                ],
            ),
            side,
        )

    @patch("proxycraft.batch.render")
    def test_duplex_mixed_and_partial(self, render):
        render.return_value = [self.card]
        selected = self.modal_entry(1)
        result = run(
            [selected, self.card, selected, selected, selected], self.root, Options(mode="auto")
        )
        self.assertEqual(result.count, 5)
        self.assertEqual([x.name for x in result.pdfs], ["Druckboegen-A4.pdf", "MDFC-A4.pdf"])
        self.assertEqual([c.kwargs["side"] for c in render.call_args_list], [0, 1] * 4)
        self.assertEqual([c.kwargs["bleed"] for c in render.call_args_list], [False, True] * 4)
        pages = PdfReader(result.pdfs[1]).pages
        self.assertEqual(len(pages), 2)
        front, back = (page.get_contents().get_data() for page in pages)
        self.assertIn(b"0.075 w", front)
        self.assertNotIn(b"0.075 w", back)
        self.assertIn(b"1 G 0.10 w", front)
        self.assertNotIn(b"1 G 0.10 w", back)
        self.assertIn(b"138.50 10.50 67.00 92.00 re W n", back)
        self.assertIn(b"138.50 102.50 67.00 92.00 re W n", back)
        self.assertIn("Platz 4 ↔ 6", result.records[-1]["Platz"])

    @patch("proxycraft.batch.render")
    def test_duplex_multi_sheet_and_split(self, render):
        render.return_value = [self.card]
        for split in (False, True):
            result = run([self.modal_entry()] * 10, self.root, Options(split=split))
            docs = [PdfReader(p) for p in result.pdfs]
            self.assertEqual([len(d.pages) for d in docs], [2, 2] if split else [4])
            self.assertEqual(
                [len(p["/Resources"]["/XObject"]) for d in docs for p in d.pages], [9, 9, 1, 1]
            )

    @patch("proxycraft.batch.render")
    def test_duplex_missing_face_does_not_shift(self, render):
        render.side_effect = [[self.card], ValueError("broken back"), [self.card], [self.card]]
        result = run([self.modal_entry()] * 2, self.root, Options(mode="auto"))
        self.assertEqual(result.count, 1)
        self.assertIn("broken back", result.records[0]["Prüfen"])
        self.assertIn("Platz 1 ↔ 3", result.records[1]["Platz"])
        self.assertEqual(
            [len(p["/Resources"]["/XObject"]) for p in PdfReader(result.pdfs[0]).pages], [1, 1]
        )

    @patch("proxycraft.batch.render")
    def test_duplex_opt_out(self, render):
        render.return_value = [self.card]
        result = run([self.modal_entry(1)], self.root, Options(duplex=False))
        self.assertEqual(render.call_count, 1)
        self.assertEqual(render.call_args.kwargs["side"], 1)
        self.assertEqual(result.pdfs[0].name, "Druckboegen-A4.pdf")

    @patch("proxycraft.catalog.printing")
    def test_direct_mdfc(self, lookup):
        lookup.return_value = self.modal_entry().card
        p = self.card.with_name("Front [abc] {2}.png")
        self.card.rename(p)
        e = plan(p, Options(mode="auto"))
        self.assertTrue(e.direct)
        self.assertEqual(e.card["layout"], "modal_dfc")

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
