"""Itens copiados nesta sessão: fila de consulta e navegação entre os resultados."""
from __future__ import annotations

from dataclasses import dataclass

WAIT, RUN, DONE, ERROR = "na fila", "consultando", "pronto", "erro"


@dataclass(eq=False)
class Entry:
    item: object
    state: str = WAIT
    res: object = None
    error: str = ""
    retried: bool = False


class Session:
    def __init__(self, limit: int = 30):
        self.entries: list[Entry] = []
        self.current: Entry | None = None    # o que está na janela
        self.limit = limit

    def add(self, item) -> Entry:
        """Põe o item na fila e passa a mostrá-lo. Item igual ainda na fila não entra duas vezes."""
        same = next((e for e in self.entries if e.item.raw == item.raw), None)
        if same and same.state in (WAIT, RUN):
            self.current = same
            return same
        if same:
            self.entries.remove(same)        # copiado de novo: consulta outra vez
        entry = Entry(item)
        self.entries.append(entry)
        self.current = entry
        finished = [e for e in self.entries if e.state in (DONE, ERROR)]
        for old in finished[:max(0, len(self.entries) - self.limit)]:
            self.entries.remove(old)
        return entry

    def next_waiting(self) -> Entry | None:
        """Próximo da fila, já marcado como em consulta. None se já há uma consulta rodando."""
        if any(e.state == RUN for e in self.entries):
            return None
        entry = next((e for e in self.entries if e.state == WAIT), None)
        if entry:
            entry.state = RUN
        return entry

    def waiting(self) -> int:
        return sum(e.state == WAIT for e in self.entries)

    def position(self) -> int:
        return self.entries.index(self.current) if self.current in self.entries else -1

    def move(self, step: int) -> bool:
        i = self.position() + step
        if not 0 <= i < len(self.entries):
            return False
        self.current = self.entries[i]
        return True
