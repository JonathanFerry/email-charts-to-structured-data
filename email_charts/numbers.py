"""What counts as a printed number, and when two readings describe the same kind of label."""

from __future__ import annotations

import re
from functools import lru_cache

_DASH = "\u2212\u2013\u2014\u2012\ufe63\uff0d"  # minus signs and dashes used as one
_THOUSANDS = re.compile(r"(?<![0-9?.,])(?!0)[0-9?]{1,3}(?:,[0-9?]{3})+(?![0-9?,])")
_NUMBER = re.compile(r"(?:(?<![\w.%)])-)?(?:[0-9?]+(?:\.[0-9?]+)?|\.[0-9?]+)(?:e[+-]?[0-9?]+\b)?")
_ESTIMATE = re.compile(
    r"[~\u2248\u2243\u223c\u2245\u2252\u301c\uff5e\u00b1]|\+/-|[0-9]\s*-?ish\b|\bca?\.\s*[0-9]|(?<!am )(?<!pm )(?<![0-9] )\best\b|"
    r"\b(about|approx\w*|around|roughly|nearly|almost|circa|estimated?|estimation|eyeballed|"
    r"interpolated|extrapolated|unlabel\w*|no printed|"
    r"(judged|read|taken|measured|inferred|derived) (from|off|against) (the |an? )?([\w-]+[- ]){0,3}(axis|scale|grid\w*))\b|"
    r"\bnear [$0-9]|[0-9] or so\b",
    re.I,
)
# Footnote marks: raised digits before a value, and signs before or after it. Digits after a value may be a power.
_UP = "[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]"
_SIGNS = "[*\u2020\u2021\u00a7\u00b6]+"
_FOOTNOTE = re.compile(
    rf"^\s*(?:{_UP}+(?:\s?[,\u00b7\u22c5\u02d2\u207b\u2013-]\s?{_UP}+)*|{_SIGNS})\s*(?=[$\u20ac\u00a3]?\.?[0-9])|"
    rf"(?<=[0-9%])\s*{_SIGNS}\s*$"
)
# One or two digits, then more after a comma, dash or space, and decimals: "5,66.9" is 6.9 with footnotes 5 and 6.
_JOINED_UP = re.compile(rf"\s*\$?([0-9]{{1,2}}(?:\s?[ ,{_DASH}-]\s?[0-9]+)+)\.[0-9]")
_GROUPED = re.compile(
    r"[0-9]{1,3}(?:([, ])[0-9]{3})(?:\1[0-9]{3})*|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3}"
)
SHARE = re.compile(r"^-?[0-9?]+(?:\.[0-9?]+)?%?\(-?[0-9?][0-9?]*(?:\.[0-9?]+)?\)$")


def unmarked(value: str) -> str:
    """The value without the footnote marks beside it, where they can't be anything else."""
    return _FOOTNOTE.sub("", value)


def _run_together(value: str) -> bool:
    """Could this be a footnote number and a value in one? "5,66.9" and "3 31.5" are no way to write a number."""
    m = _JOINED_UP.match(unmarked(value))
    return m is not None and not _GROUPED.fullmatch(m[1])


def with_footnote(a: str, b: str) -> bool:
    """Is a the same as b with one or two more digits in front, as when a raised 1 and 58.2 are read as 158.2?"""
    p, q = plain(a), plain(b)
    front = p.removesuffix(q)
    return front != p and bool(re.fullmatch(r"[0-9]{1,2}(?:[,-][0-9]{1,2})*", front))


def plain(value: str) -> str:
    """The value in one form for comparing: no spaces around it, no dollar signs, one kind of minus.

    A comma goes only where it separates thousands: "1,50" is not 150. A space between two digits stays,
    and so do other currencies, units, comparison signs and brackets, because they change the meaning.
    """
    t = unmarked(value).lower().replace("$", "").translate(dict.fromkeys(map(ord, _DASH), "-"))
    t = _THOUSANDS.sub(lambda m: m[0].replace(",", ""), t)
    t = re.sub(r"(?<![0-9?.])\s+|\s+(?![0-9?.])", "", t.strip())
    return re.sub(r"(?<![0-9?.])\.(?=[0-9?])", "0.", t)


def numbers(value: str) -> list[str]:
    """Every number in a value, thousands commas removed, in order. Digits may be "?"."""
    t = unmarked(value).lower().replace("$", "").translate(dict.fromkeys(map(ord, _DASH), "-"))
    t = _THOUSANDS.sub(lambda m: m[0].replace(",", ""), t)
    return ["0" + n if n[0] == "." else n.replace("-.", "-0.") for n in _NUMBER.findall(t)]


# Words that can stand beside a number without changing its value. "minus", "mln" or "cents" would.
_HARMLESS = frozenset(
    "a an and arrow at box buy close closing current cursor entry exit fan flag high is label ladder last "
    "level line low of open pivot point price resistance sell stop support tag target the usd".split()
)


def _words_around(value: str) -> str | None:
    """The words around a value's single number, or None if there is anything but plain words."""
    if len(numbers(value)) != 1:
        return None
    t = unmarked(value).lower().replace("$", "").translate(dict.fromkeys(map(ord, _DASH), "-"))
    m = _NUMBER.search(_THOUSANDS.sub(lambda m: m[0].replace(",", ""), t))
    if m is None:  # pragma: no cover - there is exactly one
        return None
    before, after = m.string[: m.start()], m.string[m.end() :]
    rest = before + " " + after
    if re.search(r"\w$", before) or re.match(r"\w", after):
        return None  # "1.5m"
    words = " ".join(re.findall(r"[^\W\d_]+", rest))
    odd = re.sub(r"[^\W\d_]|[\s():=@.]", "", rest)
    # Brackets around a bare number can mean a negative one.
    return None if odd or (not words and "(" in rest) else words


