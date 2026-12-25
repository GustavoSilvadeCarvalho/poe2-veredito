import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from veredito.parser import parse
from veredito import analysis as A
from veredito.config import DEFAULT_CONFIG, _DESCARTE_ANTIGO, resolve
from tests.samples import SWORD, WAND, RING, BOOTS, BOOTS_NO_MS, CHEST, DRAGON_HOLD, BLOOD_HORN, FATE_HOOF
import json

def cfg(**kw):
    c = json.loads(json.dumps(DEFAULT_CONFIG)); c.update(kw); return resolve(c)

class FakeClient:
    """Simula o trade: 200 itens com DPS/defesa de 100 a 230; preços fixos."""
    def __init__(self, prices, empty_first_band=False):
        self.queries = []; self.prices = prices; self.empty_first_band = empty_first_band; self.bands = 0
    def search(self, q, sort=None):
        self.queries.append(q)
        f = q["filters"].get("equipment_filters", {}).get("filters", {})
        rng = next(iter(f.values()), {}) if f else {}
        lo, hi = rng.get("min", 0), rng.get("max", 1e9)
        pool = [100 + i * 0.65 for i in range(200)]
        hits = [d for d in pool if lo <= d <= hi]
        has_stats = any(g["filters"] for g in q["stats"])
        if has_stats or "min" not in q["filters"].get("req_filters", {}).get("filters", {}).get("lvl", {}):
            self.bands += 1
            if self.empty_first_band and self.bands == 1:
                return {"id": "Q", "total": 0, "result": []}
        return {"id": "Q", "total": len(hits), "result": [str(i) for i in range(min(len(hits), 20))]}
    def fetch(self, qid, ids):
        return [{"listing": {"price": {"amount": p, "currency": "exalted"}}, "item": {}}
                for p in self.prices[:len(ids)]]
    def site_url(self, qid): return "https://example/" + qid

def rates():
    r = A.Rates("Standard"); r.loaded_at = 1e18; return r

class Pricing(unittest.TestCase):
    def test_only_isolated_prices_are_dropped(self):
        besta = [5, 9, 9, 11, 11, 11] + [22] * 5 + [30, 33, 40, 50, 50, 50, 50, 50, 50]
        self.assertEqual(A.price_from(besta, cfg()), (11, 5, 0, False))
        self.assertEqual(A.price_from([0.5, 1] + besta[3:], cfg())[2], 2)   # 1 -> 11: isca
    def test_old_fixed_rule_can_be_turned_back_on(self):
        c = cfg(descartar_iscas=_DESCARTE_ANTIGO)
        self.assertEqual(A.baits_to_drop(20, c), 3)
        self.assertEqual(A.baits_to_drop(10, c), 2)
        self.assertEqual(A.baits_to_drop(5, c), 1)
        self.assertEqual(A.baits_to_drop(4, c), 0)
        self.assertEqual(A.baits_to_drop(3, c), 0)
        price, quick, drop, disp = A.price_from([0.01, 0.02, 0.03] + [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], c)
        self.assertEqual(drop, 3); self.assertEqual(quick, 1); self.assertEqual(price, 5.5)
        self.assertFalse(disp)
    def test_small_sample_dispersion_before_baits(self):
        # Vortex Grip: 5 preços de 5 a 83 ex -> não descarta o 5, faixa dispersa
        price, quick, drop, disp = A.price_from([5.0, 40.0, 58.1, 60.0, 83.0], cfg())
        self.assertEqual(drop, 0); self.assertTrue(disp); self.assertEqual(quick, 5.0)
        # 6 preços sem dispersão extrema: nada é isca
        price, quick, drop, disp = A.price_from([5, 6, 7, 8, 9, 10], cfg())
        self.assertEqual(drop, 0)
    def test_vortex_grip_verdict_uses_floor(self):
        res = A.analyze(parse(RING), ScriptedClient(lambda q: [5.0, 40.0, 58.1, 60.0, 83.0]), rates(), cfg())
        self.assertEqual(res.confidence, "Baixa"); self.assertEqual(res.discarded, 0)
        self.assertIn("5.00 ex", res.reason)
        self.assertTrue(any("dispersa" in c for c in res.price_caveats))
    def test_dispersed_large_sample(self):
        price, quick, drop, disp = A.price_from([1, 2, 2, 2, 2, 2, 2, 3, 3, 90], cfg())
        self.assertTrue(disp)  # 90 > 5x a mediana
    def test_level_span(self):
        c = cfg()
        self.assertEqual(A.level_span(40, c), 8); self.assertEqual(A.level_span(65, c), 4)
    def test_preset(self):
        self.assertEqual(cfg(preset="limpeza")["vender_min_ex"], 5.0)
        self.assertEqual(cfg(preset="personalizado", vender_min_ex=3)["vender_min_ex"], 3)
    def test_old_keys(self):
        c = json.loads(json.dumps(DEFAULT_CONFIG)); c.update(vender_acima_ex=7, preset="personalizado")
        c["_user_keys"] = ["vender_acima_ex", "preset"]
        self.assertEqual(resolve(c)["vender_min_ex"], 7)
    def test_confidence(self):
        c = cfg()
        self.assertEqual(A.confidence(20, c), "Alta"); self.assertEqual(A.confidence(8, c), "Média")
        self.assertEqual(A.confidence(3, c), "Baixa")

