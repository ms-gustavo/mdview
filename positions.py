"""Onde a leitura de cada nota parou (~/.local/share/mdview/positions.json).

Uma posição é {"line", "off", "y"}: a linha do .md no topo da tela, quanto do bloco já passou (fração da
altura) e os pixels como plano B. Pela linha, ela continua certa com outro zoom ou largura de janela.
"""
import json
import os

import highlights

PATH = os.path.join(os.path.dirname(highlights.PATH), "positions.json")
MAX_FILES = 500


def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get(path):
    pos = _load().get(path)
    return pos if isinstance(pos, dict) else None


def remember(path, pos):
    """Guarda a posição; no topo da nota não há o que guardar."""
    data = _load()
    old = data.pop(path, None)
    if pos and pos.get("y"):
        data[path] = pos  # no fim do dict: as mais antigas saem primeiro
    elif old is None:
        return
    for p in list(data)[:-MAX_FILES]:
        del data[p]
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, PATH)
    except OSError:
        pass
