"""Offline deck import tests. Synthetic cards, no service credentials or artwork."""

import unittest
from concurrent.futures import CancelledError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from urllib.error import HTTPError

import proxycraft.decks as deck
from proxycraft.batch import (
    EditionsRequired,
    Entry,
    FrameReview,
    Options,
    check_frames,
    plan,
    restore_choices,
    run,
    scan,
)
from proxycraft.catalog import printing, standard_frame
from proxycraft.engine import special_layout

UID = "12345678-9abc-4def-8123-456789abcdef"


def card(**updates):
    return {
        "name": "Sample",
        "lang": "en",
        "set": "abc",
        "collector_number": "17",
        "id": UID,
        "type_line": "Artifact",
        "image_uris": {"png": "test.png"},
        **updates,
    }


def mox_row(count=1, **updates):
    return {
        "quantity": count,
        "card": {
            "name": "Sample",
            "id": "internal",
            "scryfall_id": UID,
            "set": "abc",
            "cn": "17",
            "lang": "en",
            **updates,
        },
    }


def arch_row(groups, count=1, **updates):
    return {
        "quantity": count,
        "categories": groups,
        "deletedAt": None,
        "card": {
            "oracleCard": {"name": "Sample"},
            "uid": UID,
            "displayName": None,
            "edition": {"editioncode": "abc"},
            "collectorNumber": "17",
        },
        **updates,
    }


