"""Itens 7, 9, 10, 11, 12, 16 e 18 do plano: tudo que ajuda a vender."""
import json, os, sys, unittest
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from veredito import analysis as A
from veredito import parser as P, economy as EC
from veredito.parser import parse
from veredito.session import DONE, ERROR, RUN, WAIT, Session
from tests.samples import SWORD, WAND
from tests.test_analysis import SOL_CORE, WH, WH_RING, ScriptedClient, cfg, rates

ADV_RING = """Item Class: Rings
Rarity: Rare
Chimeric Spiral
Prismatic Ring
--------
Requires: Level 60
--------
Item Level: 81
--------
{ Implicit Modifier — Elemental, Resistance }
+8(7-10)% to all Elemental Resistances
--------
{ Fractured Prefix Modifier "Virile" (Tier: 2) — Life }
+106(100-119) to maximum Life
{ Suffix Modifier "of Haste" (Tier: 1) — Speed }
14(13-16)% increased Cast Speed
"""
ORB = """Item Class: Stackable Currency
Rarity: Currency
Orb of Alchemy
--------
Stack Size: 1,012/20
--------
Upgrades a Normal item to a Rare item with 4 modifiers
"""
GEM = """Item Class: Uncut Skill Gems
Rarity: Currency
Uncut Skill Gem
--------
Level: 14
--------
Creates a Skill Gem or Level an existing gem to level 14
"""


class RichClient(ScriptedClient):
    """Anúncios completos, no formato do trade."""
    def __init__(self, rows):
        super().__init__(lambda q: rows)
    def fetch(self, qid, ids): return self.last[:len(ids)]


def row(amount, currency="exalted", **item):
    fee = item.pop("fee", None)
    listing = {"indexed": item.pop("indexed", "2026-12-01T21:00:00Z"), "price": {"amount": amount, "currency": currency}}
    if fee is not None:
        listing["fee"] = fee
    return {"listing": listing, "item": item}


class Listings(unittest.TestCase):
    def test_listings_sorted_with_details_and_bait(self):
        rows = [row(0.5, name="Isca")] + [row(5, name="Behemoth Hold", fee=900, corrupted=True,
                pseudoMods=["+154 total maximum [Life|Life]", {"description": "+67% total [Resistances|Elemental Resistance]"}])]
        rows += [row(1, "chaos", name=f"R{i}", extended={"dps": 288.4, "pdps": 288.4, "edps": 0}) for i in range(8)]
        res = A.analyze(parse(WH_RING), RichClient(rows), rates(), cfg(**WH))
        self.assertEqual([x.bait for x in res.listings[:3]], [True, False, False])
        b = res.listings[1]
        self.assertEqual((b.name, b.asked, b.instant, b.corrupted), ("Behemoth Hold", "5 exalted", True, True))
        self.assertEqual(b.detail, "+154 total maximum Life · +67% total Elemental Resistance")
        self.assertEqual((res.listings[2].detail, res.listings[2].instant), ("DPS 288 · físico 288", False))
        self.assertEqual([x.price_ex for x in res.listings], sorted(res.band_prices))
    def test_age(self):
        now = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
        for t, says in (("2026-12-22T23:39:00Z", "há 21 min"), ("2026-12-22T09:00:00Z", "há 15 h"),
                        ("2026-12-18T20:00:00Z", "há 4 dias"), ("x", ""), (None, "")):
            self.assertEqual(A.fmt_age(A._age_hours(t, now)), says)


