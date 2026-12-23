"""Peças da janela: cores, escala da tela, figuras, animação e telas de desenho.

Tudo é desenhado em tk.Canvas, em pontos "lógicos": a conversão para pixels (telas em 125%, 150%...) fica aqui.
Os cantos são sempre cortados a 45 graus, como a moldura do ícone, porque o Tk não suaviza curvas.
"""
from __future__ import annotations

import os
import re
import time
import tkinter as tk
import tkinter.font as tkfont

from .paths import resource

# --- cores (pedra, couro e ouro) ------------------------------------------------------------------
BG = "#0b0a0c"
PANEL = "#141216"
PANEL_HI = "#1c191e"
EDGE = "#2c2726"
EDGE_HI = "#4a3f30"
GOLD = "#d6b26a"
GOLD_DIM = "#8a7146"
GOLD_DARK = "#3d3020"
TEXT = "#cbc5ba"
TEXT_DIM = "#8b8478"
WHITE = "#f1ebdd"
AUG = "#9a9aff"        # valor "aumentado", como no jogo
GOOD = "#6cc26c"
WARN = "#e6a04c"
BAD = "#e0664d"

RARITY = {"normal": "#d0d0d0", "magic": "#9090ff", "rare": "#ffff8a", "unique": "#d9783a",
          "gem": "#2fbdb4", "currency": "#c9b98f"}
VERDICT = {"PEGAR": "#8fdc8f", "VENDER": "#ffd37a", "CONFERIR": "#9cc0ff", "DESCARTAR": "#ff8a72", "BAIXAR": "#ffb27a",
           "SUBIR": "#8fdc8f", "MANTER": "#ffd37a", "?": "#c8c3b8", "ERRO": "#ff8a72"}
CONF = {"Alta": (3, GOOD), "Média": (2, GOLD), "Baixa": (1, WARN)}

# mesma ordem de tools/gerar_icone.py
GLYPHS = ["pin", "pin_on", "compact", "expand", "gear", "left", "right", "link", "close", "warn"]
MEDALS = ["VENDER", "PEGAR", "CONFERIR", "DESCARTAR", "BAIXAR", "SUBIR", "MANTER", "?", "ERRO"]
FRAMES = 24


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def br(text: str) -> str:
    """"0.50 ex" -> "0,5 ex"; "1.00 ex" -> "1 ex"."""
    def num(m):
        dec = m.group(2).rstrip("0")
        return m.group(1) + ("," + dec if dec else "") + " ex"
    return re.sub(r"(\d+)\.(\d{1,2}) ex", num, text)


# --- Windows --------------------------------------------------------------------------------------
APP_ID = "PoE2Veredito.App"


def before_window():
    """Antes de criar a janela: nitidez em telas com escala e identidade própria na barra de tarefas.

    Sem a identidade, o Windows agrupa a janela com o Python e mostra o ícone do Python.
    """
    if os.name != "nt":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
    for name in ("Cinzel-Bold.ttf", "Cinzel-Regular.ttf"):   # só para este programa, sem instalar no Windows
        try:
            ctypes.windll.gdi32.AddFontResourceExW(resource("assets", "fontes", name), 0x10, 0)
        except Exception:
            pass


def dark_titlebar(root):
    """Barra de título escura no Windows 10/11 (no 11 também a cor da moldura e do título)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        # COLORREF é 0x00BBGGRR: legenda da cor do fundo, borda escura e título dourado
        for attr, value in ((20, 1), (35, 0x000C0A0B), (34, 0x0026272C), (36, 0x006AB2D6)):
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


def wants_animation() -> bool:
    """Respeita a opção do Windows "Efeitos de animação" desligada."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
        return bool(on.value)
    except Exception:
        return True


