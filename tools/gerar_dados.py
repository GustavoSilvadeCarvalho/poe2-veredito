import json, sys, re
src = sys.argv[1]; out = sys.argv[2]
CAT = {
 "Amulet":"accessory.amulet","Ring":"accessory.ring","Belt":"accessory.belt",
 "Body Armour":"armour.chest","Helmet":"armour.helmet","Gloves":"armour.gloves","Boots":"armour.boots",
 "Shield":"armour.shield","Focus":"armour.focus","Buckler":"armour.buckler","Quiver":"armour.quiver",
 "Bow":"weapon.bow","Crossbow":"weapon.crossbow","Dagger":"weapon.dagger","Claw":"weapon.claw",
 "One Hand Sword":"weapon.onesword","Two Hand Sword":"weapon.twosword","One Hand Axe":"weapon.oneaxe",
 "Two Hand Axe":"weapon.twoaxe","One Hand Mace":"weapon.onemace","Two Hand Mace":"weapon.twomace",
 "Sceptre":"weapon.sceptre","Staff":"weapon.staff","Warstaff":"weapon.warstaff","Wand":"weapon.wand",
 "Spear":"weapon.spear","Flail":"weapon.flail","Talisman":"weapon.talisman","TrapTool":"weapon.trap",
 "Jewel":"jewel","Charm":"flask.charm","Flask":"flask",
}
# Targe / CrestShield are shield subtypes in PoE1 data; in PoE2 trade they are "armour.shield"
CAT["Targe"]="armour.shield"; CAT["CrestShield"]="armour.shield"
bases = {}
for lang in ("en","pt"):
    for line in open(f"{src}/{lang}/items.ndjson", encoding="utf-8"):
        d = json.loads(line)
        if d.get("namespace") != "ITEM": continue
        c = (d.get("craftable") or {}).get("category")
        if c not in CAT: continue
        bases.setdefault(d["name"], {"ref": d["refName"], "cat": CAT[c], "cls": c})
stats = {}
for lang in ("en","pt"):
    for line in open(f"{src}/{lang}/stats.ndjson", encoding="utf-8"):
        top = json.loads(line)
        # mesmo texto, ids diferentes: "for" diz em que tipo de item cada id vale ("" = no resto)
        res = top.get("resolve") or {}
        tests = res["test"] if res.get("strat") in ("select", "only-type") else []
        for i, d in enumerate(top.get("stats") or [top]):
          ids = d.get("trade",{}).get("ids",{})
          if not ids: continue
          for m in d.get("matchers", []):
            s = m["string"]
            if "\n" in s: continue
            e = {"ref": d["ref"], "id": d.get("id",""), "ids": ids, "better": d.get("better",1)}
            if m.get("negate"): e["negate"] = True
            if "value" in m: e["value"] = m["value"]
            if tests:
                t = tests[i]
                e["for"] = t if isinstance(t, str) else f"rune:{t['rune']}" if t else ""
            stats.setdefault(s, []).append(e)
json.dump(bases, open(f"{out}/bases.json","w",encoding="utf-8"), ensure_ascii=False, separators=(",",":"))
json.dump(stats, open(f"{out}/stats.json","w",encoding="utf-8"), ensure_ascii=False, separators=(",",":"))
print(len(bases), len(stats))