class Versus(unittest.TestCase):
    """Os anéis e bestas dos prints reais (dez/2026), contra os itens copiados."""
    RING = WH_RING.replace("+8 to Strength", "+21 to Strength\n+39% to Cold Resistance\n+23 to maximum Mana")
    def compare(self, text, **raw):
        res = A.analyze(parse(text), RichClient([row(5, name="X", **raw)] * 8), rates(), cfg(**WH))
        x = res.listings[0]; return x, {d.name: (d.theirs, d.mine, d.sign) for d in x.diffs}
    def test_ring(self):
        x, d = self.compare(self.RING, implicitMods=["+29% to [Resistances|Cold Resistance]"], explicitMods=[
            "Adds 14 to 22 [Cold|Cold] damage to [Attack|Attacks]", {"description": "+128 to maximum Life"},
            "+177 to maximum Mana", "+13 to all [Attributes|Attributes]", "+38% to [Resistances|Lightning Resistance]"])
        self.assertEqual(d["Vida"], (154, 148, 0)); self.assertEqual(d["Resist. elemental"], (67, 39, 1))
        self.assertEqual(d["Cold damage to Attacks"], (18, 18.5, 0)); self.assertEqual(d["maximum Mana"], (177, 23, 1))
        self.assertEqual(x.versus, "melhor")
    def test_missing_mod_counts_against_and_runes_do_not_count(self):
        x, d = self.compare(self.RING, explicitMods=["+121 to maximum Life"], runeMods=["+50% to Fire Resistance"])
        self.assertEqual(d["Resist. elemental"], (0, 39, -1)); self.assertEqual(x.versus, "pior")
    def test_fractured_is_the_same_mod_and_extra_mod_counts(self):
        x, d = self.compare(self.RING, fracturedMods=["+39% to Cold Resistance"], explicitMods=["+148 to maximum Life",
            "Adds 14 to 23 Cold damage to Attacks", "+23 to maximum Mana", "18% increased Rarity of Items found"])
        self.assertEqual(d["Rarity of Items found"], (18, 0, 1)); self.assertEqual((x.versus, x.ups, x.downs), ("melhor", 1, 0))
    def test_weak_mod_on_one_side_uses_the_real_value(self):
        _, d = self.compare(self.RING, explicitMods=["+28 to Strength"])
        self.assertEqual(d["Strength"], (28, 21, 1))   # 21 é fraco para a busca, mas não é zero
        _, d = self.compare(self.RING.replace("+21 to S", "+28 to S"), explicitMods=["+21 to Strength"])
        self.assertEqual(d["Strength"], (21, 28, -1))
    def test_weapon(self):
        x, d = self.compare(SOL_CORE, extended={"dps": 332.5, "pdps": 250.5, "edps": 82},
                            explicitMods=["+4 to Level of all [Projectile|Projectile] Skills", "110% increased Physical Damage"])
        self.assertEqual((d["DPS físico"][2], d["DPS total"][2], d["Level of all Projectile Skills"]), (-1, 1, (4, 3, 1)))
        self.assertEqual(x.versus, "misto"); self.assertEqual(len(d), 3)
    def test_nothing_to_compare(self):
        self.assertEqual(self.compare(self.RING)[0].versus, "")


