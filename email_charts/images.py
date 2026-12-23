"""Image work that needs no AI: open safely, spot repeats, build thumbnail sheets and enlarged tiles."""

from __future__ import annotations

import base64
import hashlib
import io
import warnings
from collections.abc import Sequence

from PIL import Image, ImageDraw, UnidentifiedImageError

MAX_PIXELS = 40_000_000
MIN_SIDE, MIN_AREA = 40, 150 * 150
LONG = 1560  # longest side sent to Claude


class ImageProblem(Exception):
    """Why a picture can't be used. `label` is the state it gets; "unavailable" is tried again."""

    def __init__(self, label: str, why: str) -> None:
        super().__init__(why)
        self.label = label


# The formats emails use for pictures. Others stay closed: opening an EPS file, for one, starts another
# program on code that came with the email.
FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "BMP", "TIFF")


def open_rgb(path: str, sha256: str = "") -> Image.Image:
    """The picture on white. With `sha256`, the file must still be the one that was saved."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as e:  # the file system, not the picture
        raise ImageProblem("unavailable", f"cannot open ({type(e).__name__})") from None
    if sha256 and hashlib.sha256(data).hexdigest() != sha256:
        raise ImageProblem("unavailable", "the saved file has changed or was cut off")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=FORMATS) as im:
                if im.size[0] * im.size[1] > MAX_PIXELS:
                    raise ImageProblem("excluded", "larger than 40 million pixels")
                im.seek(0)
                rgba = im.convert("RGBA")
    except UnidentifiedImageError:
        raise ImageProblem("unsupported", "not a picture format this tool can open") from None
    except Image.DecompressionBombError:
        raise ImageProblem("excluded", "larger than 40 million pixels") from None
    except ImageProblem:
        raise
    except Exception:  # damaged pictures make the library fail in many ways; none may stop a run
        raise ImageProblem("unreadable", "the picture is damaged") from None
    flat = Image.new("RGB", rgba.size, "white")  # see-through charts are drawn for white pages
    flat.paste(rgba, mask=rgba.getchannel("A"))
    return flat


def too_small(size: tuple[int, int]) -> bool:
    """Logos and spacers. A chart can be a wide strip, so its height alone does not rule it out."""
    return min(size) < MIN_SIDE or size[0] * size[1] < MIN_AREA


def fingerprint(im: Image.Image) -> str:
    """Same pixels, same fingerprint, whatever the file format.

    Near-copies are deliberately not matched: in a test on several thousand real email images they were
    rare, and one changed digit can look smaller than re-saving does.
    """
    return hashlib.sha256(repr(im.size).encode() + im.tobytes()).hexdigest()


def sheet(
    ims: Sequence[Image.Image], cols: int = 5, cell: tuple[int, int] = (300, 210)
) -> Image.Image:
    """Numbered thumbnails on one picture, 1 at top left."""
    out = Image.new("RGB", (cols * cell[0], -(-len(ims) // cols) * cell[1]), (60, 60, 60))
    draw = ImageDraw.Draw(out)
    for n, im in enumerate(ims):
        x, y = n % cols * cell[0], n // cols * cell[1]
        t = im.copy()
        t.thumbnail((cell[0] - 6, cell[1] - 24))
        out.paste(t, (x + 3, y + 21))
        draw.text((x + 4, y + 3), f"#{n + 1}", fill="yellow", font_size=16)
    return out


def b64png(im: Image.Image) -> str:
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def grid(size: tuple[int, int]) -> tuple[int, int]:
    """Columns and rows of tiles. A long strip is cut along its length only."""
    w, h = size
    n = 3 if max(w, h) > 1200 else 2
    ratio = max(w, h) / min(w, h)
    if ratio < 4:
        return n, n
    along = min(9, max(n, round(ratio / 1.5)))
    return (along, 1) if w > h else (1, along)


def views(im: Image.Image) -> list[Image.Image]:
    """The whole chart, plus enlarged overlapping tiles.

    Small print is misread at its own size, above all on small pictures.
    """
    whole = im.copy()
    whole.thumbnail((LONG, LONG))
    out, (w, h) = [whole], im.size
    cols, rows = grid(im.size)
    for r in range(rows):
        for c in range(cols):
            box = (
                max(0, round((c - 0.12) * w / cols)),
                max(0, round((r - 0.12) * h / rows)),
                min(w, round((c + 1.12) * w / cols)),
                min(h, round((r + 1.12) * h / rows)),
            )
            q = im.crop(box)
            f = min(LONG / max(q.size), 5)
            size = (max(1, round(q.width * f)), max(1, round(q.height * f)))
            out.append(q.resize(size, Image.Resampling.LANCZOS))
    return out