def same_value(a: str, b: str) -> bool:
    """Equal, or one number that only one of them has words around: "Target ($56.38)" and "$56.38"."""
    if plain(a) == plain(b):
        return True
    x, y = _words_around(a), _words_around(b)
    if x is None or y is None or numbers(a) != numbers(b):
        return False
    return x == y or (not (x and y) and set((x or y).split()) <= _HARMLESS)


# Printed on the picture, but not a mark on the chart: a line of quotes, the grid, or the ticks of the scale.
_NEVER = re.compile(
    r"\bticks?\b|\bgrid\w*|\bquotes?\b|\bohlc\b|\bbid\b|\bask\b|"
    r"\b(status|header|legend|data) (line|bar|row|box|window|value|header)|"
    r"^\W*(open|opening|volume)( price| value| number)?\W*$",
    re.I,
)
# The scale itself, unless something on it is marked: a tag on the price axis counts.
_SCALE = re.compile(
    r"\bplain\b|\b(axis|scale) (number|value|label|figure|mark|text|price|level|reading)s?\b|"
    r"\b(number|value|figure|price|level|reading)s? (on|of|from|along|at) (the |an? )?([\w-]+ ){0,2}([xy]-)?(axis|scale)\b|"
    r"^\W*((the|[xy]|price|right|left|percent|percentage)[ -])*(axis|scale)\W*$",
    re.I,
)
_MARKED = re.compile(
    r"\b(tag|box|flag|highlight\w*|marker|arrow|last|current|latest|cursor|colou?red|lines?|ladder|fib\w*|retrace\w*|fan|"
    r"support|resistance|target|stop|pivot)\b",
    re.I,
)


def why_not_a_number(value: str, what: str = "") -> str:
    """Why this can never be confirmed as a printed number, or "" if it can."""
    if _ESTIMATE.search(value) or _ESTIMATE.search(what):
        return "an estimate, not a printed number"
    if _NEVER.search(what) or (_SCALE.search(what) and not _MARKED.search(what)):
        return "part of the scale or a quote line, not a mark on the chart"
    if role(what) == MIXED:
        return "described as two kinds of label at once"
    value = unmarked(value)
    if _run_together(value):
        return "may be a footnote number and a value run together"
    if any(ch.isnumeric() and ch not in "0123456789" for ch in value):
        return "digits of a kind this tool does not compare"
    if not re.search(r"[0-9]", value):
        return "no digits"
    if "?" in value:
        return "some digits could not be read"
    return ""


# The reader is asked to name what carries each number.
_SPECIFIC = (
    ("cursor", r"cursor|cross-?hair|hover"),
    ("last price", r"\b(last|current|latest|closing)\b"),
    ("fan", r"\bfan\b"),
    ("ladder", r"ladder|fib|retrace|extension"),
    ("arrow", r"arrow"),
    ("point", r"\bpoints?\b|\b(high|low|peak|trough|pivot)\b"),
)


MIXED = "mixed"


def is_printed(value: str, what: str) -> bool:
    """Is this a number that a label could show, whether or not all of it was read?"""
    return not why_not_a_number(value.replace("?", "5"), what)


def role(what: str, value: str = "") -> str:
    """Which kind of label this is: "" when the reader's words don't say, MIXED when they contradict."""
    found = [name for name, words in _SPECIFIC if re.search(words, what, re.I)]
    # "61.80% (138.20)" says itself that it belongs to a ladder or fan, also if an arrow points to it.
    if SHARE.match(plain(value)) and set(found) <= {"arrow", "point"}:
        return "ladder"
    if len(found) > 1:
        # A ladder can start at a high and the last price is the last point: those say where, not what. But a
        # cursor readout is never also something else, and the last price is not a step of a ladder.
        kinds = [k for k in found if k not in ("arrow", "point")]
        if kinds == ["fan", "ladder"]:  # "fib fan"
            return "fan"
        return MIXED if len(kinds) > 1 or "cursor" in kinds else kinds[0] if kinds else ""
    if found:
        return found[0]
    if re.search(r"\btags?\b|\blabel|\bbox\b|\bflag\b", what, re.I):
        return "tag"
    return "line" if re.search(r"\blines?\b|\blevel\b", what, re.I) else ""


def same_role(a: str, b: str) -> bool:
    """Can two readings mean the same label? A tag is how a number looks and a line, a point or the last
    price is what it marks, so "tag" fits those, and so does a reading that doesn't say. A cursor readout
    is not a mark on the chart at all, so it fits nothing but itself."""
    vague = {"tag", ""}
    return a == b or (bool({a, b} & vague) and not {"cursor", MIXED} & {a, b})


def timeframe(text: str) -> str:
    """Daily, 1 day and D are one bar size; so are 60 min and 1 hour. A capital M means months."""
    text = re.sub(r"\(.*?\)", "", text).strip() or text
    text = re.sub(r"(?i)(?<=\w)[ -]+(chart|bars?|candles?|candlesticks?)$", "", text)
    if m := re.fullmatch(r"([MHDW])([0-9]+)|(MN)1?", text):  # as trading programs write it: H4, D1
        text = "1 month" if m[3] else m[2] + {"M": " min", "H": "h", "D": "d", "W": "w"}[m[1]]
    if m := re.fullmatch(r"([0-9]*) ?M", text):
        return f"{int(m[1] or 1)}mo"
    t = re.sub(r"[^\w.]|_", "", text.lower()).strip(".")
    if t in (
        "1",
        "3",
        "5",
        "10",
        "15",
        "30",
        "45",
        "60",
        "120",
        "180",
        "240",
    ):  # as TradingView shows it
        t += "m"
    words = {"daily": "1d", "weekly": "1w", "monthly": "1mo", "hourly": "60m", "quarterly": "3mo"}
    if t in words:
        return words[t]
    m = re.fullmatch(
        r"([0-9]+(?:\.[0-9]+)?)?(minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|wks?|w|months?|mo)",
        t,
    )
    if not m:
        return t
    n, unit = float(m[1] or 1), m[2]
    if unit.startswith("mo"):
        return f"{n:g}mo"
    if unit.startswith("h"):
        return f"{n * 60:g}m"
    return f"{n:g}{unit[0]}"


