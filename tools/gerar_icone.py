"""Gera assets/icone.ico, icone.png, icone64.png e as figuras da janela (assets/ui/).

Uso: python tools/gerar_icone.py   (precisa do Pillow; só para quem mexe no visual)
"""
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets")

GOLD, GOLD_HI, GOLD_LO = (214, 178, 106), (255, 232, 170), (128, 92, 42)
SCALES = (100, 125, 150, 175, 200)
# mesma ordem de veredito/ui.py
GLYPHS = ["pin", "pin_on", "compact", "expand", "gear", "left", "right", "link", "close", "warn"]
MEDALS = {"VENDER": (255, 206, 104), "PEGAR": (130, 214, 130), "CONFERIR": (138, 182, 255), "DESCARTAR": (240, 112, 88),
          "BAIXAR": (255, 160, 92), "SUBIR": (130, 214, 130), "MANTER": (255, 206, 104), "?": (176, 168, 152),
          "ERRO": (240, 112, 88)}
FRAMES = 24


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def octagon(size, inset, cut=0.29):
    a, b = inset, size - inset
    k = (b - a) * cut
    return [(a + k, a), (b - k, a), (b, a + k), (b, b - k), (b - k, b), (a + k, b), (a, b - k), (a, a + k)]


def gradient(size, top, bottom):
    g = Image.new("RGB", (1, size))
    for y in range(size):
        g.putpixel((0, y), mix(top, bottom, y / max(1, size - 1)))
    return g.resize((size, size))


def paint(img, shape, top, bottom):
    """Pinta a máscara `shape` com um degradê vertical."""
    img.paste(gradient(img.size[0], top, bottom), (0, 0), shape)


def mask(size, draw):
    m = Image.new("L", (size, size), 0)
    draw(ImageDraw.Draw(m))
    return m


def balance(n, angle=0.0, heavy=1.0, base=True, cx=0.5, cy=0.5, r=0.5, gems=True):
    """Balança em RGBA n x n. `angle` em graus: inclina o braço, e os pratos ficam na vertical."""
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    u = n * r * 2
    X, Y = lambda x: n * cx + (x - 0.5) * u, lambda y: n * cy + (y - 0.5) * u
    t = 0.030 * heavy * u
    piv = (X(0.5), Y(0.27))
    arm = 0.33 * u
    a = math.radians(angle)
    ends = [(piv[0] + s * arm * math.cos(a), piv[1] + s * arm * math.sin(a)) for s in (-1, 1)]

    def metal(d):
        d.rounded_rectangle([X(0.5) - t * .75, piv[1], X(0.5) + t * .75, Y(0.82)], t * .5, fill=255)
        d.line(ends, fill=255, width=round(t * 1.5))
        for e in ends:
            d.ellipse([e[0] - t, e[1] - t, e[0] + t, e[1] + t], fill=255)
        d.ellipse([piv[0] - t * 1.7, piv[1] - t * 1.7, piv[0] + t * 1.7, piv[1] + t * 1.7], fill=255)
        d.polygon([(X(0.5), Y(0.09)), (X(0.5) + t * 1.7, Y(0.17)), (X(0.5), Y(0.25)), (X(0.5) - t * 1.7, Y(0.17))], fill=255)
        if base:
            d.polygon([(X(0.40), Y(0.86)), (X(0.60), Y(0.86)), (X(0.56), Y(0.79)), (X(0.44), Y(0.79))], fill=255)
            d.rounded_rectangle([X(0.31), Y(0.855), X(0.69), Y(0.915)], t * .5, fill=255)
        for e in ends:
            w, top, h = 0.155 * u, e[1] + 0.27 * u, 0.075 * u
            for s in (-1, 1):
                d.line([e, (e[0] + s * w * .92, top)], fill=255, width=max(1, round(t * .55)))
            d.pieslice([e[0] - w, top - h * 1.25, e[0] + w, top + h * 1.25], 0, 180, fill=255)
    paint(img, mask(n, metal), GOLD_HI, mix(GOLD, GOLD_LO, .45))
    if gems:
        for e, (hi, lo) in zip(ends, (((150, 200, 255), (52, 92, 196)), ((255, 226, 120), (196, 118, 28)))):
            g, y = 0.068 * u, e[1] + 0.27 * u - 0.045 * u
            shape = mask(n, lambda d: d.polygon([(e[0], y - g * 1.15), (e[0] + g, y), (e[0] + g * .55, y + g * .7),
                                                 (e[0] - g * .55, y + g * .7), (e[0] - g, y)], fill=255))
            layer = Image.new("RGBA", (n, n), (0, 0, 0, 0))
            layer.paste(gradient(n, hi, lo), (0, 0), shape)
            facet = mask(n, lambda d: d.polygon([(e[0], y - g * 1.15), (e[0] - g, y), (e[0] - g * .1, y)], fill=110))
            layer.paste((255, 255, 255), (0, 0), facet)
            img.alpha_composite(layer)
    return img