class SmartPrice(unittest.TestCase):
    BETTER, WORSE = ["+140 to maximum Life", "+60% to Cold Resistance", "Adds 20 to 30 Cold damage to Attacks"], ["+60 to maximum Life"]
    EQUAL = ["+106 to maximum Life", "Adds 14 to 23 Cold damage to Attacks"]
    MIXED = ["+200 to maximum Life"]
    def run_item(self, rows, note="", **kw):
        text = WH_RING.replace("+8 to Strength", "+1 to Strength") + (f"--------\nNote: {note}\n" if note else "")
        rows = [row(p, name=n, fee=1 if inst else None, explicitMods=m, **x) for p, n, m, inst, x in rows]
        return A.analyze(parse(text), RichClient(rows), rates(), cfg(**{**WH, **kw}))
    def rows(self, *cheap, rest=11, mods=None, n=8):
        return [(p, f"C{i}", m, inst, {}) for i, (p, m, inst) in enumerate(cheap)] + \
               [(rest, f"R{i}", mods or self.MIXED, True, {}) for i in range(n)]
    def test_undercuts_a_better_cheaper_listing(self):
        res = self.run_item(self.rows((5, self.BETTER, True)))
        self.assertEqual(res.ads[0], "Anuncie por 4 ex."); self.assertIn("Fique abaixo", res.ads[1]); self.assertEqual(len(res.ads), 2)
        self.assertEqual(self.run_item(self.rows((5, self.EQUAL, True))).ads[0], "Anuncie por 5 ex.")
    def test_lone_fresh_listing_only_warns(self):
        rows = self.rows((5, self.BETTER, True)); rows[0][4]["indexed"] = datetime.now(timezone.utc).isoformat()
        res = self.run_item(rows)
        self.assertEqual(res.ads[0], "Anuncie por 11 ex."); self.assertIn("há pouco", res.ads[1])
    def test_lone_message_listing_only_warns(self):
        res = self.run_item(self.rows((6, self.BETTER, False)))
        self.assertEqual(res.ads[0], "Anuncie por 11 ex."); self.assertIn("só por mensagem", res.ads[1])
        two = self.run_item(self.rows((6, self.BETTER, False), (7, self.BETTER, False)))
        self.assertEqual((two.ads[0], two.price_ex), ("Anuncie por 5 ex.", 7))   # teto: o segundo melhor que o seu
    def test_message_far_below_buyout_is_bait(self):
        res = self.run_item(self.rows((2, self.BETTER, False), (3, self.BETTER, False)))
        self.assertEqual([x.bait for x in res.listings[:3]], [True, True, False]); self.assertEqual(res.price_ex, 11)
        self.assertEqual(self.run_item(self.rows((4, self.BETTER, True), (4, self.BETTER, True))).price_ex, 4)
    def ceiling(self, better):
        cheap = [row(10, name=f"C{i}", fee=1, explicitMods=self.WORSE) for i in range(10)]
        class C(RichClient):
            def search(s, q, sort=None):
                s.queries.append(q)
                exact = '"min": 148' in json.dumps(q["stats"]) or '"min": 108' in json.dumps(q["stats"])
                s.last = better if exact else cheap
                return {"id": "B", "total": len(s.last), "result": [str(i) for i in range(len(s.last))]}
        c = C(cheap); text = WH_RING.replace("+8 to Strength", "+1 to Strength")
        return A.analyze(parse(text), c, rates(), cfg(**WH)), c
    def test_looks_for_equal_or_better_when_all_are_worse(self):
        res, c = self.ceiling([row(p, name="B", fee=1, explicitMods=self.BETTER) for p in (20, 22.5, 30, 40)])
        self.assertEqual((res.ceiling_ex, res.price_ex, res.quick_ex), (22.5, 15, 10))
        self.assertIn("Fique no meio", res.ads[1])
        res, _ = self.ceiling([])
        self.assertEqual(res.price_ex, 10); self.assertTrue(any("Ninguém à venda" in w for w in res.price_caveats))
    def test_asks_more_when_the_cheap_ones_are_worse(self):
        res = self.run_item(self.rows(*[(10, self.WORSE, True)] * 7, rest=14, mods=self.BETTER))
        self.assertEqual((res.price_ex, res.ads[0]), (11.83, "Anuncie por 12 ex.")); self.assertIn("7 mais baratos são piores", res.ads[1])
        res = self.run_item(self.rows(*[(10, self.WORSE, True)] * 7, rest=40, mods=self.BETTER, n=3))
        self.assertEqual((res.price_ex, res.ads[0]), (20, "Anuncie por 20 ex."))   # no máximo o dobro
    def test_review(self):
        rows = self.rows((5, self.MIXED, True))
        for note, verdict, says in (("~b/o 20 exalted", "BAIXAR", "20 ex. Baixe para 11 ex"), ("~price 2 exalted", "SUBIR", "pedir 11 ex"),
                                    ("~b/o 10 exalted", "MANTER", "10 ex")):
            res = self.run_item(rows, note); self.assertEqual(res.verdict, verdict); self.assertIn(says, res.reason)
        self.assertEqual(res.ads, ["Se não vender em 1 dia, baixe para 7 ex.", "Se ainda não vender, baixe para 5 ex."])
        junk = self.run_item([(0.1, f"L{i}", self.MIXED, True, {}) for i in range(8)], "~b/o 5 exalted", nivel=1)
        self.assertEqual(junk.verdict, "DESCARTAR"); self.assertIn("5 ex", junk.reason)
        res = self.run_item(self.rows(n=2), "~b/o 20 exalted")
        self.assertNotIn(res.verdict, ("BAIXAR", "SUBIR", "MANTER")); self.assertIn("já está com preço", res.warnings[0])
    def test_own_listing_is_left_out(self):
        rows = self.rows(n=8) + [(3, "Chimeric Spiral", self.EQUAL, True, {"ilvl": 70})]
        res = self.run_item(rows, "~b/o 3 exalted")
        self.assertEqual((res.verdict, res.quick_ex, len(res.listings)), ("SUBIR", 11, 8))
        rows[-1][4]["ilvl"] = 71   # outro item com o mesmo nome
        self.assertEqual(len(self.run_item(rows).listings), 9)
    def test_note(self):
        for note, asked in (("~b/o 1/2 divine", (0.5, "divine")), ("~price 3 chaos", (3.0, "chaos")), ("oi", None), ("~b/o 0 chaos", None)):
            self.assertEqual(parse(WH_RING + f"--------\nNote: {note}\n").asked, asked)