# Words that don't change which series a name means.
_FILLER = frozenset("the index indx inc corp corporation co company ltd plc".split())

# Names and tickers of the best-known indexes, which readers use for one another.
_ALIASES = (
    ("spx", "s p 500", "sp500", "gspc", "inx"),
    ("ndx", "nasdaq 100"),
    ("dji", "djia", "dow jones industrial average"),
    ("rut", "russell 2000"),
    ("vix", "cboe volatility"),
)

_CURRENCIES = "usd|eur|gbp|jpy|cny|chf|cad|aud"
_PAIRED = (
    _CURRENCIES
    + "|nzd|sek|nok|dkk|pln|mxn|brl|zar|inr|krw|hkd|sgd|cnh|xau|xag|btc|eth|try|usdt|thb|idr|php|czk|huf|ils"
)
# Beside a name, these say where. If two names give different ones, they are different series.
PLACES = frozenset(
    "us usa uk eu euro eurozone europe japan china germany france canada australia india brazil global "
    "world".split()
) | frozenset(_CURRENCIES.split("|"))
_EXCHANGES = "nasdaq|nyse|amex|arca|cboe|cme|comex|nymex|otc|tsx|lse"
_FEEDS = "sp|dj|tvc|binance|coinbase|bitstamp|kraken|oanda|forexcom|fx|cbot|nse|xetr|euronext"
# Beside a name, these say how it is drawn, not what it is.
_CONTEXT = (
    PLACES
    | frozenset(_EXCHANGES.split("|"))
    | frozenset(
        "index indx daily weekly monthly quarterly hourly intraday day week month hour minute min price "
        "close closing open stock chart log linear line candles candlestick".split()
    )
)
_BAR = re.compile(r"[0-9]+(m|min|h|hr|d|w|wk|mo|y|yr)?")
# These make another series out of a name, so both readings must have them.
_KINDS = frozenset(
    "futures future etf fund volume equal weight weighted inverse short ultra leveraged ex excluding real "
    "core breadth advance decline yield spread earnings revenue sales margin eps pe dividend sector miners "
    "growth value small mid mega option options implied realized relative strength less drawdown dominance call put".split()
)
# Of these, a ticker's own description never excuses the difference: "AAPL Volume" is not AAPL.
_MEASURES = frozenset(
    "volume breadth advance decline earnings revenue sales margin eps pe dividend option options implied "
    "realized relative strength less drawdown dominance call put".split()
)
# And these too, if both have one and they differ.
_CHANGES = frozenset("yoy mom qoq sa nsa".split())
_TERM = re.compile(r"\b([0-9]+)\s*-?\s*(?:y|yrs?|years?)\b", re.I)
# Names of whole families of series: what follows them decides which one it is.
_BARS = r"\b(intraday|hourly|daily|weekly|monthly|quarterly)\b"
_MONEY = frozenset("dollar yen euro pound sterling franc yuan peso lira rupee".split())  # in words
_FAMILIES = frozenset("cpi ppi pce gdp pmi ism nfp hpi".split())


def _tidy(text: str) -> str:
    """Common spellings of one name in one form."""
    text = re.sub(rf"^\s*({_EXCHANGES}|{_FEEDS})\s*:\s*", "", text, flags=re.I)  # "NASDAQ:AAPL"
    text = re.sub(r"\bUS (?=[0-9]{1,2}Y\b)", "US", text)  # US10Y
    text = re.sub(
        rf"^(\s*[$@^/]*[A-Z.]{{1,5}})\s+(?i:{_EXCHANGES})(\s+(?i:gs|gm|cm))?\s*$",
        r"\1",
        text,
        flags=re.A,
    )
    text = re.sub(r"\bU\.\s?S\.?(\s?A\b\.?)?", "US", text)
    text = re.sub(r"\bS\s?&\s?P\s?(?=[0-9])", "S&P ", text, flags=re.I)
    # EUR/USD, EUR-USD, EUR USD and EURUSD are one pair; USD/EUR is another one.
    return re.sub(
        rf"\b({_PAIRED})(?:\s?[/.:-]\s?|\s(?:to\s)?)({_PAIRED})\b", r"\1\2", text, flags=re.I
    )


