"""Consultas ao git: o que mudou desde o último commit, histórico e versões antigas de um arquivo."""
import os
import re
import shutil
import subprocess

GIT = shutil.which("git")
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)


def _run(args, cwd, timeout=5):
    if not GIT:
        return None
    try:
        out = subprocess.run([GIT, *args], cwd=cwd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out if out.returncode == 0 else None


def repo_root(path):
    out = _run(["rev-parse", "--show-toplevel"], os.path.dirname(path))
    return out.stdout.decode().strip() if out else None


def changes(path):
    """Trechos alterados desde o HEAD: [(tipo, início, fim)] em linhas 0-based (fim exclusivo).

    tipo: "add" (linhas novas), "mod" (linhas alteradas) ou "del" (algo removido antes da linha início).
    Retorna None se o arquivo não está num repositório git.
    """
    folder = os.path.dirname(path)
    root = repo_root(path)
    if not root:
        return None
    rel = os.path.relpath(path, root)
    tracked = _run(["ls-files", "--error-unmatch", "--", rel], root)
    if not tracked:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                n = sum(1 for _ in f)
        except OSError:
            return None
        return [("add", 0, max(n, 1))]
    out = _run(["diff", "--no-color", "--no-ext-diff", "--unified=0", "HEAD", "--", rel], root)
    if out is None:  # repositório sem commits ainda
        out = _run(["diff", "--no-color", "--no-ext-diff", "--unified=0", "--", rel], folder)
        if out is None:
            return []
    result = []
    for m in _HUNK_RE.finditer(out.stdout.decode("utf-8", errors="replace")):
        old_n = int(m.group(2)) if m.group(2) is not None else 1
        new_start = int(m.group(3))
        new_n = int(m.group(4)) if m.group(4) is not None else 1
        if new_n == 0:
            result.append(("del", new_start, new_start))  # removido depois da linha new_start (1-based)
        else:
            result.append(("mod" if old_n else "add", new_start - 1, new_start - 1 + new_n))
    return result


def log(path, limit=200):
    """[(hash, hash curto, data, autor, assunto)] dos commits que tocaram o arquivo."""
    root = repo_root(path)
    if not root:
        return None
    rel = os.path.relpath(path, root)
    out = _run(["log", "--follow", f"-n{limit}", "--date=format:%d/%m/%Y %H:%M",
                "--format=%H%x1f%h%x1f%ad%x1f%an%x1f%s", "--", rel], root, timeout=10)
    if not out:
        return []
    rows = []
    for line in out.stdout.decode("utf-8", errors="replace").splitlines():
        parts = line.split("\x1f")
        if len(parts) == 5:
            rows.append(tuple(parts))
    return rows


def show(path, commit, rel=None):
    """Conteúdo do arquivo num commit. rel: caminho dele naquele commit (se foi renomeado)."""
    root = repo_root(path)
    if not root:
        return None
    rel = rel or os.path.relpath(path, root)
    out = _run(["show", f"{commit}:{rel}"], root)
    return out.stdout.decode("utf-8", errors="replace") if out else None


def log_with_paths(path, limit=200):
    """Como log(), mas com o caminho do arquivo em cada commit (segue renomeações)."""
    root = repo_root(path)
    if not root:
        return None
    rel = os.path.relpath(path, root)
    out = _run(["log", "--follow", f"-n{limit}", "--name-only", "--date=format:%d/%m/%Y %H:%M",
                "--format=%x1e%H%x1f%h%x1f%ad%x1f%an%x1f%s", "--", rel], root, timeout=10)
    if not out:
        return []
    rows = []
    for block in out.stdout.decode("utf-8", errors="replace").split("\x1e"):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        parts = lines[0].split("\x1f")
        if len(parts) == 5:
            rows.append((*parts, lines[1] if len(lines) > 1 else rel))
    return rows
