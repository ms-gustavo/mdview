"""O que mudou num arquivo enquanto ele está aberto: linhas novas, alteradas e removidas (não depende do git)."""
import difflib

MAX_LINES = 4000   # trecho alterado maior que isso conta como uma mudança só (o diff travaria a janela)
MAX_REMOVED = 400  # letras do texto removido mostradas ao passar o mouse


def split(text):
    """Linhas como o Markdown conta (só \\n, \\r\\n e \\r quebram linha)."""
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _opcodes(a, b):
    """difflib sem o começo e o fim iguais, que num arquivo grande são quase tudo."""
    start, end = 0, 0
    top = min(len(a), len(b))
    while start < top and a[start] == b[start]:
        start += 1
    while end < top - start and a[-1 - end] == b[-1 - end]:
        end += 1
    mid_a, mid_b = a[start:len(a) - end], b[start:len(b) - end]
    if max(len(mid_a), len(mid_b)) > MAX_LINES:
        ops = [("replace", 0, len(mid_a), 0, len(mid_b))]
    else:
        ops = difflib.SequenceMatcher(None, mid_a, mid_b, autojunk=False).get_opcodes()
    out = [("equal", 0, start, 0, start)]
    out += [(op, i1 + start, i2 + start, j1 + start, j2 + start) for op, i1, i2, j1, j2 in ops]
    out.append(("equal", len(a) - end, len(a), len(b) - end, len(b)))
    return out


def changes(old, new):
    """[(tipo, início, fim, texto removido)] com linhas 0-based do texto novo; tipo: add | mod | del."""
    a, b = split(old), split(new)
    out = []
    for op, i1, i2, j1, j2 in _opcodes(a, b):
        if op == "equal":
            continue
        removed = "\n".join(a[i1:i2]).strip()
        while j1 < j2 and not b[j1].strip():
            j1 += 1
        while j2 > j1 and not b[j2 - 1].strip():
            j2 -= 1
        if j1 < j2:
            out.append(("mod" if removed else "add", j1, j2, removed[:MAX_REMOVED]))
        elif removed:
            out.append(("del", j1, j1, removed[:MAX_REMOVED]))
    return out


def map_line(old, new, line):
    """Onde a linha `line` do texto antigo foi parar no texto novo."""
    for op, i1, i2, j1, j2 in _opcodes(split(old), split(new)):
        if i1 <= line < i2:
            return j1 + (line - i1 if op == "equal" else min(line - i1, max(0, j2 - j1 - 1)))
    return line


def with_task(base, shown, line, checked_line):
    """Repete na versão de base uma tarefa marcada pelo próprio app, para ela não aparecer como mudança."""
    a, b = split(shown), split(base)
    for op, i1, i2, j1, _j2 in _opcodes(a, b):
        if op == "equal" and i1 <= line < i2:
            b[j1 + line - i1] = checked_line.rstrip("\r\n")
    return "\n".join(b)
