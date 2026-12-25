"""Compara o item com o mercado e dá o veredito: PEGAR, VENDER, CONFERIR ou DESCARTAR.

Fluxo:
1. Monta a busca base: mesma categoria, faixa de nível (menor no endgame), não-único.
2. Percentil (armas e armaduras): conta quantos à venda têm DPS/defesa >= o seu.
3. Escolhe os critérios de comparação: soma os mods em totais "pseudo" (vida, resistências,
   velocidade de movimento), dá peso a cada mod e usa só os mais importantes.
4. Busca concorrentes com esses critérios, descarta iscas baratas e calcula o preço.
5. Decide o veredito e monta o diagnóstico (mods usados/ignorados, confiança, avisos).
"""
from __future__ import annotations

import json
import math
import re
import statistics
import time
import urllib.request
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from .parser import Item, Mod, parse_mods
from .trade import TradeClient, USER_AGENT

# Valores de reserva (em Exalted) caso o poe.ninja não responda. Ajuste em "taxas_manuais_ex".
# (aproximados de Conquerors of Wraeclast, dez/2026; Standard é bem diferente: divine ~17 ex)
FALLBACK_RATES = {"exalted": 1.0, "divine": 300.0, "chaos": 13.0, "mirror": 100000.0,
                  "regal": 0.9, "alch": 1.4, "annul": 10.0, "vaal": 2.0, "aug": 0.05, "transmute": 0.02}

# que armas/escudos cada classe base usa e quais atributos ela tem de sobra
CLASS_PROFILE = {
    "Witch": ({"weapon.wand", "weapon.staff", "weapon.sceptre", "armour.focus"}, ("int",)),
    "Sorceress": ({"weapon.wand", "weapon.staff", "weapon.sceptre", "armour.focus"}, ("int",)),
    "Monk": ({"weapon.warstaff", "weapon.wand", "armour.focus"}, ("dex", "int")),
    "Warrior": ({"weapon.onemace", "weapon.twomace", "armour.shield"}, ("str",)),
    "Ranger": ({"weapon.bow", "armour.quiver"}, ("dex",)),
    "Mercenary": ({"weapon.crossbow", "armour.shield", "armour.buckler"}, ("str", "dex")),
    "Huntress": ({"weapon.spear", "armour.buckler"}, ("dex",)),
    "Druid": ({"weapon.talisman", "weapon.staff"}, ("str", "int")),
}
API_CAP = 10000  # o trade nunca devolve "total" acima disso
ARMOUR_SLOTS = {"armour.chest", "armour.helmet", "armour.gloves", "armour.boots", "armour.shield",
                "armour.buckler", "armour.focus"}

# ids pseudo do trade oficial: somam o mesmo atributo vindo de vários mods
PSEUDO_LIFE = "pseudo.pseudo_total_life"
PSEUDO_ELE_RES = "pseudo.pseudo_total_elemental_resistance"
PSEUDO_CHAOS_RES = "pseudo.pseudo_total_chaos_resistance"
PSEUDO_MS = "pseudo.pseudo_increased_movement_speed"
SPIRIT_ID = "explicit.stat_3981240776"   # "+# to Spirit" vindo de equipamento

# mods de defesa local: já estão somados na Armadura/Evasão/ES que aparece no item
DEFENCE_REFS = {"#% increased Armour", "#% increased Evasion Rating", "#% increased Energy Shield",
                "# to Armour", "# to Evasion Rating", "# to maximum Energy Shield",
                "#% increased Armour and Evasion", "#% increased Armour and Energy Shield",
                "#% increased Evasion and Energy Shield", "#% increased Armour, Evasion and Energy Shield"}

ES_SCALE = 3   # quanto 1 de Escudo de Energia vale em Armadura ou Evasão, pelos valores das bases

_RES_RE = re.compile(r"^#% to (.+?) Resistances?$")


@dataclass
class Criterion:
    label: str          # texto curto para mostrar ("Vida total ≥ 72")
    trade_id: str
    value: float | None
    weight: int
    forced: bool = False
    negate_group: bool = False   # "não ter este mod" (bota sem MS)
    name: str = ""               # nome curto para avisos ("Vida total")

    def min_value(self, factor: float):
        if self.value is None:
            return None
        v = self.value * factor
        # mod de valor inteiro (+1 nível, +52 vida): mínimo arredondado para cima, nunca 0,8 nível
        return math.ceil(v) if float(self.value).is_integer() else round(v, 1)

    def to_filter(self, factor: float) -> dict:
        f = {"id": self.trade_id}
        if self.value is not None:
            f["value"] = {"min": self.min_value(factor)}
        return f


@dataclass
class Listing:
    """Um anúncio usado no cálculo do preço."""
    price_ex: float
    asked: str                       # como o vendedor pediu ("1 chaos")
    name: str = ""
    age_h: float | None = None       # há quantas horas foi anunciado
    instant: bool = False            # compra direta, sem depender do vendedor responder
    corrupted: bool = False
    hot: bool = False                # o site marca que tem procura, ou o item já saiu
    detail: str = ""                 # números que valem a comparação (DPS, defesa, totais)
    bait: bool = False               # ficou fora da conta
    raw: dict = field(default_factory=dict, repr=False)   # item como veio do trade
    diffs: list = field(default_factory=list)             # Diff de cada número, contra o seu item

    @property
    def ups(self):
        return sum(d.sign > 0 for d in self.diffs)

    @property
    def downs(self):
        return sum(d.sign < 0 for d in self.diffs)

    @property
    def versus(self) -> str:
        """Resumo contra o seu item: melhor, pior, igual, misto ou vazio (nada para comparar)."""
        if not self.diffs:
            return ""
        if self.ups and self.downs:
            # um item com o dobro da vida e 5% menos resistência é melhor, mesmo perdendo em um número
            gain = [d.share for d in self.diffs if d.sign > 0]
            loss = [d.share for d in self.diffs if d.sign < 0]
            for a, b, name in ((gain, loss, "melhor"), (loss, gain, "pior")):
                if sum(a) >= 0.5 and sum(a) >= 2 * sum(b) and max(b) <= 0.25:
                    return name
            return "misto"
        return "melhor" if self.ups else "pior" if self.downs else "igual"


@dataclass
class Diff:
    name: str
    theirs: float
    mine: float

    @property
    def share(self) -> float:
        """Tamanho da diferença, de 0 a 1, em relação ao maior dos dois."""
        return min(1.0, abs(self.theirs - self.mine) / (max(abs(self.theirs), abs(self.mine)) or 1))

    @property
    def sign(self) -> int:
        """1 = o anúncio tem mais, -1 = tem menos, 0 = diferença de até 5%."""
        gap = self.theirs - self.mine
        return 0 if abs(gap) <= 0.05 * max(abs(self.theirs), abs(self.mine)) else 1 if gap > 0 else -1


@dataclass
class Result:
    verdict: str                     # PEGAR / VENDER / CONFERIR / DESCARTAR / BAIXAR / SUBIR / MANTER / ?
    reason: str
    price_ex: float | None = None    # mediana dos 10 seguintes depois de tirar as iscas
    quick_ex: float | None = None    # o mais barato que não é isca isolada, para vender rápido
    percentile: float | None = None  # % dos similares à venda que seu item supera
    metric: str | None = None        # "DPS", "Escudo de Energia", ...
    my_value: float | None = None
    similar_total: int | None = None
    better_total: int | None = None
    band_total: int | None = None    # concorrentes encontrados pela busca de preço
    band_prices: list = field(default_factory=list)
    discarded: int = 0               # anúncios descartados como isca
    used: list = field(default_factory=list)      # critérios usados na comparação
    ignored: list = field(default_factory=list)   # mods que ficaram de fora, com o motivo
    confidence: str = "Baixa"
    roll_pct: float | None = None
    usable: bool = False
    usable_reason: str = ""
    capped: bool = False             # total do percentil bateu no teto da API
    relevant: list = field(default_factory=list)
    weak: list = field(default_factory=list)      # mods do seu build com valor baixo demais para contar
    strong: list = field(default_factory=list)    # mods fortes para o mercado, sirvam ou não para você
    url: str | None = None
    notes: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    price_caveats: list = field(default_factory=list)  # avisos mostrados logo abaixo do preço
    dispersed: bool = False
    listings: list = field(default_factory=list)       # anúncios lidos, do mais barato ao mais caro
    ads: list = field(default_factory=list)            # por quanto anunciar, passo a passo
    unit_ex: float | None = None     # só em item empilhável: preço de um
    stack: int = 1
    ceiling_ex: float | None = None  # por quanto sai um igual ou melhor que o seu
    unknown_money: int = 0           # anúncios em moeda sem câmbio conhecido
    rare_implicit: bool = False      # poucos com o mesmo implícito, e bem mais caros
    rare_rolls: bool = False         # único com valores que quase ninguém tem à venda


# --------------------------------------------------------------------------- câmbio

