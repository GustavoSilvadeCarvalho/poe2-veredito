"""Teste rápido sem a janela: python -m veredito.cli [arquivo_com_item.txt]

Sem arquivo, usa o item que estiver na área de transferência.
"""
import sys

from .analysis import Rates, analyze, fmt_age, fmt_ex
from .config import load_config
from .economy import Economy
from .parser import parse
from .trade import TradeClient


def main():
    if len(sys.argv) > 1:
        text = open(sys.argv[1], encoding="utf-8").read()
    else:
        import tkinter as tk
        r = tk.Tk(); r.withdraw(); text = r.clipboard_get(); r.destroy()
    item = parse(text)
    if not item:
        print("Não parece um item do PoE2. Aperte Ctrl+C em cima de um item no jogo.")
        return 1
    cfg = load_config()
    if cfg.get("auto_personagem", True):
        from . import clientlog
        path = clientlog.find_log(cfg.get("client_txt") or None)
        ch = clientlog.last_character(path, cfg.get("personagem") or None) if path else None
        if ch:
            cfg["nivel"], cfg["classe"], cfg["classe_base"] = ch.level, ch.cls, ch.base_class
            print(f"Personagem do Client.txt: {ch.name} ({ch.cls}) nível {ch.level}")
        else:
            print("Client.txt não encontrado; usando nível e classe do config.json")
    client = TradeClient(cfg["liga"], cfg["site"], cfg.get("poesessid"), cfg["status_anuncio"], log=print)
    rates = Rates(cfg["liga"], cfg.get("taxas_manuais_ex"), log=print)
    print(f"Item: {item.name} / {item.base} ({item.category}), nível req {item.req_level}, DPS {item.dps}, "
          f"ES {item.es}, mods reconhecidos {sum(1 for m in item.mods if m.trade_id)}/{len(item.mods)}")
    res = analyze(item, client, rates, cfg, log=print, economy=Economy(rates))
    print(f"\n==> {res.verdict}: {res.reason}")
    print(f"Preço realista {fmt_ex(res.price_ex)} | rápido {fmt_ex(res.quick_ex)} | percentil {res.percentile} "
          f"| parecidos {res.similar_total} | taxas: {rates.source}")
    for c in res.price_caveats:
        print(" ! ", c)
    print(f"Confiança {res.confidence} | concorrentes {res.band_total} | com preço {len(res.band_prices)} "
          f"| descartados como isca {res.discarded}")
    for x in res.listings[:res.discarded + 10]:
        print(f"  {fmt_ex(x.price_ex):>9} {fmt_age(x.age_h):>10}  {x.name}  {x.detail}{'  (isca)' if x.bait else ''}")
    for a in res.ads:
        print("  $", a)
    for u in res.used:
        print("  + usado:", u)
    for i in res.ignored:
        print("  - ignorado:", i)
    for n in res.notes:
        print(" -", n)
    for w in res.warnings:
        print(" ! ", w)
    print(res.url or "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
