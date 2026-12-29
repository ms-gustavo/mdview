"""Estado salvo entre sessões em ~/.config/mdview/config.json."""
import json
import os

PATH = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mdview", "config.json")

DEFAULTS = {
    "width": 1200,
    "height": 1000,
    "maximized": False,
    "pane": 280,
    "zoom": 1.0,
    "theme": "auto",          # auto | light | dark
    "sidebar": True,
    "sidebar_tab": "files",   # files | outline | links | tasks
    "last_root": None,
    "last_file": None,
    "favorites": [],
    "recent": [],
    "editor": "",             # ex.: "code" ou "gnome-text-editor"; vazio = detectar
    "tabs": None,             # abas abertas na última sessão (esquerda/direita)
    "text_width": "normal",   # narrow | normal | wide | full
    "sync_scroll": False,     # rolagem sincronizada entre os lados
    "git_marks": True,        # destacar mudanças não commitadas
    "live_marks": True,       # destacar o que muda no arquivo enquanto ele está aberto
    "link_preview": True,     # prévia ao parar o mouse num link para outra nota
    "tasks_done": False,      # painel de tarefas: mostrar também as concluídas
    "auto_update": True,      # buscar e aplicar atualizações da main
    "seen_version": None,     # último commit cujas novidades foram mostradas
    "speech_voice": "",       # faber | system; vazio = ainda não escolheu
    "speech_language": "pt-BR",
    "speech_rate": 0,         # -100 a 100
}


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg):
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, PATH)
    except OSError:
        pass
