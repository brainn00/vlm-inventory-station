"""Typo-tolerant catalog search.

The whole catalog is held in memory and searched on every keystroke. A few
hundred items search instantly.

Rules (ported from inv-tui's fuzzy.go, which follows Meilisearch):

* Every typed word must match something.
* A word matches if it appears exactly inside the item's text.
* If not, a word of 4 to 7 letters may differ by one edit, and a word of
  8 or more letters by two. An edit is one inserted, deleted, wrong, or
  swapped letter. "drll" finds "drill".
* A typed word may also match the start of a longer word ("solder" finds
  "soldering").
* Items where every word matched exactly rank above typo matches.

Filters can sit anywhere in the query:
    tray:14     only items in tray 14
    cat:tools   only items whose category contains "tools"
"""

import re

_WORD = re.compile(r"[a-z0-9]+")


def words(text):
    """Lowercase words in text. "Kapton tape, 1 in" -> kapton, tape, 1, in."""
    return _WORD.findall(str(text).lower())


def max_edits(term_len):
    if term_len < 4:
        return 0
    if term_len < 8:
        return 1
    return 2


def edit_distance(a, b, bound):
    """Optimal string alignment distance, or bound + 1 once it exceeds bound."""
    la, lb = len(a), len(b)
    if abs(la - lb) > bound:
        return bound + 1
    prev2 = [0] * (lb + 1)
    prev = list(range(lb + 1))
    cur = [0] * (lb + 1)
    for i in range(1, la + 1):
        cur[0] = i
        row_min = i
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d = min(d, prev2[j - 2] + 1)
            cur[j] = d
            row_min = min(row_min, d)
        if row_min > bound:
            return bound + 1
        prev2, prev, cur = prev, cur, prev2
    return prev[lb]


def fuzzy_match(term, words):
    bound = max_edits(len(term))
    if bound == 0:
        return False
    for w in words:
        if len(w) < len(term) - bound:
            continue
        # A long word may match on its first letters.
        if len(w) > len(term) and edit_distance(term, w[: len(term)], bound) <= bound:
            return True
        if edit_distance(term, w, bound) <= bound:
            return True
    return False


def parse_query(query):
    """Split a query into plain terms and filters."""
    terms, tray, cat = [], None, None
    for token in query.lower().split():
        if token.startswith(("tray:", "bin:")):
            value = token.split(":", 1)[1]
            if value.isdigit():
                tray = int(value)
        elif token.startswith("cat:"):
            cat = token.split(":", 1)[1] or None
        else:
            terms.extend(_WORD.findall(token))
    return terms, tray, cat


class Catalog:
    """In-memory index over catalog items.

    items: iterable of mappings with id, name, category, keywords, tray_number.
    """

    def __init__(self, items):
        self.entries = []
        for item in items:
            item = dict(item)
            text = " ".join(
                str(part)
                for part in (
                    item.get("name", ""),
                    item.get("category", ""),
                    item.get("keywords", ""),
                    f"tray {item['tray_number']}" if item.get("tray_number") is not None else "",
                )
            ).lower()
            self.entries.append((item, text, _WORD.findall(text)))

    def search(self, query, limit=None):
        terms, tray, cat = parse_query(query)
        results = []
        for item, text, words in self.entries:
            if tray is not None and item.get("tray_number") != tray:
                continue
            if cat is not None and cat not in str(item.get("category", "")).lower():
                continue
            exact_hits = 0
            matched = True
            for term in terms:
                if term in text:
                    exact_hits += 1
                elif not fuzzy_match(term, words):
                    matched = False
                    break
            if not matched:
                continue
            name = str(item.get("name", "")).lower()
            all_exact = exact_hits == len(terms)
            name_starts = bool(terms) and name.startswith(terms[0])
            # Lower sorts first: all-exact, then name starts with the first
            # term, then alphabetical.
            results.append(((not all_exact, not name_starts, name), item))
        results.sort(key=lambda r: r[0])
        found = [item for _, item in results]
        return found[:limit] if limit else found

    def search_any(self, query, limit=None, min_hits=1):
        """Items matching any typed word, most words matched first.

        Used by the review queue. "orange high temp tape" finds nothing with
        search() because no item has every word, but "tape" alone finds
        Kapton tape, which is the likely match.

        min_hits is how many distinct typed words an item must match when no
        item matches them all. The default of 1 keeps any partial match.
        """
        terms = parse_query(query)[0]
        exact = self.search(query, limit=limit)
        if exact or not terms:
            return exact
        text_of = {id(item): text for item, text, _ in self.entries}
        scored = {}
        for term in dict.fromkeys(terms):
            for item in self.search(term):
                key = id(item)
                hits, exact, _ = scored.get(key, (0, 0, item))
                # An exact word beats a typo match: "wire" is one letter from
                # "wipe", but "solder wire" should suggest solder first.
                scored[key] = (hits + 1, exact + (term in text_of[key]), item)
        kept = [s for s in scored.values() if s[0] >= min_hits]
        ordered = sorted(kept, key=lambda s: (-s[0], -s[1], str(s[2].get("name", "")).lower()))
        found = [s[2] for s in ordered]
        return found[:limit] if limit else found
