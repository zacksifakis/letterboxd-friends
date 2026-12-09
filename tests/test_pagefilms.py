"""Matching films on a web page, on a made-up programme. No network access."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import letterboxd_pagefilms as pf  # noqa: E402

FILMS = {"poison-1991": ("Poison", "1991", 30), "poison-2024": ("Poison", "2024", 2), "home-2026": ("Home", "2026", 3),
         "clayface": ("Clayface", "2026", 6), "the-odyssey": ("The Odyssey", "1997", 3),
         "the-odyssey-2026": ("The Odyssey", "2026", 89), "fjord-2026": ("Fjord", "2026", 40),
         "i-was-born-but": ("I Was Born, But...", "1932", 2)}
IX = {"films": FILMS, "tt2slug": {},
      "by_title": {"οδυσσεια": ["the-odyssey", "the-odyssey-2026"], "φιορδ": ["fjord-2026"],
                   "αλλα": ["i-was-born-but"], "clayface": ["clayface"],
                   "poison": ["poison-1991", "poison-2024"], "home": ["home-2026"]},
      "recent": [(pf.sounds("Clayface", False), "clayface")]}


class Matching(unittest.TestCase):
    def test_greek_title_picks_the_newest_film(self):
        self.assertEqual(pf.match_line("Οδύσσεια", IX, listing=True), ("the-odyssey-2026", "greek title"))

    def test_old_films_sharing_a_greek_title_go_by_sources_then_viewers(self):
        films = {"the-devils": ("The Devils", "1971", 79), "the-demoniacs": ("The Demoniacs", "1974", 7)}
        ix = {"films": films, "tt2slug": {}, "recent": [],
              "by_title": {"οι δαιμονισμενεσ": ["the-devils", "the-demoniacs", "the-devils", "the-devils"]}}
        self.assertEqual(pf.match_line("Οι Δαιμονισμένες (Επανέκδοση σε 4Κ)", ix, listing=True)[0], "the-devils")

    def test_a_bracketed_english_title_names_the_film(self):
        films = {"the-wolfman": ("The Wolfman", "2010", 20), "the-wolf-man-1941": ("The Wolf Man", "1941", 35)}
        ix = {"films": films, "tt2slug": {}, "recent": [],
              "by_title": {"ο λυκανθρωποσ": ["the-wolf-man-1941", "the-wolfman", "the-wolf-man-1941"]}}
        self.assertEqual(pf.match_line("Ο Λυκάνθρωπος (Wolfman)", ix, listing=True)[0], "the-wolfman")
        self.assertEqual(pf.match_line("Ο Λυκάνθρωπος", ix, listing=True)[0], "the-wolf-man-1941")

    def test_old_films_sharing_an_english_title_go_by_viewers(self):
        films = {"sherlock-holmes-1932": ("Sherlock Holmes", "1932", 7),
                 "sherlock-holmes-2009": ("Sherlock Holmes", "2009", 52)}
        ix = {"films": films, "tt2slug": {}, "recent": [], "by_title": {"sherlock holmes": [
            "sherlock-holmes-1932", "sherlock-holmes-2009", "sherlock-holmes-1932"]}}
        self.assertEqual(pf.match_line("Sherlock Holmes", ix, listing=True)[0], "sherlock-holmes-2009")

    def test_a_printed_year_wins(self):
        self.assertEqual(pf.match_line("Οδύσσεια (1997)", IX)[0], "the-odyssey")

    def test_english_title_spelled_in_greek(self):
        self.assertEqual(pf.match_line("Κλέι Φέις", IX, listing=True), ("clayface", "spelled in Greek"))
        self.assertIsNone(pf.match_line("Κλέι Φέις", IX))        # only trusted in a programme

    def test_the_details_line_year_decides(self):
        # "POISON" over "USA | 1991 | 35mm | 85 min." is Haynes's, not the 2024 film
        self.assertEqual(pf.match_line("POISON", IX, listing=True, year="1991")[0], "poison-1991")
        self.assertIsNone(pf.match_line("Clayface", IX, listing=True, year="1966"))

    def test_menu_words_are_not_films(self):
        self.assertIsNone(pf.match_line("Home", IX))
        self.assertIsNone(pf.match_line("Contact", IX))

    def test_ordinary_words_are_not_films(self):
        self.assertIsNone(pf.match_line("Άλλα", IX))              # an old film's title, used as a word
        self.assertIsNone(pf.match_line("(Ντοκιμαντέρ)", IX))



class PastedList(unittest.TestCase):
    def test_list_items(self):
        items = pf.list_items("1. Psycho (1960)\n- Clayface\n\u2022 The Substance, 2024\n"
                              "Aftersun \u2605\u2605\u2605\u2605\u00bd\nIn the Mood for Love 2000\n1917")
        self.assertEqual([(t, y) for t, y, _ in items],
                         [("Psycho", "1960"), ("Clayface", None), ("The Substance", "2024"),
                          ("Aftersun", None), ("In the Mood for Love", "2000"), ("1917", None)])

    def test_numbered_without_dots(self):
        items = pf.list_items("# Movie\n1 Avengers: Doomsday\n2 Dune: Part Three\n3 Motor City\n4 Clayface")
        self.assertEqual([t for t, _, _ in items], ["Avengers: Doomsday", "Dune: Part Three", "Motor City", "Clayface"])
        # Not numbered: titles that start with a number keep it.
        items = pf.list_items("1917\n28 Years Later\n12 Angry Men")
        self.assertEqual([t for t, _, _ in items], ["1917", "28 Years Later", "12 Angry Men"])

    def test_table_rows(self):
        items = pf.list_items("Rank\tTitle\tYear\n1\tPsycho\t1960\n2\tAftersun\t2022\n3\tClayface\t2026")
        self.assertEqual([(t, y) for t, y, _ in items], [("Psycho", "1960"), ("Aftersun", "2022"), ("Clayface", "2026")])

    def test_one_line(self):
        self.assertEqual([t for t, _, _ in pf.list_items("Past Lives, Aftersun, Lady Bird")],
                         ["Past Lives", "Aftersun", "Lady Bird"])
        self.assertEqual([t for t, _, _ in pf.list_items("Clayface; Wicker")], ["Clayface", "Wicker"])
        self.assertEqual(pf.list_items("Psycho, 1960")[0][:2], ("Psycho", "1960"))      # a year, not a second film


class Showtimes(unittest.TestCase):
    def test_greek_day_prefix(self):
        # cinema-her.com writes "ΣαΚυ1630": 16:30 on Saturday and Sunday
        for line in ["Τάλως ΠεΣαΚυ1710", "Τεχνόπολις Πε2100", "Κορνάρος 1800", "7:30 pm"]:
            self.assertTrue(pf.TIME.search(line), line)
        for line in ["Πε 22/10", "Τερατο-Μία", "tt1234567"]:
            self.assertFalse(pf.TIME.search(line), line)


class MixedAlphabets(unittest.TestCase):
    def test_latin_lookalikes_in_greek(self):
        # Greek sites sometimes type a Latin H or M: read it as the Greek letter
        self.assertEqual(pf.norm("H Σκιά του Πατέρα μου"), pf.norm("Η Σκιά του Πατέρα μου"))
        self.assertEqual(pf.norm("Mποϊούνα"), pf.norm("Μποϊούνα"))
        self.assertEqual(pf.norm("Ο Tad και το Μαγικό Λυχνάρι"), "ο tad και το μαγικο λυχναρι")
        self.assertEqual(pf.norm("Coyote VS Acme"), "coyote vs acme")

class PastPages(unittest.TestCase):
    def test_past_day_pages(self):
        import datetime
        import letterboxd_pagecheck as pc
        t = datetime.date(2026, 12, 9)
        self.assertTrue(pc.past("https://www.athinorama.gr/tv/programma/20261104", t))
        self.assertFalse(pc.past("www.athinorama.gr/tv/programma/20261209", t))
        self.assertFalse(pc.past("https://www.athinorama.gr/tv/programma/simera/", t))
        self.assertFalse(pc.past("https://cinema-her.com/", t))

class Venues(unittest.TestCase):
    def test_cinema_names_are_not_films(self):
        lines = ["Πε 19/11", "Αγώνες Πείνας", "Τεχνόπολις 2000", "Τάλως 2110", "Οι Δαιμονισμένες",
                 "Τεχνόπολις 2245", "Τάλως υπότ: 2000", "Κάτι Άλλο", "Τεχνόπολις μτγλτ: 1800", "Τάλως 1900"]
        v = pf.venue_names(lines)
        self.assertTrue(pf.is_venue("Τεχνόπολις", v))
        self.assertTrue(pf.is_venue("Τάλως υπότ:", v))
        self.assertFalse(pf.is_venue("Οι Δαιμονισμένες", v))

    def test_greek_spelling_of_english_title(self):
        import difflib
        a, b = pf.sounds("Γουάιλντ Χορς Νάιν", True), pf.sounds("Wild Horse Nine", False)
        self.assertGreaterEqual(difflib.SequenceMatcher(None, a, b).ratio(), 0.88)
        self.assertEqual(pf.sounds("Clayface", False), pf.sounds("Κλέι Φέις", True))


if __name__ == "__main__":
    unittest.main()