class TextTests(unittest.TestCase):
    def test_paste_arena_archidekt_moxfield_and_bare_names(self):
        items = deck.parse_text(
            "\ufeff// Commander\n1 First // Last (SPM) 39 *CMDR*\n"
            "Deck\n2x Sol Ring (cmm) 410 *F* [Ramp]\n"
            "1 X (ABC) 33a\nLightning Bolt\n1 [XYZ:7] Fire // Ice\n"
            "2 Another (t12) 81 # note\n\n1 One, Two (SCD) 001 [de]\n"
            "1x Something (alt) [Commander{top}]\n1 Copy (ABC) 0 *E* ^Have,#00ff00^\n"
        )
        self.assertEqual(items[0], deck.CardSpec("First // Last", 1, "spm", "39"))
        self.assertEqual(items[1], deck.CardSpec("Sol Ring", 2, "cmm", "410"))
        self.assertEqual(items[2].name, "X")
        self.assertEqual(items[3].name, "Lightning Bolt")
        self.assertEqual(items[4], deck.CardSpec("Fire // Ice", 1, "xyz", "7"))
        self.assertEqual(items[5].quantity, 2)
        self.assertEqual(items[6].number, "001")
        self.assertEqual(items[6].lang, "de")
        self.assertEqual(items[7].code, "alt")
        self.assertEqual(items[8].number, "0")

    def test_tags_and_selectable_sections(self):
        text = (
            "Mainboard\n1 First\n1x Off [Maybeboard{noDeck}{noPrice}]\n"
            "1x Extra [Expensive{noDeck}]\n1x Maybe [Considering]\n"
            "SB: 2 Side\n1x Spare [Sideboard{noDeck}]\n"
            "// Tokens\n6 Token A\n// Sideboard\n3 Side B\n"
            "Maybeboard\n1 Wishlist\n[Deck]\nLast"
        )
        self.assertEqual([s.name for s in deck.parse_text(text)], ["First", "Last"])
        all_items = deck.parse_text(text, sideboard=True, tokens=True)
        self.assertEqual(
            [s.name for s in all_items], ["First", "Side", "Spare", "Token A", "Side B", "Last"]
        )
        self.assertEqual(sum(s.quantity for s in all_items), 14)

    def test_same_name_different_prints_and_the_list(self):
        a, b = deck.parse_text("1 A (PLIST) DRC-101\n1 A (ABC) 11")
        self.assertEqual((a.code, a.number), ("plst", "DRC-101"))
        self.assertEqual(b.code, "abc")
        self.assertEqual(deck.parse_text("1996 World Champion")[0].quantity, 1)

    def test_reject_invalid_or_empty_input(self):
        for value in (
            "",
            "0 Test",
            "42",
            "1x",
            "-1 Test",
            "9999 Test",
            "999 Test\n2 Other",
            "# Only a comment",
            "Sideboard\n1 Other",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                deck.parse_text(value)

    def test_text_encodings_and_size_limit(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "liste.txt"
            line = "1 Æther – Tür"
            for charset in ("utf-8-sig", "utf-16", "cp1252"):
                path.write_bytes(line.encode(charset))
                self.assertEqual(deck.read_file(path), line)
            for raw in (b"A\x00B", b"x" * (deck.TEXT_LIMIT + 1)):
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    deck.read_file(path)


class LinkTests(unittest.TestCase):
    def test_urls_generate_fixed_destinations(self):
        self.assertEqual(
            deck.deck_endpoint("https://www.archidekt.com/decks/12345/deck_title?x=3#abc"),
            ("Archidekt", "https://archidekt.com/api/decks/12345/"),
        )
        self.assertEqual(
            deck.deck_endpoint("moxfield.com/decks/aB_Z-4?utm=abc"),
            ("Moxfield", "https://api2.moxfield.com/v3/decks/all/aB_Z-4"),
        )

    @patch("proxycraft.decks.download")
    def test_no_external_destination_from_paste(self, download):
        for link in (
            "https://moxfield.com.evil.example/decks/x",
            "https://archidekt.com/decks/abc",
            "https://other.example@archidekt.com/decks/1",
            "http://archidekt.com/decks/2",
            "https://moxfield.com:9443/decks/a",
            "file:///C:/test",
            "https://moxfield.com/decks/%2F",
            "https://moxfield.com/decks/../a",
            "https://moxfield.com/decks/abc\n1 Other",
            "https://moxfield.com/not-a-deck",
        ):
            with self.subTest(link=link), self.assertRaises(ValueError):
                deck.read_deck(link)
        download.assert_not_called()

    @patch("proxycraft.decks.build_opener")
    def test_unavailable_private_and_throttled_decks_explain_text_import(self, opener):
        for status in (302, 401, 403, 404, 429, 503):
            opener.return_value.open.side_effect = HTTPError(
                "https://example.test", status, "", {}, None
            )
            with self.assertRaisesRegex(ValueError, f"{status}.*Text importieren"):
                deck.read_deck("https://moxfield.com/decks/id")

    @patch("proxycraft.decks.download")
    def test_moxfield_board_structure_and_quantities(self, download):
        download.return_value = {
            "boards": {
                name: {"cards": {"one": mox_row(count)}}
                for name, count in (
                    ("mainboard", 96),
                    ("commanders", 2),
                    ("companions", 1),
                    ("signatureSpells", 1),
                    ("maybeboard", 9),
                    ("sideboard", 15),
                    ("tokens", 4),
                )
            }
        }
        link = "https://moxfield.com/decks/test"
        result = deck.read_deck(link)
        self.assertEqual(result[0].quantity, 2)
        self.assertEqual(result[0].uid, UID)
        self.assertEqual(result[0].number, "17")
        self.assertEqual(sum(s.quantity for s in result), 100)
        self.assertEqual(sum(s.quantity for s in deck.read_deck(link, True, True)), 119)

    def test_archidekt_multiple_categories_do_not_duplicate_a_card(self):
        data = {
            "categories": [{"name": "Inactive", "includedInDeck": False}],
            "cards": [
                arch_row(["Ramp", "Artifact"], 98),
                arch_row(["Commander"]),
                arch_row([]),
                arch_row(["Sideboard"], 2),
                arch_row(["Inactive"], 4),
                arch_row(["Maybeboard"], 4),
                arch_row(["Land"], 9, deletedAt="earlier"),
            ],
        }
        items = deck.parse_online("Archidekt", data)
        self.assertEqual([r.quantity for r in items], [1, 98, 1])
        self.assertEqual((items[0].name, items[0].code, items[0].uid), ("Sample", "abc", UID))
        self.assertEqual(sum(s.quantity for s in deck.parse_online("Archidekt", data, True)), 102)

    def test_moxfield_related_cards_only_add_real_tokens_once(self):
        explicit = mox_row(3, name="Bird", layout="token")
        extra = mox_row(
            name="Rat", layout="double_faced_token", scryfall_id=UID[:-1] + "0", cn="18"
        )
        data = {
            "boards": {"tokens": {"cards": [explicit]}},
            "tokens": [
                explicit["card"],
                extra["card"],
                extra["card"],
                mox_row(layout="normal", scryfall_id=UID[:-1] + "1", cn="19")["card"],
            ],
        }
        selected = deck.parse_online("Moxfield", data, tokens=True)
        self.assertEqual(
            [(s.name, s.quantity, s.section) for s in selected],
            [("Bird", 3, "tokens"), ("Rat", 1, "tokens")],
        )

    def test_archidekt_oracle_language_does_not_override_a_printing_id(self):
        row = arch_row(["Main"])
        row["card"]["oracleCard"]["lang"] = "de"
        self.assertFalse(deck.parse_online("Archidekt", {"cards": [row]})[0].lang)
        row["card"].pop("uid")
        self.assertEqual(deck.parse_online("Archidekt", {"cards": [row]})[0].lang, "de")

    def test_missing_id_requires_set_and_number(self):
        example = {"boards": {"mainboard": {"cards": [mox_row(scryfall_id="", cn="18")]}}}
        self.assertEqual(deck.parse_online("Moxfield", example)[0].number, "18")
        for bad in (mox_row(scryfall_id="", cn=""), mox_row(scryfall_id="../bad"), {}):
            with self.assertRaises(ValueError):
                deck.parse_online("Moxfield", {"boards": {"mainboard": {"cards": [bad]}}})


class SelectionTests(unittest.TestCase):
    @patch("proxycraft.decks.printing")
    @patch("proxycraft.decks.search")
    def test_gallery_uses_the_same_edition_as_a_deck_line(self, search, printing):
        printing.return_value = card(lang="de")
        spec = deck.gallery_spec("2x Sample (ABC) 17 [de]")
        self.assertEqual(spec.quantity, 2)
        self.assertEqual(deck.gallery_prints(spec, "en"), [printing.return_value])
        printing.assert_called_once_with("abc", "17", "de")
        search.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Ausgabe gehört"):
            deck.gallery_prints(deck.gallery_spec("Other (ABC) 17 [de]"), "en")

    @patch("proxycraft.decks.search")
    def test_gallery_keeps_all_matching_prints_of_requested_set(self, search):
        search.return_value = [card(), card(set="xyz"), card(collector_number="18")]
        self.assertEqual(len(deck.gallery_prints(deck.gallery_spec("Sample"), "en")), 3)
        self.assertEqual(len(deck.gallery_prints(deck.gallery_spec("Sample (ABC)"), "en")), 2)
        with self.assertRaises(ValueError):
            deck.gallery_prints(deck.gallery_spec("Sample (DEF)"), "en")

    @patch("proxycraft.decks.printing")
    def test_naming_only_the_back_selects_that_face(self, printing):
        printing.return_value = card(
            name="Front // Back",
            layout="modal_dfc",
            card_faces=[
                {"name": name, "image_uris": {"normal": "sample"}} for name in ("Front", "Back")
            ],
        )
        values = deck.parse_text("1 Back (ABC) 17\n1 Front (ABC) 17\n1 Front // Back (ABC) 17")
        resolved = deck.resolve_deck(values)
        self.assertEqual([m.side for m in resolved], [1, 0, 0])
        self.assertEqual([m.card["id"] for m in resolved], [UID] * 3)

    def test_text_export_preserves_duplicates_language_and_selected_print(self):
        copies = [
            Entry(Path("a.json"), card()),
            Entry(Path("a.json"), card()),
            Entry(Path("b.json"), card(collector_number="19", lang="de")),
        ]
        text = deck.export_text(copies)
        recovered = deck.read_deck(text)
        self.assertEqual(
            [(s.number, s.lang) for s in recovered], [("17", "en"), ("17", "en"), ("19", "de")]
        )
        self.assertEqual([s.name for s in recovered], ["Sample"] * 3)

    def test_text_export_does_not_drop_unresolved_slots_or_local_edits(self):
        for entry in (
            None,
            Entry(Path("a")),
            Entry(Path("b"), card(), art=Path("mine.png")),
            Entry(Path("c"), card(_custom_text=True)),
            Entry(Path("d"), card(), direct=True),
        ):
            with self.assertRaisesRegex(ValueError, "Platz 2"):
                deck.export_text([Entry(Path("1.json"), card()), entry])

    @patch("proxycraft.decks.search")
    @patch("proxycraft.decks.api")
    def test_strict_ids_are_never_replaced_by_a_name_search(self, api, search):
        spec = deck.CardSpec("Sample", 2, "abc", "17", UID, "en")
        api.return_value = card(illustration_id="specific")
        self.assertEqual(deck.resolve_card(spec, "de")["illustration_id"], "specific")
        api.assert_called_with("/cards/" + UID)
        for alternate in (
            card(id="wrong"),
            card(lang="de"),
            card(collector_number="18"),
            card(set="xyz"),
            card(name="Another"),
            card(image_uris={}),
        ):
            api.return_value = alternate
            with self.assertRaises(ValueError):
                deck.resolve_card(spec)
        search.assert_not_called()

    @patch("proxycraft.decks.printing")
    def test_double_faced_card_resolves_either_name_and_retains_back(self, lookup):
        lookup.return_value = card(
            name="Front // Back",
            layout="modal_dfc",
            image_uris={},
            card_faces=[card(name="Front"), card(name="Back")],
        )
        for name in ("Front", "Back", "Front//Back"):
            result = deck.resolve_card(deck.CardSpec(name, 1, "abc", "17"))
            self.assertEqual(result["card_faces"][1]["name"], "Back")
        lookup.return_value["card_faces"][1].pop("image_uris")
        with self.assertRaises(ValueError):
            deck.resolve_card(deck.CardSpec("Back", 1, "abc", "17"))

    @patch("proxycraft.decks.api")
    def test_named_card_uses_exact_endpoint(self, api):
        api.return_value = card()
        self.assertEqual(deck.resolve_card(deck.CardSpec("Sample")), api.return_value)
        api.assert_called_once_with("/cards/named?exact=Sample")

    @patch("proxycraft.decks.search")
    def test_set_only_rejects_multiple_printings(self, search):
        search.return_value = [card(id="first"), card(id="second", collector_number="18")]
        spec = deck.CardSpec("Sample", code="abc")
        self.assertRaisesRegex(ValueError, "Sammlernummer", deck.resolve_card, spec)
        search.return_value = [card(id="first"), card(id="second", set="other")]
        self.assertEqual(deck.resolve_card(spec)["id"], "first")

    @patch("proxycraft.catalog.api")
    def test_the_list_collector_number_keeps_uppercase_prefix(self, api):
        api.return_value = card(set="plst", collector_number="TLCC-1")
        self.assertEqual(printing("PLST", "tlcc-1")["collector_number"], "TLCC-1")
        api.assert_called_once_with("/cards/plst/TLCC-1/en")

    @patch("proxycraft.decks.resolve_card")
    def test_duplicates_and_errors_stay_in_order(self, lookup):
        lookup.side_effect = [card(), ValueError("Keine Druckversion")]
        specs = deck.parse_text("1 Sample\n2 Sample\n1 Unknown")
        rows = deck.resolve_deck(specs)
        self.assertEqual(lookup.call_count, 2)
        self.assertEqual([m.spec.quantity for m in rows], [1, 2, 1])
        self.assertEqual(rows[2].error, "Keine Druckversion")
        self.assertIsNone(rows[2].card)

    @patch("proxycraft.decks.resolve_card")
    def test_cancellation(self, lookup):
        stop = Event()
        stop.set()
        with self.assertRaises(CancelledError):
            deck.resolve_deck([deck.CardSpec("Sample")], cancel=stop)
        lookup.assert_not_called()

    def test_snapshot_round_trip_and_missing_slots_block_print(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = card(
                name="Front // Back",
                layout="modal_dfc",
                card_faces=[card(name="Front"), card(name="Back")],
            )
            matches = [
                deck.Match(deck.CardSpec("Front // Back", 3, "abc", "17"), data, 1),
                deck.Match(deck.CardSpec("Unknown"), None, error="Test"),
            ]
            entries = deck.snapshot(matches, root)
            self.assertEqual(len(entries), 4)
            self.assertEqual(len({e.path for e in entries}), 4)
            self.assertEqual(scan(entries[0].path.parent), [e.path for e in entries])
            for entry in entries:
                self.assertEqual(plan(entry.path, Options()), entry)
            with self.assertRaises(EditionsRequired) as ex:
                run(entries, root)
            self.assertEqual(ex.exception.missing, [3])
            self.assertFalse(list(root.glob("ProxyCraft-*")))

    @patch("proxycraft.batch.printing")
    def test_restore_different_artwork_on_copies_of_same_source(self, lookup):
        lookup.side_effect = [card(), card(collector_number="19", id="different")]
        with TemporaryDirectory() as tmp, patch("proxycraft.catalog.HOME", Path(tmp)):
            file = Path(tmp) / "one.png"
            log = Path(tmp) / "log.txt"
            log.write_text(
                "".join(
                    f"Datei = {file}   |   Ausgabe = abc {n} en Sample   |   Platz = Bogen 1\n"
                    for n in (17, 19)
                ),
                "utf-8",
            )
            restored, failed = restore_choices(log, [file, file], Event())
            self.assertEqual(failed, [])
            self.assertEqual([restored[i].card["collector_number"] for i in range(2)], ["17", "19"])


class SpecialTests(unittest.TestCase):
    @patch("proxycraft.batch.locate", return_value=None)
    @patch("proxycraft.batch.special_layout", return_value=(Path("normal.psd"), None))
    def test_preflight_identifies_copies_before_creating_a_job(self, layout, locate):
        chosen = card(layout="normal", frame="2003")
        entries = [Entry(Path(str(i)), chosen) for i in range(3)]
        with TemporaryDirectory() as tmp:
            with self.assertRaises(FrameReview) as error:
                run(entries, Path(tmp), preflight=True)
            self.assertTrue(error.exception.can_replace)
            self.assertEqual(list(error.exception.issues), [0, 1, 2])
            self.assertEqual(layout.call_count, 1)
            self.assertFalse(list(Path(tmp).iterdir()))
        check_frames(entries, Options(standard_frames=True), lambda *_: None, lambda: None)

    @patch("proxycraft.batch.locate", return_value=None)
    @patch("proxycraft.batch.special_layout")
    def test_preflight_blocks_unsupported_back_even_with_replacement(self, layout, locate):
        faces = [card(name=name, layout="modal_dfc") for name in ("Front", "Back")]
        chosen = card(name="Front // Back", layout="modal_dfc", card_faces=faces)
        layout.side_effect = [(None, ("plan", None, None)), ValueError("Keine Vorlage")]
        with self.assertRaises(FrameReview) as error:
            check_frames(
                [Entry(Path("a"), chosen)],
                Options(standard_frames=True),
                lambda *_: None,
                lambda: None,
            )
        self.assertEqual(layout.call_count, 2)
        self.assertFalse(error.exception.can_replace)
        self.assertIn("Back", error.exception.issues[0])

    def test_allow_only_compatible_standard_templates(self):
        base = card(layout="normal", frame="2003", image_uris={"art_crop": "asset"})
        self.assertIsNone(standard_frame(card(layout="normal")))
        self.assertEqual(standard_frame(base), "normal")
        for change in (
            {"layout": "split"},
            {"layout": "class"},
            {"textless": True},
            {"type_line": "Planeswalker"},
            {"type_line": "Enchantment — Saga"},
            {"image_uris": None},
            {"type_line": None},
            {"card_faces": [{"name": "A"}, {"name": "B"}]},
        ):
            self.assertIsNone(standard_frame({**base, **change}))
        modal = {**base, "layout": "modal_dfc", "_other": {"name": "Other"}, "_side": 1}
        self.assertEqual(standard_frame(modal), "mdfc-back")

    @patch("proxycraft.engine.locate", return_value=Path("normal.psd"))
    @patch("proxycraft.special.rebuild", return_value=None)
    @patch("proxycraft.engine.reconstruct", return_value=None)
    @patch("proxycraft.engine.reference", return_value=Path("scan.png"))
    def test_standard_frame_is_opt_in_and_does_not_change_the_card(
        self, ref, reconstruct, rebuild, locate
    ):
        base = card(layout="normal", frame="2003", image_uris={"art_crop": "asset"})
        before = base.copy()
        with self.assertRaisesRegex(ValueError, "Standardrahmen als Ersatz"):
            special_layout(base, None, Path())
        locate.assert_not_called()
        self.assertEqual(
            special_layout(base, None, Path(), standard=True), (Path("normal.psd"), None)
        )
        locate.assert_called_once_with(base, None, standard=True)
        self.assertEqual(base, before)

    @patch("proxycraft.engine.locate")
    @patch("proxycraft.engine.reconstruct", return_value=("layout",))
    @patch("proxycraft.engine.reference", return_value=Path("scan.png"))
    def test_preserve_supported_original_frames_even_when_opted_in(self, ref, reconstruct, locate):
        base = card(layout="normal", image_uris={"art_crop": "asset"})
        self.assertEqual(
            special_layout(base, None, Path(), standard=True), (None, (("layout",), None, None))
        )
        locate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
