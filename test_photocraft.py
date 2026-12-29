"""Run with python -m unittest test_photocraft."""

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from photocraft import lookup, output_file
from photocraft_assets import UPSCALE_MODES, artwork
from photocraft_catalog import face, features, resolve, template_spec
from photocraft_engine import ROOT, child, frame_layers, get_frame_details, render, styled, validate


class PhotoCraftTests(unittest.TestCase):
    def setUp(self):
        self.card = json.loads((ROOT / "photocraft_demo.json").read_text("utf8"))

    @patch("photocraft_catalog._prints")
    def test_treasure_query_and_side(self, prints):
        from photocraft_catalog import search, edition_kind

        token = dict(name="Treasure", layout="token")
        back = dict(
            name="Merfolk // Treasure",
            layout="double_faced_token",
            card_faces=[
                dict(name="Merfolk", image_uris={"normal": "front"}),
                dict(name="Treasure", image_uris={"normal": "back"}),
            ],
        )
        prints.return_value = [dict(name="Treasure", layout="front_card"), token, back]
        for name in ("Treasure Token", "token: treasure", "Schatz-Spielstein"):
            cards = search(name, "en")
            self.assertIn("t:token", prints.call_args.args[0])
            self.assertEqual(len(cards), 2)
            self.assertEqual(cards[0], token)
            self.assertEqual(
                face(cards[1], cards[1]["_token_side"])["image_uris"]["normal"], "back"
            )
            self.assertNotIn("_token_side", back)
        cards = search("Treasure", "en")
        self.assertEqual(cards[0], token)
        self.assertEqual(edition_kind(cards[-1]), "Themenkarte")

    @patch("photocraft_catalog._prints")
    def test_token_same_name_as_card(self, prints):
        from photocraft_catalog import search

        token = dict(name="Shapeshifter", layout="token")
        normal = dict(name="Shapeshifter", layout="normal")
        prints.return_value = [token, normal]
        self.assertEqual(search("Shapeshifter", "en"), [normal, token])
        self.assertEqual(search("Shapeshifter Token", "en"), [token])
        prints.return_value = [normal]
        with self.assertRaisesRegex(ValueError, "Spielstein"):
            search("Shapeshifter Token", "en")

    @patch("photocraft_catalog._prints")
    def test_token_english_fallback(self, prints):
        from photocraft_catalog import search

        token = dict(name="Treasure", layout="token", lang="en")
        prints.side_effect = [[], [token]]
        self.assertEqual(search("Schatz Spielstein", "de"), [token])
        self.assertIn('!"Treasure" t:token lang:en', prints.call_args.args[0])

    @patch("photocraft_catalog.fetch")
    def test_token_preserve_when_indistinguishable(self, fetch):
        from photocraft_catalog import match_token, token_filename
        from photocraft_batch import plan, Options

        with TemporaryDirectory() as d:
            p = Path(d) / "103 - Treasure.png"
            self.assertEqual(token_filename(p), "Treasure")
            Image.new("RGB", (630, 880), "black").save(p)
            token = dict(layout="token", image_uris={"normal": "dummy"})
            fetch.return_value = p.read_bytes()
            self.assertIsNone(match_token(p, [token, dict(token)]))
            with patch("photocraft_batch.search", return_value=[token]):
                entry = plan(p, Options(mode="auto", duplex=False))
                self.assertTrue(entry.direct)
                self.assertIs(entry.card, token)
            with patch("photocraft_batch.search", side_effect=OSError("offline")):
                self.assertIsNone(plan(p, Options(mode="auto", duplex=False)).card)

    def test_proxyshop_frames(self):
        self.assertEqual(get_frame_details(self.card)["background"], "U")
        self.card["mana_cost"] = "{W}{U}"
        self.assertEqual(get_frame_details(self.card)["pinlines"], "WU")
        self.assertEqual(get_frame_details(self.card)["twins"], "Gold")
        self.card.update(type_line="Artifact", mana_cost="{2}")
        self.assertEqual(get_frame_details(self.card)["background"], "Artifact")

    def test_universes_beyond_gold_and_split_crown(self):
        for colors in ("UB", "BR", "UR"):
            for kind in ("Legendary Creature", "Legendary Artifact Creature"):
                with self.subTest(colors=colors, kind=kind):
                    cost = "{2}" + "".join("{" + c + "}" for c in colors)
                    frame = get_frame_details(dict(self.card, mana_cost=cost, type_line=kind))
                    box, groups = frame_layers(frame, ub=True, land=False, legend=True)
                    self.assertEqual(box, "Gold")
                    self.assertEqual(frame["pinlines"], colors)
                    self.assertCountEqual(
                        groups, ["Name & Title Boxes", "Background", "Legendary Crown", "Border"]
                    )

    def test_universes_beyond_gold_exceptions(self):
        dual = get_frame_details(dict(self.card, mana_cost="{U}{B}"))
        hybrid = get_frame_details(dict(self.card, mana_cost="{U/B}{U/B}"))
        self.assertEqual(frame_layers(dual, False, False, True), ("UB", []))
        self.assertEqual(frame_layers(dual, True, True, False), ("UB", []))
        self.assertEqual(frame_layers(hybrid, True, False, True), ("UB", []))
        self.assertEqual(
            frame_layers(dual, True, False, False), ("Gold", ["Background", "Name & Title Boxes"])
        )
        mono = get_frame_details(self.card)
        self.assertEqual(frame_layers(mono, True, False, False), ("U", []))
        self.assertEqual(
            frame_layers(mono, True, False, True),
            ("U", ["Name & Title Boxes", "Legendary Crown", "Border"]),
        )

    @patch("photocraft_assets.subprocess.run")
    def test_upscayl_output_scale(self, run):
        def simulate(args, **kwargs):
            self.assertEqual(args[args.index("-z") + 1], "4")
            scale = int(args[args.index("-s") + 1])
            Image.new("RGB", (37 * scale, 21 * scale)).save(args[args.index("-o") + 1])
            return subprocess.CompletedProcess(args, 0)

        run.side_effect = simulate
        self.assertEqual(next(iter(UPSCALE_MODES)), "auto")
        with TemporaryDirectory() as tmp, patch("photocraft_assets.SETTINGS", {"upscayl": tmp}):
            root = Path(tmp)
            (root / "bin").mkdir()
            (root / "bin/upscayl-bin.exe").touch()
            art = root / "input.png"
            Image.new("RGB", (37, 21)).save(art)
            for mode, factor in (("auto", 2), ("2x", 2), ("4x", 4), ("off", 1)):
                dest = root / mode
                dest.mkdir()
                result = artwork({}, art, dest, mode, 2400, lambda _: None)
                with Image.open(result) as image:
                    self.assertEqual(image.size, (37 * factor, 21 * factor))
            self.assertEqual(run.call_count, 3)

    def test_auto_skips_large_art_and_tolerates_missing_upscayl(self):
        with TemporaryDirectory() as tmp, patch("photocraft_assets.SETTINGS", {"upscayl": tmp}):
            dest = Path(tmp)
            art = dest / "input.png"
            Image.new("RGB", (800, 600)).save(art)
            messages = []
            self.assertEqual(artwork({}, art, dest, "auto", 300, messages.append), art)
            self.assertFalse(messages)
            self.assertEqual(artwork({}, art, dest, "auto", 2400, messages.append), art)
            self.assertTrue(messages)
            with self.assertRaises(ValueError):
                artwork({}, art, dest, "2x", 2400, messages.append)

    def test_mana(self):
        text, runs = styled("Äther {2}{U}{W}, {T}")
        self.assertEqual(text, "Äther o2ouow, ot")
        self.assertEqual("".join(text[r["start"] : r["end"]] for r in runs), "o2ouowot")
        self.assertEqual(len({r["color"] for r in runs[1::2]}), 4)

    def test_unknown_symbol(self):
        with self.assertRaises(ValueError):
            styled("{UNKNOWN}")

    def test_unsupported_layout(self):
        with self.assertRaises(ValueError):
            validate(dict(self.card, layout="transform"))

    def test_ambiguous_template(self):
        with self.assertRaises(ValueError):
            child([dict(name="Art"), dict(name="Art")], "Art")

    @patch("photocraft_catalog.api")
    def test_wrong_edition(self, urlopen):
        card = dict(self.card, set="xxx", collector_number="42", lang="de")
        urlopen.return_value = card
        with self.assertRaises(ValueError):
            lookup("abc", "42", "de")

    def test_no_overwrites(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "existing.png"
            original = target.with_suffix(".pcraft")
            original.write_bytes(b"untouched")
            with self.assertRaises(FileExistsError):
                render(self.card, original, original, target)
            self.assertEqual(original.read_bytes(), b"untouched")
            self.assertFalse(target.exists())

    def test_german_type(self):
        from photocraft_catalog import type_label

        self.assertEqual(type_label(dict(lang="de", type_line="Instant")), "Spontanzauber")
        self.assertEqual(
            type_label(dict(lang="de", type_line="Land", printed_type_line="Original")), "Original"
        )

    def test_templates(self):
        for tags, expected in [
            (dict(frame="1997"), "normal-classic"),
            (dict(frame_effects=["extendedart"]), "normal-extended"),
            (dict(frame_effects=["miracle"], frame="2003"), "miracle"),
            (dict(type_line="Basic Snow Land — Island"), "snow"),
            (dict(promo_types=["universesbeyond"]), "UniversesBeyond"),
            (dict(layout="mutate"), "mutate"),
            (
                dict(
                    type_line="Legendary Planeswalker — Test",
                    loyalty="4",
                    frame="2015",
                    border_color="black",
                    oracle_text="+1: A\n0: B\n−4: C",
                ),
                "pw",
            ),
            (dict(border_color="borderless"), "reference"),
            (dict(layout="saga"), "reference"),
        ]:
            with self.subTest(tags=tags):
                self.assertEqual(template_spec(dict(self.card, **tags)), expected)

    def test_two_faces(self):
        cards = [
            dict(self.card, image_uris={"normal": "test"}),
            dict(name="Night", type_line="Land"),
        ]
        for layout, prefix in [("transform", "tf"), ("modal_dfc", "mdfc")]:
            card = dict(self.card, layout=layout, card_faces=cards)
            self.assertEqual(template_spec(face(card)), prefix + "-front")
            back = face(card, 1)
            self.assertEqual(template_spec(back), prefix + "-back")
            self.assertNotIn("power", back)
            self.assertEqual(back["name"], "Night")

    def test_dpi_bounds(self):
        for dpi in [0, 299, 2401]:
            with self.assertRaises(ValueError):
                render(self.card, None, None, "sample.png", dpi=dpi)

    @patch("photocraft_catalog.search")
    @patch("photocraft_catalog.api")
    @patch("photocraft_catalog.recognize")
    def test_shared_illustration(self, match, api, search):
        match.return_value = ("uid", 0, 15)
        first = dict(self.card, oracle_id="a", illustration_id="b", set="aa")
        api.return_value = first
        search.return_value = [dict(first, illustration_id="c"), first, dict(first, set="bb")]
        ordered, side, note = resolve("", Path("example.png"))
        self.assertIn("2 Drucken", note)
        self.assertEqual(ordered[0]["set"], "aa")
        self.assertEqual(len(ordered), 3)

    @patch("photocraft_catalog.printing")
    def test_explicit_filename(self, printing):
        printing.return_value = self.card
        resolve("", Path("Test (Normal) [FRC] {20}.png"))
        printing.assert_called_once_with("FRC", "20", "en")

    def test_output_numbering(self):
        with TemporaryDirectory() as d:
            first = output_file(d, self.card, 1200)
            first.with_suffix(".pcraft").touch()
            self.assertNotEqual(first, output_file(d, self.card, 1200))

    def test_image_signatures(self):
        self.assertEqual(features(ROOT / "src/img/test.jpg").shape[1], 32)

    def test_no_external_svg_host(self):
        from photocraft_catalog import fetch

        with self.assertRaises(ValueError):
            fetch("https://example.com/icon.svg", "svg")


if __name__ == "__main__":
    unittest.main()
