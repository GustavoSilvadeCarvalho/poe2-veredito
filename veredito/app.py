"""Janela do Veredito. Fica por cima do jogo e reage ao Ctrl+C.

Não lê a tela, não aperta teclas e não mexe no jogo: só lê a área de transferência,
que é o que o próprio jogo preenche quando você aperta Ctrl+C em cima de um item.
"""
from __future__ import annotations

import math
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
import webbrowser

from . import clientlog, paths, record, ui, updater
from .analysis import API_CAP, Rates, analyze, fmt_age, fmt_ex, unique_rolls
from .clipboard import ClipboardWatcher, windows_counter
from .config import CONFIG_PATH, load_config, set_value
from .economy import Economy
from .parser import parse
from .paths import resource
from .session import DONE, ERROR, RUN, WAIT, Session
from .trade import RateLimitError, TradeClient, TradeError
from .ui import (AUG, BAD, BG, CONF, EDGE, EDGE_HI, GOLD, GOLD_DIM, GOOD, PANEL, PANEL_HI, RARITY, TEXT, TEXT_DIM, VERDICT,
                 WARN, WHITE, br, mix)
from .version import VERSION

W, H, H_MIN = 440, 820, 480
VERSUS = {"melhor": ("▲ melhor que o seu", GOOD), "pior": ("▼ pior que o seu", BAD), "igual": ("= igual ao seu", TEXT_DIM),
          "misto": ("◆ misto", GOLD), "": ("", TEXT_DIM)}
PRESETS = (("padrao", "Padrão", 1), ("endgame", "Endgame", 2), ("limpeza", "Limpeza", 5))


def ex(v):
    return br(fmt_ex(v))


