"""Tarefas "- [ ]" das notas: achar, limpar o texto para mostrar e marcar no arquivo."""
import os
import re

import render

TASK_RE = re.compile(r"^(\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])(?=\s)")
_FENCE_RE = re.compile(r"^\s*(?:>\s*)*(```+|~~~+)")
_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_WIKI_RE = re.compile(r"!?\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]")


def split_lines(text):
    """Linhas com o fim preservado, contadas como o Markdown conta (sem os separadores exóticos do splitlines)."""
    return re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+", text)


def find(text):
    """[(linha 0-based, feita?, linha original)] fora de blocos de código."""
    out, fence = [], None
    for n, line in enumerate(split_lines(text)):
        m = _FENCE_RE.match(line)
        if m:
            mark = m.group(1)
            if fence is None:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence):
                fence = None
            continue
        if fence is None:
            m = TASK_RE.match(line)
            if m and line[m.end():].strip():
                out.append((n, m.group(2) != " ", line.rstrip("\r\n")))
    return out


def label(line):
    """Texto da tarefa sem a marcação do Markdown."""
    text = line[TASK_RE.match(line).end():].strip()
    text = _WIKI_RE.sub(lambda m: m.group(2) or m.group(1), text)
    text = _LINK_RE.sub(r"\1", text)
    return re.sub(r"\*\*|__|~~|`", "", text)


def toggle(path, line, checked, expected=None):
    """Marca/desmarca a tarefa da linha e devolve (linha antiga, linha nova). ValueError se ela não está mais lá."""
    if os.path.getsize(path) > render.MAX_BYTES:
        raise ValueError("arquivo grande demais")
    with open(path, encoding="utf-8", newline="") as f:
        lines = split_lines(f.read())
    old = lines[line] if 0 <= line < len(lines) else ""
    m = TASK_RE.match(old)
    if not m or (expected is not None and old.rstrip("\r\n") != expected):
        raise ValueError("a tarefa não está mais nessa linha (o arquivo mudou?)")
    lines[line] = m.group(1) + ("x" if checked else " ") + m.group(3) + old[m.end():]
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("".join(lines))
    return old.rstrip("\r\n"), lines[line].rstrip("\r\n")