def icon(px):
    """Ícone no tamanho pedido. Nos pequenos some o enfeite e o traço engrossa, para dar para ler na barra de tarefas."""
    ss = 8 if px <= 64 else 4
    n = px * ss
    small = px <= 32
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    rim = n * (0.055 if small else 0.045)
    paint(img, mask(n, lambda d: d.polygon(octagon(n, n * .01), fill=255)), (30, 20, 10), (14, 9, 5))
    paint(img, mask(n, lambda d: d.polygon(octagon(n, n * .025), fill=255)), GOLD_HI, GOLD_LO)
    if not small:
        paint(img, mask(n, lambda d: d.polygon(octagon(n, n * .025 + rim), fill=255)), (40, 26, 13), (20, 12, 6))
        paint(img, mask(n, lambda d: d.polygon(octagon(n, n * .045 + rim), fill=255)), mix(GOLD, GOLD_LO, .5), GOLD)
    inner = n * .025 + rim + (0 if small else n * .030)
    hole = mask(n, lambda d: d.polygon(octagon(n, inner), fill=255))
    paint(img, hole, (44, 20, 14), (14, 9, 9))
    glow = Image.new("L", (n, n), 0)
    ImageDraw.Draw(glow).ellipse([n * .2, n * .12, n * .8, n * .72], fill=170)
    glow = ImageChops.multiply(glow.filter(ImageFilter.GaussianBlur(n * .13)), hole)
    img.paste((150, 52, 26), (0, 0), glow)
    b = balance(n, angle=0 if small else -7, heavy=1.9 if px <= 20 else 1.6 if small else 1.15, base=True,
                r=0.40 if small else 0.355, cy=0.50, gems=px >= 24)
    if not small:
        sh = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        sh.paste((0, 0, 0, 170), (0, round(n * .012)), b.getchannel("A"))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(n * .012)))
    img.alpha_composite(b)
    return img.resize((px, px), Image.LANCZOS)


# --- figuras da janela ----------------------------------------------------------------------------

