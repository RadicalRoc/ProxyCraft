"""Offline checks for edition-dependent wrapping, without card artwork."""

import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from photocraft_engine import styled, styled_rules, printed_punctuation
from photocraft_wrap import (
    headline_fit,
    Row,
    ink_rows,
    match_lines,
    printing_plan,
    flavor_plan,
    recover,
)


class WrapTests(unittest.TestCase):
    def test_ability_and_reminder_runs_do_not_cover_mana(self):
        text, runs = styled_rules("Photographic Reflexes — Draw a card.\nFlying (Pay {U} to draw.)")
        self.assertEqual(
            [text[r["start"] : r["end"]] for r in runs if r["italic"]],
            ["Photographic Reflexes", "(Pay ", " to draw.)"],
        )
        self.assertEqual(
            "".join(text[r["start"] : r["end"]] for r in runs if r.get("font") == "Proxyglyph"),
            "ou",
        )
        self.assertTrue(all(b["start"] >= a["end"] for a, b in zip(runs, runs[1:])))

    def test_bullets_and_upright_exceptions(self):
        text, runs = styled_rules(
            "Choose one —\n• Sell Contraband — Draw a card.\nBoast — {1}: Draw.\nChannel — {U}, Discard this card: Draw."
        )
        self.assertEqual(
            [text[r["start"] : r["end"]] for r in runs if r["italic"]],
            ["Sell Contraband", "Channel"],
        )
        self.assertEqual(styled_rules("I: Do this — or that.")[1], [])

    def test_smart_quotes_keep_character_offsets(self):
        s = '"We can’t," she said. "It\'s over."'
        self.assertEqual(
            printed_punctuation(s, {"lang": "en"}), "“We can’t,” she said. “It’s over.”"
        )
        for c in ({"lang": "de"}, {"lang": "en", "_custom_text": True}):
            self.assertEqual(printed_punctuation(s, c), s)

    def test_headline_recovers_position_and_rejects_empty_scan(self):
        from photocraft_catalog import ROOT, np
        from PIL import ImageFont

        font = ImageFont.truetype(str(ROOT / "fonts" / "BelerenProxy-Bold.ttf"), 157)
        word = "Sol Ring"
        info = dict(
            text=word,
            lines=[dict(baseline=0)],
            runs=[
                dict(
                    style=dict(
                        font_family="Beleren Proxy",
                        italic=False,
                        horizontal_scale=1,
                        vertical_scale=1,
                        size_pt=9.42,
                    )
                )
            ],
            transform=[1, 0, 0, 1, 386, 512],
            bounds=[392, 396, 955, 544],
            pxPerPt=100 / 6,
        )

        def caret(command, layer, index):
            return dict(segment=[[386 + font.getlength(word[:index]), 512]])

        ref = Image.new("L", (2976, 4160))
        self.assertIsNone(headline_fit(np.asarray(ref.resize((744, 1040))), info, "name", caret, 1))
        ImageDraw.Draw(ref).text((252, 364), word, font=font, fill=255, anchor="ls")
        sx, sy, u, v = headline_fit(np.asarray(ref.resize((744, 1040))), info, "name", caret, 1)
        self.assertAlmostEqual(u, 64, delta=1)
        self.assertAlmostEqual(v, 62, delta=1)
        self.assertAlmostEqual(sx, 1, delta=0.03)
        self.assertAlmostEqual(sy, 1, delta=0.04)

    def test_sol_ring_frc_21(self):
        # Measured row widths from this printing. In particular the last
        # line begins with "way," even though that word fits on line two.
        text, runs = styled("{T}: Add {C}{C}.")
        flavor = (
            "Jace could see the sunlight in his "
            "Multiverse, but somewhere along the way, he lost the feel of its warmth."
        )
        start = len(text) + 1
        runs.append(dict(start=start, end=start + len(flavor), italic=True))
        combined = text + "\n" + flavor
        rows = [Row(745, 202), Row(813, 489), Row(849, 549), Row(886, 511)]
        plan = match_lines(combined, runs, rows)
        self.assertEqual(
            plan.text.splitlines(),
            [
                text,
                "Jace could see the sunlight in his",
                "Multiverse, but somewhere along the",
                "way, he lost the feel of its warmth.",
            ],
        )
        self.assertEqual(plan.text[:start], combined[:start])
        for r in runs[:-1]:
            section = slice(r["start"], r["end"])
            self.assertEqual(plan.text[section], combined[section])

    def test_measurement_skips_stamp_divider_and_pt(self):
        im = Image.new("L", (744, 1040), 240)
        draw = ImageDraw.Draw(im)
        draw.rectangle((66, 700, 400, 723), fill=15)
        draw.line((70, 748, 675, 748), fill=90, width=2)
        draw.rectangle((66, 781, 366, 803), fill=15)
        draw.rectangle((600, 920, 677, 943), fill=15)
        draw.rectangle((320, 940, 404, 957), fill=15)
        self.assertEqual(ink_rows(im, True), (Row(724, 338), Row(804, 304)))
        self.assertEqual(ink_rows(Image.new("L", (744, 1040), 0), False), ())

    def test_preserve_manual_paragraphs_and_reject_bad_widths(self):
        self.assertIsNone(match_lines("First\nSecond", [], [Row(710, 170)]))
        self.assertIsNone(match_lines("Too short", [], [Row(710, 620)]))
        self.assertIsNone(match_lines("No reference", [], []))
        self.assertIsNone(match_lines("Text  with spacing", [], [Row(710, 320)]))

    def test_short_name_does_not_replace_rules(self):
        text = "Rielle gets +1/+0 for each instant and sorcery card in your graveyard."
        rows = (Row(701, 544), Row(732, 586))
        plan = recover(text, [], rows, {"name": "Rielle, the Everwise", "lang": "en"})
        self.assertEqual(plan.text, text.replace("each instant", "each\ninstant"))

    def test_independent_flavor_and_attribution(self):
        flavor = "No one really knows how deep the waters go beneath Undercity, or what amorphous horrors lurk within."
        rows = (Row(807, 239), Row(872, 599), Row(906, 562), Row(939, 264))
        plan = flavor_plan({"flavor_text": flavor}, "Custom rules.\n" + flavor, rows)
        self.assertTrue(plan.flavor_only)
        self.assertEqual(plan.text.splitlines()[0], "Custom rules.")
        self.assertEqual(plan.text.splitlines()[-1], "horrors lurk within.")
        self.assertIsNone(flavor_plan({"flavor_text": flavor}, plan.text, rows[1:]))

    @patch("photocraft_wrap.fetch", side_effect=OSError("offline"))
    def test_edited_or_missing_reference(self, fetch):
        card = dict(frame="2015", image_uris={"png": "sample"})
        self.assertIsNone(printing_plan(dict(card, _custom_text=True), "Custom text", []))
        fetch.assert_not_called()
        self.assertIsNone(printing_plan(card, "Rules", []))
        fetch.assert_called_once()
