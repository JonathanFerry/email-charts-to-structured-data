"""The scorer's own reading of a label's description, separate from the code being scored."""


def role(what: str, value: str) -> str:
    w = what.lower()
    for name, words in (
        ("cursor", ("cursor", "crosshair")),
        ("last price", ("last",)),
        ("fan", ("fan",)),
        ("ladder", ("ladder", "fib", "retrace")),
        ("tag", ("tag", "label", "box")),
        ("line", ("line", "level")),
    ):
        if any(x in w for x in words):
            return name
    return ""
