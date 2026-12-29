"""Markdown → HTML no padrão do GitHub (markdown-it-py), com highlight, math, mermaid, alerts e wikilinks."""
import html
import os
import re
import urllib.parse

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.anchors.index import slugify
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.front_matter import front_matter_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from pygments import highlight as pyg_highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

try:
    import yaml
except ImportError:  # front matter vira bloco de código se não houver PyYAML
    yaml = None

ASSETS = os.path.join(os.path.dirname(os.path.realpath(__file__)), "assets")
MAX_BYTES = 5 * 1024 * 1024  # arquivos maiores são truncados para não travar a UI
TAG_KEYS = ("tags", "tag", "keywords")
WORDS_PER_MINUTE = 220

_FORMATTER = HtmlFormatter(nowrap=True)
# [[arquivo]] com estas extensões é anexo, não nota
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".bmp")
ATTACH_EXT = IMAGE_EXT + (".pdf", ".mp3", ".mp4", ".webm", ".ogg", ".wav", ".zip", ".csv")
MAX_EMBEDS = 60       # notas embutidas por página, somando as embutidas dentro de outras
MAX_EMBED_DEPTH = 3
MAX_EXCERPT_BYTES = 1024 * 1024
_WIKI_RE = re.compile(r"\[\[([^\[\]\n]+)\]\]")


def file_uri(path):
    return "file://" + urllib.parse.quote(path)


# ---------------------------------------------------------------------------
# regras de renderização
# ---------------------------------------------------------------------------
def _with_line(html_out, token):
    """Põe data-line no primeiro elemento: usado para marcar trechos alterados no git."""
    if token.map:
        return html_out.replace(">", f' data-line="{token.map[0]}-{token.map[1]}">', 1)
    return html_out


def _highlight(code, lang, _attrs):
    if not lang:
        return ""  # sem linguagem: markdown-it gera <pre><code> padrão
    try:
        lexer = get_lexer_by_name(lang)
    except ClassNotFound:
        return ""
    body = pyg_highlight(code, lexer, _FORMATTER)
    return f'<pre class="hl" data-lang="{html.escape(lang)}"><code>{body}</code></pre>\n'


def _fence(self, tokens, idx, options, env):
    token = tokens[idx]
    lang = token.info.strip().split()[0].lower() if token.info.strip() else ""
    if lang == "mermaid":
        env["mermaid"] = True
        out = f'<pre class="mermaid">{html.escape(token.content)}</pre>\n'
    else:
        out = self.fence_default(tokens, idx, options, env)
    return _with_line(out, token)


def parse_front_matter(raw):
    if not yaml:
        return None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def tags_from_front_matter(data):
    tags = []
    for key in TAG_KEYS:
        v = (data or {}).get(key)
        if isinstance(v, str):
            tags += [t.strip().lstrip("#") for t in re.split(r"[,\s]+", v) if t.strip()]
        elif isinstance(v, (list, tuple)):
            tags += [str(t).strip().lstrip("#") for t in v if str(t).strip()]
    return list(dict.fromkeys(tags))


def _front_matter(self, tokens, idx, options, env):
    raw = tokens[idx].content
    data = parse_front_matter(raw)
    if not data:
        return _with_line(f'<pre class="frontmatter-raw"><code>{html.escape(raw)}</code></pre>\n', tokens[idx])
    rows = []
    for k, v in data.items():
        if str(k).lower() in TAG_KEYS:
            cell = " ".join(
                f'<a class="tag" href="mdview://tag/{urllib.parse.quote(t)}">#{html.escape(t)}</a>'
                for t in tags_from_front_matter({k: v})
            )
        else:
            if isinstance(v, (list, tuple)):
                v = ", ".join(str(x) for x in v)
            cell = html.escape(str(v))
        rows.append(f"<tr><th>{html.escape(str(k))}</th><td>{cell}</td></tr>")
    return _with_line(f'<table class="frontmatter"><tbody>{"".join(rows)}</tbody></table>\n', tokens[idx])


def split_wikilink(content):
    """'nota#Título|apelido' → ('nota', 'Título', 'apelido')."""
    target, _, alias = content.partition("|")
    name, _, heading = target.partition("#")
    return name.strip(), heading.strip(), alias.strip()


def _wikilink_rule(state, silent):
    pos = state.pos
    if not state.src.startswith("[[", pos):
        return False
    end = state.src.find("]]", pos + 2)
    if end < 0:
        return False
    content = state.src[pos + 2:end]
    if not content.strip() or "\n" in content or "[" in content:
        return False
    if not silent:
        token = state.push("wikilink", "", 0)
        token.content = content
    state.pos = end + 2
    return True


