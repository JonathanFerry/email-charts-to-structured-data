"""The scorer's own reading of a label's description and a bar size, separate from the code being scored."""


def role(what: str, value: str) -> str:
    w = what.lower()
    for name, words in (
        ("cursor", ("cursor", "crosshair", "cross-hair", "hover")),
        ("last price", ("last", "latest", "current", "closing")),
        ("fan", ("fan",)),
        ("ladder", ("ladder", "fib", "retrace")),
        ("tag", ("tag", "label", "box")),
        ("line", ("line", "level")),
    ):
        if any(x in w for x in words):
            return name
    return ""


BARS = {
    "Daily": ("daily", "d", "1d", "day", "1day", "d1"),
    "Weekly": ("weekly", "w", "1w", "week", "1week", "w1"),
    "Monthly": ("monthly", "1mo", "month", "1month", "mn", "mn1"),
    "60 min": ("60min", "60m", "60mins", "60minutes", "1h", "h", "h1", "1hour", "hourly"),
}


def bars(text: str) -> str:
    """The drawn wording for any usual way to write it. Anything else stays as it is."""
    if text.strip() in ("M", "1M"):  # a small m means minutes
        return "Monthly"
    short = "".join(ch for ch in text.lower() if ch.isalnum())
    return next((name for name, words in BARS.items() if short in words), text)