BOF = """Item Class: Boots
Rarity: Unique
Birth of Fury
Stone Greaves
--------
Armour: 184 (augmented)
--------
Requires: Level 33, 45 Str
--------
Item Level: 81
--------
{ Unique Modifier }
20% increased Movement Speed — Unscalable Value
{ Unique Modifier }
+58(40-60) to maximum Life
{ Unique Modifier }
+29(20-30)% to Fire Resistance
{ Unique Modifier }
10(5-10)% increased Fire Damage taken
"""


class UniqueRolls(unittest.TestCase):
    """`high` = preços de quem tem cada quantidade de valores altos filtrados."""
    def run_item(self, common, high, text=BOF, **kw):
        def rule(q):
            n = sum(len(g["filters"]) for g in q["stats"])
            return [row(p, name="Birth of Fury", explicitMods=["+45 to maximum Life"]) for p in (high.get(n, []) if n else common)]
        class C(RichClient):
            def __init__(s): ScriptedClient.__init__(s, rule); s.asked = []
            def search(s, q, sort=None):
                s.asked.append([(f["id"], f["value"]["min"]) for g in q["stats"] for f in g["filters"]])
                s.last = rule(q)
                return {"id": f"B{len(s.asked)}", "total": len(s.last), "result": [str(i) for i in range(len(s.last))]}
        c = C(); return A.analyze(parse(text), c, rates(), cfg(**{**WH, **kw})), c
    def test_high_rolls_set_the_price(self):
        res, c = self.run_item([1] * 20, {2: [8, 9, 10, 10, 10]})
        self.assertEqual(res.price_ex, 10); self.assertTrue(any("O comum sai por 1.00 ex" in w for w in res.warnings))
        self.assertEqual([v for _, v in c.asked[-1]], [56, 28])   # aceita até 10% da faixa abaixo
        self.assertEqual({d.name: d.sign for d in res.listings[0].diffs}, {"Movement Speed": -1, "maximum Life": -1, "Fire Resistance": -1})
    def test_rolls_that_do_not_matter(self):
        res, _ = self.run_item([1] * 20, {2: [1.1] * 20})
        self.assertEqual(res.price_ex, 1); self.assertTrue(any("não mudam o preço" in n for n in res.notes))
    def test_scarce_rolls_are_never_discarded(self):
        res, c = self.run_item([0.1] * 20, {2: [50], 1: [0.1] * 20}, nivel=1)
        self.assertEqual((res.verdict, res.price_ex), ("CONFERIR", 0.1)); self.assertIn("Só 1 à venda", res.price_caveats[0])
        self.assertEqual([len(a) for a in c.asked], [0, 2, 1])
    def test_low_or_unknown_rolls_search_once(self):
        low = BOF.replace("+58(", "+42(").replace("+29(", "+21(")
        res, c = self.run_item([1] * 20, {}, low); self.assertEqual(len(c.asked), 1); self.assertTrue(any("comuns" in n for n in res.notes))
        import re
        res, c = self.run_item([1] * 20, {}, re.sub(r"\(\d+-\d+\)", "", BOF)); self.assertEqual(len(c.asked), 1)
        self.assertTrue(any("Ctrl+Alt+C" in n for n in res.notes))
    def test_positions(self):
        self.assertEqual([(m.values[0], p) for m, p in A.unique_rolls(parse(BOF))], [(58, 90), (29, 90)])
        self.assertEqual(A.unique_rolls(parse(ADV_RING)), [])


