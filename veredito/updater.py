"""Atualização automática pelo GitHub Releases.

Na abertura, pergunta ao GitHub qual é a última versão publicada. Se for mais nova, a janela
baixa o instalador e atualiza sozinho (config `atualizar_sozinho`), ou mostra o botão "Atualizar".
Baixa o instalador, roda em modo silencioso e fecha o app;
o instalador abre a versão nova no fim. O config.json fica em %APPDATA% e não é tocado.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request

from . import paths
from .version import UPDATE_REPO, VERSION

ASSET_SUFFIX = "Setup.exe"
UA = f"poe2-veredito/{VERSION}"


def _ver(s: str):
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3])


def check(repo: str = UPDATE_REPO, timeout=8):
    """Retorna (versão, url_do_instalador, sha256 ou "") se houver versão nova; senão None."""
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                 headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rel = json.loads(r.read().decode("utf-8"))
    tag = rel.get("tag_name", "")
    if _ver(tag) <= _ver(VERSION):
        return None
    asset = next((a for a in rel.get("assets", []) if a.get("name", "").endswith(ASSET_SUFFIX)), None)
    if not asset:
        return None
    return tag.lstrip("v"), asset["browser_download_url"], (asset.get("digest") or "").removeprefix("sha256:")


def _mark():
    return os.path.join(paths.user_dir(), "atualizacao.txt")


def first_try(version: str) -> bool:
    """Só uma tentativa automática por versão: se o instalador falhar e reabrir a antiga, não pode virar um ciclo."""
    try:
        with open(_mark(), encoding="utf-8") as f:
            if f.read().strip() == version:
                return False
    except OSError:
        pass
    try:
        with open(_mark(), "w", encoding="utf-8") as f:
            f.write(version)
    except OSError:
        return False
    return True


def download_and_run(url: str, sha256: str = "", progress=None):
    path = os.path.join(tempfile.gettempdir(), "PoE2-Veredito-Setup.exe")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, digest = 0, hashlib.sha256()
        while chunk := r.read(64 * 1024):
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    if (total and done != total) or (sha256 and digest.hexdigest() != sha256):
        raise OSError("o download veio incompleto")
    # /SILENT mostra só a barra de progresso; o instalador reabre o app no fim
    subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                     close_fds=True)
