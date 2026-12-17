#!/usr/bin/python3
"""Atualização automática pela branch main e integração com o desktop (lançador, ícone, .desktop).

Uso pela linha de comando:
    updater.py --integrate   instala/atualiza lançador, ícone e atalho no menu de apps
    updater.py --update      busca a main e atualiza agora (mesma lógica do app)
"""
import os
import re
import shutil
import subprocess
import sys

APP_DIR = os.path.dirname(os.path.realpath(__file__))
MARKER = os.path.join(APP_DIR, ".mdview-managed")   # criado pelo install.sh: só essa cópia se atualiza sozinha
BRANCH = "main"
HOME = os.path.expanduser("~")
DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share")
BIN = os.path.join(HOME, ".local", "bin", "mdview")
DESKTOP = os.path.join(DATA, "applications", "mdview.desktop")
ICON_DIR = os.path.join(DATA, "icons", "hicolor")
REPO_WEB = "https://github.com/ms-gustavo/mdview"
REPO_HTTPS = REPO_WEB + ".git"
# remotes SSH deste mesmo repositório: aberto pelo menu, sem chave no ssh-agent, o fetch falharia calado
_SSH_REMOTES = {"git@github.com:ms-gustavo/mdview", "git@github.com:ms-gustavo/mdview.git",
                "ssh://git@github.com/ms-gustavo/mdview", "ssh://git@github.com/ms-gustavo/mdview.git"}

# sem prompts de senha nem de host desconhecido: em segundo plano, se precisar de interação, só falha
_ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="true",
            GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=10")


