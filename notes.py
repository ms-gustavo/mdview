"""Índice das notas de uma pasta: resolve [[wikilinks]], acha backlinks e lista tags."""
import os
import re
import shlex
import time
import urllib.parse

import render
import tasks
from textfold import fold

MAX_FILES = 20000
MAX_WALK_SECONDS = 2.0
MAX_FILE_BYTES = 2 * 1024 * 1024
_MD_LINK_RE = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)


def list_markdown(root, ignored, exts):
    out, start = [], time.monotonic()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in ignored)
        for fn in filenames:
            if fn.lower().endswith(exts) and not fn.startswith("."):
                out.append(os.path.join(dirpath, fn))
        if len(out) >= MAX_FILES or time.monotonic() - start > MAX_WALK_SECONDS:
            break
    return out


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0].lower()


class NoteIndex:
    def __init__(self, root, ignored, exts):
        self.root, self.ignored, self.exts = root, ignored, exts
        self._index = None      # (arquivos, {nome: [caminhos]}), trocado de uma vez só
        self._tag_cache = {}    # caminho → (mtime, tamanho, tags)
        self._task_cache = {}   # caminho → (mtime, tamanho, tarefas)
        self._attach = None     # {nome do anexo: [caminhos]}

    def invalidate(self):
        # backlinks/tags rodam em thread: elas seguem com o índice que já pegaram, nunca veem um None no meio
        self._index = None
        self._attach = None

    def _snapshot(self):
        index = self._index
        if index is None:
            files = list_markdown(self.root, self.ignored, self.exts)
            by_stem = {}
            for p in files:
                by_stem.setdefault(_stem(p), []).append(p)
            index = self._index = (files, by_stem)
        return index

    @property
    def files(self):
        return self._snapshot()[0]

    # ---------- wikilinks ----------
    def resolve(self, name, from_path=None):
        """[[nome]] → caminho. Aceita 'pasta/nome', com ou sem extensão."""
        name = name.strip()
        if not name:
            return None
        base_dir = os.path.dirname(from_path) if from_path else self.root
        if name.lower().endswith(render.ATTACH_EXT):
            return self._resolve_attachment(name, base_dir)
        if "/" in name or name.lower().endswith(self.exts):
            for base in (base_dir, self.root):
                cand = os.path.normpath(os.path.join(base, name))
                for c in (cand, *(cand + e for e in self.exts)):
                    if os.path.isfile(c):
                        return c
        cands = self._snapshot()[1].get(_stem(name + ".md") if not name.lower().endswith(self.exts) else _stem(name), [])
        if "/" in name:
            suffix = os.sep + name.lower().strip("/")
            cands = [c for c in cands if os.path.splitext(c)[0].lower().endswith(suffix)] or cands
        if not cands:
            return None
        if len(cands) == 1:
            return cands[0]
        # várias notas com o mesmo nome: a mais próxima de quem cita
        return max(cands, key=lambda c: (len(os.path.commonpath([c, base_dir])), -len(c)))

    def _resolve_attachment(self, name, base_dir):
        """Imagem ou outro anexo: ao lado da nota, na raiz ou em qualquer pasta, pelo nome."""
        for base in (base_dir, self.root):
            cand = os.path.normpath(os.path.join(base, name))
            if os.path.isfile(cand):
                return cand
        found = self._attach
        if found is None:
            found = {}
            for p in list_markdown(self.root, self.ignored, render.ATTACH_EXT):
                found.setdefault(os.path.basename(p).lower(), []).append(p)
            self._attach = found
        cands = [c for c in found.get(os.path.basename(name).lower(), [])
                 if c.lower().endswith(os.sep + name.lower().strip("/"))]
        return max(cands, key=lambda c: (len(os.path.commonpath([c, base_dir])), -len(c)), default=None)

    # ---------- tarefas ----------
    def tasks(self, cancelled=lambda: False):
        """[(arquivo, linha 0-based, feita?, linha original)] de todas as notas. Relê só as que mudaram."""
        out, cache = [], {}
        for p in sorted(self.files, key=lambda p: os.path.relpath(p, self.root).lower()):
            if cancelled():
                return None
            try:
                st = os.stat(p)
                hit = self._task_cache.get(p)
                if not hit or hit[:2] != (st.st_mtime_ns, st.st_size):
                    if st.st_size > MAX_FILE_BYTES:
                        continue
                    hit = (st.st_mtime_ns, st.st_size, tasks.find(render.read_text(p)[0]))
            except OSError:
                continue
            cache[p] = hit
            out += [(p, n, done, line) for n, done, line in hit[2]]
        self._task_cache = cache
        return out

    # ---------- backlinks ----------
    def links_from(self, text, from_path):
        """Caminhos citados num texto, por [[wikilink]] ou [link](arquivo.md)."""
        out = []
        for name in render.wikilink_targets(text):
            if name:
                out.append(self.resolve(name, from_path))
        for m in _MD_LINK_RE.finditer(text):
            href = m.group(1)
            if "://" in href and not href.startswith("file://"):
                continue
            href = urllib.parse.unquote(href.split("#")[0].replace("file://", ""))
            if href.lower().endswith(self.exts):
                out.append(os.path.normpath(os.path.join(os.path.dirname(from_path), href)))
        return out

    def backlinks(self, target, cancelled=lambda: False):
        """[(arquivo, nº da linha, linha)] das notas que apontam para target."""
        results = []
        stem = _stem(target)
        name = os.path.basename(target).lower()
        for p in list(self.files):
            if cancelled():
                return None
            if p == target:
                continue
            try:
                if os.path.getsize(p) > MAX_FILE_BYTES:
                    continue
                with open(p, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            low = text.lower()
            if stem not in low and name not in low:  # filtro rápido antes de analisar
                continue
            for n, line in enumerate(text.splitlines(), 1):
                l_low = line.lower()
                if (stem in l_low or name in l_low) and target in self.links_from(line, p):
                    results.append((p, n, line.strip()))
        return results

    # ---------- front matter e tags ----------
    def meta(self):
        """{arquivo: dict do front matter}. Relê só as notas que mudaram desde a última vez."""
        out, cache = {}, {}
        for p in list(self.files):
            try:
                st = os.stat(p)
            except OSError:
                continue
            hit = self._tag_cache.get(p)
            if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
                data = hit[2]
            else:
                data = self._read_front_matter(p)
            cache[p] = (st.st_mtime_ns, st.st_size, data)
            out[p] = data
        self._tag_cache = cache
        return out

    def tags(self):
        """{tag: [arquivos]} a partir do front matter."""
        tags = {}
        for p, data in self.meta().items():
            for t in render.tags_from_front_matter(data):
                tags.setdefault(t, []).append(p)
        return tags

    @staticmethod
    def _read_front_matter(path):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                head = f.read(8192)
        except OSError:
            return {}
        if not head.startswith("---"):
            return {}
        end = head.find("\n---", 3)
        if end < 0:
            return {}
        return render.parse_front_matter(head[3:end]) or {}

    def query(self, text):
        """Filtra notas: 'tag:ct status:aberto -status:fechado #ideia texto'.

        chave:valor compara com o front matter (contém, sem diferenciar maiúsculas nem acentos), tag: e #tag olham as tags,
        '-' na frente nega e o resto procura no nome do arquivo. Retorna [(arquivo, front matter)].
        """
        try:
            words = shlex.split(text)
        except ValueError:
            words = text.split()
        conds, free = [], []
        for w in words:
            neg = w.startswith("-") and len(w) > 1
            body = w[1:] if neg else w
            if body.startswith("#") and len(body) > 1:
                conds.append((neg, "tag", fold(body[1:])))
            elif ":" in body and not body.startswith(":"):
                k, _, v = body.partition(":")
                conds.append((neg, fold(k), fold(v)))
            else:
                free.append(fold(w))
        out = []
        for p, data in self.meta().items():
            lowered = {fold(str(k)): v for k, v in (data or {}).items()}
            ok = all(f in fold(os.path.relpath(p, self.root)) for f in free)
            for neg, key, val in conds:
                if not ok:
                    break
                ok = _matches(lowered, data, key, val) != neg
            if ok:
                out.append((p, data or {}))
        out.sort(key=lambda x: os.path.relpath(x[0], self.root).lower())
        return out

    # ---------- links quebrados e grafo ----------
    def _scan(self, path):
        """[(nº da linha, linha, alvo, caminho resolvido ou None, tipo)] dos links de uma nota, fora de código."""
        try:
            if os.path.getsize(path) > MAX_FILE_BYTES:
                return []
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            return []
        out, fence = [], None
        for n, line in enumerate(lines, 1):
            m = _FENCE_RE.match(line)
            if m:
                fence = None if fence == m.group(1) else (fence or m.group(1))
                continue
            if fence:
                continue
            clean = _INLINE_CODE_RE.sub("", line)
            if "[" not in clean:
                continue
            for name in render.wikilink_targets(clean):
                if name:
                    out.append((n, line.strip(), name, self.resolve(name, path), "nota"))
            for m in _MD_LINK_RE.finditer(clean):
                href = m.group(1)
                if href.startswith("#") or (_SCHEME_RE.match(href) and not href.startswith("file://")):
                    continue
                rel = urllib.parse.unquote(href.split("#")[0].split("?")[0].replace("file://", ""))
                if not rel:
                    continue
                target = rel if os.path.isabs(rel) else os.path.normpath(os.path.join(os.path.dirname(path), rel))
                opening = clean.rfind("[", 0, m.start())
                is_img = opening > 0 and clean[opening - 1] == "!"
                out.append((n, line.strip(), href, target if os.path.exists(target) else None,
                            "imagem" if is_img else "arquivo"))
        return out

    def broken_links(self, cancelled=lambda: False):
        """[(arquivo, nº da linha, linha, alvo, tipo)] dos links que não levam a lugar nenhum."""
        out = []
        for p in list(self.files):
            if cancelled():
                return None
            for n, line, target, resolved, kind in self._scan(p):
                if resolved is None:
                    out.append((p, n, line, target, kind))
        return out

    def graph(self, cancelled=lambda: False):
        """(arquivos, [(origem, destino)]) com as ligações entre as notas da pasta."""
        files = list(self.files)
        known = set(files)
        edges = set()
        for p in files:
            if cancelled():
                return None
            for _n, _line, _t, resolved, _k in self._scan(p):
                if resolved and resolved != p and resolved in known:
                    edges.add(tuple(sorted((p, resolved))))  # sem direção: A→B e B→A viram uma ligação só
        return files, sorted(edges)


def _matches(lowered, data, key, val):
    """Uma condição chave:valor do filtro."""
    if key in ("tag", "tags"):
        tags = [fold(t) for t in render.tags_from_front_matter(data)]
        return any(val in t for t in tags) if val else bool(tags)
    if key not in lowered:
        return False
    v = lowered[key]
    if not val:
        return v not in (None, "", [], {})  # "status:" = tem o campo preenchido
    items = v if isinstance(v, (list, tuple)) else [v]
    return any(val in fold(str(x)) for x in items)