class Criteria(unittest.TestCase):
    def ids(self, crit): return {c.trade_id: c for c in crit}
    def test_boots_ms_and_pseudo(self):
        it = parse(BOOTS)
        cands, ignored = A.build_criteria(it, cfg(), "es")
        d = self.ids(cands)
        self.assertEqual(d[A.PSEUDO_MS].value, 25); self.assertTrue(d[A.PSEUDO_MS].forced)
        self.assertEqual(d[A.PSEUDO_LIFE].value, 68)
        self.assertEqual(d[A.PSEUDO_ELE_RES].value, 30 + 22 * 2)
        self.assertEqual(d[A.PSEUDO_CHAOS_RES].value, 11)
        self.assertTrue(any("defesa" in i for i in ignored))     # +80 ES local
        self.assertTrue(any("Light Radius" in i for i in ignored))
    def test_boots_without_ms(self):
        cands, _ = A.build_criteria(parse(BOOTS_NO_MS), cfg(), "es")
        ms = [c for c in cands if c.trade_id == A.PSEUDO_MS][0]
        self.assertTrue(ms.negate_group)
        forced, chosen, _ = A.select_criteria(cands, cfg())
        groups = A._stats_groups(forced, chosen, cfg())
        self.assertTrue(any(g["type"] == "not" for g in groups))
    def test_chest_spirit_top(self):
        cands, ignored = A.build_criteria(parse(CHEST), cfg(), "es")
        self.assertEqual(cands[0].trade_id, A.SPIRIT_ID)
        self.assertTrue(any("Dexterity" in i for i in ignored))   # atributo baixo
    def test_ring_top_mods(self):
        cands, ignored = A.build_criteria(parse(RING), cfg(), None)
        self.assertEqual(self.ids(cands)[A.PSEUDO_ELE_RES].value, 8 * 3 + 15)
        self.assertTrue(any("Mana Regeneration" in i for i in ignored))
    def test_sword_impact(self):
        cands, ignored = A.build_criteria(parse(SWORD), cfg(), "dps")
        self.assertTrue(any("Attack Speed" in c.label for c in cands))
        self.assertTrue(any("Fire Resistance" in i for i in ignored))

