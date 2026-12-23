"""Cliente mínimo do site oficial de trade do PoE2 (www.pathofexile.com/trade2).

Só faz requisições HTTP como o site faz: busca (search) e detalhes (fetch).
Respeita os limites de requisição que o servidor manda nos cabeçalhos
X-Rate-Limit-* e o Retry-After, para não ser bloqueado.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "poe2-veredito/0.1 (personal price-check tool)"


# Limites vistos no site em dez/2026 (o servidor manda os atuais em cada resposta).
KNOWN_LIMITS = {"search": [(5, 10), (15, 60), (30, 300)], "fetch": [(12, 4), (16, 12)]}


class RateLimitError(Exception):
    pass


class TradeError(Exception):
    pass


class _Limiter:
    """Guarda o histórico de requisições por política (search, fetch...)."""

    def __init__(self):
        self.rules = {}       # policy -> list of (max, window_s)
        self.history = {}     # policy -> list of timestamps
        self.blocked_until = 0.0
        self.lock = threading.Lock()

    def wait(self, policy: str, on_wait=None):
        with self.lock:
            while True:
                now = time.time()
                if self.blocked_until > now:
                    delay = self.blocked_until - now
                else:
                    hist = [t for t in self.history.get(policy, []) if now - t < 1800]
                    self.history[policy] = hist
                    # padrão conservador até conhecermos as regras do servidor
                    rules = self.rules.get(policy) or KNOWN_LIMITS.get(policy, [(4, 10)])
                    delay = 0.0
                    for mx, win in rules:
                        recent = [t for t in hist if now - t < win]
                        # deixa 1 de folga em cada janela
                        if len(recent) >= max(1, mx - 1):
                            delay = max(delay, win - (now - recent[0]) + 0.3)
                    if delay <= 0:
                        hist.append(now)
                        return
                if on_wait:
                    on_wait(delay)
                time.sleep(min(delay, 5))

    def update(self, policy: str, headers):
        rules_hdr = headers.get("X-Rate-Limit-Rules")
        if rules_hdr:
            rules = []
            for rule in rules_hdr.split(","):
                lim = headers.get(f"X-Rate-Limit-{rule.strip()}")
                if not lim:
                    continue
                for part in lim.split(","):
                    mx, win, _pen = (int(x) for x in part.split(":"))
                    rules.append((mx, win))
            if rules:
                self.rules[policy] = rules


class TradeClient:
    def __init__(self, league="Standard", host="www.pathofexile.com", poesessid: str | None = None,
                 status="available", log=None):
        self.league = league
        self.host = host
        self.poesessid = poesessid or None
        self.status = status
        self.limiter = _Limiter()
        self.log = log or (lambda msg: None)
        self._cache = {}
        self.trace = []       # buscas feitas desde a última limpeza: (busca, total)

    def _request(self, policy, url, body=None):
        key = (url, json.dumps(body, sort_keys=True) if body else None)
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < 300:
            return hit[1]
        self.limiter.wait(policy, on_wait=lambda d: self.log(f"Aguardando limite do site ({d:.0f}s)..."))
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if self.poesessid:
            headers["Cookie"] = f"POESESSID={self.poesessid}"
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                self.limiter.update(policy, resp.headers)
                out = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            self.limiter.update(policy, e.headers)
            if e.code == 429:
                retry = int(e.headers.get("Retry-After") or 60)
                self.limiter.blocked_until = time.time() + retry
                raise RateLimitError(f"O site pediu uma pausa de {retry}s (limite de requisições).")
            try:
                msg = json.loads(e.read().decode()).get("error", {}).get("message")
            except Exception:
                msg = None
            if e.code == 403:
                raise TradeError("O site recusou a consulta (HTTP 403). Abra pathofexile.com/trade2 no navegador, "
                                 "faça login e cole seu POESESSID no config.json.")
            raise TradeError(f"HTTP {e.code}: {msg or e.reason}")
        except urllib.error.URLError as e:
            raise TradeError(f"Sem conexão com {self.host}: {e.reason}")
        self._cache[key] = (time.time(), out)
        return out

    def search(self, query: dict, sort=None):
        body = {"query": {"status": {"option": self.status}, **query}, "sort": sort or {"price": "asc"}}
        league = urllib.parse.quote(self.league)
        url = f"https://{self.host}/api/trade2/search/poe2/{league}"
        res = self._request("search", url, body)
        if res.get("error"):
            raise TradeError(res["error"].get("message"))
        self.trace.append([query, res.get("total")])
        return res  # {id, total, result: [ids...]}

    def fetch(self, query_id: str, ids: list[str]):
        out = []
        for i in range(0, len(ids), 10):
            chunk = ",".join(ids[i:i + 10])
            url = f"https://{self.host}/api/trade2/fetch/{chunk}?query={query_id}"
            res = self._request("fetch", url)
            out.extend(r for r in res.get("result", []) if r)
        return out

    def leagues(self) -> list[str]:
        """Ligas válidas no trade do PoE2 (ids, ex.: 'Conquerors of Wraeclast', 'Standard')."""
        res = self._request("data", f"https://{self.host}/api/trade2/data/leagues")
        return [x["id"] for x in res.get("result", []) if x.get("id")]

    def static_currencies(self):
        url = f"https://{self.host}/api/trade2/data/static"
        res = self._request("data", url)
        out = {}
        for group in res.get("result", []):
            for e in group.get("entries", []):
                if e.get("id") and e.get("text"):
                    out[e["id"]] = e["text"]
        return out

    def site_url(self, query_id: str):
        return f"https://{self.host}/trade2/search/poe2/{urllib.parse.quote(self.league)}/{query_id}"