class Rates:
    def __init__(self, league: str, overrides: dict | None = None, log=None):
        self.league = league
        self.rates = dict(FALLBACK_RATES)
        self.overrides = overrides or {}
        self.rates.update(self.overrides)
        self.loaded_at = 0
        self.source = "valores de reserva"
        self.league_found = None   # None = ainda não consultado
        self.league_id = None      # nome da liga no poe.ninja
        self.log = log or (lambda m: None)

    def refresh(self):
        if time.time() - self.loaded_at < 1800:
            return
        self.loaded_at = time.time()
        failed = time.time() - 1740   # se der erro, tenta outra vez em 1 minuto
        try:
            lg = _get_json("https://poe.ninja/poe2/api/economy/leagues")
            lid = next((x["id"] for x in lg if self.league.lower() in (x.get("name", "").lower(),
                                                                      x.get("id", "").lower())), None)
            self.league_found, self.league_id = lid is not None, lid
            if lid is None:
                self.source = f"reserva (liga \"{self.league}\" não existe no poe.ninja)"
                self.log(f"poe.ninja não tem a liga \"{self.league}\"; usando taxas de reserva.")
                return
            data = _get_json("https://poe.ninja/poe2/api/economy/exchange/current/overview"
                             f"?league={urllib.request.quote(lid)}&type=Currency")
            prim = {ln["id"]: ln["primaryValue"] for ln in data.get("lines", []) if ln.get("primaryValue")}
            primary = data.get("core", {}).get("primary")
            if primary and primary not in prim:
                prim[primary] = 1.0
            ex = prim.get("exalted")
            if not ex:
                raise ValueError("resposta sem o preço do Exalted")
            else:
                for k, v in prim.items():
                    self.rates[k] = v / ex
                self.rates.update(self.overrides)
                self.source = "poe.ninja"
        except Exception as e:  # sem internet ou mudança na API: fica com as últimas taxas lidas
            self.loaded_at = failed
            self.log(f"poe.ninja indisponível ({e}); usando " + ("as últimas taxas lidas." if self.source == "poe.ninja"
                                                                else "taxas de reserva."))

    def to_ex(self, amount, currency):
        r = self.rates.get(currency)
        return None if r is None else amount * r


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


# --------------------------------------------------------------------------- busca base

def level_span(req_level: int, cfg: dict) -> int:
    for faixa in sorted(cfg.get("faixas_nivel", []), key=lambda f: f["ate_nivel"]):
        if req_level <= faixa["ate_nivel"]:
            return faixa["faixa"]
    return 8


def normal_sockets(category: str | None) -> int:
    """Encaixes de runa de uma base comum. Acima disso a base é excepcional e vale mais."""
    two = {"armour.chest", "weapon.twomace", "weapon.twosword", "weapon.twoaxe", "weapon.warstaff", "weapon.bow",
           "weapon.crossbow", "weapon.talisman", "weapon.staff", "weapon.trap"}
    return 2 if category in two else 1


def _base_query(item: Item, cfg: dict) -> dict:
    q = {"stats": [{"type": "and", "filters": []}], "filters": {}}
    tf = {}
    if item.category:
        tf["category"] = {"option": item.category}
    if item.rarity == "unique":
        q["name"] = item.name
        q["type"] = item.base
        tf["rarity"] = {"option": "unique"}
    else:
        tf["rarity"] = {"option": "nonunique"}
        high = bool(item.item_level) and item.item_level >= cfg.get("ilvl_alto", 75)
        if item.rarity == "normal" or (item.rarity == "magic" and high):
            # o que vale é a base (para craft ou Orb of Chance): só compara com a mesma base e a mesma raridade,
            # porque mágicos e raros ruins da mesma base saem quase de graça
            tf["rarity"] = {"option": item.rarity}
            q["type"] = item.base_ref or item.base
            if item.item_level:
                tf["ilvl"] = {"min": item.item_level - 1 if high else item.item_level}
            if item.quality > 20:   # qualidade acima do normal: base excepcional
                tf["quality"] = {"min": item.quality}
        elif item.category in ("flask", "flask.charm") and item.base_ref:
            q["type"] = item.base_ref   # cada frasco ou talismã faz uma coisa diferente
    q["filters"]["type_filters"] = {"filters": tf}
    if item.req_level and item.rarity != "unique":
        span = level_span(item.req_level, cfg)
        q["filters"]["req_filters"] = {"filters": {"lvl": {"min": max(1, item.req_level - span),
                                                           "max": item.req_level + span}}}
    q["filters"]["trade_filters"] = {"filters": {"collapse": {"option": "true"}}}
    misc = {}
    if item.corrupted:
        misc["corrupted"] = {"option": "true"}
    elif cfg.get("separar_corrompido", True):
        misc["corrupted"] = {"option": "false"}
    if item.rarity != "unique":
        if not item.locked:   # espelhado ou santificado não aceita craft e sai mais barato
            misc["mirrored"] = misc["sanctified"] = {"option": "false"}
        elif item.mirrored:
            misc["mirrored"] = {"option": "true"}
        if item.sockets > normal_sockets(item.category) and item.category != "jewel":
            q["filters"]["equipment_filters"] = {"filters": {"rune_sockets": {"min": item.sockets}}}
        if item.spirit and item.category == "weapon.sceptre":
            q["filters"].setdefault("equipment_filters", {"filters": {}})["filters"]["spirit"] = {
                "min": math.floor(0.9 * item.spirit)}
    if misc:
        q["filters"]["misc_filters"] = {"filters": misc}
    return q


def _price_query(base_q: dict, item: Item) -> dict:
    """Busca de preço: quem compra aceita um item com os mesmos números que peça MENOS nível.

    Do nível 60 para cima também não há limite de cima: quem procura essas peças já pode usar qualquer uma.
    A janela de nível fica só no percentil.
    """
    q = _copy(base_q)
    lvl = q["filters"].get("req_filters", {}).get("filters", {}).get("lvl")
    if lvl:
        if item.req_level >= 60:
            del q["filters"]["req_filters"]
        else:
            lvl.pop("min", None)
    return q


def _copy(q):
    return json.loads(json.dumps(q))


def _with_equipment(q: dict, key: str, mn=None, mx=None) -> dict:
    q = _copy(q)
    rng = {}
    if mn is not None:
        rng["min"] = round(mn, 1)
    if mx is not None:
        rng["max"] = round(mx, 1)
    q["filters"].setdefault("equipment_filters", {"filters": {}})["filters"][key] = rng
    return q


def _metric(item: Item):
    """Qual número resume a força bruta do item: DPS para armas, defesa para armaduras."""
    if item.is_weapon and item.dps > 0:
        return "dps", "DPS", item.dps
    if item.es >= max(item.armour, item.evasion) and item.es:
        return "es", "Escudo de Energia", item.es
    if item.armour >= item.evasion and item.armour:
        return "ar", "Armadura", item.armour
    if item.evasion:
        return "ev", "Evasão", item.evasion
    return None, None, None


def _dps_filter(item: Item, cfg: dict):
    """DPS da arma como o site filtra: dano físico "at max quality" (20%). Retorna (filtro, nome, DPS no site, DPS no item).

    Arma quase toda física ou quase toda elemental é comparada só com esse dano, para não se misturar com a outra.
    """
    pdps = item.pdps * max(1.0, 1.2 / (1 + item.quality / 100))
    if item.pdps >= cfg.get("arma_fisica_min", 0.7) * item.dps:
        return "pdps", "DPS físico", pdps, item.pdps
    if item.edps >= cfg.get("arma_elemental_min", 0.7) * item.dps:
        return "edps", "DPS elemental", item.edps, item.edps
    return "dps", "DPS", item.dps - item.pdps + pdps, item.dps


def _defence_filters(item: Item, cfg: dict) -> list:
    """Defesas do item como o site filtra: "at max quality", ou seja, com 20% de qualidade.

    Peça híbrida (ex.: Armadura e Evasão) entra com as duas, para não ser comparada com outro tipo de base.
    """
    to_max = max(1.0, 1.2 / (1 + item.quality / 100))
    vals = [("ar", "Armadura", item.armour), ("ev", "Evasão", item.evasion), ("es", "Escudo de Energia", item.es)]
    vals.sort(key=lambda v: v[2], reverse=True)
    # Escudo de Energia vem em números uns 3x menores que Armadura e Evasão: 186 de ES equivale a uns 560 de Evasão
    size = {k: v * (ES_SCALE if k == "es" else 1) for k, _, v in vals}
    share = cfg.get("defesa_secundaria_min", 0.25)
    return [(k, name, v * to_max) for k, name, v in vals if v and size[k] >= share * max(size.values())]


# --------------------------------------------------------------------------- pesos dos mods

def _avg(m: Mod) -> float:
    if not m.values:
        return 0.0
    v = sum(m.values) / len(m.values)
    return -v if m.negate else v


_ATTR_RE = re.compile(r"# to (?:(?:Strength|Dexterity|Intelligence)(?: and (?:Strength|Dexterity|Intelligence))?"
                      r"|all Attributes)")


def _is_low_attribute(m: Mod, cfg: dict) -> bool:
    return bool(_ATTR_RE.fullmatch(m.stat_ref or m.text)) and _avg(m) < cfg.get("atributo_alto_min", 25)


def is_weak(m: Mod, item: Item, cfg: dict, level: int = 65) -> bool:
    """O valor do mod é baixo demais para contar como bom nesse nível de personagem?"""
    if _is_low_attribute(m, cfg) or is_low_flat(m, cfg):
        return True
    if not m.values:
        return False
    if m.negate:
        return True   # "reduzido" em algo que se quer aumentado
    if item.category == "jewel":
        return False  # joias rolam valores bem menores
    scale = min(1.0, max(0.3, level / 65))
    ref = m.stat_ref or m.text
    r = _res_elements(ref)
    if r:
        # caos rola menos que elemental, então cada ponto vale mais
        return _avg(m) * (r[0] + 1.6 * r[1]) < cfg.get("minimo_resistencia", 20) * scale
    keys = [k for k in cfg.get("minimos_mods", {}) if k.lower() in ref.lower()]
    return bool(keys) and _avg(m) < cfg["minimos_mods"][max(keys, key=len)] * scale


