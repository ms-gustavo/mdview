"""Destaques pessoais: trechos marcados nas notas, guardados fora do .md (~/.local/share/mdview/highlights.json)."""
import json
import os
import time

DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
PATH = os.path.join(DATA, "mdview", "highlights.json")
MAX_TEXT = 2000


def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, PATH)
    except OSError:
        pass


def for_file(path):
    """Destaques de uma nota: [{"id", "text", "prefix", "suffix", "created"}]."""
    return list(_load().get(path, [])) if path else []


def add(path, hid, text, prefix="", suffix=""):
    if not path or not text.strip():
        return
    data = _load()
    data.setdefault(path, []).append({"id": str(hid)[:40], "text": text[:MAX_TEXT], "prefix": prefix[-40:],
                                      "suffix": suffix[:40], "created": time.strftime("%d/%m/%Y %H:%M")})
    _save(data)


def remove(path, hid):
    data = _load()
    items = [h for h in data.get(path, []) if h.get("id") != hid]
    if items:
        data[path] = items
    else:
        data.pop(path, None)
    _save(data)


def all_items():
    """[(arquivo, destaque)] de todas as notas, do mais novo para o mais antigo."""
    out = [(p, h) for p, items in _load().items() for h in items if os.path.isfile(p)]
    out.reverse()
    return out
