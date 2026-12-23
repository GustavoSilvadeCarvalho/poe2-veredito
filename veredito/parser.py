"""Lê o texto que o PoE2 coloca na área de transferência (Ctrl+C ou Ctrl+Alt+C).

Funciona com o cliente em inglês ou em português.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from .paths import resource

DATA_DIR = resource("veredito", "data")

SEP = "--------"

L = {
    "item_class": ("Item Class: ", "Classe do Item: "),
    "rarity": ("Rarity: ", "Raridade: "),
    "item_level": ("Item Level: ", "Nível do Item: "),
    "quality": ("Quality: ", "Qualidade: "),
    "phys": ("Physical Damage: ", "Dano Físico: "),
    "ele": ("Elemental Damage: ", "Dano Elemental: "),
    "fire": ("Fire Damage: ", "Dano de Fogo: "),
    "cold": ("Cold Damage: ", "Dano de Frio: "),
    "light": ("Lightning Damage: ", "Dano Elétrico: "),
    "chaos": ("Chaos Damage: ", "Dano de Caos: "),
    "crit": ("Critical Hit Chance: ", "Chance de Golpe Crítico: "),
    "aps": ("Attacks per Second: ", "Ataques por Segundo: "),
    "ar": ("Armour: ", "Armadura: "),
    "ev": ("Evasion Rating: ", "Evasão: "),
    "es": ("Energy Shield: ", "Escudo de Energia: "),
    "block": ("Block chance: ", "Chance de Bloqueio: "),
    "spirit": ("Spirit: ", "Espírito: "),
    "requires": ("Requires: ", "Requer: "),
    "sockets": ("Sockets: ", "Encaixes: "),
    "corrupted": ("Corrupted", "Corrompido"),
    "unidentified": ("Unidentified", "Não Identificado"),
    "note": ("Note: ", "Nota: "),
    "stack": ("Stack Size: ", "Tamanho da Pilha: "),
    "level": ("Level: ", "Nível: "),
    "veiled_prefix": ("Desecrated Prefix", "Prefixo Profanado"),
    "veiled_suffix": ("Desecrated Suffix", "Sufixo Profanado"),
    "mirrored": ("Mirrored", "Espelhado"),
    "locked": ("Mirrored", "Espelhado", "Sanctified", "Santificado"),
}

RARITY = {
    "Normal": "normal", "Magic": "magic", "Rare": "rare", "Unique": "unique",
    "Mágico": "magic", "Raro": "rare", "Único": "unique",
    "Currency": "currency", "Moeda": "currency", "Gem": "gem", "Gema": "gem",
}

_NUM = re.compile(r"[+-]?\d+(?:\.\d+)?")
_RANGE = re.compile(r"(\d+(?:\.\d+)?)\((\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\)")
_SUFFIX_TAG = re.compile(r"\s*\((implicit|rune|enchant|crafted|desecrated|fractured|augmented|unmet|"
                         r"implícito|runa|encantamento|criado|profanado|fraturado|aumentado|não atendido)\)\s*$")

_bases = None
_stats = None


def _load():
    global _bases, _stats
    if _bases is None:
        with open(os.path.join(DATA_DIR, "bases.json"), encoding="utf-8") as f:
            _bases = json.load(f)
        with open(os.path.join(DATA_DIR, "stats.json"), encoding="utf-8") as f:
            _stats = json.load(f)


@dataclass
class Mod:
    text: str               # linha como aparece no item (sem faixa de rolagem)
    kind: str               # explicit, implicit, rune, enchant, desecrated, fractured
    values: list            # números da linha
    roll_pct: float | None  # 0-100, só com Ctrl+Alt+C (texto avançado)
    tier: int | None
    stat_ref: str | None = None
    trade_id: str | None = None
    negate: bool = False
    fractured: bool = False
    span: tuple | None = None   # (mínimo, máximo) possível, média das faixas da linha; só no texto avançado


@dataclass
class Item:
    raw: str
    lang: str
    item_class: str
    rarity: str
    name: str
    base: str
    base_ref: str | None
    category: str | None
    item_level: int | None = None
    quality: int = 0
    req_level: int = 0
    req_str: int = 0
    req_dex: int = 0
    req_int: int = 0
    phys_avg: float = 0.0
    ele_avg: float = 0.0
    chaos_avg: float = 0.0
    aps: float = 0.0
    crit: float = 0.0
    armour: int = 0
    evasion: int = 0
    es: int = 0
    spirit: int = 0
    block: int = 0
    corrupted: bool = False
    identified: bool = True
    mods: list = field(default_factory=list)
    stack: int = 1
    gem_level: int = 0
    locked: bool = False             # espelhado ou santificado: não aceita mais craft
    mirrored: bool = False
    sockets: int = 0                 # encaixes de runa
    prefixes: int | None = None      # só dá para contar com o texto avançado (Ctrl+Alt+C)
    suffixes: int | None = None
    asked: tuple | None = None       # preço já posto no item: (20.0, "exalted")

    @property
    def pdps(self):
        return round(self.phys_avg * self.aps, 1)

    @property
    def edps(self):
        return round(self.ele_avg * self.aps, 1)

    @property
    def dps(self):
        return round((self.phys_avg + self.ele_avg + self.chaos_avg) * self.aps, 1)

    @property
    def is_weapon(self):
        return bool(self.category and self.category.startswith("weapon.")) and self.aps > 0

    @property
    def is_armour(self):
        return (self.armour + self.evasion + self.es) > 0


def _strip(line: str, key: str):
    for p in L[key]:
        if line.startswith(p):
            return line[len(p):]
    return None


def _avg_ranges(s: str) -> float:
    total = 0.0
    for a, b in re.findall(r"(\d+)-(\d+)", s):
        total += (int(a) + int(b)) / 2
    return total


def _first_num(s: str) -> float:
    m = re.search(r"\d+(?:\.\d+)?", s)
    return float(m.group()) if m else 0.0


def _find_base(name_lines: list[str], rarity: str):
    _load()
    candidates = []
    if rarity in ("rare", "unique") and len(name_lines) >= 2:
        candidates.append(name_lines[1])
    candidates.extend(reversed(name_lines))
    for c in candidates:
        if c in _bases:
            return c, _bases[c]
        for pre in ("Superior ", "Superior"):
            if c.startswith(pre) and c[len(pre):].strip() in _bases:
                b = c[len(pre):].strip()
                return b, _bases[b]
    # item mágico: o nome junta prefixo + base + sufixo. Pega a maior base contida.
    line = name_lines[-1]
    best = None
    for b in _bases:
        if b in line and (best is None or len(b) > len(best)):
            best = b
    if best:
        return best, _bases[best]
    return line, None


# nome do tipo de item nos dados -> categorias do trade
_KIND_OF_ITEM = {
    "Focus": "armour.focus", "Staff": "weapon.staff", "Wand": "weapon.wand", "Belt": "accessory.belt",
    "Amulet": "accessory.amulet", "Body Armour": "armour.chest", "Gloves": "armour.gloves", "Boots": "armour.boots",
    "Shield": "armour.shield", "Sceptre": "weapon.sceptre", "Two Hand Mace": "weapon.twomace",
    "Flask": "flask", "Charm": "flask.charm",
}


def _fits(test: str, category: str | None, kind: str) -> bool:
    if test.startswith("rune:"):
        return kind == "rune" and _KIND_OF_ITEM.get(test[5:]) == category
    if test == "WEAPON":
        return (category or "").startswith("weapon.")
    if test == "ARMOUR":
        return (category or "").startswith("armour.") and category != "armour.quiver"
    return bool(category) and _KIND_OF_ITEM.get(test) == category


def _match_stat(text: str, category: str | None, kind: str):
    """Procura o id do trade para a linha de modificador.

    O mesmo texto pode ter ids diferentes: "increased Rarity of Items found" é um em anel e outro em mapa,
    "more Spell Damage" muda entre foco, cajado e varinha. Com o id errado a busca não acha nada.
    """
    _load()
    key = _NUM.sub("#", text)
    key = key.replace("+#", "#")
    entries = _stats.get(key)
    if not entries:
        return None
    entries = [e for e in entries if kind in e["ids"]] or entries
    for e in entries:
        if e.get("for") and _fits(e["for"], category, kind):
            return e
    default = [e for e in entries if not e.get("for")] or entries
    local_ok = _fits("WEAPON", category, kind) or _fits("ARMOUR", category, kind)
    return max(default, key=lambda e: e["id"].startswith("local_") == local_ok)


def parse(text: str) -> Item | None:
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return None
    first = text.split("\n", 1)[0]
    lang = "en" if first.startswith(L["item_class"][0]) else "pt" if first.startswith(L["item_class"][1]) else None
    if lang is None:
        return None
    sections = [[ln for ln in s.strip("\n").split("\n") if ln.strip()] for s in text.split(SEP)]
    sections = [s for s in sections if s]
    head = sections[0]
    item_class = _strip(head[0], "item_class") or ""
    rar_txt = _strip(head[1], "rarity") if len(head) > 1 else None
    rarity = RARITY.get((rar_txt or "").strip(), "normal")
    name_lines = head[2:]
    if not name_lines:
        return None
    base, info = _find_base(name_lines, rarity)
    name = name_lines[0]

    it = Item(raw=text, lang=lang, item_class=item_class, rarity=rarity, name=name, base=base,
              base_ref=info["ref"] if info else None, category=info["cat"] if info else None)

    pending_header = None  # (tier) quando texto avançado
    fractured = False

    for sec in sections[1:]:
        for ln in sec:
            ln = ln.strip()
            v = None
            if (v := _strip(ln, "item_level")) is not None:
                it.item_level = int(_first_num(v)); continue
            if (v := _strip(ln, "quality")) is not None:
                it.quality = int(_first_num(v)); continue
            if (v := _strip(ln, "phys")) is not None:
                it.phys_avg = _avg_ranges(v); continue
            if (v := _strip(ln, "ele")) is not None:
                it.ele_avg += _avg_ranges(v); continue
            if any((v := _strip(ln, k)) is not None for k in ("fire", "cold", "light")):
                it.ele_avg += _avg_ranges(v); continue
            if (v := _strip(ln, "chaos")) is not None:
                it.chaos_avg = _avg_ranges(v); continue
            if (v := _strip(ln, "aps")) is not None:
                it.aps = _first_num(v); continue
            if (v := _strip(ln, "crit")) is not None:
                it.crit = _first_num(v); continue
            if (v := _strip(ln, "ar")) is not None:
                it.armour = int(_first_num(v)); continue
            if (v := _strip(ln, "ev")) is not None:
                it.evasion = int(_first_num(v)); continue
            if (v := _strip(ln, "es")) is not None:
                it.es = int(_first_num(v)); continue
            if (v := _strip(ln, "spirit")) is not None:
                it.spirit = int(_first_num(v)); continue
            if (v := _strip(ln, "block")) is not None:
                it.block = int(_first_num(v)); continue
            if (v := _strip(ln, "requires")) is not None:
                _parse_requires(it, v); continue
            if (v := _strip(ln, "note")) is not None:
                it.asked = _parse_price(v); continue
            if (v := _strip(ln, "sockets")) is not None:
                it.sockets = len(v.split()); continue
            if ln in L["corrupted"]:
                it.corrupted = True; continue
            if it.prefixes is not None and ln in L["veiled_prefix"]:   # profanado ainda não revelado ocupa o lugar
                it.prefixes += 1; continue
            if it.suffixes is not None and ln in L["veiled_suffix"]:
                it.suffixes += 1; continue
            if ln in L["locked"]:
                it.locked, it.mirrored = True, ln in L["mirrored"]; continue
            if (v := _strip(ln, "stack")) is not None:
                it.stack = int(re.sub(r"\D", "", v.split("/")[0]) or 1); continue
            if not it.category and (v := _strip(ln, "level")) is not None:
                it.gem_level = int(_first_num(v)); continue
            if ln in L["unidentified"]:
                it.identified = False; continue
            if ln.startswith("{"):
                m = re.search(r"\((?:Tier|Nível|Grau): (\d+)\)", ln)
                kind = "explicit"
                low = ln.lower()
                if "implicit" in low or "implícito" in low:
                    kind = "implicit"
                elif "unique" in low or "único" in low:
                    kind = "explicit"
                if "prefix" in low or "suffix" in low or "sufixo" in low:
                    it.prefixes, it.suffixes = it.prefixes or 0, it.suffixes or 0
                    if "prefix" in low:
                        it.prefixes += 1
                    else:
                        it.suffixes += 1
                fractured = "fractured" in low or "fraturado" in low
                pending_header = (int(m.group(1)) if m else None, kind)
                continue
            mod = _parse_mod_line(ln, pending_header, it.category)
            if mod:
                mod.fractured = fractured or mod.kind == "fractured"
                it.mods.append(mod)
    return it


def _parse_price(note: str):
    """"~b/o 10 exalted" -> (10.0, "exalted"). Aceita também fração, como "~price 1/2 divine"."""
    m = re.match(r"~(?:b/o|price)\s+(\d+(?:\.\d+)?)(?:/(\d+))?\s+([\w-]+)", note.strip())
    if not m or m.group(2) == "0":
        return None
    amount = float(m.group(1)) / int(m.group(2) or 1)
    return (amount, m.group(3)) if amount > 0 else None


def parse_mods(lines: list, category: str | None) -> list:
    """Mods de um item que não veio da área de transferência (ex.: anúncio do trade)."""
    return [m for m in (_parse_mod_line(ln.strip(), None, category) for ln in lines if ln.strip()) if m]


def _parse_requires(it: Item, v: str):
    lvl = re.search(r"(?:Level|Nível)\D*(\d+)", v)
    if lvl:
        it.req_level = int(lvl.group(1))
    for attr, names in (("req_str", ("Str", "For")), ("req_dex", ("Dex", "Des")), ("req_int", ("Int",))):
        for n in names:
            m = re.search(r"(\d+)(?:\s*\([^)]*\))?\s*" + n, v)
            if m:
                setattr(it, attr, int(m.group(1)))


def _parse_mod_line(ln: str, header, category: str | None):
    kind = header[1] if header else "explicit"
    tier = header[0] if header else None
    ln = re.sub(r"\s+[—–-]\s+Unscalable Value$", "", ln)
    tag = _SUFFIX_TAG.search(ln)
    if tag:
        t = tag.group(1)
        kind = {"implícito": "implicit", "runa": "rune", "encantamento": "enchant", "criado": "crafted",
                "profanado": "desecrated", "fraturado": "fractured"}.get(t, t)
        if kind in ("augmented", "unmet", "aumentado", "não atendido"):
            kind = "explicit"
        ln = ln[:tag.start()]
    # texto avançado: 71(65-74)% increased ... -> guarda posição da rolagem
    rolls, spans = [], []
    for m in _RANGE.finditer(ln):
        val, lo, hi = float(m.group(1)), float(m.group(2)), float(m.group(3))
        lo, hi = min(lo, hi), max(lo, hi)
        spans.append((lo, hi))
        rolls.append(100.0 if hi == lo else max(0.0, min(100.0, (val - lo) / (hi - lo) * 100)))
    clean = _RANGE.sub(lambda m: m.group(1), ln)
    clean = re.sub(r"\((\d+(?:\.\d+)?)\)", "", clean).strip()
    if not clean or clean.startswith('"'):
        return None
    values = [float(x) for x in _NUM.findall(clean)]
    # mod fraturado, profanado ou criado vale o mesmo que o comum: buscar pelo id próprio esconderia quase todos
    # os concorrentes
    own = "explicit" if kind in ("fractured", "desecrated", "crafted") else kind
    st = _match_stat(clean, category, own)
    mod = Mod(text=clean, kind=kind, values=values,
              roll_pct=round(sum(rolls) / len(rolls)) if rolls else None, tier=tier)
    # só vale se todos os números da linha têm faixa: aí a média da faixa combina com a média dos valores
    if spans and len(spans) == len(values) and any(hi > lo for lo, hi in spans):
        mod.span = tuple(sum(x) / len(spans) for x in zip(*spans))
    if st:
        mod.stat_ref = st["ref"]
        mod.negate = bool(st.get("negate"))
        ids = st["ids"]
        pick = ids.get(own) or ids.get(kind) or ids.get("explicit") or next(iter(ids.values()))
        mod.trade_id = pick[0]
    return mod
