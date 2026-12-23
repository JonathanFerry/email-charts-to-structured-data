"""What counts as a printed number, and when two readings describe the same kind of label."""

from __future__ import annotations

import re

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


_SPAN = re.compile(r"\b([0-9]+)[- ]?(?:d|days?|w|weeks?|months?|y|yrs?|years?)\b", re.I)


def other_spans(a: str, b: str) -> bool:
    """Do the descriptions name different spans, as in "2-year yield" and "10-year yield"? Not if both show a
    price: then each may have picked another of the averages drawn over it."""
    price = r"\b(prices?|candles?|candlesticks?|clos(e|es|ing))\b"
    x, y = (set(_SPAN.findall(s)) for s in (a, b))
    both = re.search(price, a, re.I) and re.search(price, b, re.I)
    return bool(x - y and y - x and not both)