def glyph(name, n, color):
    """Figura de botão, desenhada numa grade de 20 x 20."""
    k = n / 20
    P = lambda *xy: [(x * k, y * k) for x, y in xy]
    w = round(1.7 * k)

    def line(d, *xy, fill=255, width=w):
        pts = P(*xy)
        d.line(pts, fill=fill, width=width, joint="curve")
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=fill)

    def draw(d):
        if name in ("pin", "pin_on"):
            head = P((7.2, 3), (12.8, 3), (12.2, 8.6), (14.6, 11.6), (5.4, 11.6), (7.8, 8.6))
            d.polygon(head, fill=255)
            if name == "pin":
                d.polygon(P((9, 4.7), (11, 4.7), (10.6, 9.3), (11.4, 10.1), (8.6, 10.1), (9.4, 9.3)), fill=0)
            line(d, (10, 11.6), (10, 17.2))
        elif name in ("compact", "expand"):
            s = 1 if name == "compact" else -1
            for y, v in ((6.2, 1), (13.8, -1)):
                m = 1.9 * v * s
                line(d, (6, y - m), (10, y + m), (14, y - m))
        elif name == "gear":
            c = 10 * k
            for i in range(8):
                a = i * math.pi / 4
                dx, dy = math.cos(a), math.sin(a)
                q = [(c + (dx * r - dy * h) * k, c + (dy * r + dx * h) * k) for r, h in ((4, -1.7), (7.8, -1.2), (7.8, 1.2), (4, 1.7))]
                d.polygon(q, fill=255)
            d.ellipse([c - 5.6 * k, c - 5.6 * k, c + 5.6 * k, c + 5.6 * k], fill=255)
            d.ellipse([c - 2.5 * k, c - 2.5 * k, c + 2.5 * k, c + 2.5 * k], fill=0)
        elif name in ("left", "right"):
            s = 1 if name == "left" else -1
            line(d, (10 + 2.4 * s, 5), (10 - 2.6 * s, 10), (10 + 2.4 * s, 15), width=round(2 * k))
        elif name == "link":
            line(d, (9, 5), (4.5, 5), (4.5, 15.5), (15, 15.5), (15, 11))
            line(d, (12, 4), (16, 4), (16, 8))
            line(d, (15.8, 4.2), (9.4, 10.6))
        elif name == "close":
            line(d, (5.5, 5.5), (14.5, 14.5)); line(d, (14.5, 5.5), (5.5, 14.5))
        elif name == "warn":
            d.polygon(P((10, 3), (18, 16.6), (2, 16.6)), fill=255)
            line(d, (10, 8), (10, 11.6), fill=0); d.ellipse([9.1 * k, 13.2 * k, 10.9 * k, 15 * k], fill=0)
    img = Image.new("RGBA", (n, n), color + (0,))
    img.putalpha(mask(n, draw))
    return img