class Outclassed(unittest.TestCase):
    """Victory Song (print de 23/12): 0.87 ex, com 8 dos 10 mais baratos melhores."""
    SWORD = SOL_CORE.replace("Quality: +20% (augmented)\n", "").replace("76-294", "92-148").replace("1.50", "1.25") \
        .replace("+3 to Level of all Projectile Skills\n", "")
    def verdict(self, n_better, price=0.87):
        rows = [row(price, name=f"X{i}", extended={"dps": d, "pdps": d}, explicitMods=["+5 to Accuracy Rating"])
                for i, d in enumerate([197.5] * n_better + [168.8] * (10 - n_better))]
        return A.analyze(parse(self.SWORD), RichClient(rows), rates(), cfg(nivel=1))
    def test_cheap_and_outclassed_is_discarded(self):
        res = self.verdict(8); self.assertEqual(res.verdict, "DESCARTAR"); self.assertIn("8 dos 10", res.reason)
        self.assertEqual([self.verdict(2).verdict, self.verdict(8, price=5).verdict], ["VENDER", "VENDER"])


HEAVY_BELT = """Item Class: Belts
Rarity: Normal
Heavy Belt
--------
Requires: Level 50
--------
Item Level: 65
--------
{ Implicit Modifier }
Has 2(1-3) Charm Slots
{ Implicit Modifier }
30(20-30)% increased Stun Threshold
"""


class PriceQuery(unittest.TestCase):
    def test_level_window_only_limits_real_alternatives(self):
        low = A._price_query({"filters": {"req_filters": {"filters": {"lvl": {"min": 37, "max": 53}}}}}, parse(WH_RING.replace("Level 60", "Level 45")))
        self.assertIn("max", low["filters"].get("req_filters", {}).get("filters", {}).get("lvl", {"max": 1}))
        item = parse(WH_RING); item.req_level = 45
        q = A._price_query(A._base_query(item, cfg()), item); self.assertEqual(q["filters"]["req_filters"]["filters"]["lvl"], {"max": 53})
        item.req_level = 65
        self.assertNotIn("req_filters", A._price_query(A._base_query(item, cfg()), item)["filters"])
    def test_fractured_and_desecrated_search_as_common_mod(self):
        for tag in ("fractured", "desecrated", "crafted"):
            m = parse(WH_RING + f"--------\n+100 to maximum Life ({tag})\n").mods[-1]
            self.assertEqual((m.kind, m.trade_id), (tag, "explicit.stat_3299347043"))
    def test_exceptional_base(self):
        item = parse(HEAVY_BELT); item.category, item.sockets, item.quality = "armour.chest", 3, 25
        f = A._base_query(item, cfg())["filters"]
        self.assertEqual(f["equipment_filters"]["filters"]["rune_sockets"], {"min": 3})
        self.assertEqual(f["type_filters"]["filters"]["quality"], {"min": 25})
        item.sockets, item.quality = 2, 20
        f = A._base_query(item, cfg())["filters"]; self.assertNotIn("equipment_filters", f); self.assertNotIn("quality", f["type_filters"]["filters"])
        self.assertEqual(parse(HEAVY_BELT + "--------\nSockets: S S S\n").sockets, 3)
    def test_every_jewel_mod_counts(self):
        text = "Item Class: Jewels\nRarity: Rare\nX\nEmerald\n--------\nItem Level: 70\n--------\n12% increased Flask Effect Duration\n9% increased Projectile Speed\n"
        item = parse(text); self.assertEqual(item.category, "jewel")
        self.assertEqual(len(A.build_criteria(item, cfg(), None)[0]), sum(bool(m.trade_id) for m in item.mods))
        self.assertGreater(sum(bool(m.trade_id) for m in item.mods), 0)
    def test_unknown_currency_is_reported(self):
        rows = [row(1, "moeda-nova")] + [row(5, name=f"R{i}") for i in range(8)]
        res = A.analyze(parse(WH_RING), RichClient(rows), rates(), cfg(**WH))
        self.assertTrue(any("sem câmbio" in c for c in res.price_caveats))


