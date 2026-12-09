"""
Films on any web page — a cinema's programme, a festival lineup, a "new this
month" article — matched to Letterboxd so the app can rank them by how many of
the people you follow have seen them.

Films are recognised by, in order:
  - links to Letterboxd film pages or to IMDb titles,
  - their English title, or their Greek title (athinorama, filmy.gr, IMDb's
    Greek titles, Letterboxd), as a line of the page,
  - for an English title spelled out in Greek letters ("Κλέι Φέις" →
    Clayface), a sound-alike match against recent films.

When a title fits several films (Οδύσσεια), a year printed next to it wins,
otherwise the most recent film — a programme is nearly always current films.
Pages whose robots.txt asks tools to stay away are not read.
"""

import os
import re
import sys
import time
import html as htmlmod
import difflib
import unicodedata
import urllib.parse
import urllib.robotparser

HOME = os.path.expanduser("~")
sys.path.insert(0, os.path.join(HOME, "Desktop"))

UA = "letterboxd-friends (personal project)"
BLOCK = r"</?(?:p|div|br|li|tr|td|th|h\d|section|article|dd|dt|table|ul|ol|header|footer)\b[^>]*>"
# A time may have Greek day letters stuck to it: "ΣαΚυ1630" is 16:30 on Saturday and Sunday.
TIME = re.compile(r"(?:\b|(?<=[Ͱ-Ͽ]))(?:[01]?\d|2[0-3])[:.]?[0-5]\d\b|\b\d{1,2}(?::\d\d)?\s*[ap]\.?m\b", re.I)
GREEK = re.compile("[Ͱ-Ͽἀ-῿]")


# ------------------------------------------------------------------ reading

class PageError(Exception):
    pass


def allowed(url):
    parts = urllib.parse.urlsplit(url)
    rp = urllib.robotparser.RobotFileParser()
    # Read it ourselves, with our user agent: Python's default one gets refused
    # by some sites, and a refusal would wrongly count as "keep out".
    import requests
    try:
        r = requests.get(f"{parts.scheme}://{parts.netloc}/robots.txt", headers={"User-Agent": UA}, timeout=15)
    except Exception:
        return True                       # no robots.txt to honour
    if r.status_code != 200 or "<html" in r.text[:500].lower():
        return True
    rp.parse(r.text.splitlines())
    return rp.can_fetch(UA, url)


def fetch(url):
    import requests
    if not re.match(r"https?://", url):
        url = "https://" + url
    if not allowed(url):
        raise PageError("that site's robots.txt asks automated tools not to read this page")
    for attempt in range(2):                   # small sites (cinema-her.com) are often slow: one more try
        try:
            r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en, el;q=0.8"}, timeout=25)
            break
        except Exception as e:
            if attempt:
                raise PageError(f"couldn't load the page ({type(e).__name__})")
            time.sleep(5)
    if r.status_code != 200:
        raise PageError(f"the site answered HTTP {r.status_code}")
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    return r.url or url, r.text                 # where it ended up: texnopolis.net → www.texnopolis.net


def page_lines(page):
    page = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", page, flags=re.S | re.I)
    page = re.sub(BLOCK, "\n", page, flags=re.I)
    text = htmlmod.unescape(re.sub(r"<[^>]+>", " ", page))
    return [re.sub(r"\s+", " ", l).strip() for l in text.split("\n") if l.strip()]


# --------------------------------------------------------------- matching

# Latin capitals that look like Greek ones. Greek sites sometimes type them by
# mistake ("H Σκιά", "Mποϊούνα"); in Greek text they're read as the Greek letter.
_LOOKALIKE = str.maketrans("ABEHIKMNOPTXYZ", "ΑΒΕΗΙΚΜΝΟΡΤΧΥΖ")