def _tokens(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[^\W_]+", text.lower()))


def symbol(text: str) -> frozenset[str]:
    """The words of a symbol or series name, without platform marks such as $, @ and .X."""
    words = _tokens(re.sub(r"^[$@^/]+|\.(x|d)$", "", text.strip(), flags=re.I))
    return words - _FILLER or words


def _ticker(words: frozenset[str]) -> str:
    """The well-known index this name means: a full name or ticker of it, and nothing else."""
    for names in _ALIASES:
        family = {w for n in names for w in n.split()}
        if words <= family and any(set(n.split()) <= words for n in names):
            return names[0]
    return ""


def _pieces(text: str) -> tuple[set[frozenset[str] | str], set[str]]:
    """The names in a symbol text, and the countries and currencies beside them.

    "Apple Inc. (AAPL)" is Apple and AAPL. "SPX S&P 500 Large Cap Index" starts with a ticker, so it is
    SPX too. "CPI (US)" is CPI, with a country.
    """
    parts = re.split(r"[()\[\]{}|,;]|\s[-\u2013\u2014]\s", text)
    first = parts[0]
    if (
        m := re.match(rf"\s*[$@^/]*([A-Z]{{2,5}}|(?i:(?:{_PAIRED}){{2}}))\s+(?=\S)", first)
    ) and re.search(r"[a-z]", first):
        if m[1].lower() not in _CONTEXT | _FAMILIES:
            parts[:1] = [m[1], first[m.end() :]]
    names: set[frozenset[str] | str] = set()
    places: set[str] = set()
    for words in map(symbol, parts):
        if not _ticker(words) and all(w in _CONTEXT | _CHANGES or _BAR.fullmatch(w) for w in words):
            places |= words & PLACES
        else:
            names.add(_ticker(words) or words)
    return names, places


def _same_order(a: str, b: str) -> bool:
    """Two names with the same words. The order matters if they are codes: "EUR per USD" is not "USD per
    EUR". In a title it does not: "Asset class returns 2025" and "2025 asset class returns"."""

    def codes(text: str) -> list[str]:
        found = re.findall(r"[^\W_]+", text)
        pair = re.compile(rf"({_PAIRED})", re.I)
        return [
            w.lower()
            for w in found
            if pair.fullmatch(w)
            or w.lower() in _MONEY
            or (re.fullmatch(r"[A-Z]{2,5}", w) and w.lower() not in _CONTEXT | _FAMILIES | _FILLER)
        ]

    return codes(a) == codes(b) or not (codes(a) and codes(b))


def _described(a: str, b: str) -> bool:
    """Is one a bare ticker, and the other that ticker with its full name? "SI" and "SI Silver Futures" are;
    "VIX" and "VIX Futures" are not: there the word is all that is added."""
    short, long = sorted((a.strip(" $@^/"), b.strip(" $@^/")), key=len)
    if not re.fullmatch(r"[A-Z]{1,5}", short) or not re.search(rf"^{short}\b|\({short}\)$", long):
        return False
    rest = symbol(long) - _KINDS - _CONTEXT - {short.lower()}
    return not _ticker(frozenset({short.lower()})) and any(w.isalpha() for w in rest)


def _differ(a: str, b: str, places_a: set[str], places_b: set[str]) -> bool:
    """Do the words beside the name say that these are two series?"""
    x, y = _tokens(a), _tokens(b)
    if (odd := (x ^ y) & _KINDS) and (odd & _MEASURES or not _described(a, b)):
        return True
    return any(
        p and q and not p & q
        for p, q in (
            (places_a, places_b),
            (set(x & _CHANGES), set(y & _CHANGES)),
            (set(_TERM.findall(a)), set(_TERM.findall(b))),
        )
    )


def same_symbol(a: str, b: str) -> bool:
    """ "S&P 500" and "S&P 500 Index (SPX)" are one series; "Gold" and "Gold Miners" are not.

    Word rules can't know every name. In doubt the answer is no: then nothing is confirmed.
    """
    a, b = _tidy(a), _tidy(b)
    ends = [
        re.search(r"(?<=[A-Z]{2}) ([0-9]{1,3} ?(?:m|min|h|H|D|W)|1M)$", s) for s in (a, b)
    ]  # "AAPL 1D"
    if ends[0] and ends[1] and timeframe(ends[0][1]) != timeframe(ends[1][1]):
        return False
    a, b = (s[: m.start()] if m else s for s, m in zip((a, b), ends, strict=True))
    bars = [set(re.findall(_BARS, s.lower())) for s in (a, b)]
    if all(bars) and bars[0] != bars[1]:
        return False
    a, b = (re.sub(rf"(?i){_BARS}", " ", s) for s in (a, b))
    if not symbol(a) or not symbol(b):
        return False
    # A ratio of two series contains each of their names but is neither.
    ratio = [
        bool(re.search(r"\w\s*/\s*\w|\w:\w|\b(vs|versus|ratio|minus|spread)\b", s, re.I))
        for s in (a, b)
    ]
    if any(ratio):  # the order matters: A/B is not B/A
        return re.findall(r"[^\W_]+", a.lower()) == re.findall(r"[^\W_]+", b.lower())
    codes = [re.search(r"\(([A-Z]{2,5})\)$", s.strip()) for s in (a, b)]
    if codes[0] and codes[1]:  # "S&P 500 (SPX)" is the index, "S&P 500 (SPY)" a fund
        p, q = (m[1].lower() for m in codes if m)
        if (
            p != q
            and not {p, q} & (_CONTEXT | _CHANGES)
            and (_ticker(symbol(p)) or p) != (_ticker(symbol(q)) or q)
        ):
            return False
    x, y = symbol(a), symbol(b)
    if x == y:
        return _same_order(a, b)
    (names_a, places_a), (names_b, places_b) = _pieces(a), _pieces(b)
    if _differ(a, b, places_a, places_b):
        return False
    # A whole title instead of a name: one may be cut short.
    if min(len(x), len(y)) >= 4 and (x <= y or y <= x):
        return True
    shared, only_a, only_b = names_a & names_b, names_a - names_b, names_b - names_a
    if not shared:
        return False
    if (only_a or only_b) and all(isinstance(n, frozenset) and n <= _FAMILIES for n in shared):
        return False  # "CPI, Shelter" is not "CPI"
    # Something else is named in both: only the same thing in fewer words is no contradiction.
    return (
        not only_a
        or not only_b
        or any(
            isinstance(p, frozenset) and isinstance(q, frozenset) and (p <= q or q <= p)
            for p in only_a
            for q in only_b
        )
    )


# --- Titles. One reader gives the printed title as the name, another as the description -----------------
_SMALL = frozenset(
    "a among an and are as at by for from in of on or per the to was were who with figure fig".split()
)
_ONE_WORD = dict.fromkeys(("percentage", "prevalence", "share", "proportion"), "percent")
# If only the longer of two titles has one of these, it is about something narrower or something else.
_NARROWER = _KINDS | frozenset(
    "not no non without except change difference ratio cumulative projected forecast versus vs minus age ages aged "
    "under over".split()
)
_PEOPLE = (  # naming all of them narrows nothing: "men, women and total"
    ({"men", "man", "male", "boy"}, {"women", "woman", "female", "girl"}),
    ({"child", "children", "youth", "adolescent", "teen"}, {"adult"}),
    ({"urban", "metropolitan"}, {"rural", "nonmetropolitan"}),
    ({"white"}, {"black"}, {"asian"}, {"hispanic"}),
)
_FIGURE = re.compile(r"(?:^\s*|\()(?:figure|fig|chart|exhibit)\.?\s*([0-9]+[a-z]?)\b\)?", re.I)
# Where and when. A reader may leave these out of a title.
_WHERE_WHEN = re.compile(
    r"\bunited states\b|\b(?:19|20)[0-9]{2}\b|\b(?:january|february|march|april|may|june|july|august|september|"
    r"october|november|december)(?= [0-9])|\bthrough\b|"
    r"\b(?:less|more|greater|fewer) than(?= [0-9])",  # and the names of groups: "less than 100% FPL"
    re.I,
)
_SPLIT_BY = re.compile(
    r",\s*by\s+([^:;(]*)", re.I
)  # "Death rate, by sex and age group: United States"


def _title(text: str, other: str = "") -> set[str]:
    """The words of a title that carry meaning. A name that `other` abbreviates gets the same short form."""
    text = _WHERE_WHEN.sub(" ", _FIGURE.sub("", text))
    for short in re.findall(
        r"\b[A-Z]{3,6}\b", other
    ):  # "attention-deficit/hyperactivity disorder" is ADHD
        long = r"[\s/-]+(?:and\s+)?".join(rf"{c}[a-z]+" for c in short)
        text = re.sub(rf"\b{long}\b", short, text, flags=re.I)
    words = re.findall(r"[^\W_]+", text.lower())
    words = [
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words
    ]
    return {_ONE_WORD.get(w, w) for w in words} - _SMALL


def _split_by(text: str) -> set[str]:
    """What a title says its bars or lines stand for."""
    return _title(" ".join(_SPLIT_BY.findall(text))) - {"group", "level"}


def _money(text: str) -> list[str]:
    return [
        w for w in re.findall(r"[^\W_]+", text.lower()) if w in _MONEY or w in _PAIRED.split("|")
    ]


def _same_title(a: str, b: str, said_a: str, said_b: str) -> bool:
    """Is one title the other, or a shorter form of it? Only for titles of four words that carry meaning or more.
    `said_a` and `said_b` are all that each reader wrote about the chart. What only the longer title has must be
    there in the other reading, or it is another chart: "severe obesity" is not "obesity"."""
    if re.findall(r"[^\W_]+", a.lower()) == re.findall(r"[^\W_]+", b.lower()):
        return True
    if any(re.search(r"[A-Z0-9]\s*/|/\s*[A-Z0-9]|\w:\w", s) for s in (a, b)):
        return False  # a ratio of two series; "counseling/therapy" is none
    figures = [m[1].lower() for s in (a, b) if (m := _FIGURE.search(s))]
    if len(set(figures)) > 1:
        return False
    both = f"{said_a} {said_b}"
    less, more, said = _title(a, both), _title(b, both), _title(said_a, both)
    if len(less) > len(more):
        less, more, said = more, less, _title(said_b, both)
    extra = more - less
    if len(less) < 4 or not less <= more or not extra <= said:
        return False
    extra -= _split_by(a) | _split_by(
        b
    )  # "by age group" says how it is drawn, not that it is narrower
    if extra & _NARROWER:
        return False
    if (by := _split_by(a)) and (other := _split_by(b)) and by != other:
        return False
    if bool(_TERM.search(a)) != bool(_TERM.search(b)):
        return False
    for groups in _PEOPLE:
        if extra & set().union(*groups) and sum(bool(more & g) for g in groups) == 1:
            return False
    p, q = _money(a), _money(b)
    return not (p and q) or p == q


def is_title(name: str) -> bool:
    """A printed title instead of a symbol or the name of a series: four words that carry meaning, or more."""
    return len(_title(name)) >= 4


def same_chart_title(name: str, shows: str, other_name: str, other_shows: str) -> bool:
    """Do two readings give one title, each in the field it chose? The name that stands beside a title used as a
    description must then occur in the other reading too: "Germany" and "France" can share a description."""
    one, two = f"{name}; {shows}", f"{other_name}; {other_shows}"

    def occurs(name: str, said: str) -> bool:
        return _title(name, f"{one} {two}") <= _title(said, f"{one} {two}")

    return (
        _same_title(name, other_name, one, two)
        or (_same_title(shows, other_name, one, two) and occurs(name, two))
        or (_same_title(name, other_shows, one, two) and occurs(other_name, one))
    )


_AGES = re.compile(r"\b([0-9]{1,2})\s*(?:[-\u2013]|to)\s*([0-9]{1,2})\b")
_AND_OLDER = re.compile(r"\b([0-9]{1,2})(?:\s*\+| (?:years )?(?:and|or) (?:older|over)\b)", re.I)
_YEAR = re.compile(r"\b(?:19|20)[0-9]{2}\b")
_GROUPED_BY = re.compile(r"\bby\s+([^:;(|]*)", re.I)
# If only one of two readings has one of these in the title, they may be about two charts of one report.
_TELLING = frozenset(
    "severe change difference ratio cumulative projected forecast not no non without except excluding ex real "
    "adjusted unadjusted".split()
)


def _ages(text: str) -> set[str]:
    return {f"{a}-{b}" for a, b in _AGES.findall(text)} | {f"{a}+" for a in _AND_OLDER.findall(text)}  # fmt: skip


def contradict(
    title: str, said: str, other_title: str, other_said: str, telling: bool = True
) -> bool:
    """Is there anything that speaks against two differently worded descriptions meaning one chart? `title` is the
    name and printed title in one reading, `said` all it wrote about the chart. Used only beside other evidence:
    that nothing speaks against it shows nothing yet. `telling` is False if the printed title is the same, so that a
    word such as "without" can only come from how the name was worded."""
    figures = [
        {m.lower() for part in t.split("; ") for m in _FIGURE.findall(part)}
        for t in (title, other_title)
    ]
    groups = [set(_title(" ".join(_GROUPED_BY.findall(t)))) for t in (title, other_title)]
    pairs: list[list[set[str]]] = [
        figures,
        groups,
        [set(_YEAR.findall(t)) for t in (title, other_title)],
        [_ages(t) for t in (title, other_title)],
        [set(_tokens(t) & PLACES) for t in (title, other_title)],
        [set(_money(t)) for t in (title, other_title)],
        *(
            [{min(g) for g in people if set(g) & _title(t)} for t in (title, other_title)]
            for people in _PEOPLE
        ),
    ]
    if any(x and y and not x & y for x, y in pairs):
        return True
    if not telling:
        return False
    mine, theirs = _tokens(title) & _TELLING, _tokens(other_title) & _TELLING
    return bool(mine - _tokens(other_said) or theirs - _tokens(said))


def content(text: str) -> set[str]:
    """The words of a text that carry meaning."""
    return _title(text)


def same_printed_title(a: str, b: str, said_a: str, said_b: str) -> bool:
    """Did both readers copy one printed title?"""
    return is_title(a) and is_title(b) and (_same_title(a, b, said_a, said_b) or _runs_on(a, b))


def _runs_on(a: str, b: str) -> bool:
    """Is it one title with the same figure number, where one reader went on copying into the notes below it?"""
    one, two = (_FIGURE.match(t) for t in (a, b))
    if not (one and two and one[1].lower() == two[1].lower()):
        return False
    short, long = sorted((re.findall(r"\w+", t.lower()) for t in (a, b)), key=len)
    # Notes are a sentence of their own. "by sex" or "Among Men" after the title would make it another chart.
    rest = max(a, b, key=len)[len(min(a, b, key=len).rstrip(" .")) :]
    first = re.match(r"[\W\d]*([A-Z][A-Za-z]+)\b", rest)
    return (
        long[: len(short)] == short
        and first is not None
        and first[1].lower()
        not in {"among", "by", "in", "for", "and", "of", "with", "without", "per", "versus"}
        and len(re.findall(r"[A-Za-z]+", rest)) >= 4
    )


def other_years(a: str, b: str) -> bool:
    """Do both titles give years, and none in common? 2014 and 2014-2024 can be one title cut short."""
    x, y = set(_YEAR.findall(a)), set(_YEAR.findall(b))
    return bool(x and y and not x & y)


def mentioned(name: str, said: str) -> bool:
    return _title(name, said) <= _title(said, name)


# Every percentage ladder has these.
_LADDER = frozenset(
    "12.5% 14.6% 23.6% 33.33% 38.2% 61.8% 66.66% 70.7% 76.4% 78.6% 87.5% 88.6% 127.2% 138.2% 141.4% 161.8% 261.8% "
    "361.8% 423.6%".split()
)


def distinctive(value: str) -> bool:
    """A number that two charts would hardly share by chance: not a round one, nor a step of a ladder."""
    t = plain(value).rstrip("%")
    if (
        plain(value) in _LADDER
        or SHARE.match(plain(value))
        or not re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", t)
    ):
        return False
    whole = t.lstrip("-")
    return "." in whole or (len(whole) > 1 and int(whole) % 5 != 0)


def evenly_spaced(values: set[str]) -> bool:
    """An axis: 2.5, 5.0, 7.5, 10.0."""
    ns = sorted(float(plain(v).rstrip("%")) for v in values)
    return len({round(b - a, 6) for a, b in zip(ns, ns[1:], strict=False)}) <= 1


# What a description says is plotted. Two descriptions that name different ones are two charts.
_PLOTTED = (
    ("valuation", r"\b(valuations?|p/?e|cape|price[- ]to[- ]\w+|earnings multiples?)\b"),
    ("volume", r"\b(volumes?|turnover)\b"),
    ("breadth", r"\b(breadth|advance[- /]decline|percent(age)? of (stocks|members)|new highs)\b"),
    (
        "earnings",
        r"\b(earnings|revenues?|eps|sales|(net|gross|operating) (profits?|margins?)|dividends?)\b",
    ),
    ("oscillator", r"\b(rsi|macd|stochastics?|oscillator|relative strength index)\b"),
    ("size", r"\b(market cap\w*|shares outstanding)\b"),
    ("positions", r"\b(open interest|short interest|positioning|inflows?|outflows?|fund flows?)\b"),
    ("sentiment", r"\bsentiment\b"),
    ("drawdown", r"\bdrawdowns?\b"),
    # Last and loosest: people also call the line of a yield, an index or a return its price.
    (
        "price",
        r"\b(clos(e|ing)|prices?|candles?|candlesticks?|ohlc|yields?|returns?|performance|volatility)\b",
    ),
)


def measured(text: str) -> frozenset[str]:
    out = set()
    for name, words in _PLOTTED:
        if re.search(words, text, re.I):
            out.add(name)
            text = re.sub(
                words, " ", text, flags=re.I
            )  # "price-to-sales" is neither price nor sales
    return frozenset(out)


# --- Spans of time in a description: "2-year", "50d", "200 DMA", "50-, 100- and 200-day" ---------------
_ONES = "one two three four five six seven eight nine".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORDS = {w: n for n, w in enumerate(_ONES, 1)}
_WORDS |= {"ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "eighteen": 18, "hundred": 100}
_WORDS |= {w: 10 * n for n, w in enumerate(_TENS, 2)}
_WORDS |= {f"{t}-{o}": _WORDS[t] + _WORDS[o] for t in _TENS for o in _ONES}
_WORDS |= {"one-hundred": 100, "two-hundred": 200}
_WORD = "|".join(sorted((w.replace("-", "[ -]") for w in _WORDS), key=len, reverse=True))
_DIGITS = r"(?!(?:19|20)[0-9]{2}\b)[0-9]{1,4}(?:\.[0-9]+)?"  # not the year 2024
_AND = r"-?\s*(?:,\s*and\b|,\s*or\b|[,/&-]|\band\b|\bor\b|\bto\b)\s*"
_MINUTE, _HOUR, _DAY = 1, 60, 1440
_UNITS = {  # name: (pattern, how many, of minutes or months)
    "minutes": (r"min(?:ute)?s?", _MINUTE, "min"),
    "hours": (r"hours?|hrs?", _HOUR, "min"),
    "days": (r"days?|sessions?|d(?:s?ma|ema)", _DAY, "min"),
    "weeks": (r"weeks?|wks?|wma", 7 * _DAY, "min"),
    "months": (r"months?|mos?|mths?|mnths?", 1, "mo"),
    "quarters": (r"quarters?", 3, "mo"),
    "years": (r"years?|yrs?", 12, "mo"),
    "decades": (r"decades?", 120, "mo"),
}
_LETTERS = {"h": "hours", "d": "days", "w": "weeks", "y": "years", "M": "months"}
_SPAN = re.compile(
    rf"(?<![\w.$])(?P<n>(?:{_DIGITS}|{_WORD})(?:{_AND}(?:{_DIGITS}|{_WORD})){{0,9}})[\s-]*"
    r"(?:(?:trading|business|calendar|consecutive|straight|full)[\s-]+)?"
    rf"(?:{'|'.join(f'(?P<{k}>{v[0]})' for k, v in _UNITS.items())})\b",
    re.I,
)
_SHORT = re.compile(  # "10Y", "50 d"; not "2 y-axes" or "10M shares"
    rf"(?<![\w.$])(?P<n>{_DIGITS}(?:{_AND}{_DIGITS}){{0,9}})[ -]?(?P<unit>[hdwyHDWYmM])\b"
    r"(?![ -]?(?:ax[ei]s|scale|shares?|contracts?|barrels?|units?|people|jobs|tons?|ounces?|b/d|bpd)\b)"
)
_MONTHS = "1 2 3 4 5 6 9 12 15 18 24 30 36 48 60".split()  # 20M is an amount
_CURVE = re.compile(r"\b([0-9]{1,2})([ymsYMS])([0-9]{1,2})([ysYS])\b")  # "2s10s", "3m10y"
_INDEX = re.compile(  # the 500 of an index is no length
    r"\b(?:S\s?&\s?P|SP|Russell|Nasdaq|Nikkei|FTSE|CSI|Wilshire|Stoxx|TOPIX|KOSPI|DAX|CAC|IBEX|Dow|Fortune)"
    r"[\s-]*[0-9]{2,4}\b(?![\s-]*(?:[dwy]|days?|weeks?|months?|years?|yrs?|[dsew]?ma)\b)",
    re.I,
)
_LAST = re.compile(r"\b(past|last|previous|prior|trailing) (?=(day|week|month|quarter|year|decade)\b)", re.I)  # fmt: skip
_JOINED = re.compile(r"[\s,/&+()-]*(?:(?:and|or|the|its|a)[\s,/&+()-]+)*", re.I)
# What is measured over a span of time, directly after the span ("2-day price change") or before it ("change over
# the past 2 days"). Averages, lines and time axes are not attached like this.
_FILL = r"(?:(?:price|total|percent(?:age)?|net|fund|inflation|(?!(?:and|or|with|lines?|averages?|support|resistance|chart|data|[dsew]?ma)\b)\w+)\W+){0,2}"  # fmt: skip
_OVER = r"(?:(?:over|in|for|during|of|on|from|vs|versus|since|the|past|last|previous|prior|trailing|rolling)\W+)*"
_MOVE = (
    r"(?:changes?|chg|returns?|gains?|loss(?:es)?|declines?|drops?|rises?|falls?|advances?|increases?|decreases?|yields?|"
    r"rates?|roc|volatility|momentum|growth|spreads?|moves?|inflation|(?:in|out)?flows?)\b"
)
_ATTACHED = re.compile(rf"\W*{_FILL}(?:{_MOVE}|(?:performance|treasur(?:y|ies)|notes?|bonds?|bills?)\b)", re.I)  # fmt: skip
_AFTER_MOVE = re.compile(rf"\b{_MOVE}\W+{_OVER}$", re.I)
# Without a number: "annual returns", "YoY". A daily yield is one drawn every day, so there it says nothing.
_TURN = (
    r"(?:changes?|chg|returns?|gains?|loss(?:es)?|declines?|increases?|decreases?|growth|moves?|inflation|"
    r"performance|(?:in|out)?flows?)\b"
)
_EVERY = {
    rf"(?:daily(?=\W+{_FILL}{_TURN})|day[- ](?:over|on)[- ]day|dod)": (1.0 * _DAY, "min"),
    rf"(?:weekly(?=\W+{_FILL}{_TURN})|week[- ](?:over|on)[- ]week|wow)": (7.0 * _DAY, "min"),
    rf"(?:monthly(?=\W+{_FILL}{_TURN})|month[- ](?:over|on)[- ]month|mom|m/m)": (1.0, "mo"),
    rf"(?:quarterly(?=\W+{_FILL}{_TURN})|quarter[- ](?:over|on)[- ]quarter|qoq|q/q)": (3.0, "mo"),
    rf"(?:(?:annual|yearly)(?=\W+{_FILL}{_TURN})|year[- ](?:over|on)[- ]year|yoy|y/y)": (
        12.0,
        "mo",
    ),
    r"(?:ytd|year[- ]to[- ]date)": (0.0, "this year"),
}
_PRICE = re.compile(r"\b(prices?|candles?|candlesticks?|clos(e|es|ing))\b", re.I)
# Here the average is not drawn over a price: it is what is measured.
_AGAINST = re.compile(
    r"(\b(percent(age)?|share|number|proportion)\b|%)( of)?( \w+){0,2} (stocks|members|issues|components|constituents|"
    r"companies)\b|((?<![0-9])(?<![0-9] )%|\b(percent(age)?|distance|deviation))( of)?( price)? (above|below|from)\b",
    re.I,
)

Span = tuple[float, str]


def _count(text: str) -> float:
    return float(_WORDS.get(re.sub(r"\s+", "-", text.lower()), 0) or text)


@lru_cache(4096)
def spans(text: str) -> tuple[frozenset[Span], frozenset[Span], frozenset[Span]]:
    """The spans of time a description names, in minutes or months: 2 days are not 2 years, but 12 months are
    one year. A small m can be either, so it keeps its letter.

    Three sets: all of them; those a change, return, yield and the like is measured over; and those that say what
    kind of change it is, as in "2-day returns", "annual returns" and "YoY".
    """
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    text = _INDEX.sub("", text)
    text = _LAST.sub(r"\1 1 ", text)
    text = _CURVE.sub(
        lambda m: f"{m[1]}{m[2].replace('s', 'y')} and {m[3]}{m[4].replace('s', 'y')}", text
    )
    amounts = bool(re.search(r"\b(volumes?|turnover|shares|contracts)\b", text, re.I))
    runs: list[list[re.Match[str]]] = []  # "2-day and 5-day returns" is one run: both are attached
    for m in sorted([*_SPAN.finditer(text), *_SHORT.finditer(text)], key=lambda m: m.start()):
        if m.re is _SHORT and m["unit"] == "M" and (amounts or m["n"] not in _MONTHS):  # fmt: skip
            continue  # millions
        near = runs and _JOINED.fullmatch(text, runs[-1][-1].end(), m.start())
        runs[-1].append(m) if near else runs.append([m])
    named, over, kind = set(), set(), set()
    for run in runs:
        found = set()
        for m in run:
            letter = m["unit"] if m.re is _SHORT else ""
            name = _LETTERS.get(letter, _LETTERS.get(letter.lower(), "")) or str(m.lastgroup)
            times, unit = (1, "m") if letter == "m" else _UNITS[name][1:]
            for n in re.findall(rf"{_DIGITS}|{_WORD}", m["n"], re.I):
                found.add((_count(n) * times, unit))
        named |= found
        if _ATTACHED.match(text, run[-1].end()):
            kind |= found
        elif _AFTER_MOVE.search(text, 0, run[0].start()):
            over |= found
    for words, every in _EVERY.items():
        if re.search(rf"\b{words}\b", text, re.I):
            kind.add(every)
    return frozenset(named), frozenset(over | kind), frozenset(kind)


def _fits(p: Span, q: Span) -> bool:
    """Can these be one span? 52 weeks are a year and 30 days a month, but 50 days are not 51."""
    if "m" in (p[1], q[1]) and p[1] != q[1]:
        letter, other = (p, q) if p[1] == "m" else (q, p)
        return any(_fits((letter[0], unit), other) for unit in ("min", "mo"))
    if p[1] == q[1] or not {p[1], q[1]} <= {"min", "mo"}:
        return p == q
    a, b = (n * (365.25 * _DAY / 12 if unit == "mo" else 1) for n, unit in (p, q))
    return abs(a - b) <= 0.02 * max(a, b)


def _differ_in(x: frozenset[Span], y: frozenset[Span]) -> bool:
    """Has each a span that the other lacks? If only one has more, it says more, and nothing contradicts."""
    return any(not any(_fits(p, q) for q in y) for p in x) and any(
        not any(_fits(p, q) for q in x) for p in y
    )


def other_spans(a: str, b: str) -> bool:
    """Do the descriptions name different spans, as in "2-year yield" and "10-year yield", or "2-day return" and
    "2-year return"? If both show a price, each may have picked another of the averages drawn over it, or
    judged the length of the time axis differently. Then only what a change is measured over counts."""
    (named, over, kind), (named_b, over_b, kind_b) = spans(a), spans(b)
    if all(_PRICE.search(s) and not _AGAINST.search(s) for s in (a, b)):
        named, named_b = over, over_b
    return _differ_in(named, named_b) or _differ_in(kind, kind_b)


def measures(name: str) -> bool:
    """Does a name itself say what is measured, as in "S&P 500 2-day returns"? "AAPL 1D" has only a bar size."""
    return bool(spans(name)[1])