def _wikilink_render(self, tokens, idx, options, env):
    name, heading, alias = split_wikilink(tokens[idx].content)
    label = html.escape(alias or (f"{name} › {heading}" if name and heading else name or heading))
    resolve = env.get("resolve")
    if not name:  # [[#Título]] aponta para o próprio documento
        return f'<a class="wikilink" href="#{html.escape(slugify(heading))}">{label}</a>'
    target = resolve(name, env.get("path")) if resolve else None
    if not target:
        if not resolve or name.lower().endswith(ATTACH_EXT):
            return f'<a class="wikilink missing" title="Arquivo não encontrado">{label}</a>'
        return (f'<a class="wikilink missing" data-new="{html.escape(name)}" '
                f'title="Esta nota ainda não existe: clique para criar">{label}</a>')
    href = file_uri(target) + (f"#{urllib.parse.quote(slugify(heading))}" if heading else "")
    return f'<a class="wikilink" href="{href}">{label}</a>'


# ---------- ![[nota]], ![[nota#Título]] e ![[imagem.png|300]] ----------
def _embed_rule(state, silent):
    if not state.src.startswith("![[", state.pos):
        return False
    state.pos += 1
    if not _wikilink_rule(state, silent):
        state.pos -= 1
        return False
    if not silent:
        state.tokens[-1].type = "embed"
    return True


def _embed_blocks(state):
    """Um parágrafo só com ![[...]] vira bloco: o conteúdo da nota não cabe dentro de um <p>."""
    out, toks, i = [], state.tokens, 0
    while i < len(toks):
        kids = toks[i + 1].children or [] if toks[i].type == "paragraph_open" else []
        embeds = [c for c in kids if c.type == "embed"]
        if embeds and all(c.type in ("embed", "softbreak", "hardbreak") or (c.type == "text" and not c.content.strip())
                          for c in kids):
            for c in embeds:
                c.type, c.block, c.map, c.level = "embed_block", True, toks[i].map, toks[i].level
                out.append(c)
            i += 3
        else:
            out.append(toks[i])
            i += 1
    state.tokens = out


def _embed_image(content, env):
    name, _heading, alias = split_wikilink(content)
    if not name.lower().endswith(IMAGE_EXT):
        return None
    resolve = env.get("resolve")
    target = resolve(name, env.get("path")) if resolve else None
    if not target:
        return f'<a class="wikilink missing" title="Imagem não encontrada">{html.escape(name)}</a>'
    size = re.fullmatch(r"(\d{1,4})(?:x\d{1,4})?", alias)
    attr = f' width="{size.group(1)}"' if size else ""
    return f'<img src="{html.escape(file_uri(target))}" alt="{html.escape("" if size else alias or name)}"{attr}>'


def _embed_inline(self, tokens, idx, options, env):
    return _embed_image(tokens[idx].content, env) or _wikilink_render(self, tokens, idx, options, env)


def _embed_block(self, tokens, idx, options, env):
    img = _embed_image(tokens[idx].content, env)
    if img:
        return _with_line(f"<p>{img}</p>\n", tokens[idx])
    link = _wikilink_render(self, tokens, idx, options, env)
    name, heading, _alias = split_wikilink(tokens[idx].content)
    resolve, shared = env.get("resolve"), env.get("shared")
    target = (resolve(name, env.get("path")) if resolve else None) if name else env.get("path")
    stack = env.get("stack", ())
    note = ""
    if target and shared is not None and not target.lower().endswith(ATTACH_EXT):
        key = (target, slugify(heading) if heading else "")
        shared["files"].add(target)
        if key in stack or (target, "") in stack[1:] or (not heading and target == env.get("path")):
            note = "esta nota já está aberta acima"
        elif len(stack) > MAX_EMBED_DEPTH or shared["count"] >= MAX_EMBEDS:
            note = "embutidas demais: abra a nota para ver"
        else:
            shared["count"] += 1
            part = excerpt(target, resolve, heading, shared=shared, stack=stack + (key,))
            if part is None:
                note = "título não encontrado" if heading else "não consegui ler a nota"
            else:
                return _with_line(f'<div class="embed"><div class="embed-title">{link}</div>\n{part}</div>\n',
                                  tokens[idx])
    note = f' <span class="embed-note">({note})</span>' if note else ""
    return _with_line(f"<p>{link}{note}</p>\n", tokens[idx])


