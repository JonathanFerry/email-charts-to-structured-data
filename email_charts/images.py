"""Image work that needs no AI: skip tiny files, spot repeats, build thumbnail sheets."""
import base64, hashlib, io
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = 40_000_000     # refuse absurdly large files
MIN_SIDE = 150


def open_rgb(path):
    with Image.open(path) as im:
        if im.size[0] * im.size[1] > Image.MAX_IMAGE_PIXELS:
            raise ValueError('image too large')
        im.seek(0)
        rgba = im.convert('RGBA')
    flat = Image.new('RGB', rgba.size, 'white')     # see-through charts are drawn for white pages
    flat.paste(rgba, mask=rgba.getchannel('A'))
    return flat


def fingerprint(im):
    """Same pixels, same fingerprint, whatever the file format. Near-copies are deliberately not matched:
    in a test on 4,841 real email images they were rare, and one changed digit can look smaller than re-saving does."""
    return hashlib.sha256(repr(im.size).encode() + im.tobytes()).hexdigest()


def sheet(ims, cols=5, cell=(300, 210)):
    """Numbered thumbnails on one picture, 1 at top left."""
    out = Image.new('RGB', (cols * cell[0], -(-len(ims) // cols) * cell[1]), (60, 60, 60))
    draw = ImageDraw.Draw(out)
    for n, im in enumerate(ims):
        x, y = n % cols * cell[0], n // cols * cell[1]
        t = im.copy()
        t.thumbnail((cell[0] - 6, cell[1] - 24))
        out.paste(t, (x + 3, y + 21))
        draw.text((x + 4, y + 3), f'#{n + 1}', fill='yellow', font_size=16)
    return out


def b64png(im):
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return base64.b64encode(buf.getvalue()).decode()


def views(im, grid=3):
    """The whole chart, plus enlarged overlapping tiles when small print would be lost."""
    whole = im.copy()
    whole.thumbnail((1560, 1560))
    out = [whole]
    if max(im.size) > 1200:
        w, h = im.size
        for r in range(grid):
            for c in range(grid):
                box = (max(0, round((c - .12) * w / grid)), max(0, round((r - .12) * h / grid)),
                       min(w, round((c + 1.12) * w / grid)), min(h, round((r + 1.12) * h / grid)))
                q = im.crop(box)
                f = 1560 / max(q.size)      # really enlarge: small price labels are misread at their own size
                out.append(q.resize((round(q.width * f), round(q.height * f)), Image.LANCZOS))
    return out