class RightId(unittest.TestCase):
    """Registro de 23/12: o mesmo texto tem ids diferentes por tipo de item, e o app usava o errado."""
    def ids(self, line, category): return P.parse_mods([line], category)[0].trade_id.split("stat_")[1]
    def test_by_item_type(self):
        for line, category, want in (
                ("14% increased Rarity of Items found", "armour.helmet", "3917489142"),
                ("14% increased Rarity of Items found", "accessory.ring", "3917489142"),
                ("63% more Spell Damage", "weapon.staff", "2886964002"), ("63% more Spell Damage", "weapon.wand", "586295982"),
                ("63% more Spell Damage", "armour.focus", "3217704906"),
                ("10% increased Attack Speed", "armour.gloves", "681332047"), ("10% increased Attack Speed", "weapon.bow", "210067635"),
                ("20% increased Critical Hit Chance", "armour.helmet", "587431675"),
                ("+50 to Accuracy Rating", "armour.gloves", "803737631"),
                ("+50 to Evasion Rating", "armour.boots", "53045048"), ("+50 to Evasion Rating", "accessory.belt", "2144192055")):
            self.assertEqual(self.ids(line, category), want, (line, category))
    def test_same_mod_twice_is_added_up(self):
        item = parse(STAFF); cands = A.build_criteria(item, cfg(), None)[0]
        self.assertEqual([(c.value, c.name) for c in cands if "Spell" in c.name], [(96, "96% more Spell Damage")])
        self.assertEqual(item.mods[0].values, [63])
    def test_lowercase_flat_damage_can_be_low(self):
        self.assertTrue(A.is_low_flat(P.parse_mods(["Adds 1 to 13 Lightning damage to Attacks"], "armour.gloves")[0], cfg()))
    def test_better_overall(self):
        x = A.Listing(1, "1 exalted", diffs=[A.Diff("Armadura", 264, 287), A.Diff("Vida", 171, 90), A.Diff("Resist.", 60, 35)])
        self.assertEqual(x.versus, "melhor"); x.diffs[0].theirs = 150; self.assertEqual(x.versus, "misto")


class Record(unittest.TestCase):
    def test_keeps_only_the_last_ones(self):
        import os, tempfile
        from veredito import record
        p = os.path.join(tempfile.mkdtemp(), "registro", "c.jsonl"); item = parse(WH_RING)
        c = RichClient([row(5, name=f"R{i}", explicitMods=["+90 to maximum Life"]) for i in range(8)])
        res = A.analyze(item, c, rates(), cfg(**WH))
        for _ in range(record.LIMIT + 3): record.save(item, res, c.queries, p)
        with open(p, encoding="utf-8") as f: lines = f.readlines()
        self.assertEqual(len(lines), record.LIMIT); self.assertEqual(len(json.loads(lines[-1])["anuncios"]), 8)


STAFF = """Item Class: Staves
Rarity: Rare
Fate Goad
Pyrophyte Staff
--------
Requires: Level 52, 31 Int
--------
Item Level: 67
--------
{ Prefix Modifier "Occultist's" (Tier: 4) }
63(58-66)% more Spell Damage
{ Prefix Modifier "Archmage's" (Tier: 2) }
33(31-34)% more Spell Damage
+80(75-82) to maximum Mana
"""


class WhiteBase(unittest.TestCase):
    """Print de 23/12: cinto branco de 1 chaos recebeu 0.26 ex, porque a busca trazia mágicos e raros."""
    def run_item(self, text, **listing):
        rows = [row(1, "chaos", name="", typeLine="Heavy Belt") for _ in range(12)]
        for r in rows: r["listing"].update(listing)
        class C(RichClient):   # base branca não tem mods: a busca vai só com os filtros
            def search(s, q, sort=None):
                s.queries.append(q); s.last = rows
                return {"id": "B", "total": 10000, "result": [str(i) for i in range(len(rows))]}
        c = C(rows); r = rates(); r.rates["chaos"] = 11.2
        return A.analyze(parse(text), c, r, cfg(**WH)), c.queries[-1]
    def test_white_only_against_white_of_same_base(self):
        res, q = self.run_item(HEAVY_BELT)
        self.assertEqual(q["filters"]["type_filters"]["filters"], {"category": {"option": "accessory.belt"},
                         "rarity": {"option": "normal"}, "ilvl": {"min": 65}})
        self.assertEqual((q["type"], res.verdict, res.price_ex), ("Heavy Belt", "VENDER", 11.2))
        self.assertFalse(any("quase perfeita" in w for w in res.warnings)); self.assertIsNone(res.roll_pct)
    def test_high_magic_base_against_magic(self):
        q = A._base_query(parse(HEAVY_BELT.replace("Normal", "Magic").replace("Level: 65", "Level: 80")), cfg())
        self.assertEqual(q["filters"]["type_filters"]["filters"]["rarity"], {"option": "magic"})
        q = A._base_query(parse(HEAVY_BELT.replace("Normal", "Magic")), cfg()); self.assertNotIn("type", q)
    def test_demand(self):
        self.assertTrue(any("vendendo bem" in w for w in self.run_item(HEAVY_BELT, in_demand=True)[0].warnings))
        self.assertFalse(any("vendendo bem" in w for w in self.run_item(HEAVY_BELT)[0].warnings))