def medal(word, color, n):
    """Medalhão octogonal do veredito."""
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    dark = mix(color, (10, 8, 6), .86)
    paint(img, mask(n, lambda d: d.polygon(octagon(n, n * .02), fill=255)), mix(color, (255, 255, 255), .25), mix(color, (0, 0, 0), .6))
    paint(img, mask(n, lambda d: d.polygon(octagon(n, n * .065), fill=255)), mix(color, (10, 8, 6), .72), dark)
    paint(img, mask(n, lambda d: (d.polygon(octagon(n, n * .10), fill=255), d.polygon(octagon(n, n * .115), fill=0))),
          mix(color, dark, .45), mix(color, dark, .75))
    k = n / 56
    P = lambda *xy: [(x * k, y * k) for x, y in xy]
    w = round(3.4 * k)

    def line(d, *xy, width=w, fill=255):
        pts = P(*xy)
        d.line(pts, fill=fill, width=width, joint="curve")
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=fill)

    def ring(d, x, y, r, width=w):
        d.ellipse([(x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k], outline=255, width=width)

    def draw(d):
        if word == "VENDER":      # pilha de moedas
            for y in (37, 31, 25):
                d.ellipse([15 * k, (y - 5) * k, 41 * k, (y + 5) * k], fill=0)
                d.rectangle([15 * k, y * k, 41 * k, (y + 3) * k], fill=255)
                d.ellipse([15 * k, (y - 2) * k, 41 * k, (y + 8) * k], fill=255)
                d.ellipse([15 * k, (y - 5) * k, 41 * k, (y + 5) * k], fill=0)
                d.ellipse([15 * k, (y - 5) * k, 41 * k, (y + 5) * k], outline=255, width=round(2.2 * k))
            d.ellipse([19 * k, 22.6 * k, 37 * k, 27.4 * k], fill=255)
        elif word == "PEGAR":     # escudo com visto
            line(d, (28, 13), (40, 17), (39, 30), (28, 43), (17, 30), (16, 17), (28, 13), width=round(2.8 * k))
            line(d, (22, 27), (27, 32), (35, 21))
        elif word == "CONFERIR":  # lupa
            ring(d, 25.5, 25, 9.5); line(d, (33, 32.5), (40, 40), width=round(4.6 * k))
        elif word == "DESCARTAR":
            line(d, (19, 19), (37, 37), width=round(4.4 * k)); line(d, (37, 19), (19, 37), width=round(4.4 * k))
        elif word in ("BAIXAR", "SUBIR"):
            f = (lambda y: y) if word == "BAIXAR" else (lambda y: 56 - y)
            line(d, (28, f(15)), (28, f(39)), width=round(4 * k)); line(d, (18.5, f(30)), (28, f(40)), (37.5, f(30)), width=round(4 * k))
        elif word == "MANTER":
            line(d, (18, 23), (38, 23), width=round(4.2 * k)); line(d, (18, 33), (38, 33), width=round(4.2 * k))
        elif word == "ERRO":
            line(d, (28, 15), (28, 31), width=round(4.8 * k)); d.ellipse([25.2 * k, 36.5 * k, 30.8 * k, 42.1 * k], fill=255)
        else:                      # interrogação
            pts = [(28 + 7.4 * math.cos(math.radians(a)), 22.5 + 7.4 * math.sin(math.radians(a))) for a in range(-200, 75, 6)]
            line(d, *pts, (28, 34), width=round(3.8 * k)); d.ellipse([25.6 * k, 38 * k, 30.4 * k, 42.8 * k], fill=255)
    paint(img, mask(n, draw), mix(color, (255, 255, 255), .45), color)
    return img


def sheet(scale):
    """Uma folha por escala da tela: linha 1 e 2 = botões (apagado e aceso), linha 3 = medalhões, linha 4 = balança."""
    s, ss = scale / 100, 6
    g, m, b = round(20 * s), round(56 * s), round(84 * s)
    small = lambda im, px: im.resize((px, px), Image.LANCZOS)
    img = Image.new("RGBA", (max(g * len(GLYPHS), m * len(MEDALS), b * FRAMES // 2), 2 * g + m + 2 * b), (0, 0, 0, 0))
    for i, name in enumerate(GLYPHS):
        img.paste(small(glyph(name, g * ss, (164, 138, 92) if name != "warn" else (224, 145, 58)), g), (i * g, 0))
        img.paste(small(glyph(name, g * ss, (255, 236, 190)), g), (i * g, g))
    for i, (word, color) in enumerate(MEDALS.items()):
        img.paste(small(medal(word, color, m * 4), m), (i * m, 2 * g))
    for i in range(FRAMES):
        f = small(balance(b * 4, angle=11 * math.sin(2 * math.pi * i / FRAMES), heavy=1.05, r=0.5), b)
        img.paste(f, (i % (FRAMES // 2) * b, 2 * g + m + i // (FRAMES // 2) * b))
    return img


if __name__ == "__main__":
    os.makedirs(os.path.join(OUT, "ui"), exist_ok=True)
    sizes = [16, 20, 24, 28, 32, 40, 48, 64, 96, 128, 256]
    ims = {p: icon(p) for p in sizes}
    ims[256].save(os.path.join(OUT, "icone.png"))
    ims[64].save(os.path.join(OUT, "icone64.png"))
    ims[256].save(os.path.join(OUT, "icone.ico"), sizes=[(p, p) for p in sizes],
                  bitmap_format="bmp", append_images=[ims[p] for p in sizes[:-1]])
    for sc in SCALES:
        sheet(sc).save(os.path.join(OUT, "ui", f"figuras_{sc}.png"))
        icon(round(24 * sc / 100)).save(os.path.join(OUT, "ui", f"logo_{sc}.png"))
