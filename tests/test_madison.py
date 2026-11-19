"""
The local-screenings logic, on a made-up newsletter. No network access.

    python3 -m unittest discover tests
"""

import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.argv = sys.argv[:1]

import letterboxd_app as app  # noqa: E402

REPORT = """
<p><strong>THIS WEEK (10/8/2026 - 10/14/2026)</strong></p>
<p><em>New Releases</em></p>
<p><a href="https://letterboxd.com/film/heat/">Heat</a> -
   <a href="https://www.amctheatres.com/movies/heat-1">AMC</a>, Marcus Point<br/>
   <a href="https://letterboxd.com/film/fargo/">Fargo</a> -
   <a href="https://flix.example/fargo">7p, 9:45p 10/13 at Flix Brewhouse</a></p>
<p><strong>NEXT WEEK (10/15/2026 - 10/21/2026)</strong></p>
<p><em>Repertory</em></p>
<p><a href="https://letterboxd.com/film/vertigo/">Vertigo</a> - 7p 10/16 at UW Cinematheque</p>
"""


LATER = """
<p><strong>NEXT WEEK (11/19/2026-11/25/2026)</strong></p>
<p><em><strong>New Releases</strong></em></p>
<p><strong>-<a href="https://letterboxd.com/film/club-kid/">Club Kid</a> - <a href="https://amc.example/ck">AMC</a>, Marcus Point<br>
</strong><em><strong>(Starting 11/24)<br></strong></em><strong>-<a href="https://letterboxd.com/film/hexed-2026/">Hexed</a> -
<a href="https://amc.example/hx">AMC</a>, Marcus Palace</strong></p>
<p>-<a href="https://letterboxd.com/film/wicker/">Wicker</a> - Marcus Point</p>
<p><em><strong>Repertory</strong></em></p>
<p>-Noir-Vember! (<a href="https://letterboxd.com/film/the-hitch-hiker/">The Hitch-Hiker</a>,
<a href="https://letterboxd.com/film/the-third-man/">The Third Man</a>) - <a href="https://ig.example/p">8p 11/20 at Aftershock Classic Arcade</a><br>
-<a href="https://letterboxd.com/film/dune-2021/">Dune: Part One</a> &amp; <a href="https://letterboxd.com/film/dune-part-two/">Two</a>
Double Feature - <a href="https://amc.example/dune">6p 11/21 at AMC</a><br>
-<a href="https://letterboxd.com/film/the-thing/">The Thing</a> &amp; <a href="https://letterboxd.com/film/halloween-1978/">Halloween</a> - AMC</p>
"""


class NewsletterLaterOpenings(unittest.TestCase):
    def setUp(self):
        es = app._parse_report(LATER, "https://news.example/p/r", "Screening Report 11/11/2026")
        self.by = {e["slug"]: e for e in es}

    def test_starting_subheading_dates_the_films_below_it(self):
        self.assertEqual(self.by["club-kid"]["venues"], ["AMC", "Marcus Point"])
        self.assertEqual(self.by["hexed-2026"]["venues"], ["11/24–11/25 at AMC", "11/24–11/25 at Marcus Palace"])
        self.assertEqual(self.by["hexed-2026"]["links"], {"11/24–11/25 at AMC": "https://amc.example/hx"})
        self.assertEqual(self.by["wicker"]["venues"], ["Marcus Point"])    # a new paragraph ends it
        self.assertEqual(self.by["the-thing"]["venues"], ["AMC"])          # and so does a new section

    def test_bracketed_programme_venue_is_clean(self):
        self.assertEqual(self.by["the-third-man"]["venues"], ["8p 11/20 at Aftershock Classic Arcade"])

    def test_numbered_parts_take_the_first_title(self):
        self.assertEqual(self.by["dune-part-two"]["title"], "Dune: Part Two")
        self.assertEqual(self.by["halloween-1978"]["title"], "Halloween")