class Analyze(unittest.TestCase):
    def test_sword_sell(self):
        c = FakeClient([0.5, 2, 2.5, 3, 3, 4, 5, 6, 8, 9, 10, 12])
        res = A.analyze(parse(SWORD), c, rates(), cfg())
        self.assertEqual(res.metric, "DPS"); self.assertTrue(45 <= res.percentile <= 55)  # 0% de qualidade: conta a 20%, como o site
        self.assertEqual(res.verdict, "VENDER"); self.assertEqual(res.discarded, 1)
        self.assertTrue(res.warnings)  # mods de impacto
        self.assertEqual(res.confidence, "Média")
    def test_sword_cheap_discard(self):
        res = A.analyze(parse(SWORD), FakeClient([0.05, 0.1, 0.1, 0.1, 0.2, 0.2]), rates(), cfg())
        self.assertEqual(res.verdict, "DESCARTAR")
    def test_boots_relax(self):
        c = FakeClient([1] * 20, empty_first_band=True)
        res = A.analyze(parse(BOOTS), c, rates(), cfg(nivel=70, atributos={"str": 0, "dex": 0, "int": 200}))
        self.assertTrue(any("tirado" in i for i in res.ignored), res.ignored)
        band = c.queries[-1]
        flat = json.dumps(band["stats"])
        self.assertIn(A.PSEUDO_MS, flat)   # MS nunca é tirado
        self.assertEqual(res.confidence, "Alta")
    def test_low_liquidity_warning(self):
        res = A.analyze(parse(RING), FakeClient([0.1, 0.1, 0.2, 0.2]), rates(), cfg())
        self.assertTrue(any("Baixa liquidez" in w for w in res.warnings))
        self.assertEqual(res.verdict, "DESCARTAR", res.reason)  # +15% de gelo é fraco: só 1 mod bom
    def test_wand_unusable(self):
        res = A.analyze(parse(WAND), FakeClient([0.1, 0.1, 0.2, 0.2, 0.2]), rates(), cfg())
        self.assertFalse(res.usable); self.assertEqual(res.verdict, "DESCARTAR")

class ScriptedClient:
    """Trade falso que decide o resultado olhando a busca. `rule(query)` -> lista de preços."""
    def __init__(self, rule, total=200):
        self.rule = rule; self.queries = []; self.total = total; self.last = []
    def search(self, q, sort=None):
        self.queries.append(q)
        if not any(g["filters"] for g in q["stats"]) and "min" in q["filters"].get("req_filters", {}).get("filters", {}).get("lvl", {}):
            return {"id": "C", "total": self.total, "result": []}   # buscas de contagem do percentil
        self.last = self.rule(q)
        return {"id": "B", "total": len(self.last), "result": [str(i) for i in range(len(self.last))]}
    def fetch(self, qid, ids):
        return [{"listing": {"price": {"amount": p, "currency": "exalted"}}, "item": {}} for p in self.last[:len(ids)]]
    def site_url(self, qid): return "https://example/" + qid

def has(q, trade_id): return trade_id in json.dumps(q["stats"])
def has_def(q): return bool(q["filters"].get("equipment_filters", {}).get("filters"))

class Config(unittest.TestCase):
    def test_default_league(self):
        self.assertEqual(DEFAULT_CONFIG["liga"], "Conquerors of Wraeclast")
    def test_old_standard_config_migrates(self):
        import tempfile, os
        from veredito.config import load_config
        d = tempfile.mkdtemp(); p = os.path.join(d, "config.json")
        with open(p, "w") as f:
            json.dump({"liga": "Standard", "nivel": 60}, f)
        self.assertEqual(load_config(p)["liga"], "Conquerors of Wraeclast")
        with open(p) as f:
            self.assertEqual(json.load(f)["config_versao"], 5)
        # depois da migração, Standard escolhido de propósito fica
        from veredito.config import set_value
        set_value("liga", "Standard", p)
        self.assertEqual(load_config(p)["liga"], "Standard")

