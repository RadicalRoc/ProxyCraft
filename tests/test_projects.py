from dataclasses import replace
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from proxycraft.batch import Entry, Options, run, paired_face
from proxycraft.catalog import face, template_spec
from proxycraft.layout import custom_back, placements, move
from proxycraft.ledger import compare, mark, stamp, merge_refresh, History
from proxycraft.media import Calibration, profiles, save_profile
from proxycraft.project import Project, save, load, canonical_link, recent, remember
from proxycraft.render_cache import usage, trim, render_key
from proxycraft.proof import cached_face
from proxycraft.sheets import inner_ticks, outer_ticks, white_marks
from proxycraft.style import edit_face, apply_style, unify_basics


def card(number="1", name="Island"):
    return {
        "name": name,
        "set": "abc",
        "collector_number": number,
        "lang": "en",
        "image_uris": {"art_crop": "https://cards.scryfall.io/file.jpg"},
        "layout": "normal",
        "type_line": "Basic Land — Island",
        "id": "id-" + number,
        "illustration_id": "i-" + number,
    }


class Projects(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "example.proxycraft"
        self.art = self.root / "illustration.png"
        Image.new("RGB", (252, 352), "#ffe000").save(self.art)
        self.a = Entry(self.root / "one.json", card())
        self.b = Entry(self.root / "two.json", card("2"))
        self.opts = Options()
        self.current = [stamp(e, self.opts) for e in [self.a, self.a, self.b]]

    def test_reprint_four_additions_and_two_changed_artworks(self):
        rows = [replace(self.a, card=card(str(i + 1), f"Card {i}")) for i in range(100)]
        current = rows[4:]
        for i in range(2):
            current[i] = replace(
                current[i], card=card(str(201 + i), current[i].card["name"])
            )
        current.extend(
            replace(self.a, card=card(str(i + 301), f"New {i}")) for i in range(4)
        )
        merged, delta = merge_refresh(rows, current, self.opts)
        self.assertEqual(
            (len(delta.same), len(delta.new), len(delta.changed), len(delta.removed)),
            (94, 4, 2, 4),
        )
        self.assertEqual(delta.due, [0, 1, 96, 97, 98, 99])
        printed = [stamp(r, self.opts) for r in rows]
        updated = [stamp(r, self.opts) for r in merged]
        self.assertFalse(compare(mark(printed, updated, delta.due), updated).due)

    def test_exact_matching_before_edited_copies(self):
        a, _, b = self.current
        c = stamp(replace(self.a, card=card("3")), self.opts)
        d = stamp(replace(self.b, card=card("4", "New")), self.opts)
        before = [a, a, b]
        after = [c, b, a, d]
        delta = compare(before, after)
        self.assertEqual(delta.changed, ((0, 1),))
        self.assertEqual(delta.new, (3,))
        self.assertEqual(delta.same, (1, 2))
        self.assertEqual(delta.due, [0, 3])
        self.assertEqual(delta.removed, ())
        confirmed = mark(before, after, [0])
        self.assertEqual(compare(confirmed, after).due, [3])
        self.assertEqual(mark(confirmed, after, [0]), confirmed)
        self.assertEqual(len(mark(confirmed, after, [0], False)), 2)

    def test_partial_job_does_not_count_exports_as_prints(self):
        records = mark([], self.current, [0, 2])
        project = Project(
            (self.a, self.a, self.b), self.opts, exported=records, pending=(1,)
        )
        save(self.file, project)
        reopened = load(self.file, self.root)
        self.assertEqual(reopened.printed, ())
        self.assertEqual(reopened.pending, (1,))
        self.assertEqual(compare(reopened.exported, self.current).due, [1])

    def test_refresh_retains_custom_copies_and_locks(self):
        edit = edit_face(
            self.a, 0, updates={"oracle_text": "Test"}, adjustment={"size": 7}
        )
        old = [edit, replace(self.b, locked=True)]
        new = [self.a, replace(self.a, card=card("3"))]
        matched, delta = merge_refresh(old, new, self.opts)
        self.assertEqual(matched, old)
        self.assertFalse(delta.due)
        result, delta = merge_refresh(old, new, self.opts, keep_choices=False)
        self.assertEqual(result, new)
        self.assertEqual(delta.due, [0, 1])
        plain = [replace(new[-1], reason="Text · nach Name")]
        self.assertEqual(merge_refresh([edit], plain, self.opts)[0], [edit])

    def test_artwork_and_settings_survive_without_original_files(self):
        edit = edit_face(
            self.a, 0, updates={"oracle_text": "First"}, crop=[0, 0.1, 0.7, 0.9]
        )
        row = replace(edit, art=self.art, slot=8, locked=True)
        options = replace(
            self.opts, back=self.art, modern=True, calibration=Calibration(back_x=0.5)
        )
        s = stamp(row, options)
        project = Project(
            (row, row),
            options,
            (s,),
            (s,),
            "moxfield.com/decks/XYZ?ref=tracker",
            "Vinyl",
        )
        save(self.file, project)
        self.assertEqual(len(ZipFile(self.file).namelist()), 2)
        self.assertNotIn(
            str(self.root).encode(), ZipFile(self.file).read("project.json")
        )
        self.art.unlink()
        loaded = load(self.file, self.root)
        self.assertEqual(loaded.link, "https://moxfield.com/decks/XYZ")
        self.assertTrue(loaded.rows[0].art.exists())
        self.assertEqual(loaded.options.back, loaded.rows[1].art)
        self.assertEqual(loaded.rows[0].card, row.card)
        self.assertEqual(loaded.rows[0].slot, 8)
        self.assertTrue(loaded.rows[0].locked)
        self.assertEqual(loaded.options.calibration.back_x, 0.5)
        self.assertEqual(stamp(loaded.rows[0], loaded.options), s)
        self.assertEqual(loaded.subset([0])[0].slot, 8)
        self.assertIsNone(loaded.subset([0], compact=True)[0].slot)

    def test_reopening_finished_card_keeps_label_and_print_history(self):
        source = Entry(self.art, direct=True)
        opts = Options(mode="ready", online=False)
        printed = stamp(source, opts)
        save(self.file, Project((source,), opts, printed=(printed,)))
        self.art.unlink()
        for _ in range(2):
            project = load(self.file, self.root)
            row = project.rows[0]
            self.assertNotEqual(row.path.name, self.art.name)
            self.assertEqual(row.filename, self.art.name)
            self.assertEqual(stamp(row, project.options), printed)
            self.assertFalse(
                compare(project.printed, [stamp(row, project.options)]).due
            )
            save(self.file, project)

    def test_archive_members_never_control_output_paths(self):
        save(self.file, Project((self.a,), self.opts))
        with ZipFile(self.file, "a") as z:
            z.writestr("../bad.txt", "bad")
        with self.assertRaises(ValueError):
            load(self.file, self.root)
        self.assertFalse((self.root / "bad.txt").exists())
        with self.assertRaises(ValueError):
            canonical_link("https://moxfield.com.other.com/decks/test")

    def test_failed_save_preserves_the_previous_file(self):
        save(self.file, Project((self.a,), self.opts))
        before = self.file.read_bytes()
        with self.assertRaises(ValueError):
            save(
                self.file,
                Project((replace(self.a, art=self.root / "missing.png"),), self.opts),
            )
        self.assertEqual(before, self.file.read_bytes())
        remember(self.file, target=self.root, root=self.root)
        remember(self.file, target=self.root, root=self.root)
        self.assertEqual(len(recent(self.root)), 1)

    def test_history_is_bounded_and_new_edit_invalidates_redo(self):
        h = History(limit=2)
        for i in range(5):
            h.push(i)
        self.assertEqual(h.step(5), 4)
        self.assertEqual(h.step(4), 3)
        self.assertIsNone(h.step(3))
        self.assertEqual(h.step(3, True), 4)
        h.push(4)
        self.assertIsNone(h.step(6, True))

    def test_custom_layout_preserves_empty_cells(self):
        entries = move([self.a, self.b], self.opts, 0, 8)
        self.assertEqual(placements(entries, self.opts), [(False, 8), (False, 1)])
        entries = move(entries, self.opts, 1, 8)
        self.assertEqual(placements(entries, self.opts), [(False, 1), (False, 8)])
        self.assertFalse(list(inner_ticks({1, 8}, 0)))
        self.assertFalse(white_marks({1, 8}, 0))
        self.assertEqual(len(list(outer_ticks({8}, 0))), 8)
        self.assertEqual(len(list(inner_ticks({4, 5}, 0))), 2)
        self.assertEqual(
            placements([replace(self.a, slot=19)], self.opts), [(False, 1)]
        )

    def test_custom_back_does_not_supersede_a_playable_face(self):
        c = dict(card(), layout="modal_dfc", card_faces=[card(), card("2")])
        both = replace(
            self.a, card=c, back=self.art, second_art=self.art, second_locked=True
        )
        self.assertIsNone(custom_back(both, self.opts))
        self.assertTrue(paired_face(both, 1).locked)
        self.assertEqual(paired_face(both, 1).art, self.art)
        self.assertEqual(paired_face(paired_face(both, 1), 0), both)
        result = edit_face(both, 1, adjustment={"x": 0.2})
        self.assertNotIn("_type_adjust", face(c, 1))
        self.assertNotIn("_type_adjust", face(result.card))
        self.assertEqual(face(result.card, 1)["_type_adjust"]["x"], 0.2)

    def test_real_sparse_duplex_and_compact_pdf(self):
        rows = [Entry(self.art, slot=8), Entry(self.art, slot=1)]
        opt = Options(
            mode="ready",
            preset="print",
            back=self.art,
            calibration=Calibration(back_x=0.5),
        )
        job = run(rows, self.root, opt)
        self.assertEqual(job.count, 2)
        self.assertIn("Platz 9 ↔ 7", job.records[0]["Platz"])
        self.assertIn("Platz 2 ↔ 2", job.records[1]["Platz"])
        doc = PdfReader(job.pdfs[0])
        self.assertEqual(len(doc.pages), 2)
        for page in doc.pages:
            images = page["/Resources"]["/XObject"]
            self.assertEqual(set(images), {"/Card8", "/Card1"})
            self.assertEqual(images["/Card1"]["/Filter"], "/DCTDecode")
        self.assertIn(b"0.52 G", doc.pages[0].get_contents().get_data())
        self.assertNotIn(b"0.52 G", doc.pages[1].get_contents().get_data())

    def test_styles_preserve_editions_and_safety(self):
        a = replace(self.a, card=dict(card(), frame="1997", flavor_text="Quote"))
        self.assertEqual(template_spec(a.card), "normal-classic")
        b = apply_style(a, replace(self.opts, modern=True, hide_flavor=True))
        self.assertEqual(template_spec(b.card), "normal")
        self.assertFalse(b.card["flavor_text"])
        self.assertEqual(a.card["flavor_text"], "Quote")
        self.assertEqual(unify_basics([self.a, self.b], [1]), [self.b, self.b])
        self.assertEqual(
            unify_basics([self.a, replace(self.b, locked=True)])[1].card, self.b.card
        )
        with self.assertRaises(ValueError):
            edit_face(self.a, 0, crop=[0, 0.8, 1, 0.2])
        with self.assertRaises(ValueError):
            edit_face(self.a, 0, adjustment={"size": 200})

    def test_calibration(self):
        c = Calibration(back_x=1, back_y=1)
        self.assertEqual(c.matrix(), (1, 1, 0, 0))
        self.assertEqual(c.matrix(True), (1, 1, 1, -1))
        self.assertEqual(c.measured(99, 101).scale_x, 101.01)
        with self.assertRaises(ValueError):
            Calibration(contrast=float("nan"))
        save_profile("One", c, True, root=self.root)
        self.assertTrue(profiles(self.root)["One"]["vinyl"])
        self.assertEqual(profiles(self.root)["One"]["values"]["back_x"], 1)
        self.assertEqual(len(profiles(self.root)), 4)

    def test_same_fonts_in_another_folder_preserve_cache_identity(self):
        other = self.root / "test.ttf"
        other.write_bytes(self.art.read_bytes())
        with patch("proxycraft.render_cache.font_path", return_value=self.art):
            first = render_key(self.a.card, 0, None, self.opts)
        with patch("proxycraft.render_cache.font_path", return_value=other):
            self.assertEqual(first, render_key(self.a.card, 0, None, self.opts))
            other.write_bytes(b"replacement font")
            self.assertNotEqual(first, render_key(self.a.card, 0, None, self.opts))

    @patch("proxycraft.batch.render")
    def test_stop_resume_keeps_live_text_and_invalidates_changed_input(self, render):
        def fake(c, template, art, output, **kw):
            Image.new("RGB", (252, 352), "white").save(output)
            base, overlay = kw["print_parts"]
            Image.new("RGB", (252, 352), "green").save(base)
            doc = Canvas(str(overlay), pagesize=(252, 352))
            doc.drawString(10, 30, c["name"])
            doc.save()
            kw["progress"]("Hybrid-PDF · 1 Textebenen")
            return [output]

        render.side_effect = fake
        o = replace(self.opts, cache=True)
        event = threading.Event()

        def notify(i, msg):
            if msg.startswith("Text · Bogen"):
                event.set()

        cache = self.root / "cache"
        with patch("proxycraft.render_cache.CACHE", cache):
            first = run([self.a, self.b], self.root, o, notify, event)
            self.assertTrue(first.stopped)
            job = run([self.a, self.b], self.root, o)
            self.assertTrue(job.records[0]["Cache"])
            cached = cached_face(self.a, 0, o)
            self.assertTrue(cached and cached.is_file())
            self.assertIsNone(cached_face(self.a, 0, replace(o, cache=False)))
            self.assertIsNone(cached_face(self.a, 0, replace(o, dpi=600)))
            cached.write_bytes(b"tampered")
            self.assertIsNone(cached_face(self.a, 0, o))
            self.assertIn("Island", PdfReader(job.pdfs[0]).pages[0].extract_text())
            self.assertEqual(render.call_count, 2)
            run([self.b], self.root, replace(o, bleed=True))
            self.assertEqual(render.call_count, 3)
            self.assertEqual(usage()[0], 3)
            trim(0)
            self.assertEqual(usage(), (0, 0))
            self.assertTrue(job.pdfs[0].exists())