class App:
    def __init__(self):
        self.cfg = load_config()
        self.q = queue.Queue()
        self.client = TradeClient(league=self.cfg["liga"], host=self.cfg["site"],
                                  poesessid=self.cfg.get("poesessid"), status=self.cfg["status_anuncio"],
                                  log=lambda m: self.q.put(("log", m)))
        self.rates = Rates(self.cfg["liga"], self.cfg.get("taxas_manuais_ex"), log=lambda m: self.q.put(("log", m)))
        self.economy = Economy(self.rates)
        self.session = Session()
        self.url = self.update_info = self.char = self.log_mtime = self.pending = None
        self.leagues = []
        self.league_problem = None      # (mensagem, ligas) quando a liga do config não existe
        self.progress = None            # 0 a 1 enquanto baixa a atualização
        self.tab, self.settings = "resumo", False
        self.status, self.step = "", ""
        self.size, self.packed = (0, 0), None
        self.shown = None               # item cujo resultado já entrou com animação

        ui.before_window()
        r = self.root = tk.Tk()
        r.withdraw()   # só aparece depois de desenhada
        r.title("PoE2 Veredito")
        r.configure(bg=BG)
        self._icon()
        self.th = ui.Theme(r)
        self.s = self.th.s
        self.mo = ui.Motion(r, bool(self.cfg.get("animacoes", True)) and ui.wants_animation())
        self.compact = bool(self.cfg.get("compacto", False))
        r.attributes("-topmost", bool(self.cfg.get("sempre_no_topo", True)))
        self._opacity()

        self.top = ui.Pane(r, self.th, self.mo, 42)
        self.alert = ui.Pane(r, self.th, self.mo, 10)      # liga errada ou versão nova
        self.hero = ui.Pane(r, self.th, self.mo, 200)
        self.tabs = ui.Pane(r, self.th, self.mo, 36)
        self.foot = ui.Pane(r, self.th, self.mo, 70)
        self.scroll = ui.ScrollPane(r, self.th, self.mo)
        self.body = self.scroll.c
        self._place()
        self._layout()
        r.bind("<Configure>", self._on_resize)
        r.protocol("WM_DELETE_WINDOW", self.close)
        r.update_idletasks()
        self.draw_all(animate=True)
        r.deiconify()
        r.update_idletasks()
        self._fit_window()
        r.after(30, lambda: ui.dark_titlebar(r))

        self.clip = ClipboardWatcher(self._read_clipboard, windows_counter())
        r.after(200, self.poll)
        threading.Thread(target=self._check_update, daemon=True).start()
        threading.Thread(target=self._check_league, daemon=True).start()
        r.after(800, self._watch_log)

    # --- janela -----------------------------------------------------------------
    def _icon(self):
        try:
            if os.name == "nt":   # o .ico tem um desenho para cada tamanho; iconphoto trocaria pelo grande reduzido
                self.root.iconbitmap(default=resource("assets", "icone.ico"))
            else:
                self._icon_img = tk.PhotoImage(file=resource("assets", "icone.png"))
                self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _opacity(self):
        try:
            self.root.attributes("-alpha", min(1.0, max(0.5, float(self.cfg.get("opacidade", 1.0)))))
        except (tk.TclError, TypeError, ValueError):
            pass

    def _place(self):
        """Volta para onde a janela estava, se o monitor ainda existir."""
        r, w, h, x, y = self.root, round(W * self.s), round(H * self.s), 24, 60
        saved = self.cfg.get("janela")
        if isinstance(saved, list) and len(saved) == 4 and all(isinstance(v, int) for v in saved) \
                and ui.on_screen(saved[0], saved[1], r):
            x, y = saved[:2]
            w, h = max(w, saved[2]), max(round(H_MIN * self.s), saved[3])
        h = min(h, r.winfo_screenheight() - y - round(90 * self.s)) if y >= 0 else h   # sem cobrir a barra de tarefas
        h = max(h, round(H_MIN * self.s))
        self.full_h = h
        r.minsize(w if w < round(W * self.s) else round(W * self.s), 0)
        r.geometry(f"{w}x{h}+{x}+{y}")
        self.width_px = w

    def _layout(self):
        """Encaixa as faixas da janela, conforme o modo compacto e a tela de ajustes."""
        now = (bool(self._alert_kind()), self.settings, self.compact, bool(self.session.entries))
        if now == self.packed:
            return
        self.packed = now
        for p in (self.top, self.alert, self.hero, self.tabs, self.foot, self.scroll):
            p.pack_forget()
        self.top.pack(fill="x")
        if self._alert_kind():
            self.alert.pack(fill="x")
        if self.settings:
            self.scroll.pack(fill="both", expand=True, padx=(round(14 * self.s), round(3 * self.s)))
            return
        self.hero.pack(fill="x")
        if self.compact:
            return
        self.foot.pack(side="bottom", fill="x")
        if self.session.entries:
            self.tabs.pack(fill="x")
        self.scroll.pack(fill="both", expand=True, padx=(round(14 * self.s), round(3 * self.s)))

    def _fit_window(self):
        """Altura da janela: guardada no modo normal, justa ao conteúdo no compacto."""
        small = self.compact and not self.settings
        h = self.full_h
        if small:
            h = sum(int(p["height"]) for p in (self.top, self.hero)) + (int(self.alert["height"]) if self._alert_kind() else 0)
        self.root.minsize(round(W * self.s), h if small else round(H_MIN * self.s))
        w = self.root.winfo_width()   # vale 1 enquanto a janela não apareceu
        if w > 1 and self.root.winfo_height() != h:
            self.root.geometry(f"{w}x{h}")

    def _on_resize(self, e):
        if e.widget is not self.root:
            return
        if not self.compact and not self.settings and e.height > round(H_MIN * self.s) - 2:
            self.full_h = e.height
        if (e.width, e.height) == self.size:
            return
        self.size, old = (e.width, e.height), self.size
        if e.width != old[0]:
            if self.pending:
                self.root.after_cancel(self.pending)
            self.pending = self.root.after(40, self._resized)

    def _resized(self):
        self.pending = None
        self.draw_all()

    def close(self):
        try:
            r = self.root
            if r.state() == "normal":
                set_value("janela", [r.winfo_x(), r.winfo_y(), r.winfo_width(), self.full_h])
        except Exception:
            pass   # não conseguir guardar a posição não pode impedir de fechar
        self.mo.stop()
        self.root.destroy()

    def toggle_pin(self):
        on = not self.cfg.get("sempre_no_topo", True)
        self._save("sempre_no_topo", on)
        self.root.attributes("-topmost", on)
        self.draw_top()

    def toggle_compact(self):
        self.settings, self.compact = False, not self.compact
        self._save("compacto", self.compact)
        self.draw_all()

    def toggle_settings(self):
        self.settings = not self.settings
        self.draw_all(animate=self.settings)

    def _save(self, key, value):
        self.cfg[key] = value
        try:
            set_value(key, value)
        except (OSError, ValueError) as e:
            self.set_status(f"Não deu para gravar o config.json ({e}).")

    # --- desenho geral ----------------------------------------------------------
    def draw_all(self, animate=False):
        self.draw_top()
        self.draw_alert()
        self.draw_hero(animate and not self.settings)
        self._layout()
        self.root.update_idletasks()
        self.draw_tabs()
        self.draw_foot()
        self.draw_body(animate)
        self._fit_window()

    def draw_top(self):
        c = self.top
        c.clear()
        w = c.w
        c.image(27, 21, self.th.logo)
        n = len(self.session.entries)
        x = w - 12 - 28
        c.icon_button(x, 7, "gear", self.toggle_settings, "Ajustes", on=self.settings)
        c.icon_button(x - 30, 7, "expand" if self.compact else "compact", self.toggle_compact,
                      "Mostrar tudo" if self.compact else "Modo compacto")
        pin = self.cfg.get("sempre_no_topo", True)
        c.icon_button(x - 60, 7, "pin_on" if pin else "pin", self.toggle_pin,
                      "Deixar de ficar por cima do jogo" if pin else "Ficar por cima do jogo", on=pin)
        if n > 1 and not self.settings:   # navegação entre os itens copiados
            i = self.session.position()
            c.line(x - 72, 13, x - 72, 29, EDGE_HI)
            right = x - 80 - 28
            c.icon_button(right, 7, "right", lambda: self.go(1), "Item seguinte", dim=i >= n - 1)
            label = f"{i + 1} / {n}"
            mid = right - c.measure(label, self.th.small) / 2 - 3
            c.text(mid, 21, label, self.th.small, TEXT, "center")
            left = mid - c.measure(label, self.th.small) / 2 - 31
            c.icon_button(left, 7, "left", lambda: self.go(-1), "Item anterior", dim=i <= 0)
            waiting = self.session.waiting()
            if waiting:
                c.text(left - 6, 21, f"{waiting} na fila", self.th.tiny, GOLD, "e")
        if n < 2 or self.settings:
            c.text(46, 21, "VEREDITO", self.th.name_s, GOLD, "w")
        c.line(0, 41, w, 41, EDGE)

    def _alert_kind(self):
        return "liga" if self.league_problem else "versao" if self.update_info else None

    def draw_alert(self):
        c, kind = self.alert, self._alert_kind()
        c.clear()
        if not kind:
            return
        w = c.w
        color = BAD if kind == "liga" else GOLD
        fill = mix(BG, color, .13)
        frame = c.shape(14, 10, w - 14, 40, 5, fill, mix(BG, color, .5))
        if kind == "liga":
            y = c.text(26, 19, self.league_problem[0], self.th.small, TEXT, width=w - 52) + 8
            c.button(26, y, w - 26, y + 30, "Escolher a liga", self.pick_league, accent=True)
            y += 30
        else:
            label = (f"Baixando {self.progress:.0%}" if self.progress is not None else "Atualizar")
            bw = c.measure(label, self.th.strong) + 28
            y = c.text(26, 24, f"Versão {self.update_info[0]} disponível", self.th.strong, WHITE)
            c.button(w - 24 - bw, 18, w - 24, 46, label, self.do_update, accent=True)
            y = 38
        k = round(5 * self.s)
        a, b, d, e = [round(v) for v in c.px(14, 10, w - 14, y + 10)]
        c.coords(frame, a + k, b, d - k, b, d, b + k, d, e - k, d - k, e, a + k, e, a, e - k, a, b + k)
        c.set_height(y + 12)

    # --- veredito ---------------------------------------------------------------
    def draw_hero(self, animate=False):
        self.mo.stop("balance")
        c, entry = self.hero, self.session.current
        c.clear()
        if not entry:
            self._hero_idle(c)
        elif entry.state == DONE:
            self._hero_done(c, entry.item, entry.res, animate)
        else:
            self._hero_wait(c, entry)

    def _card(self, c, y0, y1, color, cut=9, fade=None):
        """Moldura do item: degradê na cor da raridade até `fade` e fio duplo. Vai para trás do conteúdo."""
        x0, x1 = 14, c.w - 14
        c.shape(x0, y0, x1, y1, cut, PANEL, "", ("bg",))
        c.shade(x0, y0, x1, fade or y1 - cut, mix(PANEL, color, .15), PANEL, cut, ("bg",))
        c.shape(x0, y0, x1, y1, cut, "", mix(EDGE_HI, color, .35), ("bg",))
        c.shape(x0 + 3, y0 + 3, x1 - 3, y1 - 3, cut - 1, "", mix(PANEL, color, .16), ("bg",))
        c.tag_lower("bg")

    def _hero_idle(self, c):
        w, m = c.w, c.w / 2
        if self.compact:
            c.image(62, 50, self.th.balance[0])
            c.text(118, 28, "Aguardando um item", self.th.name_s, GOLD)
            c.text(118, 51, "Ctrl + Alt + C em cima dele, no jogo", self.th.small, TEXT_DIM)
            self._card(c, 8, 92, GOLD)
            c.set_height(100)
            return
        c.image(m, 70, self.th.balance[0])
        y = c.text(m, 122, "Pronto para julgar", self.th.name, GOLD, "n")
        y = c.text(m, y + 4, "No jogo, deixe o mouse em cima do item e aperte:", self.th.body, TEXT, "n")
        y = self._keys(c, y + 12, ("Ctrl", "Alt", "C"), "análise completa", True)
        y = self._keys(c, y + 8, ("Ctrl", "C"), "sem rolagens nem craft", False)
        self._card(c, 10, y + 18, GOLD)
        c.set_height(y + 26)

    def _keys(self, c, y, keys, note, main):
        """Atalho desenhado como teclas, com o que ele faz ao lado."""
        x = 74
        color = WHITE if main else TEXT_DIM
        for i, k in enumerate(keys):
            if i:
                c.text(x + 7, y + 13, "+", self.th.small, TEXT_DIM, "center")
                x += 14
            kw = max(28, c.measure(k, self.th.strong) + 16)
            c.shape(x, y + 2, x + kw, y + 27, 4, "#08070a", EDGE_HI)
            c.shape(x, y, x + kw, y + 24, 4, PANEL_HI, GOLD_DIM if main else EDGE_HI)
            c.text(x + kw / 2, y + 12, k, self.th.strong, color, "center")
            x += kw
        c.text(206, y + 12, note, self.th.small, color, "w")
        return y + 27

    def _title(self, c, item, y):
        """Nome, base e números do item. Devolve o y de baixo."""
        name, base = self._names(item)
        color, m = RARITY.get(item.rarity, TEXT), c.w / 2
        font = self.th.name if self.th.name.measure(name) <= (c.w - 60) * self.s else self.th.name_s
        y = c.text(m, y, name, font, color, "n", width=c.w - 56, tags=("g0",), justify="center")
        if base:
            y = c.text(m, y + 1, base, self.th.body, mix(color, TEXT_DIM, .45), "n", width=c.w - 56, tags=("g0",), justify="center")
        sub = self._sub(item)
        if sub:
            y = c.text(m, y + 3, sub, self.th.small, TEXT_DIM, "n", width=c.w - 56, tags=("g0",), justify="center")
        c.ornament(y + 11, 30, c.w - 30, mix(GOLD_DIM, color, .25))
        return y + 20

    def _hero_wait(self, c, entry):
        item, w = entry.item, c.w
        error, color = entry.state == ERROR, RARITY.get(entry.item.rarity, TEXT)
        if error:
            head, note = "Não deu para consultar", "Copie o item de novo para tentar outra vez."
        elif entry.state == RUN:
            head, note = "Pesando no mercado", br(self.step or "Consultando o trade...")
        else:
            head, note = "Na fila", "Começa quando a consulta anterior terminar."
        if self.compact:
            name = self._names(item)[0]
            x = 118
            c.text(x, 21, c.fit(name, self.th.small, w - x - 26), self.th.small, color)
            c.text(x, 38, head, self.th.name_s, VERDICT["ERRO"] if error else GOLD)
            self.step_id = c.text_id(x, 62, c.fit(note, self.th.tiny, w - x - 26), self.th.tiny, TEXT_DIM)
            cx, mid, bottom = 62, 50, 92
        else:
            y = self._title(c, item, 22)
            cx, mid, bottom = 74, y + 44, y + 92
            x = 130
            c.text(x, mid - 24, head, self.th.name_s, VERDICT["ERRO"] if error else GOLD, tags=("g1",))
            self.step_id = c.text_id(x, mid, note, self.th.small, TEXT_DIM, width=w - x - 32)
        if error:
            c.image(cx, mid, self.th.medal["ERRO"])
        else:
            pic = c.image(cx, mid, self.th.balance[0])
            if entry.state == RUN and self.mo.enabled:
                self.mo.loop("balance", 60, lambda i: c.itemconfig(pic, image=self.th.balance[i % ui.FRAMES]))
        self._card(c, 8 if self.compact else 10, bottom, color)
        c.set_height(bottom + 8)

    def _money(self, v):
        """Valor na moeda que se usa para esse preço, ou vazio se for exalted mesmo."""
        if not v:
            return ""
        for coin, least in (("divine", .95), ("chaos", .7)):
            r = self.rates.rates.get(coin)
            if r and v >= least * r:
                return f"≈ {v / r:.1f} {coin}".replace(".0 ", " ").replace(".", ",")
        return ""

    def _hero_done(self, c, item, res, animate):
        w, color = c.w, VERDICT.get(res.verdict, VERDICT["?"])
        word = {"?": "SEM PREÇO"}.get(res.verdict, res.verdict)
        medal = self.th.medal.get(res.verdict, self.th.medal["?"])
        rarity = RARITY.get(item.rarity, TEXT)
        value = res.quick_ex if res.dispersed and res.quick_ex is not None else res.price_ex
        price_font = self.th.big if self.compact else self.th.price
        price_w = max(c.measure(ex(value), price_font), c.measure(self._money(value), self.th.small)) if value is not None else 0
        ticks, fade = [], 9
        if self.compact:
            top, mid, x, bottom = 8, 50, 96, 92
            c.glow(18, 12, w - 18, bottom - 4, color, .26, PANEL, ("bg0",))
            c.image(56, mid, medal, tags=("g1",))
            room = w - x - 26
            c.text(x, 20, c.fit(self._names(item)[0], self.th.small, room), self.th.small, rarity, tags=("g0",))
            c.text(x, 36, word, self.th.verdict_s, color, tags=("g1",))
            line = res.ads[0] if res.ads else f"Confiança {res.confidence.lower()}" if value is not None else ""
            c.text(x, 63, c.fit(br(line), self.th.tiny, room - price_w), self.th.tiny, TEXT_DIM, tags=("g3",))
            price_y = 34
        else:
            top = 10
            y = fade = self._title(c, item, 22)
            mid, x = y + 32, 98
            c.glow(18, y - 8, w - 18, y + 72, color, .34, PANEL, ("bg0",))
            c.image(58, mid, medal, tags=("g1",))
            room = w - x - 30 - price_w - 10
            font = self.th.verdict if c.measure(word, self.th.verdict) <= room else self.th.verdict_s
            c.text(x, mid - 9 if value is not None else mid, word, font, color, "w", tags=("g1",))
            if value is not None:
                self._pips(c, x + 1, mid + 13, res.confidence)
            price_y = mid - 25
            y = c.text(30, y + 72, br(res.reason), self.th.body, TEXT, width=w - 60, tags=("g3",)) + 10
            facts = self._facts(res)
            if facts:
                y = self._fact_row(c, y, facts) + 10
            if res.percentile is not None:
                y, tick = self._percentile(c, y, res, color)
                ticks.append(tick)
            bottom = y + 4
        if value is not None:
            tag = ("g2",)
            num = c.text_id(w - 30, price_y, ex(value), price_font, WHITE, "ne", tags=tag)
            money = self._money(value)
            if money:
                c.text(w - 30, price_y + price_font.metrics("linespace") / self.s, money, self.th.small, TEXT_DIM, "ne", tags=tag)

            def count(t):
                c.itemconfig(num, text=ex(value if t >= 1 else value * ui.ease(min(1.0, t * 1.25))))
            ticks.append(count)
        c.tag_lower("bg0")
        self._card(c, top, bottom, rarity if not self.compact else color, fade=fade - 8 if not self.compact else top + 1)
        c.set_height(bottom + (8 if self.compact else 6))
        for tick in ticks:
            tick(1.0)
        if animate:
            c.enter(["g0", "g1", "g2", "g3", "g4"], ms=340, stagger=70, base=PANEL,
                    on=lambda t: [tick(t) for tick in ticks])

    def _pips(self, c, x, y, level):
        """Confiança em três losangos."""
        n, color = CONF.get(level, (0, TEXT_DIM))
        for i in range(3):
            c.diamond(x + 5 + i * 13, y + 8, 4.5, color if i < n else PANEL, color if i < n else EDGE_HI, ("g1",))
        c.text(x + 43, y + 8, f"confiança {level.lower()}", self.th.small, TEXT_DIM, "w", tags=("g1",))

    def _facts(self, res):
        if res.unit_ex is not None:
            return [("Cada um", ex(res.unit_ex)), ("Na pilha", f"{res.stack}")]
        out = []
        if res.quick_ex is not None and not res.dispersed:
            out.append(("Venda rápida", ex(res.quick_ex)))
        if res.ceiling_ex is not None:
            out.append(("Igual ou melhor", ex(res.ceiling_ex)))
        if res.band_total is not None:
            many = res.band_total >= API_CAP
            out.append(("À venda", "10.000+" if many else f"{res.band_total:,}".replace(",", ".")))
        return out

    def _fact_row(self, c, y, facts):
        gap, x0 = 8, 28
        cw = (c.w - 2 * x0 - gap * (len(facts) - 1)) / len(facts)
        for i, (label, value) in enumerate(facts):
            x = x0 + i * (cw + gap)
            c.shape(x, y, x + cw, y + 48, 5, "#0e0c10", EDGE, ("g4",))
            c.text(x + cw / 2, y + 7, label, self.th.tiny, TEXT_DIM, "n", tags=("g4",))
            c.text(x + cw / 2, y + 22, value, self.th.strong, WHITE, "n", tags=("g4",))
        return y + 48

    def _percentile(self, c, y, res, color):
        x0, x1 = 28, c.w - 28
        p = max(0, min(100, res.percentile))
        txt = f"Melhor que {'pelo menos ' if res.capped else ''}{p}% dos parecidos"
        c.text(x0, y, txt, self.th.small, TEXT, tags=("g4",))
        y = c.text(x1, y, f"{res.metric} {res.my_value:g}", self.th.small, AUG, "ne", tags=("g4",)) + 5
        c.shape(x0, y, x1, y + 8, 2, "#08070a", EDGE)
        bar = c.create_rectangle(0, 0, 0, 0, fill=mix(color, PANEL, .25), outline="")
        for q in (25, 50, 75):
            c.line(x0 + (x1 - x0) * q / 100, y + 1, x0 + (x1 - x0) * q / 100, y + 8, EDGE)
        knob = c.diamond(0, 0, 6, GOLD, "#000000")

        def tick(t):
            fx = x0 + (x1 - x0) * p / 100 * ui.ease(t)
            a, b, d, e = c.px(x0 + 1, y + 1, fx, y + 7)
            c.coords(bar, a, b, max(a, d), e)
            kx, ky, r = c.px(fx, y + 4, 6)
            c.coords(knob, kx, ky - r, kx + r, ky, kx, ky + r, kx - r, ky)
        return y + 14, tick

    # --- abas -------------------------------------------------------------------
    def _tab_list(self):
        entry = self.session.current
        n = len(entry.res.listings) if entry and entry.state == DONE else 0
        return [("resumo", "Resumo", 0), ("anuncios", "Anúncios", n), ("detalhes", "Detalhes", 0),
                ("historico", "Copiados", len(self.session.entries))]

    def draw_tabs(self, slide_from=None):
        c = self.tabs
        c.clear()
        tabs, w = self._tab_list(), c.w
        c.set_height(36)
        cw = (w - 28) / len(tabs)
        c.line(14, 33, w - 14, 33, EDGE)
        spots = {}
        for i, (key, label, n) in enumerate(tabs):
            x, on = 14 + i * cw, key == self.tab
            size = c.measure(label, self.th.tab) + (c.measure(str(n), self.th.tiny) + 5 if n else 0)
            left = x + (cw - size) / 2
            spots[key] = (left - 5, left + size + 5)
            t = c.text_id(left, 17, label, self.th.tab, WHITE if on else TEXT_DIM, "w")
            if n:
                c.text(left + size, 17.5, str(n), self.th.tiny, GOLD if on else GOLD_DIM, "e")
            hover = None if on else (lambda h, t=t: c.itemconfig(t, fill=GOLD if h else TEXT_DIM))
            c.hit(x, 2, x + cw, 33, lambda k=key: self.set_tab(k), hover)
        a1, b1 = spots[self.tab]
        a0, b0 = spots.get(slide_from, (a1, b1))
        bar = c.create_rectangle(0, 0, 0, 0, fill=GOLD, outline="")

        def step(t):
            x0, y0, x1, y1 = c.px(a0 + (a1 - a0) * t, 31.5, b0 + (b1 - b0) * t, 34)
            c.coords(bar, x0, y0, x1, y1)
        step(1.0)
        if slide_from:
            self.mo.run("tabs", 200, step)

    def set_tab(self, key):
        if key != self.tab:
            old, self.tab = self.tab, key
            self.draw_tabs(slide_from=old)
            self.draw_body(animate=True)

    # --- corpo ------------------------------------------------------------------
    def draw_body(self, animate=False, keep=False):
        self.mo.stop("wait")
        c, entry = self.body, self.session.current
        top = self.scroll.top() if keep else 0.0
        c.clear()
        self.k = 0
        if self.settings:
            y = self._body_settings(c)
        elif not entry:
            y = self._body_profile(c)
        elif self.tab == "historico":
            y = self._body_history(c)
        elif entry.state != DONE:
            y = self._body_wait(c, entry)
        else:
            y = {"resumo": self._body_summary, "anuncios": self._body_listings,
                 "detalhes": self._body_details}[self.tab](c, entry.item, entry.res)
        self.scroll.done(y + 10, top)
        if animate and self.k:
            c.enter([f"s{i}" for i in range(min(self.k, 7))], ms=240, stagger=40)

    def _tag(self):
        """Próximo grupo da entrada animada."""
        self.k += 1
        return (f"s{self.k - 1}",)

    def _note(self, c, y, text, color=WARN, icon=True):
        """Aviso em caixa, com faixa colorida à esquerda."""
        tag, w = self._tag(), c.w - 6
        x = 36 if icon else 14
        t = c.text_id(x, y + 8, br(text), self.th.body, mix(color, WHITE, .55), width=w - x - 10, tags=tag)
        bottom = c.bbox(t)[3] / self.s + 8
        c.tag_lower(c.rect(0, y, 3, bottom, color, tag))
        c.tag_lower(c.shape(0, y, w, bottom, 4, mix(BG, color, .10), mix(BG, color, .28), tag))
        if icon:
            c.image(20, y + 17, self.th.glyph["warn"][0], tags=tag)
        return bottom + 7

    def _body_summary(self, c, item, res):
        y, w = 8, c.w - 6
        ads = [br(a) for a in res.ads]
        if ads:
            tag = self._tag()
            y = c.heading(y, "Como anunciar", tag)
            top, first = y, ads[0]
            y += 10
            if first.startswith("Anuncie por "):
                y = c.text(14, y, "Peça", self.th.small, TEXT_DIM, tags=tag)
                y = c.text(14, y - 2, first[12:].rstrip("."), self.th.big, "#ffe2a0", tags=tag) + 4
                ads = ads[1:]
            for line in ads:
                y = c.text(14, y, line, self.th.body, TEXT, width=w - 28, tags=tag) + 4
            y += 6
            c.tag_lower(c.shape(0, top, w, y, 6, mix(BG, GOLD, .10), mix(BG, GOLD, .42), tag))
            y += 10
        for text in res.price_caveats + res.warnings:
            y = self._note(c, y, text)
        rolls = unique_rolls(item)
        if rolls:
            tag = self._tag()
            y = c.heading(y + 5, "Valores deste único", tag)
            for m, pct in rolls:
                y = self._roll(c, y, m, pct, tag)
        if len([x for x in res.listings if not x.bait]) >= 3:
            y = self._strip(c, y + 5, res)
        good = [m for m in res.relevant[:6]]
        if item.category:
            tag = self._tag()
            y = c.heading(y + 5, "Para você", tag)
            c.diamond(6, y + 9, 4, GOOD if res.usable else BAD, tags=tag)
            text = "Serve no seu personagem" if res.usable else "Não serve no seu personagem"
            y = c.text(18, y, text, self.th.strong, GOOD if res.usable else BAD, tags=tag)
            if res.usable_reason:
                y = c.text(18, y, res.usable_reason[0].upper() + res.usable_reason[1:], self.th.small, TEXT_DIM, width=w - 18, tags=tag)
            y += 4
            for m in good:
                y = self._bullet(c, y, m, "+", GOOD, TEXT, tag)
            for m in res.weak[:4]:
                y = self._bullet(c, y, f"{m} (fraco para o seu nível)", "–", TEXT_DIM, TEXT_DIM, tag)
        return y

    def _bullet(self, c, y, text, mark, mark_color, color, tag):
        c.text(4, y, mark, self.th.strong, mark_color, tags=tag)
        return c.text(18, y, br(text), self.th.body, color, width=c.w - 26, tags=tag) + 2

    def _roll(self, c, y, m, pct, tag):
        """Um mod do único, com a posição do valor dentro da faixa possível."""
        w, high = c.w - 6, pct >= self.cfg.get("unico_rolagem_alta", 70)
        color = GOOD if high else GOLD_DIM
        c.text(w, y, f"{pct}%", self.th.strong, color, "ne", tags=tag)
        y = c.text(0, y, m.text, self.th.body, WHITE if high else TEXT, width=w - 48, tags=tag) + 3
        lo, hi = f"{m.span[0]:g}", f"{m.span[1]:g}"
        left, right = c.measure(lo, self.th.tiny) + 8, w - c.measure(hi, self.th.tiny) - 8
        c.text(0, y + 3, lo, self.th.tiny, TEXT_DIM, "w", tags=tag)
        c.text(w, y + 3, hi, self.th.tiny, TEXT_DIM, "e", tags=tag)
        c.rect(left, y, right, y + 6, "#1a171c", tag)
        c.rect(left, y, left + (right - left) * pct / 100, y + 6, color, tag)
        return y + 16

    def _strip(self, c, y, res):
        """Régua de preços: cada ponto é um anúncio, e a linha dourada é o preço sugerido."""
        tag, w = self._tag(), c.w - 6
        y = c.heading(y, "Preços à venda", tag)
        rows = [x for x in res.listings if not x.bait]
        lo, hi = rows[0].price_ex, rows[-1].price_ex
        mine = res.quick_ex if res.dispersed else res.price_ex
        if mine:
            lo, hi = min(lo, mine), max(hi, mine)
        flat = hi <= lo * 1.05
        if not flat and hi < 2.5 * lo:   # preços próximos ficam próximos também no desenho
            mid = math.sqrt(lo * hi)
            left, right = mid / math.sqrt(2.5), mid * math.sqrt(2.5)
        else:
            left, right = lo, hi
        x0, x1 = 12, w - 12
        at = lambda v: (x0 + x1) / 2 if flat else x0 + (x1 - x0) * math.log(v / left) / math.log(right / left)
        stacks = {}
        for x in rows:   # anúncios no mesmo lugar empilham
            stacks.setdefault(round(at(x.price_ex) / 11), []).append(x)
        tallest = min(8, max(len(s) for s in stacks.values()))
        base = y + 20 + tallest * 9
        for col in stacks.values():
            px = at(col[0].price_ex)
            for i, x in enumerate(col):
                wrap, level = divmod(i, 8)
                c.diamond(px + wrap * (9 if px < (x0 + x1) / 2 else -9), base - 7 - level * 9, 4, VERSUS[x.versus][1] if x.versus else GOLD_DIM, tags=tag)
        c.line(x0 - 8, base, x1 + 8, base, EDGE_HI, tag)
        if mine:
            mx = at(mine)
            c.line(mx, y + 14, mx, base + 4, GOLD, tag)
            label = f"preço {ex(mine)}"
            half = c.measure(label, self.th.tiny) / 2
            c.text(max(half, min(w - half, mx)), y, label, self.th.tiny, GOLD, "n", tags=tag)
        if flat:
            bottom = c.text((x0 + x1) / 2, base + 5, f"todos perto de {ex(lo)}", self.th.tiny, TEXT_DIM, "n", tags=tag)
        else:
            near = at(lo) > x0 + 1
            c.text(at(lo) + 6 if near else x0 - 8, base + 5, ex(lo), self.th.tiny, TEXT_DIM, "ne" if near else "nw", tags=tag)
            bottom = c.text(at(hi) - 6 if near else x1 + 8, base + 5, ex(hi), self.th.tiny, TEXT_DIM, "nw" if near else "ne", tags=tag)
        kinds = [(k, VERSUS[k][1], one) for k, one in (("melhor", "melhor"), ("igual", "igual"), ("misto", "misto"), ("pior", "pior"))
                 if any(x.versus == k for x in rows)]
        if kinds:   # legenda
            size = sum(c.measure(t, self.th.tiny) + 24 for _, _, t in kinds) - 10
            x = (w - size) / 2
            for _, color, text in kinds:
                c.diamond(x + 4, bottom + 9, 3.5, color, tags=tag)
                c.text(x + 12, bottom + 9, text, self.th.tiny, TEXT_DIM, "w", tags=tag)
                x += c.measure(text, self.th.tiny) + 24
            bottom += 18
        return bottom + 4

    def _body_listings(self, c, item, res):
        y = 8
        if not res.listings:
            return self._empty(c, "Nenhum anúncio lido para este item.")
        rows = [x for x in res.listings if not x.bait]
        counts = [(sum(x.versus == k for x in rows), one, many, VERSUS[k][1]) for k, one, many in
                  (("melhor", "melhor", "melhores"), ("igual", "igual", "iguais"), ("misto", "misto", "mistos"), ("pior", "pior", "piores"))]
        if any(n for n, *_ in counts):
            tag = self._tag()
            y = c.pills(0, y, [(f"{n} {one if n == 1 else many}", color, mix(BG, color, .10), mix(BG, color, .30))
                               for n, one, many, color in counts if n], c.w - 6, tag) + 8
        for x in res.listings:
            y = self._listing(c, y, x) + 7
        return y

    def _listing(self, c, y, x):
        tag, w = self._tag(), c.w - 6
        says, color = VERSUS[x.versus]
        if x.versus == "misto":
            says = f"◆ {x.ups} a mais, {x.downs} a menos"
        elif (x.versus == "melhor" and x.downs) or (x.versus == "pior" and x.ups):
            says += " no geral"
        if x.bait:
            says, color = "isca, fora da conta", TEXT_DIM
        top = y
        price = c.text_id(14, y + 8, ex(x.price_ex), self.th.big, TEXT_DIM if x.bait else WHITE, tags=tag)
        box = c.bbox(price)
        if x.bait:
            c.create_line(box[0], (box[1] + box[3]) / 2, box[2], (box[1] + box[3]) / 2, fill=TEXT_DIM, tags=tag)
        if not x.asked.endswith(" exalted"):
            c.text(box[2] / self.s + 8, box[3] / self.s - 4, x.asked, self.th.small, TEXT_DIM, "sw", tags=tag)
        if says:
            c.text(w - 12, y + 12, says, self.th.small, color, "ne", tags=tag)
        y = c.text(14, box[3] / self.s, c.fit(x.name, self.th.body, w - 28), self.th.body, TEXT_DIM if x.bait else RARITY["rare"], tags=tag)
        info = [fmt_age(x.age_h), "compra direta" if x.instant else "por mensagem", "corrompido" if x.corrupted else ""]
        end = c.text(14, y, "  ·  ".join(i for i in info if i), self.th.small, TEXT_DIM, tags=tag)
        if x.hot:
            c.pill(18 + c.measure("  ·  ".join(i for i in info if i), self.th.small), y, "com procura", "#ffd0a0",
                   mix(BG, WARN, .18), mix(BG, WARN, .4), tag)
        y = end
        if x.diffs:
            chips = []
            for d in x.diffs:
                mark, col = {1: ("▲", GOOD), -1: ("▼", BAD), 0: ("=", TEXT_DIM)}[d.sign]
                gap = round(d.theirs - d.mine, 1)
                chips.append((f"{mark} {d.name} {round(d.theirs, 1):g}" + (f" ({gap:+g})" if d.sign else ""),
                              TEXT_DIM if x.bait else col, "#0e0c10", mix("#0e0c10", col, .25)))
            y = c.pills(14, y + 6, chips, w - 12, tag)
        elif x.detail:
            y = c.text(14, y + 3, x.detail, self.th.small, TEXT_DIM, width=w - 28, tags=tag)
        y += 10
        c.tag_lower(c.rect(0, top + 5, 2, y - 5, color if x.versus and not x.bait else EDGE_HI, tag))
        c.tag_lower(c.shape(0, top, w, y, 6, PANEL, EDGE, tag))
        return y

    def _kv(self, c, y, k, v, tag, color=WHITE):
        c.text(0, y, k, self.th.body, TEXT_DIM, tags=tag)
        return c.text(c.w - 8, y, str(v), self.th.strong, color, "ne", width=c.w * .62, tags=tag, justify="right") + 4

    def _body_details(self, c, item, res):
        y = 8
        tag = self._tag()
        y = c.heading(y, "Mercado", tag)
        if res.unit_ex is not None:
            y = self._kv(c, y, "Preço de cada um", ex(res.unit_ex), tag)
        elif res.band_prices:
            p = sorted(res.band_prices)
            y = self._kv(c, y, "Concorrentes achados", f"{res.band_total:,}".replace(",", "."), tag)
            y = self._kv(c, y, "Com preço lido", len(p), tag)
            y = self._kv(c, y, "Descartados como isca", res.discarded, tag)
            y = self._kv(c, y, "Faixa de preço", f"{ex(p[0])} a {ex(p[-1])}", tag)
        else:
            y = c.text(0, y, "Nenhum concorrente com preço.", self.th.body, TEXT_DIM, tags=tag) + 4
        if res.percentile is not None and not res.capped:
            y = self._kv(c, y, "Mais fortes que o seu", f"{res.better_total} de {res.similar_total}", tag)
        if res.roll_pct is not None:
            y = self._kv(c, y, "Rolagens", f"{res.roll_pct}% do máximo", tag)
        y = self._kv(c, y, "Câmbio", self.rates.source, tag)
        for title, rows, mark, mc, color in (("Comparado por", res.used, "+", GOOD, TEXT), ("Ficou de fora", res.ignored, "–", TEXT_DIM, TEXT_DIM),
                                             ("Notas", res.notes, "·", GOLD, TEXT_DIM)):
            if rows:
                tag = self._tag()
                y = c.heading(y + 6, title, tag)
                for r in rows:
                    y = self._bullet(c, y, r, mark, mc, color, tag)
        return y

    def _body_history(self, c):
        """Itens copiados, do mais novo ao mais antigo, com a soma do que dá para vender."""
        y, w = 8, c.w - 6
        done = [e.res for e in self.session.entries if e.state == DONE]
        sell = [r.price_ex for r in done if r.verdict in ("VENDER", "BAIXAR", "SUBIR", "MANTER") and r.price_ex]
        if sell:
            tag = self._tag()
            total = sum(sell)
            c.shape(0, y, w, y + 46, 6, mix(BG, GOLD, .10), mix(BG, GOLD, .42), tag)
            c.text(14, y + 23, f"{len(sell)} para vender" if len(sell) > 1 else "1 para vender", self.th.strong, TEXT, "w", tags=tag)
            money = self._money(total)
            c.text(w - 14, y + 23, ex(total) + (f"   {money}" if money else ""), self.th.strong, "#ffe2a0", "e", tags=tag)
            y += 54
        for e in reversed(self.session.entries):
            tag, here = self._tag(), e is self.session.current
            fill = PANEL_HI if here else PANEL
            box = c.shape(0, y, w, y + 46, 5, fill, GOLD_DIM if here else EDGE, tag)
            word = e.res.verdict if e.state == DONE else "ERRO" if e.state == ERROR else None
            color = VERDICT.get(word, TEXT_DIM)
            c.diamond(16, y + 23, 5, color if word else PANEL, color, tag)
            price = ex(e.res.price_ex) if e.state == DONE and e.res.price_ex is not None else ""
            room = w - 44 - c.measure(price, self.th.strong) - 10
            c.text(30, y + 6, c.fit(self._names(e.item)[0], self.th.body, room), self.th.body, RARITY.get(e.item.rarity, TEXT), tags=tag)
            label = {"?": "sem preço"}.get(word, word.lower()) if word else e.state
            c.text(30, y + 24, label, self.th.small, color, tags=tag)
            if price:
                c.text(w - 14, y + 23, price, self.th.strong, WHITE, "e", tags=tag)
            if not here:
                c.hit(0, y, w, y + 46, lambda e=e: self._goto(e), lambda h, b=box: c.itemconfig(b, fill=PANEL_HI if h else PANEL,
                                                                                              outline=EDGE_HI if h else EDGE))
            y += 52
        return y

    def _body_wait(self, c, entry):
        if entry.state == ERROR:
            return self._note(c, 8, entry.error, BAD)
        y, w, bars = 14, c.w - 6, []
        for frac in (.36, 1, 1, .5, 1):
            h = 14 if frac < 1 else 52
            bars.append(c.shape(0, y, w * frac, y + h, 4, PANEL))
            y += h + 10
        if self.mo.enabled:   # onda de luz passando pelos blocos

            def wave(i):
                for k, b in enumerate(bars):
                    c.itemconfig(b, fill=mix(PANEL, "#2b2630", .5 + .5 * math.sin(i * .22 - k * .7)))
            self.mo.loop("wait", 60, wave)
        return y

    def _empty(self, c, text):
        return c.text(c.w / 2, 40, text, self.th.body, TEXT_DIM, "n", width=c.w - 40, justify="center")

    def _body_profile(self, c):
        tag = self._tag()
        y = c.heading(12, "Seu perfil", tag)
        ch = self.char
        y = self._kv(c, y, "Liga", self.cfg["liga"], tag)
        y = self._kv(c, y, "Personagem", f"{ch.name}, {ch.cls} {ch.level}" if ch else f"{self.cfg['classe']} {self.cfg['nivel']}", tag)
        if not ch and self.cfg.get("auto_personagem"):
            y = c.text(0, y, "Não achei o Client.txt do jogo: usando o config.json.", self.th.small, TEXT_DIM, width=c.w - 8, tags=tag) + 4
        a = self.cfg.get("atributos")
        if isinstance(a, dict):
            y = self._kv(c, y, "Atributos", f"For {a.get('str', '?')} · Des {a.get('dex', '?')} · Int {a.get('int', '?')}", tag)
        y = self._kv(c, y, "Vender a partir de", ex(self.cfg.get("vender_min_ex")), tag)
        tag = self._tag()
        y = c.heading(y + 8, "Bom saber", tag)
        for line in ("Pode copiar vários itens seguidos: eles entram na fila.",
                     "Copie um item que já está à venda para saber se o preço está bom.",
                     "O app só lê o texto que o jogo copia. Ele não mexe no jogo."):
            c.diamond(5, y + 9, 3, GOLD_DIM, tags=tag)
            y = c.text(18, y, line, self.th.body, TEXT_DIM, width=c.w - 26, tags=tag) + 4
        return y

    # --- ajustes ----------------------------------------------------------------
    def _body_settings(self, c):
        w = c.w - 6
        tag = self._tag()
        y = c.text(0, 12, "Ajustes", self.th.name, GOLD, tags=tag) + 10
        y = c.heading(y, "Vender a partir de", tag)
        current, cw = self.cfg.get("preset", "padrao"), (w - 16) / 3
        for i, (key, label, least) in enumerate(PRESETS):
            x, on = i * (cw + 8), key == current
            box = c.shape(x, y, x + cw, y + 50, 6, mix(BG, GOLD, .16) if on else PANEL, GOLD if on else EDGE, tag)
            c.text(x + cw / 2, y + 7, f"{least} ex", self.th.strong, "#ffe2a0" if on else TEXT, "n", tags=tag)
            c.text(x + cw / 2, y + 26, label, self.th.small, TEXT if on else TEXT_DIM, "n", tags=tag)
            if not on:
                c.hit(x, y, x + cw, y + 50, lambda k=key: self.set_preset(k),
                      lambda h, b=box: c.itemconfig(b, outline=GOLD_DIM if h else EDGE))
        y = c.text(0, y + 56, "Vale para os próximos itens. Abaixo desse valor, só vende se sobrar espaço.", self.th.small, TEXT_DIM,
                   width=w, tags=tag) + 10
        tag = self._tag()
        y = c.heading(y, "Janela", tag)
        y = self._switch(c, y, "Ficar por cima do jogo", self.cfg.get("sempre_no_topo", True), self.toggle_pin_here, tag)
        y = self._switch(c, y, "Animações", bool(self.cfg.get("animacoes", True)), self.toggle_motion, tag)
        c.text(0, y + 14, "Opacidade", self.th.body, TEXT, "w", tags=tag)
        now = float(self.cfg.get("opacidade", 1.0))
        for i, v in enumerate((1.0, .9, .8)):
            x, on = w - 174 + i * 60, abs(now - v) < .02
            c.shape(x, y, x + 54, y + 28, 4, mix(BG, GOLD, .16) if on else PANEL, GOLD if on else EDGE, tag)
            c.text(x + 27, y + 14, f"{v:.0%}", self.th.small, "#ffe2a0" if on else TEXT_DIM, "center", tags=tag)
            c.hit(x, y, x + 54, y + 28, lambda v=v: self.set_opacity(v))
        y += 40
        tag = self._tag()
        y = c.heading(y, "Conta e dados", tag)
        c.text(0, y + 15, "Liga", self.th.body, TEXT, "w", tags=tag)
        league = c.fit(self.cfg["liga"], self.th.strong, w - 90)
        lw = c.measure(league, self.th.strong) + 28
        c.button(w - lw, y, w, y + 30, league, self.pick_league)
        y = self._switch(c, y + 38, "Guardar as últimas 200 consultas", bool(self.cfg.get("registrar_consultas", True)),
                         lambda: self._flip("registrar_consultas"), tag)
        y += 6
        half = (w - 8) / 2
        c.button(0, y, half, y + 32, "Abrir config.json", self.open_config)
        c.button(half + 8, y, w, y + 32, "Recarregar", self.reload_config, tip="Depois de editar o config.json")
        y += 40
        if os.name == "nt":
            c.button(0, y, w, y + 32, "Criar atalho na área de trabalho", self.make_shortcut)
            y += 40
        c.button(0, y, w, y + 34, "Voltar", self.toggle_settings, accent=True)
        y = c.text(w / 2, y + 44, br(self.status), self.th.small, GOLD, "n", width=w, justify="center") if self.status else y + 44
        return c.text(w / 2, y + 4, f"versão {VERSION}", self.th.tiny, TEXT_DIM, "n")

    def _switch(self, c, y, label, on, command, tag):
        """Linha com chave liga/desliga."""
        w = c.w - 6
        c.text(0, y + 13, label, self.th.body, TEXT, "w", tags=tag)
        x = w - 44
        box = c.shape(x, y + 2, w, y + 24, 5, mix(BG, GOLD, .28) if on else PANEL, GOLD if on else EDGE_HI, tag)
        c.shape(x + (24 if on else 3), y + 5, x + (41 if on else 20), y + 21, 4, "#ffe2a0" if on else TEXT_DIM, "", tag)
        c.hit(0, y, w, y + 26, command, lambda h: c.itemconfig(box, outline="#ffe2a0" if h and on else GOLD_DIM if h else GOLD if on else EDGE_HI))
        return y + 34

    def _again(self):
        """Redesenha os ajustes sem sair do lugar."""
        self.draw_top()
        self.draw_body(keep=True)

    def _flip(self, key):
        self._save(key, not self.cfg.get(key, True))
        self._again()

    def toggle_pin_here(self):
        self.toggle_pin()
        self._again()

    def toggle_motion(self):
        self._flip("animacoes")
        self.mo.enabled = bool(self.cfg["animacoes"]) and ui.wants_animation()

    def set_opacity(self, v):
        self._save("opacidade", v)
        self._opacity()
        self._again()

    def set_preset(self, key):
        self._save("preset", key)
        self.cfg.update(self.cfg.get("presets", {}).get(key, {}))
        self._again()

    def make_shortcut(self):
        """Atalho com o ícone do app. O Windows não deixa um .bat ter ícone próprio."""
        icon = resource("assets", "icone.ico")
        if paths.FROZEN:
            target, args, folder = sys.executable, "", os.path.dirname(sys.executable)
        else:
            exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
            target = exe if os.path.exists(exe) else sys.executable
            args, folder = "veredito.pyw", paths.SOURCE_ROOT
        safe = lambda s: "'" + s.replace("'", "''") + "'"
        script = ("$ErrorActionPreference='Stop';$d=[Environment]::GetFolderPath('Desktop');"
                  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'PoE2 Veredito.lnk'));"
                  f"$s.TargetPath={safe(target)};$s.Arguments={safe(args)};$s.WorkingDirectory={safe(folder)};"
                  f"$s.IconLocation={safe(icon + ',0')};$s.Save()")

        def run():
            try:
                subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=30,
                               capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.q.put(("note", "Atalho criado na área de trabalho."))
            except Exception as e:
                self.q.put(("note", f"Não deu para criar o atalho ({e})."))
        threading.Thread(target=run, daemon=True).start()

    # --- rodapé -----------------------------------------------------------------
    def draw_foot(self):
        c = self.foot
        c.clear()
        w, y = c.w, 8
        if self.url:
            c.button(14, y, w - 14, y + 36, "Abrir no trade", self.open_site, accent=True, icon="link")
            y += 42
        else:
            c.line(14, 4, w - 14, 4, EDGE)
            y = 9
        self.status_id = c.text_id(w / 2, y, self._status_line(), self.th.tiny, TEXT_DIM, "n")
        c.set_height(y + 21)

    def _status_line(self):
        ch = self.char
        who = f"{ch.cls} {ch.level}" if ch else f"{self.cfg['classe']} {self.cfg['nivel']}"
        return self.foot.fit(br(self.status) or f"{self.cfg['liga']}  ·  {who}  ·  câmbio: {self.rates.source}  ·  v{VERSION}",
                             self.th.tiny, self.foot.w - 28)

    def set_status(self, text, keep=6000):
        """Recado no rodapé, que some sozinho."""
        self.status = text
        self.foot.itemconfig(self.status_id, text=self._status_line(), fill=GOLD if text else TEXT_DIM)
        if text:
            self.mo.stop("status")
            self.mo.jobs["status"] = self.root.after(keep, self._clear_status)

    def _clear_status(self):
        self.mo.jobs.pop("status", None)
        self.set_status("")

    # --- fila e resultado -------------------------------------------------------
    def _sub(self, item):
        parts = []
        if item.item_level:
            parts.append(f"ilvl {item.item_level}")
        if item.req_level:
            parts.append(f"nível {item.req_level}")
        if item.is_weapon:
            parts.append(f"{item.dps:g} DPS")
            if item.pdps and item.edps:
                parts.append(f"físico {item.pdps:g} + elemental {item.edps:g}")
        elif item.es or item.armour or item.evasion:
            parts.append(" · ".join(f"{v} {n}" for v, n in ((item.armour, "AR"), (item.evasion, "EV"),
                                                            (item.es, "ES")) if v))
        if item.corrupted:
            parts.append("corrompido")
        return "   ·   ".join(parts)

    def _names(self, item):
        if item.name != item.base:
            return item.name, item.base
        return item.base, item.item_class or ""

    def enqueue(self, item):
        self.session.add(item)
        self.render()
        self._run_next()

    def _run_next(self):
        entry = self.session.next_waiting()
        if not entry:
            return
        if entry is self.session.current:
            self.render()
        threading.Thread(target=self.work, args=(entry, self.client, self.rates, self.cfg, self.economy),
                         daemon=True).start()

    def work(self, entry, client, rates, cfg, economy):
        try:
            client.trace.clear()
            res = analyze(entry.item, client, rates, cfg, log=lambda m: self.q.put(("log", m)), economy=economy)
            if cfg.get("registrar_consultas", True):
                try:
                    record.save(entry.item, res, list(client.trace))
                except OSError as e:   # pasta sem permissão ou arquivo aberto: a consulta vale do mesmo jeito
                    self.q.put(("log", f"Não deu para guardar o registro ({e})."))
            self.q.put(("done", (entry, res)))
        except RateLimitError as e:
            self.q.put(("limit", (entry, str(e))))
        except TradeError as e:
            self.q.put(("error", (entry, str(e))))
        except Exception:
            self.q.put(("error", (entry, traceback.format_exc(limit=3))))

    def go(self, step):
        if self.session.move(step):
            self.render()

    def _goto(self, entry):
        if entry in self.session.entries:
            self.session.current = entry
            self.tab = "resumo"
            self.render()

    def render(self):
        """Mostra o item atual, em qualquer estado. O resultado entra animado só na primeira vez."""
        entry = self.session.current
        fresh = entry.state == DONE and entry is not self.shown
        if entry.state == DONE:
            self.shown = entry
        self.url = entry.res.url if entry.state == DONE else None
        if self.settings:   # quem está nos ajustes continua lá; o resultado espera
            self.draw_top()
            return
        self.draw_all(animate=fresh)

    def _read_clipboard(self):
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return None

    def poll(self):
        clip = self.clip.check()  # só lê o conteúdo quando houve uma cópia nova
        if clip:
            item = parse(clip)
            if item:
                self.enqueue(item)
        self.drain()
        self.root.after(200, self.poll)

    def drain(self):
        while True:
            try:
                kind, payload = self.q.get_nowait()
            except queue.Empty:
                return
            if kind == "log":
                self._log(payload)
            elif kind == "note":
                self.set_status(payload)
                if self.settings:
                    self._again()
            elif kind == "error":
                entry, entry.error = payload
                self._finish(entry, ERROR)
            elif kind == "limit":
                entry, entry.error = payload
                if entry.retried:
                    self._finish(entry, ERROR)
                else:   # o site pediu pausa: volta para a fila, e a próxima tentativa espera o tempo pedido
                    entry.retried = True
                    self._finish(entry, WAIT)
                    self.set_status(entry.error)
            elif kind == "done":
                entry, entry.res = payload
                self._finish(entry, DONE)
            elif kind == "update":
                self.update_info = payload
                self.draw_all()
                # no meio de uma consulta não: quem já copiou um item fica com o botão
                if paths.FROZEN and self.cfg.get("atualizar_sozinho", True) and not self.session.entries \
                        and updater.first_try(payload[0]):
                    self.do_update()
            elif kind == "char":
                self.apply_char(payload)
            elif kind == "leagues":
                self.leagues = payload
            elif kind == "league_bad":
                self.league_problem = payload
                self.draw_all()
            elif kind == "progress":
                self.progress = payload
                self.draw_alert()
            elif kind == "installing":
                self.root.after(300, self.close)
            elif kind == "update_failed":
                self.progress = None
                self.draw_alert()
                self.set_status(payload)

    def _log(self, text):
        """Passo da consulta: aparece embaixo da balança, se o item em consulta é o da janela."""
        self.step = text
        entry = self.session.current
        if entry and entry.state == RUN and not self.settings:
            note = br(text)
            if self.compact:
                note = self.hero.fit(note, self.th.tiny, self.hero.w - 144)
            self.hero.itemconfig(self.step_id, text=note)
        elif not any(e.state == RUN for e in self.session.entries):
            self.set_status(text)

    def _finish(self, entry, state):
        entry.state = state
        self.step = ""
        self._run_next()
        if entry is self.session.current:
            self.render()
        else:   # quem está lendo outro item não perde o lugar
            self.draw_top()
            if not self.settings and not self.compact:
                self.draw_tabs()
                if self.tab == "historico":
                    self.draw_body(keep=True)

    # --- personagem pelo Client.txt ---------------------------------------------
    def _watch_log(self):
        if self.cfg.get("auto_personagem", True):
            threading.Thread(target=self._read_log, daemon=True).start()
        self.root.after(15000, self._watch_log)

    def _read_log(self):
        try:
            path = clientlog.find_log(self.cfg.get("client_txt") or None)
            if not path:
                return
            mtime = os.path.getmtime(path)
            if mtime == self.log_mtime:
                return
            self.log_mtime = mtime
            ch = clientlog.last_character(path, self.cfg.get("personagem") or None)
            if ch:
                self.q.put(("char", ch))
        except Exception as e:
            self.q.put(("log", f"Não deu para ler o Client.txt ({e})."))

    def apply_char(self, ch):
        changed = not self.char or (ch.level, ch.cls, ch.name) != (self.char.level, self.char.cls, self.char.name)
        self.char = ch
        self.cfg["nivel"], self.cfg["classe"], self.cfg["classe_base"] = ch.level, ch.cls, ch.base_class
        if changed and not self.settings and not self.compact:
            self.set_status(f"Personagem: {ch.name} ({ch.cls}) nível {ch.level}")
            if not self.session.entries:
                self.draw_body(keep=True)

    # --- liga -------------------------------------------------------------------
    def _check_league(self):
        """Confere a liga do config na lista oficial do trade e no poe.ninja."""
        liga = self.cfg["liga"]
        try:
            leagues = self.client.leagues()
            self.q.put(("leagues", leagues))
        except Exception as e:
            self.q.put(("log", f"Não deu para conferir a liga no trade ({e})."))
            leagues = None
        if leagues and liga not in leagues:
            self.q.put(("league_bad", (f"A liga \"{liga}\" do config.json não existe no trade oficial. "
                                       "Os preços estariam errados. Escolha a sua liga:", leagues)))
            return
        self.rates.refresh()
        if self.rates.league_found is False:
            self.q.put(("league_bad", (f"O poe.ninja não tem a liga \"{liga}\", então a conversão de Divine e "
                                       "Chaos usa valores aproximados. Confira a liga:", leagues or [liga])))

    def pick_league(self):
        """Menu com as ligas do trade, embaixo do mouse."""
        menu = tk.Menu(self.root, tearoff=0, bg=PANEL_HI, fg=TEXT, activebackground="#4a3816", activeforeground=WHITE,
                       font=self.th.body, bd=0)
        for lg in (self.league_problem[1] if self.league_problem else self.leagues) or [self.cfg["liga"]]:
            menu.add_command(label=("◆  " if lg == self.cfg["liga"] else "     ") + lg, command=lambda v=lg: self.choose_league(v))
        try:
            menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        finally:
            menu.grab_release()

    def choose_league(self, league):
        self.league_problem = None
        self._save("liga", league)
        self.reload_config()
        threading.Thread(target=self._check_league, daemon=True).start()

    # --- atualização ------------------------------------------------------------
    def _check_update(self):
        try:
            info = updater.check()
            if info:
                self.q.put(("update", info))
        except Exception:
            pass  # sem internet ou repositório privado: segue sem avisar

    def do_update(self):
        if not self.update_info or not getattr(sys, "frozen", False):
            webbrowser.open(f"https://github.com/{updater.UPDATE_REPO}/releases/latest")
            return
        if self.progress is not None:
            return
        self.progress = 0.0
        self.draw_alert()

        def run():
            try:
                updater.download_and_run(*self.update_info[1:], progress=lambda p: self.q.put(("progress", p)))
                self.q.put(("installing", None))
            except Exception as e:
                self.q.put(("update_failed", f"Falha ao atualizar: {e}"))
        threading.Thread(target=run, daemon=True).start()

    # --- botões -----------------------------------------------------------------
    def open_site(self):
        if self.url:
            webbrowser.open(self.url)

    def open_config(self):
        if sys.platform.startswith("win"):
            os.startfile(CONFIG_PATH)  # abre no Bloco de Notas
        else:
            webbrowser.open(CONFIG_PATH)

    def reload_config(self):
        self.cfg = load_config()
        self.log_mtime = None  # relê o Client.txt com o config novo
        if not self.cfg.get("auto_personagem", True):
            self.char = None
        if self.char:
            self.cfg["nivel"], self.cfg["classe"], self.cfg["classe_base"] = \
                self.char.level, self.char.cls, self.char.base_class
        self.client.league = self.cfg["liga"]
        self.client.status = self.cfg["status_anuncio"]
        self.client.poesessid = self.cfg.get("poesessid") or None
        self.rates = Rates(self.cfg["liga"], self.cfg.get("taxas_manuais_ex"), log=lambda m: self.q.put(("log", m)))
        self.economy = Economy(self.rates)
        self.mo.enabled = bool(self.cfg.get("animacoes", True)) and ui.wants_animation()
        self.compact = bool(self.cfg.get("compacto", False))
        self.root.attributes("-topmost", bool(self.cfg.get("sempre_no_topo", True)))
        self._opacity()
        self.set_status(f"Configuração lida: {self.cfg['liga']}")
        self.draw_all()
        if self.cfg.get("auto_personagem", True):
            threading.Thread(target=self._read_log, daemon=True).start()

    def run(self):
        self.root.mainloop()


def main():
    try:
        app = App()
    except Exception:   # pelo pythonw não há terminal: sem este aviso o app só não abriria
        details = traceback.format_exc()
        try:
            from tkinter import messagebox
            messagebox.showerror("PoE2 Veredito não abriu", details[-1500:])
        except tk.TclError:
            pass
        raise
    app.run()


if __name__ == "__main__":
    main()