def _shared():
    """O que as notas embutidas somam à página: quantas são, quais arquivos e se há fórmulas ou diagramas."""
    return {"count": 0, "files": set(), "math": False, "mermaid": False}


def excerpt(path, resolve=None, heading="", budget=None, shared=None, stack=()):
    """HTML de uma nota (ou só da seção `heading`) para mostrar dentro de outra; None se não der.

    budget: para depois de mais ou menos tantas letras, sem cortar um bloco no meio.
    """
    try:
        if os.path.getsize(path) > MAX_EXCERPT_BYTES:
            return None
        text, _ = read_text(path)
    except OSError:
        return None
    shared = shared if shared is not None else _shared()
    env = {"path": path, "resolve": resolve, "shared": shared, "stack": stack or ((path, ""),)}
    tokens = [t for t in _MD.parse(text, env) if t.type != "front_matter"]
    if heading:
        slug = slugify(heading)
        start = next((i for i, t in enumerate(tokens) if t.type == "heading_open" and t.attrGet("id") == slug), None)
        if start is None:
            return None
        end = next((i for i in range(start + 1, len(tokens)) if tokens[i].type == "heading_open"
                    and tokens[i].level <= tokens[start].level and tokens[i].tag <= tokens[start].tag), len(tokens))
        tokens = [t for t in tokens[start:end]]
        foot = next((i for i, t in enumerate(tokens) if t.type == "footnote_block_open"), None)
        tokens = tokens[:foot]
    more = False
    if budget:
        used, depth = 0, 0
        for i, t in enumerate(tokens):
            depth += t.nesting
            used += len(t.content)
            if depth == 0 and used >= budget and i + 1 < len(tokens):
                tokens, more = tokens[:i + 1], True
                break
    shared["math"] = shared["math"] or _has(tokens, MATH_TYPES)
    body = _alerts(_MD.renderer.render(tokens, _MD.options, env))
    shared["mermaid"] = shared["mermaid"] or bool(env.get("mermaid"))
    # as linhas e os ids são da outra nota: não podem se misturar com os da página
    body = re.sub(r' (?:data-line|id)="[^"]*"', "", body)
    body = body.replace('href="#', f'href="{html.escape(file_uri(path))}#')
    body = absolutize(body, file_uri(os.path.dirname(path)) + "/")
    return body + ("<p class='embed-note'>…</p>" if more else "")


def _line_attrs(state):
    """Marca blocos com as linhas de origem (para as marcas do git)."""
    for t in state.tokens:
        if t.map and t.nesting == 1 and t.type != "front_matter":
            t.attrSet("data-line", f"{t.map[0]}-{t.map[1]}")


def _build():
    md = MarkdownIt("gfm-like", {"highlight": _highlight, "html": True})
    md.use(front_matter_plugin)
    md.use(footnote_plugin)
    md.use(tasklists_plugin, enabled=True)  # clicáveis: o viewer.js salva no arquivo
    md.use(dollarmath_plugin, allow_space=False, allow_digits=False, double_inline=True)  # "R$50 e R$60" não vira fórmula
    md.use(anchors_plugin, min_level=1, max_level=6)
    md.use(deflist_plugin)
    md.inline.ruler.before("link", "wikilink", _wikilink_rule)
    md.inline.ruler.before("link", "embed", _embed_rule)
    md.core.ruler.push("embed_blocks", _embed_blocks)
    md.core.ruler.push("line_attrs", _line_attrs)
    md.renderer.fence_default = md.renderer.rules["fence"]
    md.add_render_rule("fence", _fence)
    md.add_render_rule("front_matter", _front_matter)
    md.add_render_rule("wikilink", _wikilink_render)
    md.add_render_rule("embed", _embed_inline)
    md.add_render_rule("embed_block", _embed_block)
    return md


_MD = _build()

_ALERTS = {
    "NOTE": "Nota",
    "TIP": "Dica",
    "IMPORTANT": "Importante",
    "WARNING": "Atenção",
    "CAUTION": "Cuidado",
}
_ALERT_RE = re.compile(
    r'<blockquote( data-line="[\d-]+")?>\s*<p( data-line="[\d-]+")?>\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*\n?',
    re.I,
)


def _alerts(body):
    def repl(m):
        kind = m.group(3).upper()
        return (
            f'<blockquote class="alert alert-{kind.lower()}"{m.group(1) or ""}>'
            f'<p class="alert-title">{_ALERTS[kind]}</p>\n<p{m.group(2) or ""}>'
        )

    # "[!NOTE]" sozinho na linha deixa um <p></p> vazio logo após o título
    body = _ALERT_RE.sub(repl, body)
    return re.sub(r'</p>\n<p( data-line="[\d-]+")?></p>', "</p>", body)


