"""What counts as a printed number, and when two readings describe the same kind of label."""

from __future__ import annotations

import re

_DASH = "\u2212\u2013\u2014\u2012\ufe63\uff0d"  # minus signs and dashes used as one
_THOUSANDS = re.compile(r"(?<![0-9?.,])(?!0)[0-9?]{1,3}(?:,[0-9?]{3})+(?![0-9?,])")
_NUMBER = re.compile(r"(?:(?<![\w.%)])-)?(?:[0-9?]+(?:\.[0-9?]+)?|\.[0-9?]+)(?:e[+-]?[0-9?]+\b)?")
_ESTIMATE = re.compile(
    r"[~\u2248\u2243\u223c\u2245\u2252\u301c\uff5e\u00b1]|\+/-|[0-9]\s*-?ish\b|\bca?\.\s*[0-9]|"
    r"\b(about|approx\w*|around|roughly|nearly|almost|circa|est|estimated?|estimation|eyeballed|"
    r"interpolated|extrapolated|unlabel\w*|no printed|"
    r"(judged|read|taken|measured|inferred|derived) (from|off|against) (the |an? )?(\w+[- ])?(axis|scale|grid\w*))\b",
    re.I,
)
SHARE = re.compile(r"^-?[0-9?]+(?:\.[0-9?]+)?%?\(-?[0-9?][0-9?]*(?:\.[0-9?]+)?\)$")


def plain(value: str) -> str:
    """The value in one form for comparing: no spaces around it, no dollar signs, one kind of minus.

    A comma goes only where it separates thousands: "1,50" is not 150. A space between two digits stays,
    and so do other currencies, units, comparison signs and brackets, because they change the meaning.
    """
    t = value.lower().replace("$", "").translate(dict.fromkeys(map(ord, _DASH), "-"))
    t = _THOUSANDS.sub(lambda m: m[0].replace(",", ""), t)
    t = re.sub(r"(?<![0-9?.])\s+|\s+(?![0-9?.])", "", t.strip())
    return re.sub(r"(?<![0-9?.])\.(?=[0-9?])", "0.", t)


def numbers(value: str) -> list[str]:
    """Every number in a value, thousands commas removed, in order. Digits may be "?"."""
    t = value.lower().replace("$", "").translate(dict.fromkeys(map(ord, _DASH), "-"))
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
    t = value.lower().replace("$", "").translate(dict.fromkeys(map(ord, _DASH), "-"))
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


def why_not_a_number(value: str, what: str = "") -> str:
    """Why this can never be confirmed as a printed number, or "" if it can."""
    if _ESTIMATE.search(value) or _ESTIMATE.search(what):
        return "an estimate, not a printed number"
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


def role(what: str, value: str = "") -> str:
    """Which kind of label this is, or "" when the reader's words don't say, or say two things."""
    found = [name for name, words in _SPECIFIC if re.search(words, what, re.I)]
    if len(found) > 1:
        return ""
    # "61.80% (138.20)" says itself that it belongs to a ladder or fan, whatever the words.
    if not found and SHARE.match(plain(value)):
        return "ladder"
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
    return a == b or (bool({a, b} & vague) and "cursor" not in (a, b))


def timeframe(text: str) -> str:
    """Daily, 1 day and D are one bar size; so are 60 min and 1 hour. A capital M means months."""
    text = re.sub(r"\(.*?\)", "", text).strip() or text
    if m := re.fullmatch(r"([0-9]*) ?M", text):
        return f"{int(m[1] or 1)}mo"
    t = re.sub(r"[^\w.]|_", "", text.lower()).strip(".")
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
_FILLER = frozenset(
    "the index indx inc corp corporation co company ltd plc nyse nasdaq amex".split()
)

# Names and tickers of the best-known indexes, which readers use for one another.
_ALIASES = (
    ("spx", "s p 500", "sp500", "gspc", "inx"),
    ("ndx", "nasdaq 100"),
    ("dji", "djia", "dow jones industrial average"),
    ("rut", "russell 2000"),
    ("vix", "cboe volatility"),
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


# Words beside a name that say where or how, not which series. Two charts can share all of these.
_PLACES = frozenset(
    "us usa uk eu euro eurozone europe japan china germany france canada australia india brazil global world "
    "usd eur gbp jpy cny chf cad aud".split()
)
_CONTEXT = _PLACES | frozenset(
    "nasdaq nyse amex arca cboe cme comex nymex otc tsx lse gs gm cm index indx indices daily weekly monthly "
    "quarterly yearly annual hourly intraday day week month year hour minute min price close closing open "
    "volume futures future spot etf stock stocks equity equities fund chart yoy mom qoq sa nsa adjusted "
    "change percent log linear line candles candlestick".split()
)
_BAR = re.compile(r"[0-9]+(m|min|h|hr|d|w|wk|mo|y|yr)?")
# Names of whole families of series: what follows them decides which one it is.
_FAMILIES = frozenset("cpi ppi pce gdp pmi ism nfp ip hpi m1 m2 eps pe".split())
_EXCHANGE = re.compile(r"^\s*(nasdaq|nyse|amex|arca|cboe|tsx|lse)\s*:\s*", re.I)


def _pieces(text: str) -> tuple[set[frozenset[str] | str], set[str]]:
    """The names in a symbol text, and the countries and currencies beside them.

    "Apple Inc. (AAPL)" is Apple and AAPL. "SPX S&P 500 Large Cap Index" starts with a ticker, so it is
    SPX too. "CPI (US)" is CPI, with a country.
    """
    parts = re.split(r"[()\[\]{}|,;]|\s[-\u2013\u2014]\s", text)
    first = parts[0]
    if (m := re.match(r"\s*[$@^/]*([A-Z]{2,5})\s+(?=\S)", first)) and re.search(r"[a-z]", first):
        if m[1].lower() not in _CONTEXT | _FAMILIES:
            parts[:1] = [m[1], first[m.end() :]]
    names: set[frozenset[str] | str] = set()
    places: set[str] = set()
    for words in map(symbol, parts):
        if all(w in _CONTEXT or _BAR.fullmatch(w) for w in words):
            places |= words & _PLACES
        else:
            names.add(_ticker(words) or words)
    return names, places


def same_symbol(a: str, b: str) -> bool:
    """ "S&P 500" and "S&P 500 Index (SPX)" are one series; "Gold" and "Gold Miners" are not."""
    a, b = _EXCHANGE.sub("", a), _EXCHANGE.sub("", b)
    if not symbol(a) or not symbol(b):
        return False
    # A ratio of two series contains each of their names but is neither.
    ratio = [
        bool(re.search(r"\w\s*/\s*\w|\w:\w|\b(vs|versus|ratio|minus|spread)\b", s, re.I))
        for s in (a, b)
    ]
    if any(ratio):  # the order matters: A/B is not B/A
        return re.findall(r"[^\W_]+", a.lower()) == re.findall(r"[^\W_]+", b.lower())
    x, y = symbol(a), symbol(b)
    if x == y:
        return True
    (names_a, places_a), (names_b, places_b) = _pieces(a), _pieces(b)
    if places_a and places_b and not places_a & places_b:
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
