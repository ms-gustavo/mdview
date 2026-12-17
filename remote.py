"""Abrir um .md direto de uma URL: GitHub (blob, repositório ou pasta), raw ou qualquer endereço."""
import hashlib
import os
import re
import urllib.parse
import urllib.request

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "mdview", "remote")
MAX_BYTES = 5 * 1024 * 1024
_GH_RE = re.compile(r"^https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+)(?:/(blob|tree)/([^/]+)(/[^#?]*)?)?/?(?:[#?].*)?$")
MD_EXT = (".md", ".markdown", ".mdown", ".mkd")


def to_raw(url):
    """URL que o usuário colou → URL do arquivo cru. github.com/dono/repo vira o README da branch padrão."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    m = _GH_RE.match(url)
    if m:
        owner, repo, kind, ref, path = m.groups()
        repo = repo.removesuffix(".git")
        ref = ref or "HEAD"
        path = (path or "").strip("/")
        if kind != "blob" and not path.lower().endswith(MD_EXT):
            path = (path + "/README.md").lstrip("/")
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{urllib.parse.quote(path)}"
    return url


def web_url(raw):
    """Endereço para abrir no navegador (raw do GitHub volta a ser a página do arquivo)."""
    m = re.match(r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.*)$", raw)
    return f"https://github.com/{m.group(1)}/{m.group(2)}/blob/{m.group(3)}/{m.group(4)}" if m else raw


def looks_like_markdown_url(url):
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(MD_EXT)


def fetch(url):
    """(url crua, texto, caminho no cache). Levanta OSError/ValueError com mensagem legível."""
    raw = to_raw(url)
    if urllib.parse.urlparse(raw).scheme not in ("http", "https"):
        raise ValueError("só endereços http(s)")
    req = urllib.request.Request(raw, headers={"User-Agent": "mdview", "Accept": "text/plain, text/markdown, */*"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read(MAX_BYTES + 1)
            ctype = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise OSError("arquivo não encontrado (404). Repositório privado não funciona por aqui.") from e
        raise OSError(f"o servidor respondeu {e.code}") from e
    except urllib.error.URLError as e:
        raise OSError(f"sem conexão: {e.reason}") from e
    if "text/html" in ctype and not looks_like_markdown_url(raw):
        raise ValueError("esse endereço é uma página web, não um arquivo Markdown")
    text = data[:MAX_BYTES].decode("utf-8", errors="replace")
    parsed = urllib.parse.urlparse(raw)
    name = os.path.basename(urllib.parse.unquote(parsed.path)) or "documento.md"
    if not name.lower().endswith(MD_EXT):
        name += ".md"
    folder = os.path.join(CACHE, hashlib.sha1(raw.encode()).hexdigest()[:12])
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return raw, text, path