def strong_mods(item: Item, cfg: dict) -> list:
    """Mods de peso alto com valor bom: o item pode valer algo mesmo sem parecidos à venda."""
    return [m.text for m in _strong(item, cfg)]


def craft_space(item: Item):
    """(prefixos livres, sufixos livres) de um raro que ainda aceita craft, ou None se não dá para saber."""
    if item.rarity != "rare" or item.corrupted or item.locked or item.prefixes is None:
        return None
    each = 2 if item.category == "jewel" else 3
    return max(0, each - item.prefixes), max(0, each - item.suffixes)


def craft_warning(item: Item, cfg: dict) -> str | None:
    """Aviso de item com mods ótimos e lugar para mais: o preço dos parecidos não mostra esse valor."""
    great = [m for m in _strong(item, cfg) if m.tier and m.tier <= cfg.get("craft_tier_max", 3)]
    free = craft_space(item)
    if not free or not sum(free) or len(great) < cfg.get("craft_mods_fortes", 2):
        return None
    names = [f"{n} {w}{'s' if n > 1 else ''}" for n, w in zip(free, ("prefixo", "sufixo")) if n]
    fixed = " Um deles é fraturado, que não sai no craft." if any(m.fractured for m in great) else ""
    return (f"{len(great)} mods fortes e espaço livre ({' e '.join(names)}): dá para melhorar com craft, "
            f"então pode valer mais que o preço exibido.{fixed}")


def _weight(m: Mod, item: Item, cfg: dict) -> int:
    """Peso do mod nesse tipo de item. Em joia e frasco não há mod "de enfeite": todos dizem para que ele serve."""
    w = mod_weight(m, cfg)
    if item.category in ("jewel", "flask", "flask.charm") and m.kind != "implicit":
        return max(w, cfg.get("peso_mod_joia", 5))
    return w


def _strong(item: Item, cfg: dict) -> list:
    main_w = cfg.get("peso_mod_principal", 7)
    return [m for m in item.mods if m.trade_id and m.kind not in ("rune", "enchant", "implicit")
            and _weight(m, item, cfg) >= main_w and not is_weak(m, item, cfg)]


def mod_weight(m: Mod, cfg: dict) -> int:
    ref = m.stat_ref or m.text
    if any(w.lower() in ref.lower() for w in [*cfg.get("mods_fracos", []), *cfg.get("mods_fracos_extras", [])]):
        return 0
    if _ATTR_RE.fullmatch(ref):
        return 0 if _is_low_attribute(m, cfg) else cfg.get("peso_atributo_alto", 5)
    if is_low_flat(m, cfg):
        return 0
    best = 0
    for key, w in [*cfg.get("pesos_mods", {}).items(), *cfg.get("pesos_extras", {}).items()]:
        if key.lower() in ref.lower():
            best = max(best, w)
    return best


_FLAT_RE = re.compile(r"Adds # to # (Physical|Fire|Cold|Lightning|Chaos) Damage", re.I)


def is_low_flat(m: Mod, cfg: dict) -> bool:
    """Dano flat com média (mín+máx)/2 abaixo do piso configurado: não vale como mod principal."""
    fm = _FLAT_RE.search(m.stat_ref or "")
    if not fm or not m.values:
        return False
    kind = fm.group(1).capitalize()
    floor = (cfg.get("flat_fisico_min", 6) if kind == "Physical"
             else cfg.get("flat_caos_min", 8) if kind == "Chaos"
             else cfg.get("flat_elemental_min", 10))
    return _avg(m) < floor


def _res_elements(ref: str):
    """'#% to Fire and Chaos Resistances' -> (1 elemental, 1 caos)."""
    m = _RES_RE.match(ref or "")
    if not m or "Maximum" in ref or "maximum" in ref:
        return None
    what = m.group(1)
    if what == "all Elemental":
        return 3, 0
    if what == "All":
        return 3, 1
    parts = [p.strip() for p in what.split(" and ")]
    ele = sum(p in ("Fire", "Cold", "Lightning") for p in parts)
    chaos = sum(p == "Chaos" for p in parts)
    return (ele, chaos) if ele or chaos else None


def _life_from_strength(item: Item) -> float:
    """O site soma 2 de vida por ponto de Força no "total maximum Life"."""
    return sum(2 * _avg(m) for m in item.mods if m.kind not in ("rune", "enchant")
               and _ATTR_RE.fullmatch(m.stat_ref or "") and ("Strength" in m.stat_ref or "all Attributes" in m.stat_ref))


def _merged(mods: list) -> list:
    """Junta linhas do mesmo mod (63% + 33% de dano mágico = 96%), como o site faz. O texto avançado mostra separado."""
    out, seen = [], {}
    for m in mods:
        i = seen.get(m.trade_id) if m.trade_id and m.values and m.kind not in ("rune", "enchant", "implicit") else None
        if i is not None and len(out[i].values) == len(m.values):
            total = [a + b for a, b in zip(out[i].values, m.values)]
            it = iter(total)
            out[i] = replace(out[i], values=total, span=None, roll_pct=None,
                             text=re.sub(r"\d+(?:\.\d+)?", lambda _: f"{next(it):g}", out[i].text, count=len(total)))
            continue
        if m.trade_id and m.kind not in ("rune", "enchant", "implicit"):
            seen[m.trade_id] = len(out)
        out.append(m)
    return out


def build_criteria(item: Item, cfg: dict, metric_key: str | None):
    """Transforma os mods do item em critérios de busca, com peso. Retorna (candidatos, ignorados)."""
    life = ele = chaos = ms = spirit = 0.0
    life_mods, res_mods, ms_mods, spirit_mods = [], [], [], []
    others: list[tuple[Mod, int]] = []
    ignored: list[str] = []
    is_armour = item.category in ARMOUR_SLOTS
    weapon_by_dps = metric_key == "dps"
    impact = [k.lower() for k in cfg.get("armas_mods_impacto", [])]

    for m in _merged(item.mods):
        if not m.trade_id:
            if m.tier:   # é mod de verdade, e o app não sabe procurar por ele
                ignored.append(f"{m.text} (não reconhecido)")
            continue
        if m.kind in ("rune", "enchant"):
            ignored.append(f"{m.text} (runa/encantamento)")
            continue
        ref = m.stat_ref or ""
        if ref == "# to maximum Life":
            life += _avg(m); life_mods.append(m.text); continue
        r = _res_elements(ref)
        if r:
            v = _avg(m)
            ele += v * r[0]; chaos += v * r[1]; res_mods.append(m.text); continue
        if ref == "#% increased Movement Speed":
            ms += _avg(m); ms_mods.append(m.text); continue
        if ref == "# to Spirit":
            spirit += _avg(m); spirit_mods.append(m.text); continue
        if is_armour and ref in DEFENCE_REFS:
            ignored.append(f"{m.text} (já conta na defesa)")
            continue
        if weapon_by_dps:
            is_impact = cfg.get("armas_incluir_mods_impacto", True) and any(k in ref.lower() for k in impact)
            if is_impact and "Attack Speed" in ref and _avg(m) < cfg.get("armas_velocidade_ataque_min", 10):
                is_impact = False
            if not is_impact:
                ignored.append(f"{m.text} (arma comparada pelo DPS)")
                continue
            others.append((m, max(mod_weight(m, cfg), 6)))
            continue
        w = _weight(m, item, cfg)
        if w < cfg.get("peso_minimo", 3):
            why = "dano flat baixo" if is_low_flat(m, cfg) else "mod fraco"
            ignored.append(f"{m.text} ({why})")
            continue
        others.append((m, w))

    W = cfg.get("pesos_mods", {})
    cands: list[Criterion] = []
    if life and not weapon_by_dps:
        from_str = _life_from_strength(item)
        life += from_str
        what = "Vida total com Força" if from_str else "Vida total"
        cands.append(Criterion(f"{what} ≥ {{}} (seu: {life:g})", PSEUDO_LIFE, life, W.get("maximum Life", 8),
                               name="Vida total"))
    if ele and not weapon_by_dps:
        cands.append(Criterion(f"Resist. elemental total ≥ {{}} (seu: {ele:g}%)", PSEUDO_ELE_RES, ele,
                               W.get("Elemental Resistance", 6), name="Resistência elemental total"))
    if chaos and not weapon_by_dps:
        cands.append(Criterion(f"Resist. caos ≥ {{}} (seu: {chaos:g}%)", PSEUDO_CHAOS_RES, chaos,
                               W.get("Chaos Resistance", 7), name="Resistência de caos"))
    if spirit:
        cands.append(Criterion(f"Espírito ≥ {{}} (seu: {spirit:g})", SPIRIT_ID, spirit, W.get("Spirit", 9),
                               name="Espírito"))
    if weapon_by_dps:
        for t in life_mods + res_mods:
            ignored.append(f"{t} (arma comparada pelo DPS)")
    for m, w in others:
        cands.append(Criterion(f"{m.text} → ≥ {{}}", m.trade_id, _avg(m) if m.values else None, w, name=m.text))

    # Botas: velocidade de movimento é obrigatória na comparação
    if item.category == "armour.boots" and cfg.get("botas_ms_obrigatorio", True):
        if ms > 0:
            floor = math.floor(ms / 5) * 5 - cfg.get("botas_ms_tolerancia", 0)
            cands.append(Criterion(f"Vel. de movimento ≥ {{}}% (seu: {ms:g}%)", PSEUDO_MS, max(floor, 1), 99,
                                   forced=True))
        else:
            cands.append(Criterion("Sem velocidade de movimento (igual à sua)", PSEUDO_MS, None, 99,
                                   forced=True, negate_group=True))
    elif ms > 0:
        cands.append(Criterion(f"Vel. de movimento ≥ {{}}% (seu: {ms:g}%)", PSEUDO_MS, ms, W.get("Movement Speed", 9),
                               name="Velocidade de movimento"))

    cands.sort(key=lambda c: c.weight, reverse=True)
    return cands, ignored