class NewsletterParser(unittest.TestCase):
    def setUp(self):
        self.entries = app._parse_report(REPORT, "https://news.example/p/report", "Screening Report 10/7/2026")

    def by(self, slug):
        return next(e for e in self.entries if e["slug"] == slug)

    def test_finds_every_film_with_its_week(self):
        self.assertEqual({e["slug"] for e in self.entries}, {"heat", "fargo", "vertigo"})
        self.assertEqual(self.by("heat")["start"], "2026-10-08")
        self.assertEqual(self.by("vertigo")["week"], "Next Week")
        self.assertEqual(self.by("vertigo")["section"], "Repertory")

    def test_venues_and_their_links(self):
        heat = self.by("heat")
        self.assertEqual(heat["venues"], ["AMC", "Marcus Point"])
        self.assertEqual(heat["links"], {"AMC": "https://www.amctheatres.com/movies/heat-1"})

    def test_two_times_for_one_date_stay_together(self):
        fargo = self.by("fargo")
        self.assertEqual(fargo["venues"], ["7p, 9:45p 10/13 at Flix Brewhouse"])
        self.assertIn("7p, 9:45p 10/13 at Flix Brewhouse", fargo["links"])


class PlayingNow(unittest.TestCase):
    """A screening drops off once its showtime has passed; an undated run stays."""

    def setUp(self):
        today = datetime.date.today()
        start, end = today - datetime.timedelta(days=3), today + datetime.timedelta(days=3)
        yesterday, tomorrow = today - datetime.timedelta(days=1), today + datetime.timedelta(days=1)
        md = lambda d: f"{d.month}/{d.day}"
        base = {"section": "", "note": "", "week": "This Week", "links": {},
                "start": start.isoformat(), "end": end.isoformat(),
                "post": f"Screening Report {start.month}/{start.day}/{start.year}", "url": ""}
        self.data = {"asOf": "", "latest": None, "entries": [
            dict(base, slug="gone", title="Gone", venues=[f"7p {md(yesterday)} at Somewhere"]),
            dict(base, slug="soon", title="Soon", venues=[f"7p {md(tomorrow)} at Somewhere"]),
            dict(base, slug="running", title="Running", venues=["Marcus Point"]),
        ]}
        self._saved = (app.load_madison, app.get_index)
        app.load_madison = lambda: self.data
        app.get_index = lambda: {}

    def tearDown(self):
        app.load_madison, app.get_index = self._saved

    def test_past_screenings_drop_off(self):
        now = {x["slug"] for x in app.madison_listings()["now"]}
        self.assertEqual(now, {"soon", "running"})

    def test_regular_runs_and_dated_screenings_are_told_apart(self):
        now = {x["slug"]: x for x in app.madison_listings()["now"]}
        self.assertTrue(now["running"]["allWeek"])
        self.assertFalse(now["soon"]["allWeek"])
        self.assertEqual(now["soon"]["days"], [(datetime.date.today() + datetime.timedelta(days=1)).isoformat()])

    def test_next_showing_is_reported(self):
        soon = next(x for x in app.madison_listings()["now"] if x["slug"] == "soon")
        self.assertEqual(soon["next"], (datetime.date.today() + datetime.timedelta(days=1)).isoformat())


class WhenToCheck(unittest.TestCase):
    """From Wednesday on, until that week's issue is in."""

    def due(self, latest, today):
        saved = app.load_madison
        app.load_madison = lambda: {"latest": {"title": f"Screening Report {latest}"}}
        try:
            return app.madison_due(today)
        finally:
            app.load_madison = saved

    def test_waits_from_wednesday_until_the_issue_arrives(self):
        wed, thu = datetime.date(2026, 10, 21), datetime.date(2026, 10, 22)
        self.assertTrue(self.due("10/14/2026", wed))
        self.assertTrue(self.due("10/14/2026", thu))          # late issue: keep checking
        self.assertFalse(self.due("10/21/2026", thu))         # it's in
        self.assertFalse(self.due("10/21/2026", datetime.date(2026, 10, 27)))   # Tuesday after
        self.assertFalse(self.due("10/20/2026", wed))         # posted a day early counts


if __name__ == "__main__":
    unittest.main()