class ClientLog(unittest.TestCase):
    def test_last_level_up(self):
        import tempfile, os
        from veredito import clientlog
        d = tempfile.mkdtemp(); p = os.path.join(d, "Client.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("2026/12/20 10:00:00 1 abc [INFO Client 99] : Outro (Ranger) is now level 12\n")
            f.write("2026/12/20 10:05:00 2 abc [INFO Client 99] : Arqueiro (Witchhunter) is now level 59\n")
            f.write("2026/12/20 10:06:00 3 abc [INFO Client 99] Generating level 60 area \"X\" with seed 1\n")
            f.write("2026/12/20 11:00:00 4 abc [INFO Client 99] : Arqueiro (Witchhunter) is now level 60\n")
            f.write("2026/12/20 11:30:00 5 abc [INFO Client 99] : Alt (Infernalist) chegou ao nível 33\n")
        ch = clientlog.last_character(p)
        self.assertEqual((ch.name, ch.level, ch.base_class), ("Alt", 33, "Witch"))
        ch = clientlog.last_character(p, "Arqueiro")
        self.assertEqual((ch.cls, ch.base_class, ch.level), ("Witchhunter", "Mercenary", 60))

class Usable(unittest.TestCase):
    def test_auto_attributes_only_level(self):
        it = parse(FATE_HOOF)  # nível 50, 80 For
        ok, why = A._usable(it, cfg(nivel=60, classe="Witchhunter", classe_base="Mercenary"))
        self.assertTrue(ok); self.assertEqual(why, "atributos não conferidos")
        ok, why = A._usable(it, cfg(nivel=45))
        self.assertFalse(ok); self.assertIn("nível 50", why)
    def test_explicit_attributes(self):
        ok, why = A._usable(parse(FATE_HOOF), cfg(atributos={"str": 40, "dex": 40, "int": 160}))
        self.assertFalse(ok); self.assertIn("80 For", why)
    def test_migration_turns_old_default_attributes_auto(self):
        import tempfile, os
        from veredito.config import load_config
        d = tempfile.mkdtemp(); p = os.path.join(d, "config.json")
        with open(p, "w") as f:
            json.dump({"config_versao": 2, "liga": "Standard", "atributos": {"str": 40, "dex": 40, "int": 160}}, f)
        c = load_config(p)
        self.assertEqual(c["atributos"], "auto"); self.assertEqual(c["liga"], "Standard")

class Cap(unittest.TestCase):
    def test_both_capped_no_percentile(self):
        c = ScriptedClient(lambda q: [1, 2, 3, 4, 5, 6, 7], total=10000)
        c.search_orig = c.search
        res = A.analyze(parse(BOOTS), c, rates(), cfg())
        self.assertTrue(res.capped); self.assertIsNone(res.percentile)
        self.assertFalse(any("mais fraco" in n for n in res.notes))
        self.assertTrue(any("limite da API" in n for n in res.notes))

class RealItems(unittest.TestCase):
    """Os quatro itens dos testes no jogo (dez/2026)."""
    def test_dragon_hold_no_bait_and_dispersed(self):
        res = A.analyze(parse(DRAGON_HOLD), ScriptedClient(lambda q: [1.0, 10.0, 118.0]), rates(), cfg())
        self.assertEqual(res.discarded, 0)
        self.assertEqual(res.price_ex, 10.0); self.assertEqual(res.quick_ex, 1.0)
        self.assertEqual(res.confidence, "Baixa")
        self.assertTrue(any("dispersa" in c for c in res.price_caveats), res.price_caveats)
    def test_dragon_hold_low_flat_ignored(self):
        it = parse(DRAGON_HOLD)
        cands, ignored = A.build_criteria(it, cfg(), None)
        self.assertFalse(any("Physical Damage" in c.label for c in cands))
        self.assertTrue(any("dano flat baixo" in i for i in ignored), ignored)
    def test_high_flat_kept(self):
        it = parse(DRAGON_HOLD.replace("Adds 2 to 3 Physical", "Adds 5 to 9 Physical"))
        cands, _ = A.build_criteria(it, cfg(), None)
        self.assertTrue(any("Physical Damage" in c.label for c in cands))
    def test_blood_horn_second_relax_drops_defence(self):
        # sem filtro de defesa aparecem concorrentes; com ele, nenhum
        rule = lambda q: [] if has_def(q) else [2, 3, 3, 4, 5, 6, 7]
        c = ScriptedClient(rule)
        res = A.analyze(parse(BLOOD_HORN), c, rates(), cfg(nivel=60, atributos={"str": 80, "dex": 0, "int": 160}))
        last = c.queries[-1]
        self.assertFalse(has_def(last))
        self.assertTrue(has(last, A.PSEUDO_LIFE))            # vida mantida
        self.assertIn("Minion Skills → ≥ 1", " ".join(res.used))  # +1 minion mantido, mínimo 1 (não 0,8)
        self.assertTrue(any("filtro de defesa removido no 2º relaxamento" in i for i in res.ignored), res.ignored)
        self.assertNotEqual(res.verdict, "DESCARTAR")
        self.assertFalse(any("Armadura ≥" in u for u in res.used))
    def test_fate_hoof_life_removed_caveat(self):
        rule = lambda q: [] if has(q, A.PSEUDO_LIFE) else [5, 5, 6, 7, 8, 9]
        c = ScriptedClient(rule)
        res = A.analyze(parse(FATE_HOOF), c, rates(), cfg(atributos={"str": 100, "dex": 0, "int": 100}))
        self.assertTrue(has(c.queries[-1], A.PSEUDO_MS))     # MS nunca sai
        self.assertTrue(any("Comparado sem Vida total" in x for x in res.price_caveats), res.price_caveats)
        self.assertFalse(res.dispersed)  # 6 preços: amostra normal
    def test_weapon_dps_band_never_dropped(self):
        rule = lambda q: []
        c = ScriptedClient(rule)
        A.analyze(parse(SWORD), c, rates(), cfg())
        self.assertIn('"dps"', json.dumps(c.queries[-1]["filters"]))


WH = dict(nivel=66, classe="Witchhunter", classe_base="Mercenary")
XBOW = """Item Class: Crossbows
Rarity: Rare
Storm Core
Desolate Crossbow
--------
Physical Damage: 60-200 (augmented)
Critical Hit Chance: 5.00%
Attacks per Second: 1.65 (augmented)
--------
Requires: Level 66, 80 Str, 80 Dex
--------
Item Level: 75
--------
90% increased Physical Damage
12% increased Attack Speed
"""
WH_RING = """Item Class: Rings
Rarity: Rare
Chimeric Spiral
Prismatic Ring
--------
Requires: Level 60
--------
Item Level: 70
--------
Adds 14 to 23 Cold damage to Attacks
+106 to maximum Life
+8 to Strength
"""


class BuildProfile(unittest.TestCase):
    CHEAP = [0.1, 0.1, 0.2, 0.2, 0.2]
    def verdict(self, text, **kw):
        return A.analyze(parse(text), ScriptedClient(lambda q: self.CHEAP), rates(), cfg(**{**WH, **kw}))
    def test_ring_for_witchhunter(self):
        res = self.verdict(WH_RING)
        self.assertEqual(len(res.relevant), 2, res.relevant)  # gelo e vida; +8 Força não conta
        self.assertEqual(res.verdict, "PEGAR")
        self.assertNotEqual(self.verdict(WH_RING, classe="Witch", classe_base="Witch").verdict, "PEGAR")
    def test_weapon_must_match_class(self):
        self.assertEqual(self.verdict(XBOW).verdict, "PEGAR")
        self.assertEqual(self.verdict(XBOW.replace("Crossbows", "One Hand Swords")
                                      .replace("Desolate Crossbow", "Shortsword")).verdict, "DESCARTAR")
    def test_witch_items_do_not_count(self):
        self.assertNotEqual(self.verdict(WAND, nivel=95).verdict, "PEGAR")
        mods = " ".join(self.verdict(CHEST).relevant)
        self.assertNotIn("Energy Shield", mods); self.assertNotIn("Intelligence", mods)
    def test_fixed_list_still_wins(self):
        self.assertEqual(A.wanted_mods(cfg(mods_desejados=["Spirit"], **WH)), ["Spirit"])
    def test_old_fixed_bait_rule_is_turned_off(self):
        import tempfile
        from veredito.config import load_config
        mine = [{"min_resultados": 10, "descartar": 1}]
        for before, after in ((_DESCARTE_ANTIGO, []), (mine, mine)):
            p = os.path.join(tempfile.mkdtemp(), "config.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"config_versao": 4, "descartar_iscas": before}, f)
            self.assertEqual(load_config(p)["descartar_iscas"], after)
    def test_old_full_config_migrates(self):
        import tempfile
        from veredito.config import load_config, _MODS_PADRAO
        for before, after in ((_MODS_PADRAO, "auto"), (["Spirit"], ["Spirit"])):
            p = os.path.join(tempfile.mkdtemp(), "config.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"config_versao": 3, "nivel": 61, "mods_desejados": before}, f)
            c = load_config(p)
            self.assertEqual((c["mods_desejados"], c["nivel"], c["config_versao"]), (after, 61, 5))


TOP_WAND = """Item Class: Wands
Rarity: Rare
Doom Bite
Withered Wand
--------
Requires: Level 60, 90 Int
--------
Item Level: 82
--------
+4 to Level of all Chaos Spell Skills
100% increased Spell Damage
"""
GOOD_RING = WH_RING.replace("+8 to Strength", "+40% to Fire Resistance")
WEAK_RING = WH_RING.replace("Adds 14 to 23 Cold damage to Attacks", "+6% to Fire Resistance").replace("+106", "+10")


class SafeVerdict(unittest.TestCase):
    def run_item(self, text, prices, **kw):
        return A.analyze(parse(text), ScriptedClient(lambda q: prices), rates(), cfg(**{**WH, **kw}))
    def test_strong_item_never_discarded_for_lack_of_prices(self):
        for prices in ([], [0.1, 0.1], [500, 600]):
            self.assertEqual(self.run_item(TOP_WAND, prices).verdict, "CONFERIR", prices)
        self.assertIn("500 ex e 600 ex", self.run_item(TOP_WAND, [500, 600]).reason)
    def test_weak_item_without_prices_is_discarded(self):
        self.assertEqual(self.run_item(WEAK_RING, []).verdict, "DESCARTAR")
    def test_isolated_bait_removed(self):
        res = self.run_item(TOP_WAND, [0.2, 80, 90, 100, 110])
        self.assertEqual((res.verdict, res.price_ex, res.quick_ex, res.discarded), ("VENDER", 95, 80, 1))
    def test_two_isolated_baits_in_bigger_sample(self):
        self.assertEqual(A.isolated_baits([0.1, 0.2, 50, 55, 60, 61, 62, 63], cfg()), 2)
    def test_cheap_group_is_not_bait(self):
        self.assertEqual(A.isolated_baits([0.1, 0.1, 0.1, 50, 60], cfg()), 0)
    def test_unclear_range_asks_to_check(self):
        res = self.run_item(TOP_WAND, [0.2, 80, 90])
        self.assertEqual(res.verdict, "CONFERIR"); self.assertTrue(res.dispersed)
    def test_weak_mods_do_not_count(self):
        res = self.run_item(WEAK_RING, [0.1] * 20)
        self.assertEqual(res.verdict, "DESCARTAR"); self.assertEqual(res.relevant, []); self.assertEqual(len(res.weak), 3)
        self.assertEqual(self.run_item(GOOD_RING, [0.1] * 20).verdict, "PEGAR")
    def test_minimum_follows_character_level(self):
        life = [m for m in parse(WH_RING.replace("+106", "+30")).mods if "Life" in m.text][0]
        it = parse(WH_RING)
        self.assertTrue(A.is_weak(life, it, cfg(), 66)); self.assertFalse(A.is_weak(life, it, cfg(), 25))


WOE_SHROUD = """Item Class: Body Armours
Rarity: Rare
Woe Shroud
Lamellar Mail
--------
Quality: +20% (augmented)
Armour: 337 (augmented)
Evasion Rating: 305 (augmented)
--------
Requires: Level 54, 48 Str, 48 Dex
--------
Item Level: 56
--------
+18% to Fire Resistance (rune)
+18% to Cold Resistance (rune)
--------
22% increased Armour and Evasion (fractured)
+22 to maximum Life (fractured)
+102 to maximum Life
+44 to Spirit
+30% to Lightning Resistance
+11% to Chaos Resistance
"""


class WoeShroud(unittest.TestCase):
    """Peito testado no trade real em 22/12/2026: 6.823 resultados com a folga de 1 mod."""
    class Client(ScriptedClient):
        def __init__(self, tight):
            super().__init__(lambda q: tight if not any(g["type"] == "count" for g in q["stats"]) else [1.0] * 20)
        def search(self, q, sort=None):
            r = super().search(q, sort)
            if any(g["type"] == "count" for g in q["stats"]):
                r["total"] = 6823
            return r
    def run_item(self, tight, text=WOE_SHROUD, **kw):
        c = self.Client(tight); return A.analyze(parse(text), c, rates(), cfg(**{**WH, **kw})), c
    def test_too_many_results_requires_all_mods(self):
        res, c = self.run_item([8.0] * 10)
        self.assertEqual(res.price_ex, 8.0); self.assertEqual(res.band_total, 10)
        self.assertTrue(any("4 mods principais" in n for n in res.notes))
        self.assertFalse(any("precisa bater" in n for n in res.notes))
    def test_few_with_all_mods_keeps_price_and_warns(self):
        res, _ = self.run_item([50.0, 60.0])
        self.assertEqual(res.price_ex, 1.0)
        self.assertTrue(any("Só 2 à venda" in x for x in res.price_caveats))
    def test_quick_price_is_cheapest_real_listing(self):
        res, _ = self.run_item([5.0, 6.0, 10.0] + [11.0] * 15 + [22.0, 33.1])
        self.assertEqual((res.price_ex, res.quick_ex, res.discarded), (11.0, 5.0, 0))
    def test_can_be_turned_off(self):
        res, _ = self.run_item([8.0] * 10, apertar_acima_de=0)
        self.assertEqual(res.price_ex, 1.0)
    def test_hybrid_uses_both_defences_at_max_quality(self):
        for q, f in ((20, 1.0), (0, 1.2), (30, 1.0)):
            _, c = self.run_item([8.0] * 10, WOE_SHROUD.replace("+20%", f"+{q}%"))
            eq = c.queries[-1]["filters"]["equipment_filters"]["filters"]
            self.assertAlmostEqual(eq["ar"]["min"], 337 * .8 * f, delta=.1)
            self.assertAlmostEqual(eq["ev"]["min"], 305 * .8 * f, delta=.1)

    def test_energy_shield_hybrid_is_not_compared_with_pure_evasion(self):
        # caso real: 593 de Evasão e 186 de ES era comparado só pela Evasão, com peitos sem ES
        _, c = self.run_item([8.0] * 10, VIPER_SUIT)
        eq = c.queries[-1]["filters"]["equipment_filters"]["filters"]
        self.assertAlmostEqual(eq["ev"]["min"], 593 * 1.2 * .8, delta=.1)
        self.assertAlmostEqual(eq["es"]["min"], 186 * 1.2 * .8, delta=.1)
    def test_listing_without_one_of_the_defences_counts_as_zero(self):
        diffs = A.compare_listing(parse(VIPER_SUIT), {"extended": {"ev": 712}}, cfg(), "ev",
                                  [("ev", "Evasão", 711.6), ("es", "Escudo de Energia", 223.2)])
        self.assertEqual([d.sign for d in diffs], [0, -1])


VIPER_SUIT = """Item Class: Body Armours
Rarity: Rare
Viper Suit
Reckoner Jacket
--------
Evasion Rating: 593 (augmented)
Energy Shield: 186 (augmented)
--------
Requires: Level 61, 58 Dex, 58 Int
--------
Item Level: 73
--------
{ Implicit Modifier }
Gain 1 Tailwind when you enter Stealth
--------
{ Prefix Modifier "Illusory" (Tier: 2) }
100(92-100)% increased Evasion and Energy Shield
{ Suffix Modifier "of the Lightning" (Tier: 2) }
+37(36-40)% to Lightning Resistance
{ Suffix Modifier "of the Kiln" (Tier: 5) }
+22(21-25)% to Fire Resistance"""


class SameImplicit(unittest.TestCase):
    def run_item(self, same, **kw):
        def prices(q):
            return same if "implicit.stat_3863309166" in str(q["stats"]) else [1.0] * 20
        return A.analyze(parse(VIPER_SUIT), ScriptedClient(prices), rates(), cfg(**{**WH, **kw}))
    def test_pricier_implicit_sets_the_price(self):
        res = self.run_item([20.0, 22.0, 25.0, 30.0, 30.0, 40.0])
        self.assertEqual((res.verdict, res.price_ex), ("VENDER", 27.5))
        self.assertTrue(any("Tailwind" in w for w in res.warnings))
    def test_same_price_keeps_the_bigger_sample(self):
        res = self.run_item([1.0] * 5)
        self.assertEqual((res.price_ex, len(res.listings)), (1.0, 20))
    def test_one_expensive_listing_is_not_a_price(self):
        res = self.run_item([300.0])
        self.assertEqual((res.verdict, res.price_ex), ("CONFERIR", 1.0))
        self.assertTrue(any("Só 1" in x for x in res.price_caveats))
    def test_can_be_turned_off(self):
        self.assertEqual(self.run_item([20.0] * 6, comparar_implicito=False).price_ex, 1.0)


SOL_CORE = """Item Class: Crossbows
Rarity: Rare
Sol Core
Cumbrous Crossbow
--------
Quality: +20% (augmented)
Physical Damage: 76-294 (augmented)
Critical Hit Chance: 5.00%
Attacks per Second: 1.50
--------
Requires: Level 54, 53 Str, 53 Dex
--------
Item Level: 54
--------
18% increased Physical Damage (rune)
--------
135% increased Physical Damage
+3 to Level of all Projectile Skills
"""


class FullMarket(unittest.TestCase):
    def warned(self, total, price=1.0):
        item, res = parse(WH_RING), A.Result("?", "")
        res.band_prices, res.price_ex, res.quick_ex, res.band_total = [price] * 20, price, price, total
        return any("demorar para vender" in w for w in A.decide(item, res, cfg(**WH)).warnings)
    def test_warns_only_when_selling_into_a_full_market(self):
        self.assertTrue(self.warned(10000))
        self.assertFalse(self.warned(1886))
        self.assertFalse(self.warned(10000, price=0.05))


class LifeFromStrength(unittest.TestCase):
    def life(self, extra):
        item = parse(WH_RING.replace("+8 to Strength", extra))
        cands, _ = A.build_criteria(item, cfg(**WH), None)
        return next(c.value for c in cands if c.trade_id == A.PSEUDO_LIFE)
    def test_same_total_as_the_site(self):
        self.assertEqual(self.life("+21 to Strength"), 148)      # 106 + 2 x 21
        self.assertEqual(self.life("+13 to all Attributes"), 132)
        self.assertEqual(self.life("+21 to Dexterity"), 106)
        self.assertEqual(self.life("+21 to Strength (rune)"), 106)


class WeaponDps(unittest.TestCase):
    def band(self, text):
        c = ScriptedClient(lambda q: [1.0] * 10)
        res = A.analyze(parse(text), c, rates(), cfg(**WH))
        return res, c, c.queries[-1]["filters"]["equipment_filters"]["filters"]
    def test_physical_weapon_uses_physical_dps(self):
        res, c, eq = self.band(SOL_CORE)
        self.assertEqual(list(eq), ["pdps"])
        self.assertAlmostEqual(eq["pdps"]["min"], 277.5 * .9, delta=.1)
        self.assertNotIn("max", eq["pdps"])   # arma melhor e mais barata também conta
        self.assertEqual((res.metric, res.my_value), ("DPS físico", 277.5))
        self.assertIn("pdps", c.queries[0]["filters"]["equipment_filters"]["filters"])  # percentil
    def test_low_quality_is_raised_to_what_the_site_filters(self):
        res, _, eq = self.band(SOL_CORE.replace("+20%", "+0%"))
        self.assertAlmostEqual(eq["pdps"]["min"], 277.5 * 1.2 * .9, delta=.1)
        self.assertEqual(res.my_value, 277.5)  # na janela continua o número do jogo
    def test_mixed_weapon_uses_total_and_only_physical_gets_quality(self):
        _, _, eq = self.band(SWORD)
        self.assertAlmostEqual(eq["dps"]["min"], (57.5 * 1.2 + 32) * 1.65 * .9, delta=.2)


if __name__ == "__main__":
    unittest.main()
