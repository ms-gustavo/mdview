"""Índice das notas de uma pasta: resolve [[wikilinks]], acha backlinks e lista tags."""
import os
import re
import time
import urllib.parse

import render

MAX_FILES = 20000
MAX_WALK_SECONDS = 2.0
MAX_FILE_BYTES = 2 * 1024 * 1024
_MD_LINK_RE = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")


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
        self._files = None
        self._by_stem = None
        self._tags = None

    def invalidate(self):
        self._files = self._by_stem = self._tags = None

    @property
    def files(self):
        if self._files is None:
            self._files = list_markdown(self.root, self.ignored, self.exts)
            self._by_stem = {}
            for p in self._files:
                self._by_stem.setdefault(_stem(p), []).append(p)
        return self._files

    # ---------- wikilinks ----------
    def resolve(self, name, from_path=None):
        """[[nome]] → caminho. Aceita 'pasta/nome', com ou sem extensão."""
        name = name.strip()
        if not name:
            return None
        base_dir = os.path.dirname(from_path) if from_path else self.root
        if "/" in name or name.lower().endswith(self.exts):
            for base in (base_dir, self.root):
                cand = os.path.normpath(os.path.join(base, name))
                for c in (cand, *(cand + e for e in self.exts)):
                    if os.path.isfile(c):
                        return c
        self.files  # garante o índice
        cands = self._by_stem.get(_stem(name + ".md") if not name.lower().endswith(self.exts) else _stem(name), [])
        if "/" in name:
            suffix = os.sep + name.lower().strip("/")
            cands = [c for c in cands if os.path.splitext(c)[0].lower().endswith(suffix)] or cands
        if not cands:
            return None
        if len(cands) == 1:
            return cands[0]
        # várias notas com o mesmo nome: a mais próxima de quem cita
        return max(cands, key=lambda c: (len(os.path.commonpath([c, base_dir])), -len(c)))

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

    # ---------- tags ----------
    def tags(self):
        """{tag: [arquivos]} a partir do front matter."""
        if self._tags is None:
            tags = {}
            for p in list(self.files):
                try:
                    with open(p, encoding="utf-8", errors="replace") as f:
                        head = f.read(8192)
                except OSError:
                    continue
                if not head.startswith("---"):
                    continue
                end = head.find("\n---", 3)
                if end < 0:
                    continue
                data = render.parse_front_matter(head[3:end])
                for t in render.tags_from_front_matter(data):
                    tags.setdefault(t, []).append(p)
            self._tags = tags
        return self._tags