def select_criteria(cands: list[Criterion], cfg: dict):
    forced = [c for c in cands if c.forced]
    free = [c for c in cands if not c.forced]
    n = cfg.get("max_mods_busca", 4)
    chosen, left = free[:n], free[n:]
    return forced, chosen, left


def _stats_groups(forced, chosen, cfg, need_all=False, factor=None) -> list:
    factor = factor or cfg.get("fator_valor_mod", 0.8)
    groups = []
    must = []
    for c in forced:
        if c.negate_group:
            groups.append({"type": "not", "filters": [{"id": c.trade_id}]})
        else:
            f = {"id": c.trade_id, "value": {"min": c.value}}
            must.append(f)
    if chosen:
        filters = [c.to_filter(factor) for c in chosen]
        if len(chosen) >= 4 and not need_all:
            need = len(chosen) - cfg.get("mods_folga", 1)
            groups.append({"type": "count", "value": {"min": need}, "filters": filters})
        else:
            must.extend(filters)
    groups.insert(0, {"type": "and", "filters": must})
    return groups


def _label(c: Criterion, cfg) -> str:
    if c.value is None:
        return c.label.replace(" → ≥ {}", "")
    v = c.value if c.forced else c.min_value(cfg.get("fator_valor_mod", 0.8))
    return c.label.format(f"{v:g}")


# --------------------------------------------------------------------------- preço

_MARKUP = re.compile(r"\[(?:[^\]|]*\|)?([^\]]*)\]")   # "[Resistances|Resistance]" -> "Resistance"


def _mod_texts(mods) -> list:
    texts = [m.get("description", "") if isinstance(m, dict) else str(m) for m in mods or []]
    return [_MARKUP.sub(r"\1", t) for t in texts if t]


def _detail(it: dict) -> str:
    ext = it.get("extended") or {}
    if ext.get("dps"):
        parts = [f"DPS {ext['dps']:.0f}"]
        parts += [f"{name} {ext[k]:.0f}" for k, name in (("pdps", "físico"), ("edps", "elemental")) if ext.get(k)]
    else:
        parts = [f"{ext[k]:.0f} {name}" for k, name in (("ar", "AR"), ("ev", "EV"), ("es", "ES")) if ext.get(k)]
        parts += _mod_texts(it.get("pseudoMods"))
    return " · ".join(parts or _mod_texts(it.get("explicitMods"))[:3])


def _age_hours(indexed: str | None, now: datetime | None = None):
    try:
        t = datetime.fromisoformat((indexed or "").replace("Z", "+00:00"))
        return max(0.0, ((now or datetime.now(timezone.utc)) - t).total_seconds() / 3600)
    except (ValueError, TypeError):
        return None


