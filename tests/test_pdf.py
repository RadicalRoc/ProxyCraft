"""Hybrid card and sheet tests, without a running PhotoCraft instance."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader

from proxycraft.batch import scan
from proxycraft.engine import divider_offset, wants_divider
from proxycraft.pdf import capture, save_card, typeface
from proxycraft.sheets import MM, SheetWriter, card_pdf


class HybridTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.hidden = []
        self.style = dict(
            font_family="Plantin MT Pro",
            weight=400,
            italic=False,
            size_pt=8,
            horizontal_scale=1,
            vertical_scale=1,
            baseline_shift_pt=0,
            color={"c": [0, 0, 0]},
        )

    def rpc(self, method, **kw):
        if method == "doc.inspect":
            return dict(
                width=630,
                height=880,
                layers=[
                    dict(kind="Type", id=2, name="Hidden", visible=False, opacity=1),
                    dict(kind="Type", id=1, name="Name", visible=True, opacity=1),
                ],
            )
        if method == "doc.save":
            Image.new("RGB", (630, 880), "white").save(kw["path"])
            return
        command, params = kw["command"], kw["params"]
        if command == "type.info":
            return dict(
                text="Sol Ring",
                transform=[1, 0, 0, 1, 20, 50],
                orientation="Horizontal",
                pxPerPt=3,
                lines=[dict(start=0, end=8, x0=0, baseline=0)],
                runs=[dict(start=0, end=8, style=self.style)],
            )
        if command == "type.caret":
            return dict(
                segment=[
                    [
                        20
                        + typeface(self.style).stringWidth(
                            "Sol Ring"[: params["index"]], 24
                        ),
                        50,
                    ]
                ]
            )
        if command == "layer.setProps":
            self.assertFalse(params["visible"])
            self.hidden.extend(params["layers"])
            return
        self.fail(command)

    def test_pdf_font_assignments(self):
        for family, weight, italic, expected in [
            ("Beleren Proxy", 700, False, "BelerenProxy-Bold"),
            ("Beleren Small Caps", 700, False, "BelerenSmallCaps-Bold"),
            ("Gotham", 350, False, "Gotham-Medium"),
            ("Plantin MT Pro", 400, False, "PlantinMTPro-Regular"),
            ("Plantin MT Pro", 400, True, "PlantinMTPro-Italic"),
            ("Plantin MT Pro", 700, False, "PlantinMTPro-Bold"),
            ("Plantin MT Pro", 600, True, "PlantinMTPro-SemiboldIt"),
            ("Magic:the Gathering", 400, False, "Magic:theGathering"),
            ("Matrix", 700, False, "Matrix-Bold"),
        ]:
            with self.subTest(expected=expected):
                style = dict(
                    self.style, font_family=family, weight=weight, italic=italic
                )
                self.assertEqual(typeface(style).face.name.decode(), expected)

    def test_classic_credits_keep_template_faces_and_fit(self):
        from proxycraft.engine import classic_credits

        group = dict(
            id="legal",
            children=[
                dict(id=name, name=name, bounds=[0, 0, 2407, 280])
                for name in ("Artist", "Set", "Collector", "Collector Reference")
            ],
        )
        visible, values, sizes = {}, {}, {}

        def cmd(action, layer, **kw):
            if action == "layer.setProps":
                visible[layer] = kw["visible"]
            elif action == "type.edit":
                values[layer] = kw["text"]
                return dict(
                    bounds=[0, 0, 2000 if layer == "Artist" else 450, 60],
                    runs=[dict(style=dict(size_pt=6))],
                )
            else:
                self.assertEqual(action, "type.setStyle")
                self.assertEqual(set(kw), {"size"})
                sizes[layer] = kw["size"]

        classic_credits(
            cmd,
            group,
            dict(artist="Eric Deschamps", set="rvr", collector_number="319", power="0"),
        )
        self.assertEqual(
            visible, dict(legal=True, Artist=True, Set=False, Collector=True)
        )
        self.assertEqual(
            values, dict(Artist="Illus. Eric Deschamps", Collector="319 • RVR")
        )
        self.assertLess(sizes["Artist"], 6)
        classic_credits(cmd, group, dict(set="rvr", lang="de"))
        self.assertEqual(
            visible, dict(legal=True, Artist=False, Set=True, Collector=False)
        )
        self.assertEqual(values["Set"], "RVR • DE")

    def test_italic_runs_keep_symbols_upright(self):
        from proxycraft.engine import styled_rules

        _, runs = styled_rules("Landfall — Draw. (Pay {U}.)")
        self.assertEqual([r["fontStyle"] for r in runs if r["italic"]], ["Italic"] * 3)
        self.assertTrue(
            all(
                r["font"] == "Proxyglyph" and r["fontStyle"] == "Regular"
                for r in runs
                if not r["italic"]
            )
        )

    def test_divider_requires_both_sections(self):
        for frame, rules, flavor, expected in [
            ("2015", "Add mana.", "A story.", True),
            ("2015", "Add mana.", " ", False),
            ("2015", "", "A story.", False),
            ("1997", "Add mana.", "A story.", False),
        ]:
            self.assertEqual(wants_divider({"frame": frame}, rules, flavor), expected)

    def test_divider_follows_last_wrapped_rules_line(self):
        lines = [
            dict(start=i * 10, end=i * 10 + 9, baseline=y, descent=20, ascent=70)
            for i, y in enumerate([80, 180, 325, 425])
        ]
        info = dict(lines=lines, transform=[1, 0, 0, 2, 20, 400])
        bounds = [20, 900, 360, 16]
        self.assertEqual(divider_offset(info, 20, bounds), -70)
        self.assertIsNone(divider_offset(info, 40, bounds))

    def test_foreground_clips_only_live_title(self):
        import io

        polygon = [(45, 50), (74, 25), (97, 50)]

        def two_layers(method, **kwargs):
            result = self.rpc(method, **kwargs)
            if method == "doc.inspect":
                result["layers"][0].update(name="Type", visible=True)
            return result

        for mask in [None, polygon]:
            _, data = capture(
                two_layers, self.root, None, lambda _: None, name_mask=mask
            )
            page = PdfReader(io.BytesIO(data)).pages[0]
            self.assertEqual(page.extract_text().count("Sol Ring"), 2)
            commands = page.get_contents().operations
            ops = [op for args, op in commands]
            self.assertEqual(ops.count(b"W*"), int(mask is not None))
            if mask:
                start, end = ops.index(b"q"), ops.index(b"Q")
                self.assertLess(start, ops.index(b"W*"))
                self.assertLess(ops.index(b"W*"), ops.index(b"TJ"))
                self.assertEqual(ops[start:end].count(b"TJ"), 1)
                self.assertEqual(ops[end:].count(b"TJ"), 1)
                self.assertEqual(
                    [tuple(args) for args, op in commands if op in (b"m", b"l")],
                    polygon,
                )

    def test_selectable_and_embedded(self):
        bg, overlay = capture(self.rpc, self.root, None, lambda m: None)
        self.assertEqual(self.hidden, [1])
        pdf = self.root / "Sol Ring.pdf"
        save_card(pdf, bg, overlay)
        page = card_pdf(pdf)
        self.assertIn("Sol Ring", page.extract_text())
        self.assertAlmostEqual(float(page.trimbox.width) / MM, 63, places=4)
        self.assertAlmostEqual(float(page.trimbox.height) / MM, 88, places=4)
        fonts = page["/Resources"]["/Font"].values()
        self.assertNotIn("/Helvetica", [obj.get_object()["/BaseFont"] for obj in fonts])
        self.assertTrue(
            any(
                "/ToUnicode" in f.get_object()
                and "/FontFile2" in f.get_object()["/FontDescriptor"]
                for f in fonts
            )
        )

    def test_selectable_on_multiple_sheets(self):
        bg, overlay = capture(self.rpc, self.root, None, lambda m: None)
        text = self.root / "type.pdf"
        text.write_bytes(overlay)
        writer = SheetWriter(self.root, vinyl=True, gap=1.5)
        for _ in range(10):
            writer.append(bg, text)
        out = self.root / "A4.pdf"
        writer.save(out)
        reader = PdfReader(out)
        self.assertEqual(
            [p.extract_text().count("Sol Ring") for p in reader.pages], [9, 1]
        )
        self.assertIn(b"0.075 w", reader.pages[0].get_contents().get_data())
        self.assertIn(b"1 G 0.10 w", reader.pages[0].get_contents().get_data())
        self.assertNotIn(b"1 G 0.10 w", reader.pages[1].get_contents().get_data())

    def test_mana_cost_and_set_art_stay_in_background(self):
        def rpc(method, **kw):
            result = self.rpc(method, **kw)
            if method == "doc.inspect":
                result["layers"].extend(
                    [
                        dict(kind=kind, id=i, name=name, visible=True, opacity=1)
                        for i, kind, name in [
                            (3, "Type", "Mana Cost"),
                            (4, "Pixel", "FRC-U"),
                        ]
                    ]
                )
            return result

        capture(rpc, self.root, self.root / "FRC-U.png", lambda _: None)
        self.assertEqual(self.hidden, [1])

    def test_inline_keeps_native_glyph_and_prints_words_once(self):
        cleared = []

        def rpc(method, **kw):
            if kw.get("command") == "type.setStyle":
                self.assertEqual(kw["params"]["color"], [0, 0, 0, 0])
                cleared.append(kw["params"]["range"])
                return
            result = self.rpc(method, **kw)
            if kw.get("command") == "type.info":
                result["text"] = "o1  Ring"
                result["runs"] = [
                    dict(
                        start=0, end=2, style=dict(self.style, font_family="Proxyglyph")
                    ),
                    dict(start=2, end=8, style=self.style),
                ]
            return result

        bg, overlay = capture(rpc, self.root, None, lambda _: None)
        self.assertEqual(self.hidden, [])
        self.assertEqual(cleared, [[2, 8]])
        pdf = self.root / "mixed.pdf"
        save_card(pdf, bg, overlay)
        self.assertEqual(card_pdf(pdf).extract_text().strip(), "Ring")

    def test_unknown_font_stays_in_background(self):
        self.style["font_family"] = "Unknown"
        messages = []
        capture(self.rpc, self.root, None, messages.append)
        self.assertFalse(self.hidden)
        self.assertIn("Unknown".lower(), messages[0])

    def test_companions_are_not_duplicate_cards(self):
        png = self.root / "sol.png"
        png.touch()
        project = png.with_suffix(".pcraft")
        with ZipFile(project, "w") as archive:
            archive.writestr("manifest.json", "{}")
        self.assertEqual(scan(self.root), [project])
        pdf = png.with_suffix(".pdf")
        pdf.touch()
        self.assertEqual(scan(self.root), [pdf])
        self.assertEqual(scan(self.root, rerender=True), [png])
        stamp = pdf.stat().st_mtime + 10
        os.utime(project, (stamp, stamp))
        self.assertEqual(scan(self.root), [project])
