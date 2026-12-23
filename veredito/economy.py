"""Preço de currency, runas, essências, omens, gemas brutas e outros itens empilháveis, pelo poe.ninja.

Não usa a busca do trade, então não gasta o limite de consultas do site.
"""
from __future__ import annotations

import math
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import analysis as A
from .parser import Item

CATEGORIES = ["Currency", "Runes", "Essences", "Ritual", "UncutGems", "SoulCores", "Fragments", "Abyss",
              "Expedition", "Breach", "Delirium", "Idols", "LineageSupportGems", "Verisium"]
MONEY = {"exalted orb", "chaos orb", "divine orb"}   # não faz sentido mandar vender
_URL = "https://poe.ninja/poe2/api/economy/exchange/current/overview?league={}&type={}"


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name.replace("’", "'")).strip().lower()


class Economy:
    def __init__(self, rates, log=None):
        self.rates = rates
        self.log = log or (lambda m: None)
        self.prices = {}        # nome em minúsculas -> (valor em ex, volume em divine, variação em 7 dias)
        self.expires = 0.0
        self.failed = []        # categorias que não responderam na última leitura

    def refresh(self):
        if time.time() < self.expires:
            return
        self.rates.refresh()
        league = self.rates.league_id
        if not league:
            self.failed = list(CATEGORIES)
            return
        self.log("Lendo preços do poe.ninja...")

        def load(cat):
            try:
                return cat, A._get_json(_URL.format(urllib.request.quote(league), cat))
            except Exception:
                return cat, None
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(load, CATEGORIES))
        self.failed = [cat for cat, data in results if data is None]
        for _, data in results:
            self.prices.update(self._read(data or {}))
        self.expires = time.time() + (60 if self.failed else 1800)

    @staticmethod
    def _read(data: dict) -> dict:
        per_primary = (data.get("core", {}).get("rates") or {}).get("exalted")  # quantos ex valem 1 divine
        if not per_primary:
            return {}
        names = {i["id"]: i.get("name") for i in data.get("items", [])}
        out = {}
        for ln in data.get("lines", []):
            name, value = names.get(ln.get("id")), ln.get("primaryValue")
            if name and value:
                out[_key(name)] = (value * per_primary, ln.get("volumePrimaryValue") or 0,
                                   (ln.get("sparkline") or {}).get("totalChange"))
        return out

    def find(self, item: Item):
        self.refresh()
        name = item.name
        if item.gem_level and "(" not in name:
            name = f"{name} (Level {item.gem_level})"
        return self.prices.get(_key(name))


def analyze_stackable(item: Item, economy: Economy, cfg: dict) -> A.Result:
    found = economy.find(item)
    if not found:
        if item.item_class in ("Waystones", "Mapas"):
            why = "Ainda não sei dar preço para Waystones: ele depende dos mods. Confira no trade."
        elif economy.failed:
            why = "Não deu para ler todos os preços do poe.ninja agora. Tente de novo em um minuto."
        elif item.lang == "pt":
            why = "O poe.ninja usa nomes em inglês, e não achei esse nome. Com o jogo em inglês funciona."
        else:
            why = f"Ainda não sei dar preço para \"{item.name}\": ele não está no poe.ninja."
        return A.Result("?", why)
    unit, volume, change = found
    n = max(1, item.stack)
    total = unit * n
    res = A.Result("?", "", price_ex=total, unit_ex=unit, stack=n)
    res.confidence = "Alta" if volume >= 20 else "Média" if volume >= 2 else "Baixa"
    if res.confidence == "Baixa":
        res.warnings.append("Pouca gente negocia esse item: o preço pode estar errado. Confira na Currency Exchange.")
    if change is not None:
        res.notes.append(f"Variação em 7 dias no poe.ninja: {change:+.0f}%.")
    sell_at = cfg.get("vender_min_ex", 1.0)
    each = f"{A.fmt_ex(unit)} cada"
    if _key(item.name) in MONEY:
        res.verdict = "PEGAR"
        res.reason = f"É a moeda que você usa para comprar. {n} " + ("valem " if n > 1 else "vale ") + f"{A.fmt_ex(total)}."
    elif total >= sell_at:
        res.verdict = "VENDER"
        res.reason = (f"A pilha de {n} vale {A.fmt_ex(total)} ({each})." if n > 1 else f"Vale {A.fmt_ex(total)}.") \
            + " Venda na Currency Exchange, se não for usar."
    else:
        res.verdict = "PEGAR"
        need = math.ceil(sell_at / unit)
        res.reason = f"Vale pouco sozinho ({each}). Guarde: com {need} você chega a {A.fmt_ex(sell_at)}."
    return res
