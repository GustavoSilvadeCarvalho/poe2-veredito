"""Avisa quando houve uma cópia nova, lendo o conteúdo uma única vez por cópia.

A regra da GGG permite uma leitura da área de transferência por tecla apertada. No Windows, o app
consulta só o contador de alterações do sistema (que não mostra o conteúdo). Quando o contador muda,
e para de mudar, o texto é lido uma vez. Ao abrir, nada é lido.
"""
from __future__ import annotations

import os

MAX_TRIES = 5  # outro programa pode estar com a área de transferência aberta


def windows_counter():
    """Função que devolve o contador de alterações do Windows, ou None em outros sistemas."""
    if os.name != "nt":
        return None
    import ctypes
    fn = ctypes.windll.user32.GetClipboardSequenceNumber
    fn.restype = ctypes.c_uint
    fn.argtypes = []
    return fn


class ClipboardWatcher:
    """`read()` devolve o texto, ou None se não conseguiu ler."""

    def __init__(self, read, counter=None):
        self.read, self.counter = read, counter
        self.pending = None   # valor do contador visto na última checagem, ainda não lido
        self.tries = 0
        self.last_text = None
        if counter:
            self.done = counter()   # o que já estava copiado antes de abrir não interessa
        else:
            self.last_text = read()

    def check(self) -> str | None:
        """Texto da cópia nova, ou None se não houve cópia nova."""
        if not self.counter:        # fora do Windows não há contador: compara o texto
            text = self.read()
            if not text or text == self.last_text:
                return None
            self.last_text = text
            return text
        now = self.counter()
        if now == self.done:
            return None
        if now != self.pending:     # uma cópia pode mexer no contador várias vezes: espera assentar
            self.pending, self.tries = now, 0
            return None
        text = self.read()
        self.tries += 1
        if text is not None or self.tries >= MAX_TRIES:
            self.done, self.pending = now, None
        return text or None