def on_screen(x, y, root) -> bool:
    """A janela guardada ainda cai em algum monitor?"""
    left, top, w, h = 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()
    if os.name == "nt":
        try:
            import ctypes
            left, top, w, h = (ctypes.windll.user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        except Exception:
            pass
    return left - 20 <= x <= left + w - 120 and top - 10 <= y <= top + h - 80


# --- tema -----------------------------------------------------------------------------------------
class Theme:
    def __init__(self, root):
        self.root = root
        scale = os.environ.get("VEREDITO_ESCALA")
        self.s = float(scale) if scale else max(1.0, root.winfo_fpixels("1i") / 96)
        have = set(tkfont.families(root))
        pick = lambda names, last: next((n for n in names if n in have), last)
        title = pick(["Cinzel", "Fontin SmallCaps", "Palatino Linotype", "Georgia", "Caladea"], "Times")
        body = pick(["Segoe UI", "Carlito", "Liberation Sans", "DejaVu Sans"], "Helvetica")
        semi = pick(["Segoe UI Semibold"], body)
        semi_w = "normal" if semi != body else "bold"
        make = lambda fam, px, w="normal": tkfont.Font(root, family=fam, size=-round(px * self.s), weight=w)
        self.verdict, self.verdict_s = make(title, 27, "bold"), make(title, 20, "bold")
        self.name, self.name_s = make(title, 18, "bold"), make(title, 14, "bold")
        self.head, self.tab = make(title, 12, "bold"), make(semi, 13, semi_w)
        self.price, self.big = make(semi, 24, semi_w), make(semi, 17, semi_w)
        self.body, self.strong = make(body, 13), make(semi, 13, semi_w)
        self.small, self.tiny = make(body, 12), make(body, 11)
        near = min((100, 125, 150, 175, 200), key=lambda v: abs(v - self.s * 100))
        self._load(near)

    def _load(self, near):
        k = near / 100
        g, m, b = round(20 * k), round(56 * k), round(84 * k)
        self.logo = tk.PhotoImage(master=self.root, file=resource("assets", "ui", f"logo_{near}.png"))
        sheet = tk.PhotoImage(master=self.root, file=resource("assets", "ui", f"figuras_{near}.png"))

        def cut(x, y, n):
            img = tk.PhotoImage(master=self.root, width=n, height=n)
            img.tk.call(img, "copy", sheet, "-from", x, y, x + n, y + n)
            return img
        self.glyph = {n: (cut(i * g, 0, g), cut(i * g, g, g)) for i, n in enumerate(GLYPHS)}
        self.medal = {n: cut(i * m, 2 * g, m) for i, n in enumerate(MEDALS)}
        half = FRAMES // 2
        self.balance = [cut(i % half * b, 2 * g + m + i // half * b, b) for i in range(FRAMES)]


# --- animação -------------------------------------------------------------------------------------
def ease(t):
    return 1 - (1 - t) ** 3


class Motion:
    """Animações por chave: começar outra com a mesma chave cancela a anterior."""

    def __init__(self, root, enabled=True):
        self.root, self.enabled, self.jobs = root, enabled, {}

    def stop(self, key=None):
        for k in [key] if key is not None else list(self.jobs):
            job = self.jobs.pop(k, None)
            if job:
                self.root.after_cancel(job)

    def run(self, key, ms, step, delay=0, done=None):
        """Chama step(0..1) até acabar. Com as animações desligadas, vai direto para o fim."""
        self.stop(key)
        if not self.enabled:
            step(1.0)
            if done:
                done()
            return
        start = time.perf_counter() + delay / 1000

        def tick():
            self.jobs.pop(key, None)
            t = (time.perf_counter() - start) * 1000 / ms
            if t >= 0:
                step(ease(min(1.0, t)))
            if t < 1:
                self.jobs[key] = self.root.after(15, tick)
            elif done:
                done()
        step(0.0)
        self.jobs[key] = self.root.after(15, tick)

    def loop(self, key, ms, step):
        """Repete step(contador) até stop(key)."""
        self.stop(key)

        def tick(i=0):
            step(i)
            self.jobs[key] = self.root.after(ms, tick, i + 1)
        tick()


# --- tela de desenho ------------------------------------------------------------------------------
class Pane(tk.Canvas):
    """Canvas em pontos lógicos, com áreas clicáveis e entrada animada."""

    def __init__(self, master, theme, motion, height=10, width=440):
        super().__init__(master, bg=BG, highlightthickness=0, bd=0, height=round(height * theme.s), width=round(width * theme.s))
        self.th, self.mo, self.s = theme, motion, theme.s
        self.hits, self.over, self.tip = [], None, None
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda e: self._hover(None))
        self.bind("<Button-1>", self._click)

    # medidas
    @property
    def w(self):
        w = self.winfo_width()
        return (w if w > 1 else self.winfo_reqwidth()) / self.s

    def px(self, *vals):
        return [v * self.s for v in vals]

    def set_height(self, h):
        px = round(h * self.s)
        if px != int(self["height"]):
            self.config(height=px)

    def clear(self):
        self.mo.stop((self, "in"))
        self._hover(None)
        self.delete("all")
        self.hits = []

    # desenho
    def text(self, x, y, text, font, fill=TEXT, anchor="nw", width=None, tags=(), justify="left"):
        """Escreve e devolve o y de baixo."""
        i = self.text_id(x, y, text, font, fill, anchor, width, tags, justify)
        box = self.bbox(i)
        return box[3] / self.s if box else y

    def text_id(self, x, y, text, font, fill=TEXT, anchor="nw", width=None, tags=(), justify="left"):
        """Escreve e devolve o id, para mudar depois."""
        return self.create_text(*self.px(x, y), text=text, font=font, fill=fill, anchor=anchor, tags=tags, justify=justify,
                             **({"width": round(width * self.s)} if width else {}))

    def fit(self, text, font, width):
        """Corta com reticências o que não cabe na largura."""
        limit = width * self.s
        if font.measure(text) <= limit:
            return text
        while text and font.measure(text + "…") > limit:
            text = text[:-1]
        return text.rstrip() + "…"

    def measure(self, text, font):
        return font.measure(text) / self.s

    def shape(self, x0, y0, x1, y1, cut=5, fill="", outline="", tags=(), width=1):
        a, b, c, d = [round(v) for v in self.px(x0, y0, x1, y1)]
        k = round(cut * self.s)
        return self.create_polygon(a + k, b, c - k, b, c, b + k, c, d - k, c - k, d, a + k, d, a, d - k, a, b + k,
                                   fill=fill, outline=outline, tags=tags, width=width)

    def shade(self, x0, y0, x1, y1, top, bottom, cut=5, tags=()):
        """Fundo em degradê vertical com cantos cortados."""
        a, b, c, d = [round(v) for v in self.px(x0, y0, x1, y1)]
        k, n = round(cut * self.s), max(1, d - b)
        for i in range(n):
            inset = max(0, k - i)   # só os cantos de cima: embaixo o degradê já sumiu
            self.create_line(a + inset, b + i, c - inset, b + i, fill=mix(top, bottom, i / n), tags=tags)

    def glow(self, x0, y0, x1, y1, color, strength=0.3, base=PANEL, tags=()):
        """Brilho suave atrás do veredito, mais forte à esquerda e no centro da altura."""
        a, b, c, d = [round(v) for v in self.px(x0, y0, x1, y1)]
        cell = max(3, round(3 * self.s))
        cols, rows = (c - a) // cell, (d - b) // cell
        if cols < 2 or rows < 2:
            return
        data = []
        for r in range(rows):
            dy = 1 - (abs(r - rows / 2) / (rows / 2)) ** 2
            data.append("{" + " ".join(mix(base, color, strength * dy * max(0.0, 1 - q / cols) ** 1.6)
                                       for q in range(cols)) + "}")
        small = tk.PhotoImage(master=self, width=cols, height=rows)
        small.put(" ".join(data))
        img = small.zoom(cell)
        self.create_image(a, b, image=img, anchor="nw", tags=tags)
        self.glow_img = img   # sem uma referência, o Python apaga a imagem

    def image(self, x, y, img, anchor="center", tags=()):
        return self.create_image(*[round(v) for v in self.px(x, y)], image=img, anchor=anchor, tags=tags)

    def line(self, x0, y0, x1, y1, fill, tags=(), width=1):
        return self.create_line(*[round(v) for v in self.px(x0, y0, x1, y1)], fill=fill, tags=tags, width=width)

    def rect(self, x0, y0, x1, y1, fill, tags=()):
        return self.create_rectangle(*[round(v) for v in self.px(x0, y0, x1, y1)], fill=fill, outline="", tags=tags)

    def diamond(self, x, y, r, fill, outline="", tags=()):
        x, y, r = self.px(x, y, r)
        return self.create_polygon(x, y - r, x + r, y, x, y + r, x - r, y, fill=fill, outline=outline, tags=tags)

    def ornament(self, y, x0, x1, color=GOLD_DIM, tags=()):
        """Linha com losango no meio, como os separadores do jogo. Some nas pontas."""
        m = (x0 + x1) / 2
        half = m - x0 - 12
        for i in range(24):
            for s in (-1, 1):
                self.line(m + s * (12 + half * i / 24), y, m + s * (12 + half * (i + 1) / 24), y, mix(color, PANEL, i / 24), tags)
        self.diamond(m, y, 3.5, color, tags=tags)

    def heading(self, y, text, tags=(), x=0):
        """Título de seção com um fio dourado até o fim."""
        end = self.text(x, y, text, self.th.head, GOLD, tags=tags)
        left = x + self.measure(text, self.th.head) + 10
        if left < self.w - 14:
            self.line(left, (y + end) / 2, self.w - 14, (y + end) / 2, EDGE, tags)
        return end + 5

    def pill(self, x, y, text, color=TEXT, fill=PANEL_HI, outline=EDGE, tags=(), font=None, pad=7):
        """Etiqueta; devolve (x, y) do canto de baixo à direita."""
        font = font or self.th.tiny
        w, h = self.measure(text, font) + 2 * pad, font.metrics("linespace") / self.s + 4
        self.shape(x, y, x + w, y + h, 3, fill, outline, tags)
        self.text(x + w / 2, y + h / 2, text, font, color, "center", tags=tags)
        return x + w, y + h

    def pills(self, x, y, items, right, tags=(), gap=5):
        """Várias etiquetas (texto, cor, fundo, borda), quebrando a linha. Devolve o y de baixo."""
        cx, bottom = x, y
        for text, color, fill, edge in items:
            text = self.fit(text, self.th.tiny, right - x - 14)
            w = self.measure(text, self.th.tiny) + 14
            if cx > x and cx + w > right:
                cx, y = x, bottom + 4
            cx, bottom = self.pill(cx, y, text, color, fill, edge, tags)
            cx += gap
        return bottom

    # cliques
    def hit(self, x0, y0, x1, y1, command, hover=None, tip=""):
        self.hits.append((*self.px(x0, y0, x1, y1), command, hover, tip))

    def _find(self, e):
        x, y = self.canvasx(e.x), self.canvasy(e.y)
        return next((h for h in reversed(self.hits) if h[0] <= x <= h[2] and h[1] <= y <= h[3]), None)

    def _move(self, e):
        self._hover(self._find(e))

    def _hover(self, hit):
        if hit is self.over:
            return
        old, self.over = self.over, hit
        if old and old[5]:
            old[5](False)
        if hit and hit[5]:
            hit[5](True)
        self.config(cursor="hand2" if hit else "")
        if self.tip:
            self.after_cancel(self.tip[0])
            if self.tip[1]:
                self.tip[1].destroy()
            self.tip = None
        if hit and hit[6]:
            self.tip = [self.after(450, self._show_tip, hit), None]

    def _show_tip(self, hit):
        if self.over is not hit or not self.tip:
            return
        t = tk.Toplevel(self)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        tk.Label(t, text=hit[6], bg=PANEL_HI, fg=TEXT, font=self.th.tiny, padx=round(8 * self.s), pady=round(4 * self.s),
                 highlightthickness=1, highlightbackground=EDGE_HI).pack()
        t.update_idletasks()
        right = self.winfo_rootx() + self.winfo_width()
        x = min(self.winfo_rootx() + round(hit[0]), right - t.winfo_reqwidth() - 4)
        t.geometry(f"+{x}+{self.winfo_rooty() + round(hit[3] - self.canvasy(0)) + 5}")
        self.tip[1] = t

    def _click(self, e):
        hit = self._find(e)
        if hit:
            self._hover(None)
            hit[4]()

    def button(self, x0, y0, x1, y1, text, command, accent=False, icon=None, tip=""):
        """Botão com brilho que acende aos poucos."""
        n = len(self.hits)
        tag, key = f"b{n}", (self, "b", n)
        fill = "#4a3816" if accent else PANEL_HI
        edge = GOLD if accent else EDGE_HI
        color = "#ffe9b5" if accent else GOLD
        box = self.shape(x0, y0, x1, y1, 5, fill, edge, (tag,))
        self.line(x0 + 7, y0 + 1.5, x1 - 7, y0 + 1.5, mix(fill, "#ffffff", .10), (tag,))
        mid, gap = (x0 + x1) / 2, 13 if icon and text else 0
        label = self.create_text(*self.px(mid + gap, (y0 + y1) / 2), text=text, font=self.th.strong, fill=color, tags=(tag,))
        img = None
        if icon:
            img = self.image(mid + gap - self.measure(text, self.th.strong) / 2 - 14 if text else mid, (y0 + y1) / 2,
                             self.th.glyph[icon][0], tags=(tag,))
        state = {"t": 0.0}

        def hover(on):
            a, b = state["t"], 1.0 if on else 0.0

            def step(t):
                state["t"] = v = a + (b - a) * t
                self.itemconfig(box, fill=mix(fill, "#6e5424" if accent else "#30291f", v), outline=mix(edge, "#ffe2a0" if accent else GOLD_DIM, v))
                self.itemconfig(label, fill=mix(color, "#ffffff", v * .7))
            self.mo.run(key, 130, step)
            if img:
                self.itemconfig(img, image=self.th.glyph[icon][1 if on else 0])
        self.hit(x0, y0, x1, y1, command, hover, tip)

    def icon_button(self, x, y, icon, command, tip="", on=False, dim=False):
        """Botão só com figura, de 28 x 28."""
        box = self.shape(x, y, x + 28, y + 28, 4, BG, BG)
        img = self.image(x + 14, y + 14, self.th.glyph[icon][1 if on else 0])
        if dim:
            self.itemconfig(img, state="hidden")
            self.diamond(x + 14, y + 14, 2, EDGE_HI)
            return

        def hover(h):
            self.itemconfig(box, fill=PANEL_HI if h else BG, outline=EDGE_HI if h else BG)
            self.itemconfig(img, image=self.th.glyph[icon][1 if h or on else 0])
        self.hit(x, y, x + 28, y + 28, command, hover, tip)

    # entrada
    def enter(self, groups, ms=260, stagger=45, dy=9, on=None, base=BG):
        """Os grupos (tags) aparecem em sequência, subindo e saindo do fundo."""
        if not self.mo.enabled:
            if on:
                on(1.0)
            return
        info = []
        for g in groups:
            rows = []
            for i in self.find_withtag(g):
                kind = self.type(i)
                opts = {}
                if kind != "image":
                    for o in ("fill", "outline") if kind in ("polygon", "rectangle", "oval") else ("fill",):
                        c = self.itemcget(i, o)
                        if c.startswith("#"):
                            opts[o] = c
                rows.append((i, opts))
            info.append([g, rows, 0.0])
        total = ms + stagger * max(0, len(groups) - 1)
        off = dy * self.s
        for g, _, _ in info:
            self.move(g, 0, off)

        # o tempo de cada grupo é linear dentro do total; a suavização é aplicada por grupo
        def step(eased):
            t = 1 - (1 - eased) ** (1 / 3)
            for k, row in enumerate(info):
                g, items, last = row
                v = ease(max(0.0, min(1.0, (t * total - k * stagger) / ms)))
                if v == last and v in (0.0, 1.0) and eased not in (0.0,):
                    continue
                for i, opts in items:
                    for o, c in opts.items():
                        self.itemconfig(i, **{o: mix(base, c, v)})
                self.move(g, 0, -off * (v - last))
                row[2] = v
            if on:
                on(t)
        self.mo.run((self, "in"), total, step)


class ScrollPane(tk.Frame):
    """Área com rolagem suave e barra fina."""

    def __init__(self, master, theme, motion):
        super().__init__(master, bg=BG)
        self.s, self.mo = theme.s, motion
        self.c = Pane(self, theme, motion, width=415)
        self.bar = tk.Canvas(self, width=round(8 * self.s), bg=BG, highlightthickness=0, bd=0)
        self.bar.pack(side="right", fill="y")
        self.c.pack(side="left", fill="both", expand=True)
        self.c.config(yscrollcommand=self._moved)
        self.height, self.goal, self.view, self.grab = 1, 0.0, (0.0, 1.0), None
        for seq, d in (("<MouseWheel>", None), ("<Button-4>", -1), ("<Button-5>", 1)):
            self.c.bind(seq, lambda e, d=d: self.scroll(d if d else -e.delta / 120))
            self.bar.bind(seq, lambda e, d=d: self.scroll(d if d else -e.delta / 120))
        self.bar.bind("<Button-1>", self._press)
        self.bar.bind("<B1-Motion>", self._drag)
        self.bar.bind("<ButtonRelease-1>", lambda e: self._release())
        self.bar.bind("<Configure>", lambda e: self._bar())

    def done(self, y, top=0.0):
        """Fecha o desenho com a altura total em pontos lógicos."""
        self.mo.stop((self, "y"))
        self.height = max(1, round(y * self.s))
        self.c.config(scrollregion=(0, 0, 1, max(self.height, self.c.winfo_height())))
        self.goal = top
        self.c.yview_moveto(top)

    def top(self):
        return self.c.yview()[0]

    def scroll(self, notches):
        full, seen = max(1, self.height), self.c.winfo_height()
        if full <= seen:
            return
        limit = 1 - seen / full
        self.goal = max(0.0, min(limit, self.goal + notches * 70 * self.s / full))
        a, b = self.c.yview()[0], self.goal
        self.mo.run((self, "y"), 170, lambda t: self.c.yview_moveto(a + (b - a) * t))

    def _moved(self, a, b):
        self.view = (float(a), float(b))
        self._bar()

    def _bar(self):
        self.bar.delete("all")
        a, b = self.view
        if b - a >= 0.999:
            return
        h, w = self.bar.winfo_height(), int(self.bar["width"])
        y0, y1 = a * h, max(b * h, a * h + 24 * self.s)
        self.bar.create_rectangle(w * .4, y0, w * .85, y1, fill=GOLD_DIM if self.grab is not None else EDGE_HI, outline="")

    def _press(self, e):
        self.mo.stop((self, "y"))
        h, (a, b) = max(1, self.bar.winfo_height()), self.view
        if not a <= e.y / h <= b:
            self.c.yview_moveto(e.y / h - (b - a) / 2)
        self.grab = e.y / h - self.c.yview()[0]
        self._bar()

    def _drag(self, e):
        self.c.yview_moveto(e.y / max(1, self.bar.winfo_height()) - (self.grab or 0))
        self.goal = self.c.yview()[0]

    def _release(self):
        self.grab, self.goal = None, self.c.yview()[0]
        self._bar()
