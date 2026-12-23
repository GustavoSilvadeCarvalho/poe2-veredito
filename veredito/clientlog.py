"""Lê o nível e a classe do personagem no Client.txt do jogo.

Só lê o arquivo de log que o próprio jogo grava (como o Exiled Exchange 2 faz). Pega a última
linha do tipo "Nome (Classe) is now level 61" / "Nome (Classe) chegou ao nível 61".
O log não registra a liga nem os atributos.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

DEFAULT_PATHS = [
    r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
    r"C:\Program Files\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
    r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
    r"C:\Program Files\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
] + [rf"{d}:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt" for d in "DEFG"] \
  + [rf"{d}:\Path of Exile 2\logs\Client.txt" for d in "DEFG"]

LEVEL_RE = re.compile(r"\] : (?P<name>.+?) \((?P<cls>[^()]+)\) (?:is now level|chegou ao nível) (?P<lvl>\d+)\s*$")

# ascendência -> classe base (para saber que tipo de item a classe usa)
ASCENDANCY = {
    "Infernalist": "Witch", "Blood Mage": "Witch", "Lich": "Witch", "Abyssal Lich": "Witch",
    "Stormweaver": "Sorceress", "Chronomancer": "Sorceress", "Disciple of Varashta": "Sorceress",
    "Invoker": "Monk", "Acolyte of Chayula": "Monk",
    "Titan": "Warrior", "Warbringer": "Warrior", "Smith of Kitava": "Warrior",
    "Deadeye": "Ranger", "Pathfinder": "Ranger",
    "Witchhunter": "Mercenary", "Gemling Legionnaire": "Mercenary", "Tactician": "Mercenary",
    "Amazon": "Huntress", "Ritualist": "Huntress",
    "Oracle": "Druid", "Shaman": "Druid",
}


@dataclass
class Character:
    name: str
    cls: str          # como aparece no log (ascendência ou classe base)
    base_class: str
    level: int
    path: str


def find_log(custom: str | None = None) -> str | None:
    for p in ([custom] if custom else []) + DEFAULT_PATHS:
        if p and os.path.isfile(p):
            return p
    return None


def last_character(path: str, name: str | None = None, max_bytes: int = 16 * 1024 * 1024) -> Character | None:
    """Última subida de nível no log (de um personagem específico, se `name` for dado)."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        f.seek(max(0, size - max_bytes))
        data = f.read().decode("utf-8", errors="replace")
    for line in reversed(data.splitlines()):
        m = LEVEL_RE.search(line)
        if m and (not name or m.group("name") == name):
            cls = m.group("cls").strip()
            return Character(m.group("name"), cls, ASCENDANCY.get(cls, cls), int(m.group("lvl")), path)
    return None
