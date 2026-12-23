import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from veredito.parser import parse
from tests.samples import SWORD, WAND, RING, MACE

class T(unittest.TestCase):
    def test_sword(self):
        it = parse(SWORD)
        self.assertEqual(it.category, "weapon.onesword"); self.assertEqual(it.base, "Shortsword")
        self.assertEqual(it.req_level, 52); self.assertEqual(it.req_str, 61); self.assertEqual(it.req_dex, 61)
        self.assertAlmostEqual(it.dps, round((57.5 + 32) * 1.65, 1))
        ids = [m.trade_id for m in it.mods]
        self.assertTrue(all(ids), [(m.text, m.trade_id) for m in it.mods])
    def test_wand(self):
        it = parse(WAND)
        self.assertEqual(it.category, "weapon.wand"); self.assertEqual(it.req_int, 125); self.assertEqual(it.req_level, 90)
        chaos = [m for m in it.mods if "Chaos Damage" in m.text][0]
        self.assertEqual(chaos.tier, 4); self.assertEqual(chaos.roll_pct, round((71-65)/9*100))
        self.assertTrue(chaos.trade_id)
    def test_ring(self):
        it = parse(RING)
        self.assertEqual(it.category, "accessory.ring")
        imp = [m for m in it.mods if m.kind == "implicit"]
        self.assertEqual(len(imp), 1); self.assertTrue(imp[0].trade_id.startswith("implicit."), imp[0].trade_id)

    def test_magic(self):
        it = parse(MACE)
        self.assertEqual(it.base, "Temple Maul"); self.assertEqual(it.category, "weapon.twomace")
    def test_not_item(self):
        self.assertIsNone(parse("hello"))

if __name__ == "__main__":
    unittest.main()
