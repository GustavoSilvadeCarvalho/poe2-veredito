"""Guarda as últimas consultas em registro/consultas.jsonl, só no seu computador, para conferir preços errados depois.

Não guarda nome de vendedor. Para desligar, ponha "registrar_consultas": false no config.json.
"""
from __future__ import annotations

import json
import os
import time

from . import paths
from .version import VERSION

LIMIT = 200


def file_path() -> str:
    # rodando pela pasta, fica nela; instalado, a pasta do programa não aceita escrita
    return os.path.join(paths.user_dir() if paths.FROZEN else paths.SOURCE_ROOT, "registro", "consultas.jsonl")


def entry(item, res, queries: list) -> dict:
    return {
        "quando": time.strftime("%Y-%m-%d %H:%M:%S"), "versao": VERSION, "item": item.raw,
        "veredito": res.verdict, "motivo": res.reason, "preco": res.price_ex, "rapido": res.quick_ex,
        "teto": res.ceiling_ex, "confianca": res.confidence, "total": res.band_total, "url": res.url,
        "avisos": res.price_caveats + res.warnings + res.notes, "usado": res.used, "ignorado": res.ignored,
        "buscas": queries,
        "anuncios": [{"ex": round(x.price_ex, 3), "pediu": x.asked, "nome": x.name, "idade_h": x.age_h,
                      "direto": x.instant, "procura": x.hot, "isca": x.bait, "contra_o_seu": x.versus,
                      "numeros": [[d.name, d.theirs, d.mine] for d in x.diffs]} for x in res.listings],
    }


def save(item, res, queries: list, path: str | None = None) -> None:
    path = path or file_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = f.readlines()[-(LIMIT - 1):]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.writelines(old + [json.dumps(entry(item, res, queries), ensure_ascii=False) + "\n"])
    os.replace(tmp, path)
