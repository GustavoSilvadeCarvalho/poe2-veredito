"""Onde ficam os arquivos, tanto rodando do código quanto instalado (PyInstaller)."""
import os
import sys

FROZEN = getattr(sys, "frozen", False)
# pasta com assets/ e veredito/data/ (no app instalado, é a pasta interna do PyInstaller)
BUNDLE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource(*parts):
    return os.path.join(BUNDLE, *parts)


def user_dir():
    """Config e cache do usuário. No Windows: %APPDATA%\\PoE2Veredito (sobrevive a atualizações)."""
    if os.name == "nt":
        base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PoE2Veredito")
    elif FROZEN:
        base = os.path.join(os.path.expanduser("~"), ".poe2veredito")
    else:
        return SOURCE_ROOT
    os.makedirs(base, exist_ok=True)
    return base