class Corrupted(unittest.TestCase):
    def option(self, text, **kw):
        c = ScriptedClient(lambda q: [1.0] * 10); A.analyze(parse(text), c, rates(), cfg(**{**WH, **kw}))
        got = {json.dumps(q["filters"].get("misc_filters")) for q in c.queries}
        self.assertEqual(len(got), 1); return json.loads(got.pop())
    def test_clean_and_corrupted_never_mixed(self):
        self.assertEqual(self.option(WH_RING)["filters"]["corrupted"]["option"], "false")
        self.assertEqual(self.option(WH_RING + "--------\nCorrupted\n")["filters"]["corrupted"]["option"], "true")
        self.assertNotIn("corrupted", self.option(WH_RING, separar_corrompido=False)["filters"])


class Weapons(unittest.TestCase):
    def test_elemental_weapon_uses_elemental_dps(self):
        ele = SWORD.replace("Physical Damage: 40-75 (augmented)", "Physical Damage: 5-10")
        c = ScriptedClient(lambda q: [1.0] * 10); res = A.analyze(parse(ele), c, rates(), cfg())
        self.assertEqual(list(c.queries[-1]["filters"]["equipment_filters"]["filters"]), ["edps"])
        self.assertEqual((res.metric, res.my_value), ("DPS elemental", 52.8))


class Ads(unittest.TestCase):
    def plan(self, price, quick, **kw):
        res = A.Result("VENDER", "", price_ex=price, quick_ex=quick, band_prices=[1] * 10)
        for k, v in kw.items(): setattr(res, k, v)
        r = rates(); r.rates.update(chaos=11.2, divine=300)
        return [s.split(" por ")[-1].split(" para ")[-1].rstrip(".") for s in A.ad_plan(res, r)]
    def test_steps_down_to_cheapest(self):
        self.assertEqual(self.plan(11.2, 5), ["11 ex", "7 ex", "5 ex"])
        self.assertEqual(self.plan(1.13, 1), ["1 ex"])
        self.assertEqual(self.plan(22.3, 22.3), ["2 chaos"])
        self.assertEqual(self.plan(600, 400), ["2 divine", "44 chaos", "36 chaos"])
    def test_no_plan_without_a_reliable_price(self):
        self.assertEqual(self.plan(11, 5, dispersed=True), [])
        self.assertEqual(self.plan(11, 5, verdict="PEGAR"), [])
        self.assertEqual(self.plan(11, 5, band_prices=[5, 11]), [])


class Craft(unittest.TestCase):
    def test_counts_affixes_only_with_advanced_text(self):
        item = parse(ADV_RING)
        self.assertEqual((item.prefixes, item.suffixes), (1, 1)); self.assertEqual(A.craft_space(item), (2, 2))
        self.assertIsNone(A.craft_space(parse(WH_RING)))
        self.assertIsNone(A.craft_space(parse(ADV_RING + "--------\nCorrupted\n")))
        self.assertIsNone(A.craft_space(parse(ADV_RING + "--------\nMirrored\n")))
        self.assertEqual(A.craft_space(parse(ADV_RING + "Desecrated Prefix\n")), (1, 2))
    def test_strong_item_with_space_is_not_discarded(self):
        run = lambda text: A.analyze(parse(text), ScriptedClient(lambda q: [0.1] * 20), rates(), cfg(nivel=30))
        res = run(ADV_RING)
        self.assertEqual(res.verdict, "CONFERIR")
        self.assertTrue(any("2 prefixos e 2 sufixos" in w and "fraturado" in w for w in res.warnings), res.warnings)
        self.assertEqual(run(ADV_RING.replace("(Tier: 1)", "(Tier: 6)")).verdict, "DESCARTAR")