def _git(*args, timeout=30):
    try:
        out = subprocess.run(["git", "-C", APP_DIR, *args], capture_output=True, text=True, env=_ENV,
                             timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    if out.returncode != 0:
        return None, (out.stderr or out.stdout).strip()
    return out.stdout.strip(), None


def is_managed():
    return os.path.isfile(MARKER) and os.path.isdir(os.path.join(APP_DIR, ".git"))


def version():
    """(hash curto, data do commit) da versão em uso, ou (None, None) fora do git."""
    out, _ = _git("log", "-1", "--format=%h%x1f%cd", "--date=format:%d/%m/%Y")
    if not out:
        return None, None
    h, _, d = out.partition("\x1f")
    return h, d


_TRAILER_RE = re.compile(r"^[A-Za-z][\w-]*: .+$")


def changelog(limit=80, since=None):
    """Commits da main, do mais novo pro mais antigo: [{"hash", "date", "subject", "body", "new"}].

    new = o commit entrou depois da versão `since` (a última que o usuário viu).
    """
    out, _ = _git("log", f"-n{limit}", "--date=format:%d/%m/%Y", "--format=%x1e%h%x1f%ad%x1f%s%x1f%b")
    if not out:
        return []
    fresh = set()
    if since:
        ids, err = _git("rev-list", "--abbrev-commit", f"{since}..HEAD")
        if not err and ids:
            fresh = {i[:7] for i in ids.split()}
    rows = []
    for block in out.split("\x1e"):
        parts = block.strip("\n").split("\x1f")
        if len(parts) != 4:
            continue
        h, date, subject, body = parts
        # tira as linhas finais de metadados (Co-Authored-By:, Claude-Session: …)
        lines = body.strip().splitlines()
        while lines and (_TRAILER_RE.match(lines[-1].strip()) or not lines[-1].strip()):
            lines.pop()
        rows.append({"hash": h, "date": date, "subject": subject, "body": "\n".join(lines).strip(),
                     "new": h[:7] in fresh})
    return rows


def previous_version():
    """Commit anterior ao da última atualização (pelo reflog), ou None numa instalação nova."""
    out, err = _git("rev-parse", "--short", "HEAD@{1}")
    return None if err else out


def missing_packages():
    """Pacotes do apt listados em apt-packages.txt que não estão instalados."""
    path = os.path.join(APP_DIR, "apt-packages.txt")
    if not shutil.which("dpkg-query") or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        pkgs = [ln.split("#")[0].strip() for ln in f if ln.split("#")[0].strip()]
    missing = []
    for p in pkgs:
        out = subprocess.run(["dpkg-query", "-W", "-f=${Status}", p], capture_output=True, text=True)
        if "install ok installed" not in out.stdout:
            missing.append(p)
    return missing


def check_and_update():
    """Busca a main e avança (só fast-forward). Retorna um dict com "status":

    updated (com old, new, changes), uptodate, skipped (com reason) ou error (com reason).
    """
    if not is_managed():
        return {"status": "skipped", "reason": "esta cópia não foi instalada pelo install.sh"}
    branch, err = _git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != BRANCH:
        return {"status": "skipped", "reason": f"a cópia instalada está na branch {branch or '?'}"}
    dirty, _ = _git("status", "--porcelain", "--untracked-files=no")
    if dirty:
        return {"status": "skipped", "reason": "há alterações locais na cópia instalada"}
    url, _ = _git("remote", "get-url", "origin")
    if url in _SSH_REMOTES:
        _git("remote", "set-url", "origin", REPO_HTTPS)  # repositório público: HTTPS não precisa de chave
    _, err = _git("fetch", "--quiet", "origin", BRANCH, timeout=60)
    if err:
        return {"status": "error", "reason": f"não consegui buscar atualizações: {err.splitlines()[-1] if err else ''}"}
    behind, _ = _git("rev-list", "--count", f"HEAD..origin/{BRANCH}")
    if not behind or behind == "0":
        return {"status": "uptodate"}
    ahead, _ = _git("rev-list", "--count", f"origin/{BRANCH}..HEAD")
    if ahead and ahead != "0":
        return {"status": "skipped", "reason": "a cópia instalada tem commits que não estão na main"}
    old, _ = _git("rev-parse", "--short", "HEAD")
    _, err = _git("merge", "--ff-only", "--quiet", f"origin/{BRANCH}")
    if err:
        return {"status": "error", "reason": f"não consegui aplicar a atualização: {err}"}
    new, _ = _git("rev-parse", "--short", "HEAD")
    changes, _ = _git("log", "--format=%s", f"{old}..{new}")
    # ícone/atalho podem ter mudado: roda a integração do código novo, não a já carregada na memória
    try:
        subprocess.run([sys.executable, os.path.join(APP_DIR, "updater.py"), "--integrate"],
                       capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass
    return {"status": "updated", "old": old, "new": new,
            "changes": [c for c in (changes or "").splitlines() if c][:10],
            "missing": missing_packages()}


def integrate():
    """Lançador em ~/.local/bin, ícone no tema hicolor e atalho .desktop apontando para esta cópia."""
    os.makedirs(os.path.dirname(BIN), exist_ok=True)
    tmp = BIN + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f'#!/bin/sh\nexec /usr/bin/python3 "{os.path.join(APP_DIR, "main.py")}" "$@"\n')
    os.chmod(tmp, 0o755)
    os.replace(tmp, BIN)

    icons = os.path.join(APP_DIR, "assets", "icon")
    pairs = [(os.path.join(icons, "mdview.svg"), "scalable/apps/mdview.svg")]
    pairs += [(os.path.join(icons, f"mdview-{n}.png"), f"{n}x{n}/apps/mdview.png")
              for n in (32, 48, 64, 128, 256, 512)]
    for src, sub in pairs:
        if os.path.isfile(src):
            dst = os.path.join(ICON_DIR, sub)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)

    os.makedirs(os.path.dirname(DESKTOP), exist_ok=True)
    with open(DESKTOP, "w", encoding="utf-8") as f:
        f.write(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=mdview\n"
            "GenericName=Leitor de Markdown\n"
            "Comment=Leia arquivos Markdown com abas, links entre notas e git\n"
            f"Exec={BIN} %f\n"
            "Icon=mdview\n"
            "Terminal=false\n"
            "StartupWMClass=mdview\n"
            "Categories=Utility;TextTools;Viewer;\n"
            "Keywords=markdown;md;notas;leitor;viewer;\n"
            "MimeType=text/markdown;text/x-markdown;\n"
        )
    for cmd in (["update-desktop-database", os.path.dirname(DESKTOP)],
                ["gtk-update-icon-cache", "-q", "-t", "-f", ICON_DIR]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, capture_output=True)


def main():
    if "--integrate" in sys.argv:
        integrate()
        print(f"Atalho, ícone e comando 'mdview' apontando para {APP_DIR}")
    elif "--update" in sys.argv:
        r = check_and_update()
        print(r)
        sys.exit(0 if r["status"] in ("updated", "uptodate") else 1)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
