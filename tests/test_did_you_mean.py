"""The Other popup suggests catalog items while the user types."""

import unittest

from station.search import Catalog
from tests.test_ui import UITestCase, form_entries

ITEMS = [
    {"id": 1, "name": "Painter's tape", "category": "Shop consumables", "keywords": "masking blue", "tray_number": 5},
    {"id": 2, "name": "Kapton tape", "category": "Electronics", "keywords": "polyimide", "tray_number": 3},
    {"id": 3, "name": "Soldering station", "category": "Electronics", "keywords": "iron", "tray_number": 3},
    {"id": 4, "name": "Drill, cordless 20V", "category": "Power tools", "keywords": "", "tray_number": 1},
]


def ids(results):
    return [r["id"] for r in results]


class MinHitsTest(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog(ITEMS)

    def test_default_keeps_single_word_matches(self):
        self.assertEqual(sorted(ids(self.catalog.search_any("orange tape"))), [1, 2])

    def test_min_hits_two_drops_single_word_matches(self):
        self.assertEqual(self.catalog.search_any("orange tape", min_hits=2), [])

    def test_min_hits_two_keeps_two_word_matches(self):
        found = self.catalog.search_any("blue kapton tape holder", min_hits=2)
        self.assertEqual(ids(found), [2, 1])

    def test_min_hits_ignored_when_every_word_matches(self):
        self.assertEqual(ids(self.catalog.search_any("kapton", min_hits=2)), [2])

    def test_repeated_word_counts_once(self):
        self.assertEqual(self.catalog.search_any("orange orange tape", min_hits=2), [])


def suggestion_buttons(dialog):
    """Suggestion buttons in the Other popup, top to bottom."""
    out = []

    def walk(widget):
        for child in widget.winfo_children():
            if child.winfo_class() == "TButton":
                out.append(child)
            walk(child)

    walk(dialog.body)
    return out


def suggestion_labels(dialog):
    return [b.cget("text") for b in suggestion_buttons(dialog)]


class OtherSuggestionsTest(UITestCase):
    def open_other(self, prefill=""):
        from station.ui.screens import CartScreen
        self.login("1002")
        self.app.show(CartScreen, mode="check_out")
        self.cart = self.app.screen
        self.cart.add_other(prefill=prefill)
        self.pump()
        self.dialog = self.app.dialogs[0]
        self.text_box, self.qty_box = form_entries(self.dialog)[:2]

    def type_text(self, text):
        self.text_box.delete(0, "end")
        self.text_box.insert(0, text)
        self.pump()

    def test_empty_text_shows_nothing(self):
        self.open_other()
        self.assertEqual(suggestion_buttons(self.dialog), [])

    def test_typing_shows_matches(self):
        self.open_other()
        self.type_text("solder")
        labels = suggestion_labels(self.dialog)
        self.assertEqual(len(labels), 2)
        self.assertTrue(any(l.startswith("Soldering station") for l in labels))
        self.assertTrue(any(l.startswith("Solder, 63/37") for l in labels))

    def test_prefill_shows_matches_right_away(self):
        self.open_other(prefill="solder")
        self.assertEqual(len(suggestion_buttons(self.dialog)), 2)

    def test_at_most_three(self):
        self.open_other()
        self.type_text("a")
        self.assertLessEqual(len(suggestion_buttons(self.dialog)), 3)

    def test_matches_update_and_clear(self):
        self.open_other()
        self.type_text("solder")
        self.type_text("zzzzzz")
        self.assertEqual(suggestion_buttons(self.dialog), [])

    def test_tap_adds_catalog_item_with_typed_qty_and_closes(self):
        self.open_other()
        self.type_text("solder")
        self.qty_box.delete(0, "end")
        self.qty_box.insert(0, "3")
        button = [b for b in suggestion_buttons(self.dialog) if b.cget("text").startswith("Solder, 63/37")][0]
        button.invoke()
        self.pump()
        self.assertEqual(self.app.dialogs, [])
        self.assertEqual(len(self.cart.cart), 1)
        line = self.cart.cart[0]
        self.assertEqual(line["item"]["name"], "Solder, 63/37 rosin core")
        self.assertEqual(line["qty"], 3)
        self.assertIsNone(line["free_text"])

    def test_tap_with_bad_qty_uses_one(self):
        self.open_other()
        self.type_text("solder")
        self.qty_box.delete(0, "end")
        self.qty_box.insert(0, "abc")
        suggestion_buttons(self.dialog)[0].invoke()
        self.pump()
        self.assertEqual(self.cart.cart[0]["qty"], 1)

    def test_two_words_with_one_match_suggests(self):
        # Half the words matching is enough: "solder wire" means solder.
        self.open_other()
        self.type_text("solder wire")
        self.assertTrue(any("Solder" in b.cget("text") for b in suggestion_buttons(self.dialog)))

    def test_three_words_with_one_match_shows_nothing(self):
        self.open_other()
        self.type_text("solder banana grape")
        self.assertEqual(suggestion_buttons(self.dialog), [])

    def test_short_words_ignored(self):
        # "in" appears inside many names; it must not count as a match.
        self.open_other()
        self.type_text("banana in")
        self.assertEqual(suggestion_buttons(self.dialog), [])

    def test_nonsense_shows_nothing(self):
        self.open_other()
        self.type_text("qqqxxzz")
        self.assertEqual(suggestion_buttons(self.dialog), [])

    def test_add_to_cart_still_adds_free_text(self):
        self.open_other()
        self.type_text("solder")
        self.dialog.buttons[0].invoke()                # [0] is "Add to cart"
        self.pump()
        self.assertEqual(self.app.dialogs, [])
        self.assertEqual(self.cart.cart[0]["free_text"], "solder")
        self.assertIsNone(self.cart.cart[0]["item"])


if __name__ == "__main__":
    unittest.main()