def norm(s):
    if GREEK.search(s):
        s = " ".join(w.translate(_LOOKALIKE) if GREEK.search(w) or len(w) == 1 else w for w in s.split())
    s = unicodedata.normalize("NFD", s.lower().replace("&", " and ").replace("ς", "σ"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(re.findall(r"\w+", s))


_GR = [("γι", "i"), ("ου", "u"), ("ει", "i"), ("οι", "i"), ("υι", "i"), ("αι", "e"), ("αυ", "av"), ("ευ", "ev"),
       ("ντ", "d"), ("μπ", "b"), ("γκ", "g"), ("γγ", "g"), ("τσ", "ts"), ("τζ", "dz")]
_GR1 = dict(zip("αβγδεζηθικλμνξοπρστυφχψω", ["a", "v", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n",
                                            "ks", "o", "p", "r", "s", "t", "i", "f", "h", "ps", "o"]))
_EN = [("ph", "f"), ("th", "t"), ("ck", "k"), ("qu", "kv"), ("q", "k"), ("x", "ks"), ("w", "u"),
       ("ee", "i"), ("ea", "i"), ("oo", "u"), ("ou", "u"), ("ay", "ei"), ("ai", "ei"), ("ey", "ei"),
       ("y", "i"), ("j", "dz")]


def _en_word(s):
    s = s.replace("aw", "o")                    # "Paw" as Greek writes it: Πο
    s = re.sub(r"c(?=[eiy])", "s", s)
    s = s.replace("c", "k")
    s = re.sub(r"a([bdfgklmnprstvz])e$", r"ei\1", s)     # face → feis
    s = re.sub(r"i([bdfgklmnprstvz])e$", "a\x01\\1", s)  # time → taim (kept apart from "ai" → "ei")
    for a, b in _EN:
        s = s.replace(a, b)
    if len(s) > 3:
        s = re.sub(r"e$", "", s)                # silent final e ("horse"; not "the")
    s = s.replace("\x01", "i")
    return s.replace("nt", "d").replace("mp", "b")         # as Greek spells them: ντ, μπ


def sounds(s, greek):
    """A rough pronunciation key, so 'Κλέι Φέις' and 'Clayface' land close together."""
    if greek:                                    # "Κλέι": é and ι said apart, as in "clay"
        s = re.sub(r"([έάό])ι", lambda m: {"έ": "εj", "ά": "αj", "ό": "οj"}[m.group(1)], s.lower())
        s = re.sub(r"(^|\s)γου(?=[αεηιοωάέήίόώ])", r"\1ου", s)     # "Γουάιλντ": Greek's English w
    if greek:
        s = norm(s).replace(" ", "")
        for a, b in _GR:
            s = s.replace(a, b)
        s = "".join(_GR1.get(c, c) for c in s)
    else:
        s = "".join(_en_word(w) for w in norm(s).split())       # word by word, so "nine" ends where it ends
    s = s.replace("j", "i").replace("z", "s").replace("h", "").replace("v", "b")   # β is b or v
    return re.sub(r"(.)\1+", r"\1", s)


_index = {"at": 0, "data": None}


def index():
    """{normalized title: [slug]} for English and Greek titles, plus lookups. Rebuilt hourly."""
    if _index["data"] and time.time() - _index["at"] < 3600:
        return _index["data"]
    import letterboxd_greek_titles as gt
    films = gt.films()
    by_title, tt2slug = {}, {}
    for slug, (title, year, _) in films.items():
        if norm(title):
            by_title.setdefault(norm(title), []).append(slug)
    for slug, (el, _) in gt.resolve_all().items():
        by_title.setdefault(norm(el), []).append(slug)
    for slug, els in gt.greek_hints().items():
        for el in els:
            by_title.setdefault(norm(el), []).append(slug)
    ids = gt._load(gt.IMDB_IDS, {})
    for slug, tt in ids.items():
        if tt:
            tt2slug[tt] = slug
    for tt, el in gt.imdb_greek().items():
        by_title.setdefault(norm(el), []).append(tt2slug.get(tt, "imdb:" + tt))
    this_year = time.localtime().tm_year
    recent_films = [(slug, t) for slug, (t, y, _) in films.items() if y.isdigit() and int(y) >= this_year - 1]
    recent = [(sounds(t, False), slug) for slug, t in recent_films]
    recent_heads = [(norm(head(t)), sounds(head(t), False), slug) for slug, t in recent_films if norm(head(t))]
    _index.update(at=time.time(), data={"films": films, "by_title": by_title, "tt2slug": tt2slug,
                                        "recent": recent, "recent_heads": recent_heads})
    return _index["data"]


def head(title):
    """The part of a title before '&', ':' or a dash — 'Minions' of 'Minions & Monsters'."""
    return re.split(r"\s*(?:&|:|\s[-–]\s|\band\b|\bκαι\b)\s*", title, maxsplit=1)[0]


def _pick(cands, films, hint_year=None, greek=False):
    """
    One film out of several with the same title: a printed year; else a current
    release (the newest); else, for a Greek title, the film more title sources
    give that name ("Οι Δαιμονισμένες" is Russell's The Devils, 1971, more than
    The Demoniacs, 1974), and for an English one the film more friends saw
    (Sherlock Holmes, 2009, not 1932).
    """
    sources = {c: cands.count(c) for c in cands}
    cands = list(sources)
    known = [c for c in cands if c in films]
    if hint_year:
        exact = [c for c in known if films[c][1] == hint_year]
        if exact:
            return exact[0]
    new = [c for c in known if _recent(c, films, 1)]
    if new:
        return max(new, key=lambda c: (films[c][1] or "0", films[c][2]))
    if known:
        if greek:
            return max(known, key=lambda c: (sources[c], films[c][2], films[c][1] or "0"))
        return max(known, key=lambda c: (films[c][2], sources[c], films[c][1] or "0"))
    return cands[0]


LABELS = re.compile(r"^(εισιτηρια|ωρεσ προβολων|προβολεσ|πρεμιερα|προσεχωσ|τρειλερ|trailer|tickets?|showtimes|"
                    r"book now|buy tickets|αγοραστε.*|περισσοτερα|δειτε περισσοτερα|more info|απορρητο|"
                    r"coming soon|now showing|now playing|today|tonight|this week|movies|cinemas|kids.? movies|"
                    r"open.air cinemas|παιζονται τωρα|σημερα|ταινιεσ|κινηματογραφοι|παιδικεσ ταινιεσ|"
                    r"home|contact|contact us|about|about us|menu|search|login|log in|events|calendar|news|"
                    r"map|donate|support|visit|schedule|archive|press|faq|tickets and passes)$")


INLINE = re.compile(r"([^()]{2,120}?)\s*\([^()]{2,60}?,\s*((?:18|19|20)\d\d)\s*,\s*\d{1,3}\s*min\.?\)")
DETAILS = re.compile(r"^\(?[^()]{0,60}\b(18|19|20)\d\d\b[^()]{0,60}\b(\d{2,3}\s*min|35mm|16mm|DCP|digital)"
                     r"|\|\s*(18|19|20)\d\d\s*\||^(18|19|20)\d\d\s*[|,·]", re.I)
COUNT = re.compile(r"\s*[·|-]?\s*\d+\s+(?:cinemas?|theaters?|theatres?|screens?|venues?|showtimes?|movies?|films?|"
                   r"αίθουσες|αίθουσα|σινεμά|κινηματογράφοι|κινηματογράφους|προβολές|ταινίες)\s*$", re.I)


def is_label(line):
    """Buttons, headings and footers that happen to share a film's title."""
    l = norm(COUNT.sub("", line))
    return bool(LABELS.match(l)) or bool(re.search(r"©|cookie", line, re.I)) or \
        bool(re.search(r"αιθουσα\s*(\d|[α-ω]\b)", l))


def _recent(slug, films, years=2):
    y = films.get(slug, ("", "", 0))[1]
    return y.isdigit() and int(y) >= time.localtime().tm_year - years


def _bare_title(t):
    """'The Wolfman' → 'wolfman': for comparing a bracketed English title with a film's."""
    return re.sub(r"^(?:the|a|an)\s+", "", norm(t))


def match_line(line, ix, listing=False, year=None):
    """
    (slug or 'imdb:tt…', how) for a line that is a film's title, else None.
    `listing` says the line is followed by showtimes or a details line, as in a
    programme: then one-word and sound-alike matches are trusted; elsewhere a
    one-word line ("Home", "Contact") isn't taken for a film. `year` is the
    year printed in that details line ("Canada | 1992 | 35mm"): the film must
    be from that year.
    """
    if not 2 <= len(line) <= 90 or len(line.split()) > 14 or line.startswith("(") or is_label(line):
        return None
    m = re.search(r"\((\d{4})\)|\b(19\d\d|20\d\d)\b", line)
    hint = year or ((m.group(1) or m.group(2)) if m else None)
    line = COUNT.sub("", line).strip()             # "Clayface 52 cinemas" → "Clayface"
    bare = re.sub(r"\(.*?\)|\[.*?\]|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\b(19|20)\d\d\b", " ", line).strip(" -–:·|")
    for text in (line, bare):
        key = norm(text)
        hit = ix["by_title"].get(key) if key else None
        if hit:
            # "Ο Λυκάνθρωπος (Wolfman)": a bracketed English title says which of the films it is.
            said = {_bare_title(p) for p in re.findall(r"\(([^()]*[A-Za-z][^()]*)\)", line)} - {""}
            named = [c for c in dict.fromkeys(hit) if c in ix["films"] and _bare_title(ix["films"][c][0]) in said]
            slug = named[0] if len(named) == 1 else _pick(hit, ix["films"], hint, greek=bool(GREEK.search(text)))
            if hint and slug in ix["films"] and ix["films"][slug][1].isdigit() \
                    and abs(int(ix["films"][slug][1]) - int(hint)) > 1:
                return None                     # the page says another year: some other film of that name
            if len(key.split()) == 1 and not listing and not hint:
                return None
            if len(key.split()) == 1 and slug.startswith("imdb:"):
                return None
            return slug, "greek title" if GREEK.search(text) else "title"
    # Half-translated titles: "Minions & Τέρατα", "Paw Patrol: Κουτάβια και Δεινόσαυροι",
    # or the same spelled in Greek ("Μίνιον & Τέρατα"). The first part names the
    # film; it's matched against the first part of recent films' titles.
    first = head(bare)
    if first != bare and len(norm(first)) >= 5:
        f = norm(first)
        exact = [sl for h, _, sl in ix["recent_heads"] if h == f]
        if exact and not GREEK.search(first):
            return _pick(exact, ix["films"], hint), "title (first part)"
        if listing and GREEK.search(first):
            # "Αγώνες Πείνας: Η Ανατολή του Θερισμού": the series is a film we know
            # by its Greek title (The Hunger Games), so it's that series' new film.
            series = {norm(head(ix["films"][c][0])) for c in ix["by_title"].get(f, []) if c in ix["films"]}
            sequel = list(dict.fromkeys(sl for h, _, sl in ix["recent_heads"]
                                        if h in series and norm(ix["films"][sl][0]) not in series))
            if len(sequel) == 1:
                return sequel[0], "series named in Greek"
            key = sounds(first, True)
            best = max(((difflib.SequenceMatcher(None, key, k).ratio(), sl) for _, k, sl in ix["recent_heads"]
                        if abs(len(k) - len(key)) <= 2), default=(0, None))
            if best[0] >= 0.88:
                return best[1], "spelled in Greek"
    if listing and GREEK.search(bare) and len(norm(bare)) >= 4:
        key = sounds(bare, True)
        best = max(((difflib.SequenceMatcher(None, key, k).ratio(), s) for k, s in ix["recent"]
                    if abs(len(k) - len(key)) <= 3), default=(0, None))
        need = 1.0 if len(key) < 5 else 0.88
        if best[0] >= need:
            return best[1], "spelled in Greek"
    return None


def athinorama_cards(page):
    """athinorama.gr's TV and cinema listings: each film's Greek title, original
    title, year, and channel and time (or venue), straight from its card."""
    out, seen = [], set()
    # The page opens with a banner of featured films; the schedule proper comes
    # after the day's date heading (the "guide list"). Only that is read.
    guide = re.search(r'<div class="(?:sticky-breaker-title|guide-list)', page)
    if guide:
        page = page[guide.start():]
    for m in re.finditer(r'<a href="(/(?:tv|cinema)/movie/[^"]+)"[^>]*>([^<]{2,120})</a>', page):
        href, greek = m.group(1), htmlmod.unescape(m.group(2)).strip()
        if href in seen:
            continue
        seen.add(href)
        win = page[m.end():m.end() + 1500]
        nxt = re.search(r'<a href="/(?:tv|cinema)/movie/', win)
        win = win[:nxt.start()] if nxt else win            # stop at the next film's card
        orig = re.search(r'original-title[^>]*>\s*<span>(.*?)</span>', win, re.S)
        when = re.search(r'<span class="channel">(.*?)</span>\s*<span class="time">(.*?)</span>', win, re.S)
        details = re.sub(r"<p\b.*?</p>", " ", win, flags=re.S)          # not the plot ("…του έτους 2035")
        year = re.search(r"\b(19[1-9]\d|20[0-3]\d)\b", re.sub(r"<[^>]+>", " ", details))
        if year and int(year.group(1)) > time.localtime().tm_year + 1:
            year = None
        out.append({"href": href, "greek": greek, "original": htmlmod.unescape(orig.group(1)).strip() if orig else "",
                    "year": year.group(1) if year else None,
                    "when": " ".join(htmlmod.unescape(x).strip() for x in when.groups()) if when else ""})
    return out


def match_card(c, ix):
    """(slug, how) for one athinorama card: titles and year together, else Letterboxd's search."""
    films, by = ix["films"], ix["by_title"]
    greek_hits = set(by.get(norm(c["greek"]), [])) if c["greek"] else set()
    orig_hits = set(by.get(norm(c["original"]), [])) if c["original"] and c["original"] != c["greek"] else set()
    both = greek_hits & orig_hits
    for pool, how in ((both, "both titles"), (orig_hits, "original title"), (greek_hits, "greek title")):
        known = [x for x in pool if x in films]
        if c["year"]:
            known = [x for x in known if films[x][1] and abs(int(films[x][1]) - int(c["year"])) <= 1]
        if known:                               # several: the most watched (TV shows old films too)
            return max(known, key=lambda x: films[x][2]), how
    if not c["year"] and c.get("href"):          # the film's own page has the year
        try:
            _, page = fetch("https://www.athinorama.gr" + c["href"])
            y = re.search(r'class="year">\s*(\d{4})', page)
            c["year"] = y.group(1) if y else None
        except Exception:
            pass
    for q in filter(None, (c["original"], c["greek"])):
        hit = letterboxd_search(q, c["year"], any_year=not c["year"])
        if hit:
            SEARCHED[hit[0]] = hit
            return hit[0], "Letterboxd search"
    return None


def venue_names(lines):
    """Cinema names a listing puts before its times ("Τεχνόπολις 2030 2230",
    "Κορνάρος 1815", "Τάλως υπότ: 2000"): the words before a time, three times or more."""
    seen = {}
    for l in lines:
        m = TIME.search(l)
        if not m:
            continue
        head = re.sub(r"(?:\s+\S+:)+\s*$", "", l[:m.start()]).strip(" :-–|,")
        if head and len(head.split()) <= 3 and not re.search(r"\d", head):
            seen[norm(head)] = seen.get(norm(head), 0) + 1
    return {v for v, n in seen.items() if n >= 3 and v}


def is_venue(line, venues):
    return bool(venues) and norm(re.sub(r"(?:\s+\S+:)+\s*$", "", line).strip(" :")) in venues


def _title_like(line, site_words):
    return 3 <= len(line) <= 60 and len(line.split()) <= 10 and not TIME.search(line) \
        and not re.search(r"\d{3,4}\b|www\.|https?:", line) and not line.endswith(".") \
        and not line.startswith("(") and not is_label(line) and not set(norm(line).split()) <= site_words


def films_on(url, limit=1000, cross_check=True):
    """{"url", "title", "films": [...], "unmatched": [...]} for a web page."""
    url, page = fetch(url)
    ix = index()
    found, order = {}, []
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    title = htmlmod.unescape(title.group(1).strip()) if title else url

    if "athinorama.gr" in urllib.parse.urlsplit(url).netloc:
        cards = athinorama_cards(page)
        if cards:
            films, unmatched = [], []
            for c in cards:
                hit = match_card(c, ix)
                if hit and hit[0] not in found:
                    found[hit[0]] = {"key": hit[0], "how": hit[1], "times": [c["when"]] if c["when"] else [],
                                     "text": c["greek"] + (f" ({c['original']})" if c["original"] and c["original"] != c["greek"] else "")}
                    films.append(found[hit[0]])
                elif not hit:
                    unmatched.append(c["greek"])
            return {"url": url, "title": title, "films": films, "links": {}, "unmatched": unmatched,
                    "checkedWith": None}

    def add(key, how, text, times=None):
        if key not in found:
            found[key] = {"key": key, "how": how, "text": text, "times": []}
            order.append(key)
        if times:
            found[key]["times"] = list(dict.fromkeys(found[key]["times"] + times))[:6]

    for slug in re.findall(r"letterboxd\.com/film/([a-z0-9-]+)/", page):
        add(slug, "Letterboxd link", "")
    for tt in re.findall(r"imdb\.com/title/(tt\d+)", page):
        add(ix["tt2slug"].get(tt, "imdb:" + tt), "IMDb link", "")

    lines = page_lines(page)
    venues = venue_names(lines)
    unmatched, times_of, coming = [], {}, []
    page_title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    site_words = set(norm(htmlmod.unescape(page_title.group(1))).split()) if page_title else set()
    searched = [0]
    for i, line in enumerate(lines):
        # notes in brackets ("(Ντοκιμαντέρ)", "(μτγλτ)") can sit between a title and its times
        nxt = [l for l in lines[i + 1:i + 6] if not (l.startswith("(") and l.endswith(")"))]
        # A details line right under a title — "Canada | 1992 | 35mm | 100 min.",
        # "(Švankmajer, 1992, 17 min.)" — gives the film's year.
        details = next((l for l in lines[i + 1:i + 3] if DETAILS.search(l)), None)
        year = re.search(r"\b(18\d\d|19\d\d|20\d\d)\b", details).group(1) if details else None
        # The showtimes are the lines under the title, up to the first line
        # that isn't one — usually the next film's title. A couple of other
        # lines (a genre, a rating) may come before them.
        after = []
        for j, l in enumerate(nxt[:8]):
            if TIME.search(l) and "©" not in l and l != details and not match_line(l, ix):
                after.append(l)
            elif after or j >= 2:
                break
        after = after[:6]
        listing = (bool(after) and bool(nxt) and nxt[0] in after) or bool(year)
        if is_venue(line, venues):
            continue                            # "Τάλως", "Τεχνόπολις υπότ:": a cinema, not a film
        if any(upcoming(l) for l in [line] + after + nxt[:1]):
            coming.append(line)
            continue                            # "coming soon": not playing yet, so left out
        hit = match_line(line, ix, listing, year)
        if not hit and year and 2 <= len(line) <= 80 and not is_label(line) and not re.search(r"\d{3,}", line):
            found_it = letterboxd_search(line, year)          # not in your lists: ask Letterboxd, with the year
            if found_it:
                SEARCHED[found_it[0]] = found_it
                hit = (found_it[0], "Letterboxd search")
        if not hit and listing and searched[0] < 30 and _title_like(line, site_words):
            searched[0] += 1                    # a new release none of your friends has logged yet
            found_it = letterboxd_search(line)
            if found_it:
                SEARCHED[found_it[0]] = found_it
                hit = (found_it[0], "Letterboxd search")
        if hit:
            add(hit[0], hit[1], COUNT.sub("", line).strip(), after)
        elif listing and not TIME.search(line) and not re.search(r"\d{3,4}\b", line) and 3 <= len(line) <= 60 \
                and len(line.split()) <= 10 and not line.endswith(".") and not line.startswith("(") \
                and not re.search(r"www\.|https?:|cinema|\bpage\b", line, re.I) and not is_label(line) \
                and not set(norm(line).split()) <= site_words:
            unmatched.append(line)              # looks like a programme entry we couldn't place
            times_of[undated(line)] = after
        # Films named inside a paragraph: "…includes Food (Švankmajer, 1992, 17 min.), and
        # A Walk Through H (Greenaway, 1978, 41 min.)" — the title is what comes before
        # the brackets, back to the previous comma, "and" or "includes".
        for m in INLINE.finditer(line):
            name = re.split(r"[,;:.]\s+|(?:^|\s)and\s+|\bincludes?\s+|\bfeaturing\s+|\bwith\s+",
                            m.group(1).strip(" ,"))[-1].strip(" ,")
            if not 2 <= len(name) <= 70 or name in {found[k]["text"] for k in order}:
                continue
            hit = match_line(name, ix, True, m.group(2))
            if not hit:
                found_it = letterboxd_search(name, m.group(2))
                if found_it:
                    SEARCHED[found_it[0]] = found_it
                    hit = (found_it[0], "Letterboxd search")
            if hit:
                add(hit[0], hit[1], name)
        if len(order) >= limit:
            break

    # Titles that link to the cinema's own page for the film: that page often
    # names the director, whose Letterboxd page settles which film it is.
    site = urllib.parse.urlsplit(url).netloc.removeprefix("www.")
    links = {}
    for href, text in re.findall(r'<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
        text = re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", text))).strip()
        href = urllib.parse.urljoin(url, href)
        if text and urllib.parse.urlsplit(href).netloc.removeprefix("www.") == site and \
                re.search(r"/(movies?|films?|tainies|tainia|ταινίες)/[^/]+", href, re.I):
            links.setdefault(text, href)
    # A title that matched an old film of the same name ("The Suitcase", 2008)
    # is checked against the film's own page: a different year means it's
    # another film, found through its director.
    by_name = {undated(COUNT.sub("", t)): h for t, h in links.items()}
    for key in list(order):
        f = found[key]
        href = by_name.get(f["text"])
        if not href or key not in ix["films"] or _recent(key, ix["films"], 2):
            continue
        _, year = film_page(href)
        if year and abs(int(year) - int(ix["films"][key][1] or 0)) > 1:
            found_it = letterboxd_search(f["text"], year)
            better = found_it[0] if found_it else by_director(href, ix)
            if found_it:
                SEARCHED[better] = found_it
            if better and better not in found:
                found[better] = dict(f, key=better, how=f"newer film ({year})")
                order[order.index(key)] = better
                del found[key]

    # The film page's own address often is the film's name: /movies/clayface.
    for text, href in list(links.items()):
        name = undated(COUNT.sub("", text))
        if name in {undated(found[k]["text"]) for k in order} or upcoming(text) or is_label(name):
            continue
        slug = by_address(href, ix)
        if slug:
            add(slug, "page address", name)
    unmatched = [u for u in unmatched if undated(COUNT.sub("", u)) not in {undated(found[k]["text"]) for k in order}]
    placed = {undated(found[k]["text"]) for k in order}
    tried, done = 0, set()
    for text, href in links.items():
        name = undated(COUNT.sub("", text))
        if name in placed or name in done or not 2 <= len(name) <= 80 or upcoming(text) \
                or is_label(name) or set(norm(name).split()) <= site_words:
            continue
        titled = match_line(name, ix, True)        # a film page's link named by its title: "Οδύσσεια"
        if titled:
            add(titled[0], titled[1], name)
            placed.add(name)
            continue
        if tried >= 40:                            # past the film-page budget: still tried by search below
            done.add(name)
            unmatched.append(name)
            continue
        tried += 1
        done.add(name)
        _, year = film_page(href)
        found_it = letterboxd_search(name, year)
        hit = found_it[0] if found_it else by_director(href, ix)
        if hit:
            add(hit, "Letterboxd search" if found_it else "director", name)
            placed.add(name)
            if found_it:
                SEARCHED[hit] = found_it
        else:
            unmatched.append(name)
    # "Ευκαιρίες απασχόλησης στο Τεχνόπολις": a line naming the site is about the site, not a film.
    unmatched = [u for u in dict.fromkeys(undated(u) for u in unmatched) if u not in placed
                 and not any(len(w) >= 5 and w in site_words for w in norm(u).split())]
    still = []
    for u in unmatched[:40]:
        found_it, how = letterboxd_search(u), "Letterboxd search"
        if not found_it and GREEK.search(u):
            found_it, how = greek_title_elsewhere(u)
        if found_it and found_it[0] not in found:
            add(found_it[0], how, u, times_of.get(u))
            SEARCHED[found_it[0]] = found_it
        else:
            still.append(u)
    unmatched = still + unmatched[40:]

    if cross_check:
        helper = CROSS_CHECK.get(site.replace("www.", ""))
        if helper:
            unmatched = cross_checked(found, order, unmatched, helper, ix, times_of)

    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    return {"url": url, "title": htmlmod.unescape(title.group(1).strip()) if title else url,
            "films": [found[k] for k in order], "links": {undated(t): h for t, h in links.items()},
            "unmatched": list(dict.fromkeys(unmatched))[:30],
            "checkedWith": CROSS_CHECK.get(site.replace("www.", "")) if cross_check else None,
            "coming": coming}


_searches = {}
# ------------------------------------------------- a pasted list of films

_BULLET = re.compile(r"^\s*(?:\d{1,3}[.)]\s+|#\d{1,3}\s+|[-–—•*·▪►✓]\s*)")
_TAIL_YEAR = re.compile(r"\s*(?:\((\d{4})\)|[,\-–—|]\s*((?:18|19|20)\d\d)|\s((?:18|19|20)\d\d))\s*$")
_RATING = re.compile(r"\s*(?:[★☆½]+|\d(?:\.\d)?\s*/\s*(?:5|10)|\d(?:\.\d)?\s*★)\s*$")


def list_items(text):
    """[(title, year or None, the line as pasted)] from a pasted list: one film a
    line, numbered or bulleted, with or without a year ("Psycho (1960)",
    "Psycho 1960", "Psycho, 1960"); a single line of several films can be split
    by semicolons, slashes or commas."""
    lines = [l.strip() for l in text.replace("\r", "").split("\n") if l.strip()]
    if len(lines) <= 2:
        joined = " ; ".join(lines)
        for sep in (r"\s*;\s*", r"\s+/\s+|\s*\|\s*", r"\s*,\s*(?!(?:18|19|20)\d\d\b)"):
            parts = [x for x in re.split(sep, joined) if x.strip()]
            if len(parts) >= 3 or (sep.startswith(r"\s*;") and len(parts) >= 2):
                lines = parts
                break
    # A header row ("# Movie", "Rank  Title  Year") isn't a film.
    header = {"#", "no", "rank", "movie", "movies", "title", "titles", "film", "films", "name", "year", "release"}
    lines = [l for l in lines if not set(re.findall(r"[#\w]+", l.lower().replace("#", " # "))) <= header]
    # Numbered without a dot ("1 Avengers: Doomsday", "2 Dune: Part Three"): strip
    # the numbers only when they run 1, 2, 3 … down the list, so "1917" or
    # "28 Years Later" in an unnumbered list keep theirs.
    lead = [re.match(r"\s*(\d{1,3})(?:[.)]|\t|\s)\s*(?=\S)", l) for l in lines]
    nums = [int(m.group(1)) for m in lead if m]
    counted = len(lines) >= 3 and len(nums) >= 0.8 * len(lines) and \
        sum(1 for a, b in zip(nums, nums[1:]) if b == a + 1) >= 0.7 * (len(nums) - 1)
    out = []
    for raw, m in zip(lines, lead):
        line = raw[m.end():] if counted and m else raw
        if "\t" in line:                     # a table row: the title cell, and a year cell if there is one
            cells = [c.strip() for c in line.split("\t") if c.strip()]
            words = [c for c in cells if re.search(r"[^\W\d_]{2}", c)]
            yr = next((c for c in cells if re.fullmatch(r"(?:18|19|20)\d\d", c)), None)
            line = (words[0] if words else line) + (f" ({yr})" if yr else "")
        line = _RATING.sub("", _BULLET.sub("", line)).strip()
        m = _TAIL_YEAR.search(line)
        year = next((g for g in m.groups() if g), None) if m else None
        title = line[:m.start()].strip(" -–—,|") if m else line
        if title:
            out.append((title, year, raw))
    return out


def _by_title(title, year, ix, recent=False):
    """A film in your own lists with exactly this title (and year, if given).
    With no year: the newest version if the list is of current films (`recent`),
    else the one most friends saw."""
    films = ix["films"]
    hit = ix["by_title"].get(norm(title))
    if not hit:
        return None
    if year:
        near = [c for c in hit if c in films and films[c][1].isdigit() and abs(int(films[c][1]) - int(year)) <= 1]
        return _pick(near, films, year) if near else None
    known = [c for c in hit if c in films]
    if recent:
        new = [c for c in known if _recent(c, films, 1)]
        if new:
            return max(new, key=lambda c: films[c][1])
    return max(known, key=lambda c: films[c][2]) if known else hit[0]


def _mostly_recent(items, ix):
    """Is this a list of current films? Judged by the titles that name only one film."""
    films, n, new = ix["films"], 0, 0
    for title, year, _ in items:
        if year:
            n += 1
            new += year.isdigit() and int(year) >= time.localtime().tm_year - 1
            continue
        known = [c for c in ix["by_title"].get(norm(title), []) if c in films]
        if len(set(known)) == 1:
            n += 1
            new += _recent(known[0], films, 1)
    return n >= 3 and new >= 0.6 * n


def films_in_text(text, limit=2000, searches=200):
    """The films in a pasted list, in the shape films_on() returns."""
    ix = index()
    found, unmatched, searched = {}, [], 0
    for slug in re.findall(r"letterboxd\.com/(?:[\w-]+/)?film/([a-z0-9-]+)", text):
        found.setdefault(slug, {"key": slug, "how": "Letterboxd link", "text": "", "times": []})
    for tt in re.findall(r"imdb\.com/title/(tt\d+)", text):
        key = ix["tt2slug"].get(tt, "imdb:" + tt)
        found.setdefault(key, {"key": key, "how": "IMDb link", "text": "", "times": []})
    items = list_items(text)[:limit]
    recent = _mostly_recent(items, ix)
    for title, year, raw in items:
        if re.search(r"https?://|www\.", raw):
            continue
        whole = re.sub(r"^\s*\d{1,3}(?:[.)]|\t|\s)\s*", "", raw) if not re.match(r"\s*\d", title) else raw
        whole = _BULLET.sub("", whole).strip()
        # "Fjord (Φιόρδ)", "Monster Mia (Τερατο-Μία)": a second title in brackets.
        alt = re.match(r"(.+?)\s*\(([^()]*[^\W\d_][^()]*)\)\s*$", title)
        names = [title] + ([alt.group(1), alt.group(2)] if alt else [])
        # "Blade Runner 2049" is a title, not Blade Runner from 2049: try the line whole first.
        slug = _by_title(whole, None, ix, recent) if whole != title else None
        if slug:
            title = whole
        for name in names:
            slug = slug or _by_title(name, year, ix, recent)
        how = "title"
        for name in names:
            if not slug:
                hit = match_line(name, ix, True, year)
                slug, how = hit if hit else (None, "")
        for name in names[-2:] if alt else names:
            if slug or searched >= searches:
                break
            searched += 1
            got = letterboxd_search(name, year, any_year=not year)
            if got:
                SEARCHED[got[0]] = got
                slug, how = got[0], "Letterboxd search"
        if not slug and whole != title and searched < searches:
            searched += 1
            got = letterboxd_search(whole, None, any_year=True)
            if got:
                SEARCHED[got[0]] = got
                slug, how = got[0], "Letterboxd search"
        if slug:
            found.setdefault(slug, {"key": slug, "how": how, "text": title, "times": []})
        else:
            unmatched.append(title)
    return {"url": "", "title": "your list", "films": list(found.values()), "links": {},
            "unmatched": unmatched, "checkedWith": None}


SEARCHED = {}          # slug -> (slug, title, year) for films found by search, for display


def letterboxd_search(title, year=None, any_year=False):
    """
    A film by title through Letterboxd's own search box: (slug, title, year) for
    a result whose title or original title is this one — from the given year if
    known, else the newest (a cinema shows current films). None if unsure.
    """
    q = re.sub(r"\(.*?\)", " ", undated(title))
    q = re.sub(r"\s+", " ", re.sub(r"[.…,;!?]+", " ", q)).strip()      # "Μια Τρελή... Τρελή..." spoils the search
    if len(q) < 3:
        return None
    key = (norm(q), year, any_year)
    if key in _searches:
        return _searches[key]
    hit, answered = None, False
    try:
        import letterboxd_net as net
        r = net.session().get("https://letterboxd.com/s/autocompletefilm",
                              params={"q": q, "limit": 10}, timeout=20)
        answered = r.status_code == 200
        results = r.json().get("data", []) if answered else []
        loose = lambda t: re.sub(r"(.)\1+", r"\1", norm(t))         # old spellings: Τρελλή = Τρελή
        same = [d for d in results if loose(q) in (loose(d.get("name") or ""), loose(d.get("originalName") or ""))]
        if year:
            same = [d for d in same if d.get("releaseYear") and abs(int(d["releaseYear"]) - int(year)) <= 1]
            if not same:            # same year, title written a little differently ("Απ' τον" / "Από τον")
                close = lambda t: difflib.SequenceMatcher(None, loose(q).replace(" ", ""),
                                                          loose(t).replace(" ", "")).ratio() >= 0.8
                same = [d for d in results if d.get("releaseYear") and abs(int(d["releaseYear"]) - int(year)) <= 1
                        and (close(d.get("name") or "") or close(d.get("originalName") or ""))]
        elif any_year:
            same = same[:1]                     # Letterboxd's own best match
        else:
            this_year = time.localtime().tm_year
            same = [d for d in same if d.get("releaseYear") and int(d["releaseYear"]) >= this_year - 2]
        if same:
            d = max(same, key=lambda d: d.get("releaseYear") or 0)
            m = re.search(r"/film/([a-z0-9-]+)/", d.get("url") or "")
            if m:
                hit = (m.group(1), d.get("name"), str(d.get("releaseYear") or ""))
    except Exception:
        hit, answered = None, False
    if answered:                                  # no answer isn't "no such film": ask again next time
        _searches[key] = hit
    time.sleep(0.7)
    return hit


def by_address(href, ix):
    """A Letterboxd film named by the last part of a film page's address, if it's a recent film."""
    last = urllib.parse.urlsplit(href).path.rstrip("/").rsplit("/", 1)[-1].lower()
    last = re.sub(r"[^a-z0-9-]", "", re.sub(r"^\d+-", "", last))
    if len(last) < 3:
        return None
    year = time.localtime().tm_year
    for cand in (last, f"{last}-{year}", f"{last}-{year - 1}"):
        if cand in ix["films"] and _recent(cand, ix["films"], 2):
            return cand
    return None


DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


def undated(text):
    return re.sub(r"\s+", " ", DATE.sub(" ", text)).strip()


def upcoming(text):
    """True when the text carries a date that's still ahead: a "coming soon" premiere."""
    import datetime
    today = datetime.date.today()
    for d, m, y in DATE.findall(text):
        try:
            if datetime.date(int(y), int(m), int(d)) > today:
                return True
        except ValueError:
            pass
    # "Πρεμιέρα από Τρίτη 15/12": a premiere date without the year
    for d, m in re.findall(r"(?:πρεμι[εέ]ρα|premiere|opens)\D{0,30}?\b(\d{1,2})/(\d{1,2})\b(?!/)", text, re.I):
        try:
            when = datetime.date(today.year, int(m), int(d))
            if when < today - datetime.timedelta(days=60):
                when = when.replace(year=today.year + 1)
            if when > today:
                return True
        except ValueError:
            pass
    return False


def latin_name(greek_name):
    """A person's name as spelled in English, from Wikidata, given its Greek spelling."""
    import requests
    try:
        r = requests.get("https://www.wikidata.org/w/api.php", timeout=20,
                         headers={"User-Agent": "168SeatsPersonalProject/1.0 (personal film list)"},
                         params={"action": "wbsearchentities", "search": greek_name, "language": "el",
                                 "uselang": "en", "type": "item", "limit": 5, "format": "json"})
        for hit in r.json().get("search", []):
            desc = (hit.get("description") or "").lower()
            if any(w in desc for w in ("director", "filmmaker", "screenwriter", "actor", "actress")):
                return hit.get("label")
    except Exception:
        pass
    return None


def _wikidata_by_greek(name, min_year=None):
    """[(Letterboxd slug or None, English title, year)] for films whose Greek title on Wikidata is this one."""
    import requests
    out = []
    H = {"User-Agent": "168SeatsPersonalProject/1.0 (personal film list)"}
    api = "https://www.wikidata.org/w/api.php"
    hits = requests.get(api, headers=H, timeout=20, params={
        "action": "wbsearchentities", "search": name, "language": "el", "uselang": "en",
        "type": "item", "limit": 5, "format": "json"}).json().get("search", [])
    ids = [h["id"] for h in hits]
    ents = requests.get(api, headers=H, timeout=20, params={
        "action": "wbgetentities", "ids": "|".join(ids), "props": "claims|labels|aliases",
        "languages": "el|en", "format": "json"}).json().get("entities", {}) if ids else {}
    for q in ids:
        e = ents.get(q, {})
        names = [e.get("labels", {}).get("el", {}).get("value", "")] + \
                [a["value"] for a in e.get("aliases", {}).get("el", [])]
        if norm(name) not in {norm(n) for n in names if n}:
            continue                              # found by a word or two, not by its title
        claim = lambda p: [c["mainsnak"].get("datavalue", {}).get("value") for c in e.get("claims", {}).get(p, [])]
        years = [v["time"][1:5] for v in claim("P577") if isinstance(v, dict) and v.get("time")]
        year = min(years) if years else None
        if min_year and (not year or int(year) < min_year):
            continue
        lb = [v for v in claim("P6127") if isinstance(v, str)]
        out.append((lb[0] if lb else None, e.get("labels", {}).get("en", {}).get("value", ""), year))
    return out


def _sequel(name):
    """
    (slug, title, year) for "Γάτες στο Μουσείο 2: Οι Θησαυροί της Αιγύπτου": the
    first film's Greek title is known (here or on Wikidata), so its English
    title plus the number is looked up — "Cats in the Museum 2".
    """
    m = re.match(r"(.+?)\s+(\d{1,2})(?:\s*[:\-–]|$)", name)
    if not m or m.group(2) in ("0", "1"):
        return None
    base, n = m.group(1).strip(), m.group(2)
    ix = index()
    english = None
    for slug in ix["by_title"].get(norm(base), []):
        if slug in ix["films"]:
            english = ix["films"][slug][0]
        elif slug.startswith("imdb:"):
            hit = resolve_imdb(slug[5:])
            english = hit[1] if hit else None
        if english:
            break
    if not english:
        english = next((en for _, en, _ in _wikidata_by_greek(base) if en), None)
    if not english:
        return None
    try:
        import letterboxd_net as net
        r = net.session().get("https://letterboxd.com/s/autocompletefilm",
                              params={"q": f"{english} {n}", "limit": 10}, timeout=20)
        this_year = time.localtime().tm_year
        for d in (r.json().get("data", []) if r.status_code == 200 else []):
            y, u = d.get("releaseYear"), re.search(r"/film/([a-z0-9-]+)/", d.get("url") or "")
            if u and y and int(y) >= this_year - 2 and norm(d.get("name") or "").startswith(norm(f"{english} {n}")):
                return u.group(1), d.get("name"), str(y)
    except Exception:
        pass
    return None


def greek_title_elsewhere(text):
    """
    ((slug, title, year), how) for a Greek title Letterboxd doesn't know, or (None, None).
    Wikidata often has the Greek title ("Τερατο-Μία" is Monster Mia) and the
    film's Letterboxd ID or English title. A sequel of a film whose Greek title
    is known is looked up by the first film's English title and its number.
    A title that is an English one spelled in Greek ("Δε Ινφλουένσερ Πρότζεκτ")
    is searched as it sounds. Only recent films: a cinema's new titles are the
    ones Letterboxd lacks in Greek.
    """
    name = re.sub(r"\s+", " ", re.sub(r"\(.*?\)", " ", undated(text))).strip()
    this_year = time.localtime().tm_year
    try:
        for lb, english, year in _wikidata_by_greek(name, this_year - 2):
            if lb:
                return (lb, english or name, year), "Wikidata"
            if english:
                hit = letterboxd_search(english, year)
                if hit:
                    return hit, "Wikidata"
    except Exception:
        pass
    try:
        hit = _sequel(name)
        if hit:
            return hit, "sequel"
    except Exception:
        pass
    # English spelled in Greek: search by the longest words, keep a result that sounds the same.
    def latin(w):                               # "Πρότζεκτ" → "projekt"
        w = norm(w).replace("τζ", "j")
        for a, b in _GR:
            w = w.replace(a, b)
        return "".join(_GR1.get(c, c) for c in w)
    words = [latin(w) for w in re.findall(r"\w+", name) if len(w) >= 4 and norm(w) != "εναντιον"]
    key = sounds(re.sub(r"\bεναντίον\b", "vs", name), True)
    for q in dict.fromkeys([" ".join(words)] + sorted(words, key=len, reverse=True)[:1]):
        if not q:
            continue
        try:
            import letterboxd_net as net
            r = net.session().get("https://letterboxd.com/s/autocompletefilm", params={"q": q, "limit": 10}, timeout=20)
            for d in (r.json().get("data", []) if r.status_code == 200 else []):
                y = d.get("releaseYear")
                m = re.search(r"/film/([a-z0-9-]+)/", d.get("url") or "")
                if m and y and int(y) >= this_year - 2 and \
                        difflib.SequenceMatcher(None, key, sounds(d.get("name") or "", False)).ratio() >= 0.85:
                    return (m.group(1), d.get("name"), str(y)), "spelled in Greek"
        except Exception:
            pass
        time.sleep(0.7)
    return None, None


_pages = {}


def film_page(film_url):
    """(director, year) a cinema's page for one film gives — from its schema.org
    Movie data when it has it, else from a "Director:" line. Cached per page."""
    if film_url in _pages:
        return _pages[film_url]
    out = (None, None)
    try:
        if allowed(film_url):
            _, page = fetch(film_url)
            out = _director_and_year(page)
    except Exception:
        return out                          # a failed load is tried again next time
    _pages[film_url] = out
    return out


def _director_and_year(page):
    import json
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(block)
        except Exception:
            continue
        for g in (data.get("@graph") or [data]) if isinstance(data, dict) else data:
            if isinstance(g, dict) and g.get("@type") == "Movie":
                d = g.get("director")
                d = d[0] if isinstance(d, list) and d else d
                name = d.get("name") if isinstance(d, dict) else (d if isinstance(d, str) else None)
                date = str(g.get("datePublished") or g.get("dateCreated") or g.get("copyrightYear") or "")
                if name:
                    return name, (date[:4] if re.match(r"\d{4}", date) else None)
    text = " ".join(page_lines(page))
    m = re.search(r"(?:Σκηνοθεσία|Directed by|Director|Regie|Réalisation)\s*:?\s*([A-Za-zÀ-ÿͰ-Ͽἀ-῿.'’ -]{4,60}?)"
                  r"(?=\s+(?:Ηθοποιοί|Cast|Starring|Πρωταγωνιστούν|Σενάριο|Writer)|,|\s{2}|$)", text)
    return (m.group(1).strip(), None) if m else (None, None)


def director_by_sound(greek_name):
    """A director's Letterboxd slug for a Greek spelling Wikidata doesn't know
    ("Ακινόλα Ντέιβις" → akinola-davies-jr): Letterboxd's search for the name
    as it sounds, keeping a director whose name sounds the same."""
    words = re.findall(r"\w+", greek_name)
    if not words:
        return None
    def latin(w):
        w = norm(w).replace("τζ", "j")
        for a, b in _GR:
            w = w.replace(a, b)
        return "".join(_GR1.get(c, c) for c in w)
    key = sounds(greek_name, True)
    best = (0, None)
    for q in dict.fromkeys([" ".join(latin(w) for w in words), max(map(latin, words), key=len)]):
        try:
            import letterboxd_net as net
            r = net.session().get(f"https://letterboxd.com/s/search/{urllib.parse.quote(q)}/", timeout=20)
        except Exception:
            continue
        for slug in dict.fromkeys(re.findall(r'href="/director/([a-z0-9-]+)/"', r.text if r.status_code == 200 else "")):
            name = " ".join(w for w in slug.split("-") if w not in {"jr", "sr", "ii", "iii"} and not w.isdigit())
            score = difflib.SequenceMatcher(None, key, sounds(name, False)).ratio()
            best = max(best, (score, slug))
        time.sleep(0.7)
        if best[0] >= 0.75:
            return best[1]
    return None


def by_director(film_url, ix, keep=None):
    """
    The film a cinema's film page is about, from the director (and year) it
    gives: that director's film from that year on Letterboxd, else their newest.
    A Greek spelling of a foreign name is turned into English via Wikidata.
    """
    name, year = film_page(film_url)
    if not name:
        return None
    if GREEK.search(name):
        latin = latin_name(name)            # "Ζαν-Πολ Σαλομέ" → "Jean-Paul Salomé"
        slug = director_by_sound(name) if not latin else None
        if not latin and not slug:
            return None
        name = latin or slug
    slug = "-".join(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", name.lower())
                                              .encode("ascii", "ignore").decode()))
    if not slug:
        return None
    try:
        import letterboxd_net as net
        r = net.session().get(f"https://letterboxd.com/director/{slug}/by/release/", timeout=20)
    except Exception:
        return None
    if r.status_code != 200:
        return None
    films = list(dict.fromkeys(re.findall(r'data-film-slug="([^"]+)"', r.text)
                               or re.findall(r'/film/([a-z0-9-]+)/', r.text)))
    if keep and keep in films:                  # an old film by this director: a reissue, so it was right
        return keep
    if year:                                    # the director's film from that year
        dated = [f for f in films if ix["films"].get(f, ("", ""))[1] in (year, str(int(year) - 1))
                 or f.endswith("-" + year)]
        if dated:
            return dated[0]
    known = [f for f in films if _recent(f, ix["films"], 1)]
    if known:
        return max(known, key=lambda f: ix["films"][f][1])
    return films[0] if films else None          # newest first: what's playing is the latest film


# ------------------------------------------------------------ cross-checking

# A listing whose titles are checked against a second site for the same town:
# cinema-her.com (every Heraklion cinema, Greek titles only) against the
# Texnopolis chain's own pages (English titles and directors for many films).
CROSS_CHECK = {"cinema-her.com": "https://www.texnopolis.net/movies/"}
STRONG = {"title", "title (first part)", "director", "Letterboxd link", "IMDb link"}
_helpers = {}


def clean_title(text):
    """'Minions & Τέρατα (Μεταγλωττισμένο) 29/10/2026' → 'minions τερατα', for comparing sites."""
    text = re.sub(r"\(.*?\)|\|.*$", " ", undated(text))
    return norm(text)


def helper_map(url, ix):
    """{clean title: {"slug", "how", "href"}} from the second site, kept for six hours."""
    hit = _helpers.get(url)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    res = films_on(url, cross_check=False)
    out = {}
    for f in res["films"]:
        k = clean_title(f["text"])
        if k:
            out[k] = {"slug": f["key"], "how": f["how"], "href": None}
    for text, href in res["links"].items():
        k = clean_title(text)
        if k:
            out.setdefault(k, {"slug": None, "how": None, "href": None})["href"] = href
    _helpers[url] = (time.time(), out)
    return out


def _lookup(helper, text):
    k = clean_title(text)
    if k in helper:
        return helper[k]
    close = difflib.get_close_matches(k, list(helper), n=1, cutoff=0.88)   # Θησαυροί / Θυσαυροί
    if close:
        return helper[close[0]]
    if GREEK.search(text):          # "Δε Ινφλουένσερ Πρότζεκτ" on one site, "The Influencer Project" on the other
        key = sounds(re.sub(r"\bεναντίον\b", "vs", re.sub(r"\(.*?\)", " ", undated(text))), True)
        best = max(((difflib.SequenceMatcher(None, key, sounds(h, False)).ratio(), h) for h in helper
                    if not GREEK.search(h) and len(h) >= 4), default=(0, None))
        if best[0] >= 0.85:
            return helper[best[1]]
    return None


def cross_checked(found, order, unmatched, helper_url, ix, times_of={}):
    """Confirm, correct or fill in the page's matches from the second site."""
    try:
        helper = helper_map(helper_url, ix)
    except Exception:
        return unmatched
    site = urllib.parse.urlsplit(helper_url).netloc.replace("www.", "")
    on_helper = {h["slug"] for h in helper.values() if h["slug"]}
    for i, key in enumerate(list(order)):
        f = found[key]
        h = _lookup(helper, f["text"]) if f["text"] else None
        old_namesake = key in ix["films"] and not _recent(key, ix["films"], 2)
        if not old_namesake and (key in on_helper or (h and h["slug"] == key)):
            f["checked"] = site                        # both sites point to the same film
            continue
        if not h:
            continue
        better = h["slug"] if h["slug"] and h["how"] in STRONG and h["slug"] != key else None
        if not better and h["href"] and old_namesake:
            better = by_director(h["href"], ix, keep=key)   # an old namesake: ask the film's own page
        if better and better != key and better not in found:
            found[better] = dict(f, key=better, how=f"corrected by {site}", checked=site)
            order[order.index(key)] = better
            del found[key]
    still = []
    for text in unmatched:
        h = _lookup(helper, text)
        slug = h["slug"] if h and h["slug"] else (by_director(h["href"], ix) if h and h["href"] else None)
        if slug and slug not in found:
            found[slug] = {"key": slug, "how": f"found via {site}", "text": text,
                           "times": times_of.get(text, []), "checked": site}
            order.append(slug)
        elif not slug:
            still.append(text)
    return still


def resolve_imdb(tt):
    """Letterboxd's page for an IMDb title we don't have: (slug, title, year) or None."""
    try:
        import letterboxd_net as net
        r = net.session().get(f"https://letterboxd.com/imdb/{tt}/", timeout=20)
        m = re.search(r"letterboxd\.com/film/([a-z0-9-]+)/", r.url)
        if r.status_code != 200 or not m:
            return None
        t = re.search(r'<meta property="og:title" content="([^"]+)"', r.text)
        title = htmlmod.unescape(t.group(1)) if t else m.group(1)
        y = re.search(r"\((\d{4})\)\s*$", title)
        return m.group(1), re.sub(r"\s*\(\d{4}\)\s*$", "", title), y.group(1) if y else ""
    except Exception:
        return None
