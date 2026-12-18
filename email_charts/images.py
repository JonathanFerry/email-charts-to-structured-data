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


def views(im):
    """The whole chart, plus four enlarged quarters when small print would be lost."""
    whole = im.copy()
    whole.thumbnail((1560, 1560))
    out = [whole]
    if max(im.size) > 1560:
        w, h = im.size
        ox, oy = w // 20, h // 20       # overlap, so nothing is cut in half
        for box in ((0, 0, w // 2 + ox, h // 2 + oy), (w // 2 - ox, 0, w, h // 2 + oy),
                    (0, h // 2 - oy, w // 2 + ox, h), (w // 2 - ox, h // 2 - oy, w, h)):
            q = im.crop(box)
            q.thumbnail((1560, 1560))
            out.append(q)
    return out