class FakeRates:
    league_id = "Liga"
    def refresh(self): pass


def overview(**names):
    return {"core": {"rates": {"exalted": 300.0}, "primary": "divine"},
            "items": [{"id": k, "name": v[0]} for k, v in names.items()],
            "lines": [{"id": k, "primaryValue": v[1], "volumePrimaryValue": v[2], "sparkline": {"totalChange": -35.2}}
                      for k, v in names.items()]}


class Stackables(unittest.TestCase):
    def setUp(self):
        self.old, self.calls, self.down = A._get_json, [], False
        def get(url):
            self.calls.append(url)
            if self.down: raise OSError
            if url.endswith("type=Currency"): return overview(alch=("Orb of Alchemy", 0.004, 400))
            if url.endswith("type=UncutGems"): return overview(g=("Uncut Skill Gem (Level 14)", 0.001, 0.5))
            return overview()
        A._get_json = get
    def tearDown(self): A._get_json = self.old
    def run_item(self, text, eco=None):
        c = ScriptedClient(lambda q: [])
        res = A.analyze(parse(text), c, rates(), cfg(), economy=eco or EC.Economy(FakeRates()))
        self.assertEqual(c.queries, [])   # não gasta o limite do trade
        return res
    def test_stack_value(self):
        res = self.run_item(ORB)
        self.assertEqual((res.verdict, res.stack, res.confidence), ("VENDER", 1012, "Alta"))
        self.assertAlmostEqual(res.unit_ex, 1.2); self.assertAlmostEqual(res.price_ex, 1214.4)
    def test_uncut_gem_level_and_low_volume(self):
        res = self.run_item(GEM)
        self.assertEqual((res.verdict, res.confidence), ("PEGAR", "Baixa")); self.assertIn("com 4 você chega", res.reason)
        self.assertEqual(self.run_item(GEM.replace("Gem\n--------\nLevel: 14", "Gem (Level 14)\n--------\nLevel: 14")).unit_ex, res.unit_ex)
    def test_money_is_kept(self):
        A._get_json = lambda url: overview(c=("Chaos Orb", 0.04, 400))
        self.assertEqual(self.run_item(ORB.replace("Orb of Alchemy", "Chaos Orb")).verdict, "PEGAR")
    def test_unknown_offline_and_cache(self):
        eco = EC.Economy(FakeRates())
        self.assertIn("não está no poe.ninja", self.run_item(ORB.replace("Orb of Alchemy", "Xyz"), eco).reason)
        n = len(self.calls); self.run_item(ORB, eco); self.assertEqual(len(self.calls), n)
        self.down = True
        self.assertIn("Tente de novo", self.run_item(ORB).reason)


class Queue(unittest.TestCase):
    def test_queue_order_navigation_and_repeats(self):
        s = Session(limit=3); a, b, c = (s.add(parse(t)) for t in (SWORD, WAND, WH_RING))
        self.assertIs(s.current, c); self.assertIs(s.next_waiting(), a); self.assertIsNone(s.next_waiting())
        self.assertIs(s.add(parse(SWORD)), a); self.assertEqual((len(s.entries), s.waiting()), (3, 2))
        a.state = DONE; self.assertIs(s.next_waiting(), b)
        self.assertFalse(s.move(-1)); self.assertTrue(s.move(1)); self.assertIs(s.current, b)
        again = s.add(parse(SWORD)); self.assertIsNot(again, a); self.assertNotIn(a, s.entries)
        b.state = ERROR; s.add(parse(SOL_CORE))
        self.assertNotIn(b, s.entries); self.assertEqual([e.state for e in s.entries], [WAIT] * 3)


if __name__ == "__main__":
    unittest.main()