def fmt_age(hours: float | None) -> str:
    if hours is None:
        return ""
    if hours < 1:
        return f"há {max(1, round(hours * 60))} min"
    if hours < 24:
        return f"há {hours:.0f} h"
    days = int(hours // 24)
    return f"há {days} dia{'s' if days > 1 else ''}"


def _fetch_listings(client: TradeClient, rates: Rates, res: dict, n: int = 20, unknown: list | None = None) -> list:
    ids = res.get("result", [])[:n]
    if not ids:
        return []
    out = []
    for r in client.fetch(res["id"], ids):
        listing, it = r.get("listing") or {}, r.get("item") or {}
        p = listing.get("price") or {}
        ex = rates.to_ex(p.get("amount", 0), p.get("currency", ""))
        if ex is not None and ex > 0:
            out.append(Listing(ex, f"{p['amount']:g} {p['currency']}", it.get("name") or it.get("typeLine") or "",
                               _age_hours(listing.get("indexed")), listing.get("fee") is not None,
                               bool(it.get("corrupted")),
                               bool(listing.get("in_demand") or r.get("gone")), _detail(it), raw=it))
        elif p and unknown is not None:
            unknown.append(p.get("currency"))
    return sorted(out, key=lambda x: x.price_ex)


_SHORT = {PSEUDO_LIFE: "Vida", PSEUDO_ELE_RES: "Resist. elemental", PSEUDO_CHAOS_RES: "Resist. caos",
          PSEUDO_MS: "Vel. de movimento", SPIRIT_ID: "Espírito"}


def _clean_name(text: str) -> str:
    """"Adds 14 to 23 Cold damage to Attacks" -> "Cold damage to Attacks"."""
    return re.sub(r"^(Adds [\d.]+ to [\d.]+ |[+-]?[\d.]+%? (increased |to )?)", "", text)


def _short_name(c: Criterion) -> str:
    return _SHORT.get(c.trade_id) or _clean_name(c.name)


def _values(item: Item, cfg: dict, metric_key: str | None) -> dict:
    """Números que contam na comparação: id do mod -> (nome, valor, peso). Runas ficam de fora."""
    out = {}
    for c in build_criteria(item, cfg, metric_key)[0]:
        key = c.trade_id.split(".", 1)[-1]   # o mesmo mod pode ser explicit, fractured, desecrated...
        name, old, w = out.get(key, (_short_name(c), 0, c.weight))
        out[key] = (name, old + (c.value or 0), w)
    return out


def _raw_value(mods: list, key: str) -> float:
    """Soma de um mod mesmo que ele seja fraco demais para entrar na busca."""
    return sum(_avg(m) for m in mods if m.trade_id and m.kind not in ("rune", "enchant")
               and m.trade_id.split(".", 1)[-1] == key)


_LESS_RE = re.compile(r"\b(reduced|less|taken|lose|Requirements)\b")


def _less_is_better(m: Mod) -> bool:
    """Mod em que o número maior pode ser pior ("damage taken"): não dá para chamar de valor alto."""
    return m.negate or bool(_LESS_RE.search(m.text))


def unique_rolls(item: Item) -> list:
    """Valores do único que podem variar: [(mod, posição na faixa em %)], do mais alto ao mais baixo."""
    if item.rarity != "unique":
        return []
    out = [(m, round(100 * max(0.0, min(1.0, (_avg(m) - m.span[0]) / (m.span[1] - m.span[0])))))
           for m in item.mods if m.span and m.kind not in ("rune", "enchant") and not _less_is_better(m)]
    return sorted(out, key=lambda x: -x[1])


def _roll_filter(m: Mod) -> dict:
    """Aceita anúncio até 10% da faixa abaixo do seu valor."""
    v = _avg(m) - 0.1 * (m.span[1] - m.span[0])
    return {"id": m.trade_id, "value": {"min": math.ceil(v) if _avg(m).is_integer() else round(v, 2)}}


def _price_high_rolls(item, query, common, client, rates, cfg, res, log):
    """Busca o mesmo único com valores altos como os seus. `common` = (busca, anúncios) do preço comum.

    Devolve o par (busca, anúncios) que deve virar o preço.
    """
    rolls = unique_rolls(item)
    if not rolls:
        if not any(m.roll_pct is not None for m in item.mods):
            res.notes.append("Copie com Ctrl+Alt+C para o app ver se os valores deste único são altos.")
        return common
    high = [(m, pct) for m, pct in rolls if pct >= cfg.get("unico_rolagem_alta", 70) and m.trade_id]
    if not high:
        res.notes.append("Os valores deste único são comuns: vale o preço dos mais baratos.")
        return common
    high.sort(key=lambda x: (-mod_weight(x[0], cfg), -x[1]))
    chosen = [m for m, _ in high[:3]]
    price = price_from([x.price_ex for x in common[1]], cfg)[0]
    scarce = None   # quantos têm todos os valores altos, se forem poucos demais para dar preço
    while chosen:
        log("Buscando o mesmo único com valores altos...")
        q = _copy(query)
        q["stats"] = [{"type": "and", "filters": [_roll_filter(m) for m in chosen]}]
        found = client.search(q)
        listings = _fetch_listings(client, rates, found)
        if len(listings) >= 3:
            break
        if scarce is None:
            scarce = len(listings)
        chosen.pop()
    if scarce is not None:
        res.rare_rolls = True
        res.price_caveats.append(f"Só {scarce} à venda com valores altos como os seus: pode valer mais que o preço "
                                 "exibido. Confira no trade.")
    if not chosen:
        return common
    better = price_from([x.price_ex for x in listings], cfg)[0]
    names = ", ".join(_clean_name(m.text) for m in chosen)
    if better < cfg.get("unico_ganho_min", 1.3) * price:
        res.notes.append(f"Valores altos em {names} não mudam o preço deste único.")
        return common
    res.used += [f"{_clean_name(m.text)} ≥ {_roll_filter(m)['value']['min']:g} (seu: {_avg(m):g})" for m in chosen]
    res.warnings.append(f"Valores altos em {names}: assim ele sai por volta de {fmt_ex(better)}. "
                        f"O comum sai por {fmt_ex(price)}.")
    return found, listings


def _price_same_implicit(item, query, common, client, rates, cfg, res, log):
    """Peito: o implícito é da base e só ela tem. Se quem tem o mesmo implícito pede bem mais, esse é o preço.

    `common` = (busca, anúncios) do preço comum. Devolve (filtros a mais, busca, anúncios) do que deve virar o preço.
    """
    implicit = next((m for m in item.mods if m.kind == "implicit" and m.trade_id), None)
    if not cfg.get("comparar_implicito", True) or item.category != "armour.chest" or not implicit \
            or len(common[1]) < 3:
        return [], *common
    log("Comparando com quem tem o mesmo implícito...")
    q = _copy(query)
    group = [{"type": "and", "filters": [{"id": implicit.trade_id}]}]
    q["stats"] += group
    found = client.search(q)
    listings = [x for x in _fetch_listings(client, rates, found) if not is_own_listing(item, x)]
    if not listings:
        return [], *common
    usual = price_from([x.price_ex for x in common[1]], cfg)[0]
    if len(listings) < 3:
        if listings[0].price_ex >= 3 * usual:
            res.rare_implicit = True
            res.price_caveats.append(f"Só {len(listings)} parecido(s) com \"{implicit.text}\" à venda, a partir de "
                                     f"{fmt_ex(listings[0].price_ex)}. É pouco para dar preço: confira no trade.")
        return [], *common
    better = price_from([x.price_ex for x in listings], cfg)[0]
    if better < cfg.get("implicito_ganho_min", 1.3) * usual:
        res.notes.append(f"O implícito \"{implicit.text}\" não muda o preço.")
        return [], *common
    res.used.append(f"Implícito: {implicit.text}")
    res.warnings.append(f"Com \"{implicit.text}\", parecidos saem por volta de {fmt_ex(better)}. "
                        f"Sem ele, por {fmt_ex(usual)}.")
    return group, found, listings


def compare_listing(item: Item, raw: dict, cfg: dict, metric_key: str | None, base: list) -> list:
    """Diferença entre um anúncio e o seu item. `base` = [(campo do trade, nome, seu valor)] de DPS ou defesa."""
    ext = raw.get("extended") or {}
    # peça sem uma das defesas da sua conta como zero nela, não como "sem informação"
    known = any(ext.get(k) is not None for k, _, _ in base)
    diffs = [Diff(name, ext.get(k) or 0, v) for k, name, v in base if known]
    lines = [ln for k in ("implicitMods", "explicitMods", "fracturedMods", "craftedMods", "desecratedMods", "mutatedMods")
             for t in _mod_texts(raw.get(k)) for ln in t.split("\n")]
    mods = parse_mods(lines, item.category)
    if not mods:
        return diffs
    if item.rarity == "unique":   # as linhas são as mesmas: o que muda é o valor de cada uma
        seen = set()
        for m in item.mods:
            mod_key = (m.trade_id or "").split(".", 1)[-1]
            if (not mod_key or mod_key in seen or not m.values or m.kind in ("rune", "enchant")
                    or m.stat_ref in DEFENCE_REFS or _less_is_better(m)):
                continue
            seen.add(mod_key)
            d = Diff(_clean_name(m.text), _raw_value(mods, mod_key), _raw_value(item.mods, mod_key))
            if m.span or d.theirs != d.mine:
                diffs.append(d)
        return diffs
    other = Item(raw="", lang="en", item_class="", rarity=item.rarity, name="", base="", base_ref=None,
                 category=item.category, mods=mods)
    weak = {m.trade_id.split(".", 1)[-1] for m in mods if m.trade_id and is_weak(m, item, cfg)}
    mine, theirs = _values(item, cfg, metric_key), _values(other, cfg, metric_key)
    for key in sorted(mine, key=lambda k: -mine[k][2]):
        diffs.append(Diff(mine[key][0], theirs[key][1] if key in theirs else _raw_value(mods, key), mine[key][1]))
    # mod bom que só o anúncio tem também conta a favor dele
    diffs += [Diff(name, v, _raw_value(item.mods, key)) for key, (name, v, _) in theirs.items() if key not in mine and key not in weak and v]
    return [d for d in diffs if d.theirs or d.mine]


def _ad_price(ex: float, rates: Rates):
    """Preço redondo para digitar no anúncio: (texto, valor em ex)."""
    chaos, divine = rates.rates.get("chaos") or 0, rates.rates.get("divine") or 0
    if not chaos or ex < 1.5 * chaos:
        n = max(1, round(ex))
        return f"{n} ex", n
    if divine and ex >= 0.95 * divine:
        n = round(ex / divine)
        if abs(ex - n * divine) <= 0.1 * ex:
            return f"{n} divine", n * divine
    n = round(ex / chaos)
    if abs(ex - n * chaos) > 0.12 * ex:   # arredondar para chaos mudaria demais o preço
        return f"{round(ex)} ex", round(ex)
    return f"{n} chaos", n * chaos


def _below(ex: float, rates: Rates):
    """Preço redondo uns 10% abaixo de um anúncio."""
    text, v = _ad_price(0.9 * ex, rates)
    if v >= ex:   # o arredondamento voltou para o mesmo preço
        v = max(1, int(0.9 * ex))
        text = f"{v} ex"
    if v < 0.7 * ex:   # em preço baixo, 1 ex a menos já é metade: melhor pedir o mesmo
        return _ad_price(ex, rates)
    return text, v


def _ad_start(res: Result, rates: Rates):
    """Primeiro preço a pedir e o motivo, quando os anúncios melhores ou piores que o seu mudam o preço comum."""
    real = [x for x in res.listings if not x.bait and x.versus]
    rivals = [x for x in real if x.versus in ("melhor", "igual") and x.price_ex <= res.price_ex]
    # um anúncio sozinho não basta para derrubar o preço: por mensagem pode ser isca, e recém-posto logo é
    # comprado. Compra direta parada há um dia mostra que nem por aquele preço está saindo.
    if rivals and (len(rivals) >= 2 or (rivals[0].instant and (rivals[0].age_h or 0) >= 24)):
        r = rivals[0]
        # muito mais barato que o próximo e posto há pouco: some logo, então o concorrente de verdade é o próximo
        if len(rivals) >= 2 and r.price_ex <= 0.5 * rivals[1].price_ex and (r.age_h or 0) < 24:
            r = rivals[1]
        if r.versus == "igual":
            return _ad_price(r.price_ex, rates), f"{r.name} é igual ao seu e está por {fmt_ex(r.price_ex)}."
        below = _below(r.price_ex, rates)
        return below, (f"{r.name} é melhor que o seu e está por {fmt_ex(r.price_ex)}. "
                       + ("Fique abaixo dele." if below[1] < 0.98 * r.price_ex else "Não peça mais que isso."))
    worse = 0
    while worse < len(real) and real[worse].versus == "pior":
        worse += 1
    if worse >= 3 and res.ceiling_ex and res.ceiling_ex > res.price_ex:
        return _ad_price(res.price_ex, rates), (f"Os {worse} mais baratos são piores que o seu, e os iguais ou melhores "
                                                f"começam em {fmt_ex(res.ceiling_ex)}. Fique no meio.")
    if worse >= 3:
        # até 1,5x o preço comum: anúncio parado não prova que alguém pague aquilo
        top = real[worse].price_ex if worse < len(real) else real[-1].price_ex
        start = min(top, 1.5 * res.price_ex)
        if start > 1.1 * res.price_ex:
            return _ad_price(start, rates), f"Os {worse} mais baratos são piores que o seu, então dá para pedir mais."
    note = ""
    if rivals:
        r = rivals[0]
        note = f"{r.name} é melhor ou igual ao seu e está por {fmt_ex(r.price_ex)}, " + (
            "mas foi posto há pouco e deve sair logo. Para vender antes dele, peça menos." if r.instant
            else "mas só por mensagem. Se o vendedor responder, o seu vale menos.")
    return _ad_price(res.price_ex, rates), note


def ad_steps(res: Result, rates: Rates):
    """Preços a pedir, do primeiro ao mais baixo, como [(texto, valor em ex)], e o motivo do primeiro."""
    if res.dispersed or len(res.band_prices) < 3 or not res.price_ex:
        return [], ""
    first, why = _ad_start(res, rates)
    quick = min(res.quick_ex or res.price_ex, first[1])
    steps = [first]
    for v in (math.sqrt(first[1] * quick), quick):
        text, ex = _ad_price(v, rates)
        if ex < 0.95 * steps[-1][1]:
            steps.append((text, ex))
    return steps, why


def _lower_later(steps: list) -> list:
    says = ["Se não vender em 1 dia, baixe para {}.", "Se ainda não vender, baixe para {}."]
    return [say.format(text) for say, (text, _) in zip(says, steps)]


def ad_plan(res: Result, rates: Rates) -> list:
    """Por quanto anunciar um item que ainda não está à venda."""
    if res.verdict != "VENDER" or (res.price_ex or 0) < 1:
        return []
    steps, why = ad_steps(res, rates)
    if not steps:
        return []
    return [f"Anuncie por {steps[0][0]}."] + ([why] if why else []) + _lower_later(steps[1:])


def review_price(item: Item, res: Result, rates: Rates) -> None:
    """Item que já tem preço: troca o veredito por BAIXAR, SUBIR ou MANTER."""
    asked = rates.to_ex(*item.asked)
    steps, why = ad_steps(res, rates)
    unit = "ex" if item.asked[1] == "exalted" else item.asked[1]
    mine = f"{item.asked[0]:g} {unit}"
    if not asked:
        return
    if res.verdict == "DESCARTAR":   # não vale o espaço na aba, nem baixando
        res.reason += f" O preço no item é {mine}."
        return
    if not steps:
        res.warnings.insert(0, f"O item já está com preço de {mine}, mas não há anúncios confiáveis para dizer se é bom.")
        return
    best, low = steps[0], steps[-1]
    if asked > 1.2 * best[1]:
        res.verdict = "BAIXAR"
        res.reason = f"O preço no item é {mine}. Baixe para {best[0]}."
        later = steps[1:]
    elif asked < 0.8 * low[1]:
        res.verdict = "SUBIR"
        res.reason = f"O preço no item é {mine}, abaixo do mercado. Dá para pedir {best[0]}."
        later = steps[1:]
    else:
        res.verdict = "MANTER"
        res.reason = f"O preço no item é {mine}, dentro do que os parecidos pedem."
        later = [s for s in steps if s[1] < 0.95 * asked]
    res.ads = ([why] if why else []) + _lower_later(later)
    if res.price_caveats and res.verdict == "BAIXAR":
        res.ads.append("Antes de baixar, leia o aviso no topo: o preço pode não ser confiável.")


def is_own_listing(item: Item, x: Listing) -> bool:
    """O anúncio é este mesmo item? Nome de raro é sorteado; em único, tudo precisa bater."""
    same = x.raw.get("name") == item.name and x.raw.get("ilvl") == item.item_level
    if item.rarity == "unique":
        same = same and bool(item.asked) and x.asked == f"{item.asked[0]:g} {item.asked[1]}" \
            and bool(x.diffs) and all(abs(d.theirs - d.mine) <= max(1, 0.01 * abs(d.mine)) for d in x.diffs)
    return item.rarity in ("rare", "unique") and same


def baits_to_drop(n: int, cfg: dict) -> int:
    if n < cfg.get("iscas_min_amostra", 5):
        return 0  # amostra pequena: o mais barato pode ser o preço real
    for rule in sorted(cfg.get("descartar_iscas", []), key=lambda r: r["min_resultados"], reverse=True):
        if n >= rule["min_resultados"]:
            return rule["descartar"]
    return 0


def isolated_baits(p: list[float], cfg: dict) -> int:
    """Quantos dos mais baratos estão isolados, muito abaixo do resto. `p` já vem em ordem.

    Só tira até 1/4 da amostra (no máximo 3), para um grupo barato de verdade não ser confundido com isca.
    """
    # em amostra pequena o mais barato pode ser o preço real: só sai se estiver muito longe
    small = len(p) <= cfg.get("dispersao_amostra_pequena", 6)
    factor = cfg.get("isca_isolada_fator", 10) if small else cfg.get("isca_fator_amostra_grande", 3)
    for k in range(min(3, len(p) // 4), 0, -1):
        if p[k] > factor * p[k - 1]:
            return k
    return 0


def message_baits(listings: list, cfg: dict) -> int:
    """Quantos dos mais baratos são venda por mensagem bem abaixo da compra direta: na prática ninguém consegue comprar."""
    direct = [x.price_ex for x in listings if x.instant]
    if len(direct) < cfg.get("isca_mensagem_min_diretos", 5):
        return 0
    floor = cfg.get("isca_mensagem_fracao", 0.5) * direct[0]
    return sum(x.price_ex < floor for x in listings)


def refine_price(res: Result, search_better, cfg: dict) -> None:
    """Acerta o preço pela qualidade dos anúncios, não só pela mediana.

    Teto: ninguém paga pelo seu mais do que custa um igual ou melhor. Usa o segundo mais barato deles, porque um
    sozinho pode ser isca. Se os baratos são quase todos piores, a mediana está baixa demais: procura os iguais ou
    melhores (`search_better`) e fica no meio, sem passar do dobro.
    """
    real = [x for x in res.listings if not x.bait]
    if res.dispersed or len(real) < 5 or not res.price_ex:
        return
    good = [x.price_ex for x in real if x.versus in ("melhor", "igual")]
    head = real[:10]
    worse = sum(x.versus == "pior" for x in head) >= len(head) / 2
    if len(good) >= 2:
        res.ceiling_ex = good[1]
    elif worse and search_better:
        better = search_better()
        skip = message_baits(better, cfg)
        better = [x.price_ex for x in better[skip:]]
        better = better[isolated_baits(better, cfg):]
        if len(better) < 3:
            res.price_caveats.append((f"Só {len(better)} à venda" if better else "Ninguém à venda")
                                     + (" são iguais ou melhores" if len(better) > 1 else " é igual ou melhor")
                                     + " que o seu: ele pode valer mais que o preço exibido.")
        if better:
            res.ceiling_ex = better[min(1, len(better) - 1)]
    if not res.ceiling_ex:
        return
    if res.ceiling_ex < res.price_ex:
        res.price_ex = round(res.ceiling_ex, 2)
        res.quick_ex = min(res.quick_ex, res.price_ex)
        res.notes.append("Preço limitado pelos anúncios iguais ou melhores que o seu.")
    elif worse and res.ceiling_ex > 1.1 * res.price_ex:
        low = res.price_ex
        res.price_ex = round(min(math.sqrt(low * res.ceiling_ex), 2 * low), 2)
        res.quick_ex = low
        res.notes.append(f"Os mais baratos ({fmt_ex(low)}) são piores que o seu, e os iguais ou melhores começam em "
                         f"{fmt_ex(res.ceiling_ex)}: o preço ficou entre os dois.")


def is_dispersed(prices: list[float], cfg: dict, sample_size: int | None = None) -> bool:
    """Amostra pequena (contada antes das iscas), ou maior preço muito longe da mediana ou do menor."""
    p = sorted(prices)
    if not p:
        return False
    if (sample_size if sample_size is not None else len(p)) < cfg.get("iscas_min_amostra", 5):
        return True
    if (sample_size or len(p)) >= 15 and len(p) >= 5:
        p = p[1:-1]   # com bastante anúncio, um preço fora da curva em cada ponta não torna o resto duvidoso
    med = statistics.median(p)
    return p[-1] > cfg.get("dispersao_max_mediana", 5) * med or p[-1] > cfg.get("dispersao_max_min", 10) * p[0]


def price_from(prices: list[float], cfg: dict):
    """Retorna (preço realista, preço rápido, quantos descartados, faixa dispersa?).

    - Preço isolado (muito abaixo do seguinte, ver `isolated_baits`) sai antes de tudo: é isca.
    - Amostra pequena (até `dispersao_amostra_pequena`) com max > `dispersao_max_min` × min:
      faixa dispersa já de cara, e nada é descartado (o piso pode ser o preço real).
    - Com menos de `iscas_min_amostra` preços nada é descartado.
    - Nos outros casos a dispersão é medida nos preços que entram na mediana (depois das iscas).
    """
    p = sorted(prices)
    if not p:
        return None, None, 0, False
    alone = isolated_baits(p, cfg)
    small = len(p) <= cfg.get("dispersao_amostra_pequena", 6)
    if small and p[-1] > cfg.get("dispersao_max_min", 10) * p[alone]:
        head = p[alone:][:10]
        return round(statistics.median(head), 2), round(head[0], 2), alone, True
    # numa amostra pequena a isca isolada já saiu: não descarta mais ninguém
    drop = alone if small and alone else max(alone, min(baits_to_drop(len(p), cfg), len(p) - 1))
    head = p[drop:][:10]
    # "rápido" = o mais barato que não é isca isolada: quem compra vê esse anúncio antes do seu
    return round(statistics.median(head), 2), round(p[alone], 2), drop, is_dispersed(head, cfg, len(p))


def confidence(n: int, cfg: dict) -> str:
    c = cfg.get("confianca", {"alta": 15, "media": 6})
    return "Alta" if n >= c["alta"] else "Média" if n >= c["media"] else "Baixa"


# --------------------------------------------------------------------------- análise

def _usable(item: Item, cfg: dict):
    """(serve?, motivo). Nível sempre; atributos só se o config tiver números."""
    lvl = cfg.get("nivel", 60)
    if item.req_level > lvl + cfg.get("folga_nivel", 2):
        return False, f"pede nível {item.req_level}, você é {lvl}"
    a = cfg.get("atributos")
    if isinstance(a, dict):
        for key, label, need in (("str", "For", item.req_str), ("dex", "Des", item.req_dex),
                                 ("int", "Int", item.req_int)):
            if need > a.get(key, 999):
                return False, f"pede {need} {label}, seu config diz {a.get(key)}"
        return True, ""
    _, primary = CLASS_PROFILE.get(cfg.get("classe_base") or cfg.get("classe"), (set(), ()))
    reqs = {"str": item.req_str, "dex": item.req_dex, "int": item.req_int}
    top = max(reqs, key=reqs.get)
    if primary and reqs[top] and top not in primary:
        names = {"str": "For", "dex": "Des", "int": "Int"}
        return True, f"atributos não conferidos; pede {reqs[top]} {names[top]}, que não é atributo da sua classe"
    return True, "atributos não conferidos"


def wanted_mods(cfg: dict) -> list:
    """Mods que o seu build quer: lista fixa do config ou, em "auto", a da ascendência/classe."""
    wanted = cfg.get("mods_desejados", "auto")
    if isinstance(wanted, list):
        return wanted
    by_class = cfg.get("mods_por_classe", {})
    for key in (cfg.get("classe"), cfg.get("classe_base"), "padrao"):
        if key in by_class:
            return by_class[key]
    return []


def _relevant(item: Item, cfg: dict):
    wanted = wanted_mods(cfg)
    hits, weak = [], []
    for m in item.mods:
        if any(w.lower() in m.text.lower() or (m.stat_ref and w.lower() in m.stat_ref.lower()) for w in wanted):
            (weak if is_weak(m, item, cfg, cfg.get("nivel", 60)) else hits).append(m.text)
    if item.spirit:
        hits.append(f"Espírito base {item.spirit}")
    return hits, weak


def analyze(item: Item, client: TradeClient, rates: Rates, cfg: dict, log=None, economy=None) -> Result:
    log = log or (lambda m: None)
    if not item.identified and item.rarity != "unique":
        return Result("?", "Item não identificado. Identifique e copie de novo (Ctrl+C).")
    if economy and (not item.category or item.rarity in ("currency", "gem")):
        from .economy import analyze_stackable
        economy.log = log
        return analyze_stackable(item, economy, cfg)
    if not item.category:
        return Result("?", f"Não reconheci o tipo base \"{item.base}\". Esse protótipo cobre armas, "
                           "armaduras, joias e acessórios.")
    rates.refresh()
    res = Result("?", "")
    res.usable, res.usable_reason = _usable(item, cfg)
    res.relevant, res.weak = _relevant(item, cfg)
    res.strong = strong_mods(item, cfg)
    rolls = [m.roll_pct for m in item.mods if m.roll_pct is not None and m.kind not in ("implicit", "rune", "enchant")]
    res.roll_pct = round(sum(rolls) / len(rolls)) if rolls else None

    base_q = _base_query(item, cfg)
    if item.req_level and item.rarity != "unique":
        span = level_span(item.req_level, cfg)
        res.notes.append(f"Nível de requisito {item.req_level} ± {span}.")
    if item.item_level and item.item_level >= cfg.get("ilvl_alto", 75):
        if item.rarity in ("normal", "magic"):
            res.notes.append(f"ilvl {item.item_level}: base boa para craft (comparada só com a mesma base e ilvl).")
        else:
            res.notes.append(f"ilvl {item.item_level} (alto).")

    key, label, val = _metric(item)
    search_key = key
    defences = _defence_filters(item, cfg) if key and key != "dps" else []
    search_val = defences[0][2] if defences else val  # o site compara na qualidade máxima
    if key == "dps":
        search_key, label, search_val, val = _dps_filter(item, cfg)
    res.metric, res.my_value = label, val

    # 1) percentil pela força bruta (DPS ou defesa)
    if key and item.rarity != "unique":
        log(f"Contando itens parecidos ({label})...")
        same_type = base_q
        for k, _, _ in defences[1:]:   # peça híbrida conta só contra híbridas do mesmo tipo
            same_type = _with_equipment(same_type, k, mn=1)
        better = client.search(_with_equipment(same_type, search_key, mn=search_val + 0.1))
        res.better_total = better.get("total", 0)
        # se só os melhores já passam do teto da API, o total também passa: não gasta outra consulta
        res.similar_total = API_CAP if res.better_total >= API_CAP else client.search(same_type).get("total", 0)
        res.capped = res.similar_total >= API_CAP
        if res.similar_total and not (res.capped and res.better_total >= API_CAP):
            # com o total no teto, o total real é maior: o valor vira um mínimo ("pelo menos X%")
            res.percentile = round(100 * (1 - res.better_total / res.similar_total))
        if res.capped:
            res.notes.append(f"Mais de {API_CAP:,} parecidos à venda (limite da API)".replace(",", ".")
                             + ("; percentil não calculado." if res.percentile is None
                                else "; o percentil mostrado é um mínimo."))

    if not item.corrupted and cfg.get("separar_corrompido", True):
        res.notes.append("Comparado só com itens não corrompidos.")

    # 2) critérios de comparação
    cands, res.ignored = build_criteria(item, cfg, key)
    forced, chosen, left = select_criteria(cands, cfg) if item.rarity != "unique" else ([], [], [])
    for c in left:
        res.ignored.append(f"{_label(c, cfg)} (fora dos {cfg.get('max_mods_busca', 4)} mais importantes)")

    band_q = _price_query(base_q, item)
    if key == "dps":
        # sem limite de cima: uma arma melhor e mais barata também derruba o preço da sua
        lo = cfg.get("faixa_dps", [0.9, 1.15])[0]
        band_q = _with_equipment(band_q, search_key, mn=search_val * lo)
        res.used.append(f"{label} ≥ {search_val * lo:.0f}")
        if chosen:
            res.warnings.append("Arma com mods de alto impacto: o preço só pelo DPS estaria subestimado, "
                                "então eles entraram na busca.")
    defence_label = None
    if key and key != "dps" and item.category in ARMOUR_SLOTS and cfg.get("armadura_usar_defesa", True):
        parts = []
        for k, name, v in defences:
            mn = v * cfg.get("faixa_defesa_min", 0.8)
            band_q = _with_equipment(band_q, k, mn=mn)
            parts.append(f"{name} ≥ {mn:.0f}")
        defence_label = " e ".join(parts) + " (filtro secundário)"

    # 3) busca de preço. Se vierem menos de 3 preços, afrouxa em passos:
    #    1º tira o critério de menor peso · 2º tira o filtro secundário de defesa (armaduras).
    #    MS das botas (forçado) e a faixa de DPS das armas nunca saem.
    steps = cfg.get("relaxar_passos", 2) if cfg.get("relaxar_busca", True) else 0
    main_w = cfg.get("peso_mod_principal", 7)
    step = 0
    while True:
        band_q["stats"] = _stats_groups(forced, chosen, cfg) if (forced or chosen) else [{"type": "and", "filters": []}]
        log("Buscando concorrentes..." if step == 0 else f"Poucos concorrentes, afrouxando a busca ({step}º passo)...")
        band = client.search(band_q)
        unknown = []
        listings = _fetch_listings(client, rates, band, unknown=unknown)
        prices = [x.price_ex for x in listings]
        if len(prices) >= 3 or step >= steps:
            break
        step += 1
        if step == 1 and chosen:
            dropped = chosen.pop()  # o de menor peso
            res.ignored.append(f"{_label(dropped, cfg)} (tirado no 1º relaxamento para achar concorrentes)")
            if dropped.weight >= main_w:
                res.price_caveats.append(f"Comparado sem {dropped.name or 'um mod principal'}: "
                                         "seu item pode valer mais que o preço exibido.")
        elif defence_label:
            for k, _, _ in defences:
                band_q["filters"]["equipment_filters"]["filters"].pop(k, None)
            res.ignored.append(f"{defence_label.replace(' (filtro secundário)', '')} "
                               f"(filtro de defesa removido no {step}º relaxamento para achar concorrentes)")
            defence_label = None
        else:
            break  # nada mais para afrouxar
    if item.rarity == "unique" and len(prices) >= 3:
        band, listings = _price_high_rolls(item, band_q, (band, listings), client, rates, cfg, res, log)
        prices = [x.price_ex for x in listings]
    # Concorrentes demais: a folga trouxe itens piores que o seu. Exige todos os mods, se ainda sobrar amostra.
    all_mods = False
    limit = cfg.get("apertar_acima_de", 300)
    if step == 0 and limit and len(chosen) >= 4 and band.get("total", 0) > limit:
        log("Muitos concorrentes, exigindo todos os mods...")
        tight_q = _copy(band_q)
        tight_q["stats"] = _stats_groups(forced, chosen, cfg, need_all=True)
        tight = client.search(tight_q)
        tight_listings = _fetch_listings(client, rates, tight)
        tight_prices = [x.price_ex for x in tight_listings]
        if len(tight_prices) >= cfg.get("confianca", {}).get("media", 6):
            band, listings, prices, all_mods = tight, tight_listings, tight_prices, True
            res.notes.append(f"Concorrente precisa ter os {len(chosen)} mods principais.")
        elif tight_prices:
            res.price_caveats.append(f"Só {len(tight_prices)} à venda têm todos os seus mods: "
                                     "seu item pode valer mais que o preço exibido.")
    same_implicit = []
    if item.rarity == "rare":
        query = tight_q if all_mods else band_q
        same_implicit, band, listings = _price_same_implicit(item, query, (band, listings), client, rates, cfg, res, log)
        prices = [x.price_ex for x in listings]
    if step:
        res.notes.append(f"A busca foi afrouxada {step} vez(es) porque quase não havia concorrentes.")
    if defence_label:
        res.used.insert(0 if key != "dps" else 1, defence_label)

    res.used.extend(_label(c, cfg) for c in forced + chosen)
    if len(chosen) >= 4 and not all_mods:
        res.notes.append(f"Concorrente precisa bater {len(chosen) - cfg.get('mods_folga', 1)} "
                         f"dos {len(chosen)} mods principais.")
    res.band_total = band.get("total", 0)
    res.url = client.site_url(band["id"]) if band.get("id") else None
    res.band_prices = prices
    base = defences
    if key == "dps":
        total = item.dps - item.pdps + item.pdps * max(1.0, 1.2 / (1 + item.quality / 100))
        base = [(search_key, label, search_val)] + ([("dps", "DPS total", total)] if search_key != "dps" else [])
    for x in listings:
        x.diffs = compare_listing(item, x.raw, cfg, key, base)
    others = [x for x in listings if not is_own_listing(item, x)]
    if len(others) < len(listings):
        res.notes.append("O seu próprio anúncio ficou fora da conta.")
        listings, prices = others, [x.price_ex for x in others]
        res.band_prices = prices
    skip = message_baits(listings, cfg)
    res.price_ex, res.quick_ex, res.discarded, res.dispersed = price_from(prices[skip:], cfg)
    res.discarded += skip
    for x in listings[:res.discarded]:
        x.bait = True
    res.listings = listings
    res.confidence = confidence(len(prices), cfg)
    if res.dispersed and prices:
        res.confidence = "Baixa"
        res.price_caveats.insert(0, "Faixa de preços muito dispersa: valor pouco confiável. "
                                    f"Use o menor ({fmt_ex(res.quick_ex)}) como referência.")
    if unknown:
        res.price_caveats.append(f"{len(unknown)} anúncio(s) em moeda sem câmbio conhecido ficaram fora da conta.")
    if rates.source != "poe.ninja" and any(not x.asked.endswith(" exalted") for x in listings):
        res.price_caveats.append("O poe.ninja não respondeu: a conversão para ex usa valores aproximados.")

    def search_better():
        q = _copy(band_q)
        top = chosen + [c for c in left if c.weight >= main_w]
        q["stats"] = _stats_groups(forced, top, cfg, need_all=True, factor=1.0) + same_implicit
        if key == "dps":
            q = _with_equipment(q, search_key, mn=search_val)
        else:
            for k, _, v in defences if defence_label else []:
                q = _with_equipment(q, k, mn=v)
        log("Buscando iguais ou melhores que o seu...")
        found = _fetch_listings(client, rates, client.search(q), 10)
        return [x for x in found if not is_own_listing(item, x)]
    refine_price(res, search_better if item.rarity != "unique" and (chosen or key) else None, cfg)
    if item.corrupted and any(m.kind == "enchant" for m in item.mods):
        res.price_caveats.append("O encantamento da corrupção não entrou na conta: se ele for bom, vale mais.")
    decide(item, res, cfg)
    drop_if_outclassed(item, res, cfg)
    if item.asked:
        review_price(item, res, rates)
    else:
        res.ads = ad_plan(res, rates)
    return res


def drop_if_outclassed(item: Item, res: Result, cfg: dict) -> None:
    """Barato, e com gente vendendo melhor pelo mesmo preço: ninguém vai escolher o seu."""
    if res.verdict != "VENDER" or res.price_ex is None or res.price_ex > 1.2 * cfg.get("vender_min_ex", 1.0) \
            or sum(x.hot for x in res.listings[:10]) >= 3 or item.rarity == "unique" or craft_warning(item, cfg):
        return
    cheapest = [x for x in res.listings if not x.bait][:10]
    better = sum(x.versus == "melhor" for x in cheapest)
    if len(cheapest) >= 5 and better >= len(cheapest) / 2:
        res.verdict = "DESCARTAR"
        res.reason = (f"Parecidos saem por {fmt_ex(res.price_ex)}, e {better} dos {len(cheapest)} mais baratos "
                      "são melhores que o seu.")
        res.warnings = [w for w in res.warnings if "demorar para vender" not in w]


def decide(item: Item, res: Result, cfg: dict) -> Result:
    _decide(item, res, cfg)
    if res.rare_implicit and res.verdict in ("DESCARTAR", "VENDER"):
        res.verdict = "CONFERIR"
        res.reason += " Mas os poucos com o mesmo implícito pedem bem mais."
    if res.rare_rolls and res.verdict == "DESCARTAR":
        res.verdict = "CONFERIR"
        res.reason += " Mas os valores dele são altos, e quase ninguém tem igual à venda."
    craft = craft_warning(item, cfg)
    if craft:
        res.warnings.append(craft)
        if res.verdict == "DESCARTAR":
            res.verdict = "CONFERIR"
            res.reason += " Mas ele tem mods fortes e espaço para craft."
    return res


def _decide(item: Item, res: Result, cfg: dict) -> Result:
    sell_at = cfg.get("vender_min_ex", 1.0)
    spare = cfg.get("vender_se_sobrar_espaco_ex", 0.3)
    n = len(res.band_prices)
    cats, primary = CLASS_PROFILE.get(cfg.get("classe_base") or cfg.get("classe"), (set(), ("int",)))
    reqs = {"str": item.req_str, "dex": item.req_dex, "int": item.req_int}
    top = max(reqs, key=reqs.get)
    # arma só serve se for do tipo que a classe usa: espada pede Força, mas não serve pra besta
    is_weapon = item.category.startswith("weapon.")
    fits_class = (item.category in cats or (not is_weapon and (not reqs[top] or top in primary))
                  or item.category.startswith("accessory.") or item.category == "jewel")
    useful = res.usable and fits_class and (len(res.relevant) >= 2 or (res.percentile or 0) >= 70)

    # avisos de checagem manual
    if n <= 5:
        res.warnings.append(f"Baixa liquidez: só {n} concorrente(s) com preço. Confira no site antes de vender.")
    near_perfect = ((res.percentile or 0) >= cfg.get("quase_perfeito_percentil", 95)
                    or (res.roll_pct or 0) >= cfg.get("quase_perfeito_rolagem", 85))
    if near_perfect:
        res.warnings.append("Peça quase perfeita: confira manualmente no trade antes de vender barato.")

    if n < 3:
        found = f" Achei só {n}: {' e '.join(fmt_ex(p) for p in sorted(res.band_prices))}." if n else ""
        if useful:
            res.verdict, res.reason = "PEGAR", "Poucos parecidos à venda, mas o item serve pra você e tem mods do seu build." + found
        elif item.rarity == "unique":
            res.verdict, res.reason = "PEGAR", "Único sem preço claro no mercado. Guarde e confira no site." + found
        elif near_perfect:
            res.verdict, res.reason = "PEGAR", "Quase ninguém vende algo assim e ele é forte. Vale testar um preço alto." + found
        elif n and max(res.band_prices) >= sell_at:
            res.verdict, res.reason = "CONFERIR", "Poucos parecidos à venda, e eles têm valor. Confira no trade." + found
        elif res.strong or (res.percentile or 0) >= 70:
            why = f"tem mod forte ({res.strong[0]})" if res.strong else f"supera {res.percentile}% em {res.metric}"
            res.verdict, res.reason = "CONFERIR", f"Quase ninguém vende algo parecido, mas ele {why}. Confira no trade." + found
        else:
            res.verdict, res.reason = "DESCARTAR", "Quase nenhum item parecido à venda, e nenhum mod forte." + found
        return res

    price = res.price_ex or 0
    if res.dispersed and res.quick_ex is not None:
        if res.quick_ex < sell_at <= (res.price_ex or 0):
            res.verdict = "CONFERIR"
            res.reason = (f"Os parecidos vão de {fmt_ex(res.quick_ex)} a {fmt_ex(max(res.band_prices))}: "
                          "não dá para confiar no preço. Confira no trade."
                          + (" Também serve pra você." if useful else ""))
            return res
        price = res.quick_ex  # faixa dispersa: decide pelo menor preço, o valor mais seguro
        res.notes.append("Com a faixa dispersa, o veredito usa o menor preço, não a mediana.")
    where = (f"O mais barato parecido sai por {fmt_ex(price)} (faixa dispersa)." if res.dispersed
             else f"Parecidos saem por volta de {fmt_ex(price)}.")
    if price >= sell_at:
        res.verdict = "VENDER"
        res.reason = where
        if useful:
            res.reason += " Também serve pra você: se for upgrade, use antes de vender."
    elif useful:
        res.verdict, res.reason = "PEGAR", "Vale pouco no mercado, mas serve pro seu build. Compare com o que você usa."
    elif price >= spare:
        res.verdict = "VENDER"
        res.reason = f"Vale pouco (~{fmt_ex(price)}). Só venda se sobrar espaço no baú."
    else:
        res.verdict = "DESCARTAR"
        res.reason = f"Parecidos estão a {fmt_ex(price)} ou menos. Não compensa o espaço."
    hot = sum(x.hot for x in res.listings[:10])
    if hot >= 3:
        res.warnings.append(f"Está vendendo bem: {hot} dos 10 mais baratos têm procura ou já saíram.")
    elif res.verdict == "VENDER" and res.band_total >= API_CAP:
        res.warnings.append(f"Mais de {API_CAP:,} iguais ou parecidos à venda: ".replace(",", ".")
                            + "pode demorar para vender, mesmo por esse preço.")
    if res.percentile is not None and res.percentile < 30 and res.verdict == "VENDER" and not res.capped:
        res.notes.append("Seu item é mais fraco que a maioria à venda; o preço real tende a ser o mais baixo da faixa.")
    return res


def fmt_ex(v):
    if v is None:
        return "?"
    if v >= 100:
        return f"{v:.0f} ex"
    if v >= 10:
        return f"{v:.1f} ex"
    if 0 < v < 0.01:
        return "< 0.01 ex"
    return f"{v:.2f} ex"
