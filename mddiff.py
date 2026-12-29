"""Diff entre duas versões de um Markdown, marcado no próprio texto.

Gera um Markdown novo, com <ins>/<del> nas palavras que mudaram e blocos inteiros
envolvidos em <div class="diff-add|diff-del|diff-mod">, para ser renderizado normalmente.
"""
import difflib
import re

import render

# blocos que não dá para marcar palavra por palavra: entram ou saem inteiros
ATOMIC = {"fence", "code_block", "table_open", "html_block", "math_block", "math_block_label", "hr", "raw",
          "footnote_block_open", "embed_block"}
# início de linha que precisa ficar fora das marcas (lista, título, citação, tarefa)
_PREFIX_RE = re.compile(r"^(\s*(?:>\s*)*(?:(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?|#{1,6}\s+)?)")
# tokens que não podem ser cortados ao meio: código, fórmula, links, wikilinks e tags HTML
_TOKEN_RE = re.compile(r"`[^`\n]*`|\$[^$\n]*\$|!?\[[^\]\n]*\]\([^)\n]*\)|\[\[[^\]\n]*\]\]|<[^>\n]+>|\s+|[^\s`$<\[]+|.")


def _blocks(text):
    """[(tipo, texto do bloco)] dos blocos de primeiro nível, sem perder linhas soltas (notas de rodapé…)."""
    lines = text.splitlines()
    tokens = render._MD.parse(text, {})
    spans = []
    for t in tokens:
        if t.level == 0 and t.map and t.nesting in (0, 1):
            if spans and t.map[0] < spans[-1][2]:
                continue  # já coberto pelo bloco anterior
            spans.append((t.type, t.map[0], t.map[1]))
    out, pos = [], 0
    for kind, start, end in spans:
        if start > pos and any(ln.strip() for ln in lines[pos:start]):
            out.append(("raw", "\n".join(lines[pos:start]).strip("\n")))
        out.append((kind, "\n".join(lines[start:end]).rstrip("\n")))
        pos = max(pos, end)
    if pos < len(lines) and any(ln.strip() for ln in lines[pos:]):
        out.append(("raw", "\n".join(lines[pos:]).strip("\n")))
    return out


def _atomic(kind, src):
    return kind in ATOMIC or "```" in src or "~~~" in src or "$$" in src or re.search(r"^\s*\|", src, re.M)


def _wrap_inline(tag, text):
    """<ins>/<del> em volta do texto, deixando espaços das pontas de fora."""
    if not text.strip():
        return text
    lead = text[:len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    return f"{lead}<{tag}>{text.strip()}</{tag}>{trail}"


def _split_prefix(line):
    m = _PREFIX_RE.match(line)
    return (m.group(1), line[m.end(1):]) if m else ("", line)


def _word_diff(old, new):
    old_pre, old_rest = _split_prefix(old)
    new_pre, new_rest = _split_prefix(new)
    a, b = _TOKEN_RE.findall(old_rest), _TOKEN_RE.findall(new_rest)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            out.append("".join(b[j1:j2]))
            continue
        if i2 > i1:
            out.append(_wrap_inline("del", "".join(a[i1:i2])))
        if j2 > j1:
            out.append(_wrap_inline("ins", "".join(b[j1:j2])))
    return new_pre + "".join(out)


def _whole_line(tag, line):
    pre, rest = _split_prefix(line)
    return pre + _wrap_inline(tag, rest) if rest.strip() else line


def _line_diff(old, new):
    a, b = old.split("\n"), new.split("\n")
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            out += b[j1:j2]
            continue
        olds, news = a[i1:i2], b[j1:j2]
        paired = min(len(olds), len(news)) if op == "replace" else 0
        for k in range(paired):
            out.append(_word_diff(olds[k], news[k]))
        out += [_whole_line("del", ln) for ln in olds[paired:]]
        out += [_whole_line("ins", ln) for ln in news[paired:]]
    return "\n".join(out)


def _box(cls, src):
    # linha em branco depois da <div>: o conteúdo continua sendo Markdown
    return f'<div class="{cls}">\n\n{src}\n\n</div>'


def diff_markdown(old, new):
    """Retorna (markdown marcado, {"add", "del", "mod"} com o número de blocos)."""
    fm_old = fm_new = ""
    a, b = _blocks(old), _blocks(new)
    if a and a[0][0] == "front_matter":
        fm_old = a.pop(0)[1]
    if b and b[0][0] == "front_matter":
        fm_new = b.pop(0)[1]
    stats = {"add": 0, "del": 0, "mod": 0}
    parts = []
    if fm_new:
        parts.append(fm_new)  # precisa ficar no topo para continuar sendo front matter
    if fm_old != fm_new:
        stats["mod"] += 1
        parts.append("> [!NOTE]\n> O front matter mudou nesta versão.")

    sm = difflib.SequenceMatcher(None, [s for _k, s in a], [s for _k, s in b], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            parts += [s for _k, s in b[j1:j2]]
            continue
        olds, news = a[i1:i2], b[j1:j2]
        paired = min(len(olds), len(news)) if op == "replace" else 0
        for k in range(paired):
            (ka, sa), (kb, sb) = olds[k], news[k]
            similar = difflib.SequenceMatcher(None, sa, sb, autojunk=False).quick_ratio() > 0.4
            if ka == kb and similar and not _atomic(ka, sa) and not _atomic(kb, sb):
                parts.append(_box("diff-mod", _line_diff(sa, sb)))
                stats["mod"] += 1
            else:
                parts += [_box("diff-del", sa), _box("diff-add", sb)]
                stats["del"] += 1
                stats["add"] += 1
        for _k, s in olds[paired:]:
            parts.append(_box("diff-del", s))
            stats["del"] += 1
        for _k, s in news[paired:]:
            parts.append(_box("diff-add", s))
            stats["add"] += 1
    return "\n\n".join(parts) + "\n", stats
