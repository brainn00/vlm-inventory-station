import unittest

from station.search import Catalog, edit_distance, parse_query

ITEMS = [
    {"id": 1, "name": "Drill, cordless 20V", "category": "Power tools", "keywords": "dewalt", "tray_number": 1},
    {"id": 2, "name": "Soldering station", "category": "Electronics", "keywords": "iron", "tray_number": 3},
    {"id": 3, "name": "Solder, 63/37 rosin core", "category": "Electronics", "keywords": "", "tray_number": 3},
    {"id": 4, "name": "Isopropyl wipes", "category": "Shop consumables", "keywords": "ipa", "tray_number": 4},
    {"id": 5, "name": "Drill bits, cobalt set", "category": "Hand tools", "keywords": "", "tray_number": 2},
]


def ids(results):
    return [r["id"] for r in results]


class EditDistanceTest(unittest.TestCase):
    def test_basic_edits(self):
        self.assertEqual(edit_distance("drill", "drill", 2), 0)
        self.assertEqual(edit_distance("drll", "drill", 2), 1)       # insert
        self.assertEqual(edit_distance("dirll", "drill", 2), 1)      # transpose
        self.assertEqual(edit_distance("drilk", "drill", 2), 1)      # substitute

    def test_bound_stops_early(self):
        self.assertEqual(edit_distance("abc", "xyzxyz", 1), 2)


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.cat = Catalog(ITEMS)

    def test_exact_word(self):
        self.assertEqual(set(ids(self.cat.search("drill"))), {1, 5})

    def test_all_words_must_match(self):
        self.assertEqual(ids(self.cat.search("drill cordless")), [1])

    def test_typo_tolerance(self):
        self.assertIn(1, ids(self.cat.search("cordles")))       # 7 letters, 1 edit
        self.assertIn(2, ids(self.cat.search("solderign")))     # 9 letters, transpose

    def test_short_words_must_be_exact(self):
        self.assertEqual(ids(self.cat.search("ipx")), [])

    def test_partial_word(self):
        self.assertIn(2, ids(self.cat.search("solder")))

    def test_keywords_and_category_searched(self):
        self.assertEqual(ids(self.cat.search("dewalt")), [1])
        self.assertEqual(set(ids(self.cat.search("electronics"))), {2, 3})

    def test_exact_ranks_above_typo(self):
        # "soldering" exactly matches item 2; item 3 only by typo/prefix.
        self.assertEqual(ids(self.cat.search("soldering"))[0], 2)

    def test_tray_filter(self):
        self.assertEqual(ids(self.cat.search("drill tray:2")), [5])
        self.assertEqual(set(ids(self.cat.search("tray:3"))), {2, 3})

    def test_category_filter(self):
        self.assertEqual(ids(self.cat.search("drill cat:power")), [1])

    def test_search_any_ranks_by_words_matched(self):
        self.assertEqual(self.cat.search("orange cordless drill"), [])
        found = ids(self.cat.search_any("orange cordless drill"))
        self.assertEqual(found[0], 1)            # 2 words matched
        self.assertIn(5, found)                  # 1 word matched

    def test_search_any_prefers_full_match(self):
        self.assertEqual(ids(self.cat.search_any("drill cordless")), [1])

    def test_search_any_ranks_exact_words_above_typos(self):
        # "wire" is one typo from "wipe", but "solder" matches exactly.
        found = ids(self.cat.search_any("solder wire"))
        self.assertIn(found[0], (2, 3))
        self.assertEqual(found[-1], 4)

    def test_parse_query(self):
        self.assertEqual(parse_query("LED tray:20 cat:tools"), (["led"], 20, "tools"))


if __name__ == "__main__":
    unittest.main()