def _headings(tokens):
    out = []
    for i, t in enumerate(tokens):
        if t.type == "heading_open" and t.attrGet("id"):
            inline = tokens[i + 1]
            text = "".join(c.content for c in (inline.children or []) if c.type in ("text", "code_inline"))
            out.append((int(t.tag[1]), text or inline.content, t.attrGet("id")))
    return out


def _has(tokens, types):
    for t in tokens:
        if t.type in types:
            return True
        if t.children and _has(t.children, types):
            return True
    return False


def _word_count(tokens):
    n = 0
    for t in tokens:
        if t.type == "inline":
            n += len(re.findall(r"\w+", t.content))
    return n


MATH_TYPES = {"math_inline", "math_block", "math_inline_double", "math_block_label"}


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
def read_text(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES + 1)
    return raw[:MAX_BYTES].decode("utf-8", errors="replace"), len(raw) > MAX_BYTES


def render_text(text, path=None, resolve=None, truncated=False):
    """Retorna dict: body, headings [(nível, texto, id)], math, mermaid, words, minutes, tags."""
    shared = _shared()
    env = {"path": path, "resolve": resolve, "shared": shared, "stack": ((path, ""),)}
    tokens = _MD.parse(text, env)
    body = _alerts(_MD.renderer.render(tokens, _MD.options, env))
    if truncated:
        body += "<p class='truncated'>Arquivo muito grande: mostrando só os primeiros 5 MB.</p>"
    tags = []
    for t in tokens:
        if t.type == "front_matter":
            tags = tags_from_front_matter(parse_front_matter(t.content))
    words = _word_count(tokens)
    return {
        "body": body,
        "headings": _headings(tokens),
        "math": _has(tokens, MATH_TYPES) or shared["math"],
        "mermaid": bool(env.get("mermaid")) or shared["mermaid"],
        "embeds": shared["files"],
        "words": words,
        "minutes": max(1, round(words / WORDS_PER_MINUTE)) if words else 0,
        "tags": tags,
    }


def render(path, resolve=None):
    text, truncated = read_text(path)
    return render_text(text, path, resolve, truncated)


def render_slides(text, path=None, resolve=None):
    """Divide o documento em slides nas linhas '---' (fora de blocos de código)."""
    shared = _shared()
    env = {"path": path, "resolve": resolve, "shared": shared, "stack": ((path, ""),)}
    tokens = _MD.parse(text, env)
    chunks, current = [], []
    for t in tokens:
        if t.type == "front_matter":
            continue
        if t.type == "hr" and t.level == 0:
            chunks.append(current)
            current = []
        else:
            current.append(t)
    chunks.append(current)
    slides = [_alerts(_MD.renderer.render(c, _MD.options, env)) for c in chunks if c]
    return {
        "slides": slides or ["<p class='empty'>Documento vazio</p>"],
        "math": _has(tokens, MATH_TYPES) or shared["math"],
        "mermaid": bool(env.get("mermaid")) or shared["mermaid"],
    }


def wikilink_targets(text):
    """Nomes de notas citados como [[nome]] num texto."""
    return [split_wikilink(m.group(1))[0] for m in _WIKI_RE.finditer(text)]


_REL_ATTR_RE = re.compile(r'(<(?:a|img|source|video|audio)\b[^>]*?\s(?:href|src))="([^"]*)"', re.I)


def absolutize(body, base_url):
    """Links e imagens relativos viram absolutos (para documentos abertos de uma URL)."""
    def repl(m):
        url = html.unescape(m.group(2))
        if not url or url.startswith("#") or re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
            return m.group(0)
        return f'{m.group(1)}="{html.escape(urllib.parse.urljoin(base_url, url))}"'
    return _REL_ATTR_RE.sub(repl, body)


def pygments_css():
    def defs(style, prefix):
        css = HtmlFormatter(style=style).get_style_defs(prefix)
        # tira o fundo do bloco e a linha destacada: as cores de fundo vêm do nosso tema
        return "\n".join(
            ln for ln in css.splitlines() if ln.startswith(prefix + " .") and not ln.startswith(prefix + " .hll ")
        )

    light = defs("default", ".hl")
    dark_forced = defs("github-dark", ":root[data-theme=dark] .hl")
    dark_auto = defs("github-dark", ":root:not([data-theme=light]) .hl")
    return f"{light}\n{dark_forced}\n@media (prefers-color-scheme: dark) {{\n{dark_auto}\n}}\n"
