"""Janela de busca genérica: arquivos, comandos, títulos, tags, commits e busca de texto em todos os .md."""
import os
import threading

from gi.repository import Gdk, GLib, Gtk, Pango

from textfold import fold, nfc

MAX_SHOWN = 200
MAX_RESULTS = 300
MAX_FILE_BYTES = 2 * 1024 * 1024


def fuzzy_score(query, text):
    """Subsequência: todas as letras da busca aparecem em ordem. Maior = melhor."""
    q = fold(query).replace(" ", "")
    s = fold(text)
    pos, prev, score = -1, -2, 0
    for ch in q:
        pos = s.find(ch, pos + 1)
        if pos < 0:
            return None
        score += 3 if pos == prev + 1 else 1
        prev = pos
    base = os.path.basename(s)
    if q in base:
        score += 10
        if base.startswith(q):
            score += 5
    elif q in s:
        score += 6
    return score - len(s) * 0.01


class Item:
    __slots__ = ("title", "subtitle", "payload", "text", "markup")

    def __init__(self, title, subtitle="", payload=None, text=None, markup=False):
        self.title, self.subtitle, self.payload = title, subtitle, payload
        self.text = text if text is not None else title
        self.markup = markup  # title/subtitle já são markup Pango


class Palette(Gtk.Window):
    """items: lista de Item (busca fuzzy) | content_files: lista de arquivos (busca de texto, em thread)."""

    def __init__(self, parent, on_choose, items=None, placeholder="Buscar…", content_files=None,
                 root=None, keep_order=False, empty_text="Nada encontrado", query_fn=None, initial="",
                 hint=""):
        super().__init__(transient_for=parent, modal=True, destroy_with_parent=True,
                         type_hint=Gdk.WindowTypeHint.DIALOG, decorated=False)
        self.on_choose = on_choose
        self.items = items or []
        self.content_files = content_files
        self.root = root
        self.keep_order = keep_order
        self.empty_text = empty_text
        self.query_fn = query_fn    # texto → lista de Item (filtro próprio, sem busca fuzzy)
        self.hint = hint
        self.generation = 0
        self.debounce = None

        w, h = parent.get_size()
        self.set_default_size(min(720, w - 80), min(520, h - 120))
        self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=10)
        self.entry = Gtk.SearchEntry(placeholder_text=placeholder)
        self.entry.connect("search-changed", self.on_changed)
        self.entry.connect("activate", lambda *_: self.choose_selected())
        self.entry.connect("key-press-event", self.on_entry_key)
        box.pack_start(self.entry, False, False, 0)

        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        self.listbox.connect("row-activated", lambda _lb, row: self.choose(row))
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroller.add(self.listbox)
        box.pack_start(self.scroller, True, True, 0)

        self.status = Gtk.Label(xalign=0)
        self.status.get_style_context().add_class("dim-label")
        box.pack_start(self.status, False, False, 0)

        frame = Gtk.Frame()
        frame.add(box)
        self.add(frame)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", self.on_destroy)

        if initial:
            self.entry.set_text(initial)
        self.on_changed(self.entry)
        self.show_all()
        self.entry.grab_focus()
        if initial:
            self.entry.set_position(-1)

    # ---------- resultados ----------
    def clear(self):
        for child in self.listbox.get_children():
            self.listbox.remove(child)

    def add_row(self, item):
        row = Gtk.ListBoxRow()
        row.payload = item.payload
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=6)
        t = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        s = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        if item.markup:
            t.set_markup(item.title)
            s.set_markup(item.subtitle)
        else:
            t.set_markup(f"<b>{GLib.markup_escape_text(item.title)}</b>")
            s.set_text(item.subtitle)
        s.get_style_context().add_class("dim-label")
        v.pack_start(t, False, False, 0)
        if item.subtitle:
            v.pack_start(s, False, False, 0)
        row.add(v)
        self.listbox.add(row)
        row.show_all()

    def on_changed(self, entry):
        if self.query_fn is not None:
            self.show_query(entry.get_text())
        elif self.content_files is None:
            self.filter_items(entry.get_text())
        else:
            if self.debounce:
                GLib.source_remove(self.debounce)
            self.debounce = GLib.timeout_add(250, self.start_content_search)

    def show_query(self, text):
        self.clear()
        items = self.query_fn(text)
        for it in items[:MAX_SHOWN]:
            self.add_row(it)
        n = len(items)
        msg = f"{n} nota{'s' if n != 1 else ''}" if n else self.empty_text
        self.status.set_text(f"{msg}    ·    {self.hint}" if self.hint else msg)
        self.select_first()

    def filter_items(self, query):
        self.clear()
        if query.strip():
            scored = []
            for i, it in enumerate(self.items):
                sc = fuzzy_score(query, it.text)
                if sc is not None:
                    scored.append((i if self.keep_order else -sc, it))
            scored.sort(key=lambda x: x[0])
            matches = [it for _, it in scored[:MAX_SHOWN]]
        else:
            matches = self.items[:MAX_SHOWN]
        for it in matches:
            self.add_row(it)
        self.status.set_text(f"{len(matches)} de {len(self.items)}" if self.items else self.empty_text)
        self.select_first()

    def start_content_search(self):
        self.debounce = None
        query = self.entry.get_text().strip()
        self.generation += 1
        gen = self.generation
        self.clear()
        if len(query) < 2:
            self.status.set_text("Digite pelo menos 2 letras")
            return False
        self.status.set_text("Buscando…")
        threading.Thread(target=self.content_worker, args=(query, gen, list(self.content_files)),
                         daemon=True).start()
        return False

    def content_worker(self, query, gen, files):
        q = fold(query)
        results, nfiles = [], 0
        for p in files:
            if gen != self.generation:
                return
            try:
                if os.path.getsize(p) > MAX_FILE_BYTES:
                    continue
                with open(p, encoding="utf-8", errors="replace") as f:
                    hit = False
                    for n, line in enumerate(f, 1):
                        if q in fold(line):
                            results.append((p, n, nfc(line.strip())))
                            hit = True
                            if len(results) >= MAX_RESULTS:
                                break
                    nfiles += hit
            except OSError:
                continue
            if len(results) >= MAX_RESULTS:
                break
        GLib.idle_add(self.show_content_results, query, gen, results, nfiles)

    def show_content_results(self, query, gen, results, nfiles):
        if gen != self.generation:
            return False
        self.clear()
        size = len(fold(query))
        for p, n, line in results:
            i = fold(line).find(fold(query))
            start = max(0, i - 60)
            snippet = line[start:i + size + 120]
            j = i - start
            snip = (GLib.markup_escape_text(snippet[:j]) + "<b>" + GLib.markup_escape_text(snippet[j:j + size])
                    + "</b>" + GLib.markup_escape_text(snippet[j + size:]))
            rel = os.path.relpath(p, self.root) if self.root else p
            title = f"{GLib.markup_escape_text(rel)} <span alpha='60%'>:{n}</span>"
            self.add_row(Item(title, snip, (p, line[i:i + size]), markup=True))
        extra = " (limite atingido)" if len(results) >= MAX_RESULTS else ""
        self.status.set_text(f"{len(results)} ocorrências em {nfiles} arquivos{extra}")
        self.select_first()
        return False

    # ---------- navegação ----------
    def select_first(self):
        row = self.listbox.get_row_at_index(0)
        if row:
            self.listbox.select_row(row)

    def move(self, delta):
        row = self.listbox.get_selected_row()
        idx = (row.get_index() if row else -1) + delta
        target = self.listbox.get_row_at_index(max(0, idx))
        if target:
            self.listbox.select_row(target)
            alloc = target.get_allocation()
            adj = self.scroller.get_vadjustment()
            if alloc.y >= 0:
                if alloc.y < adj.get_value():
                    adj.set_value(alloc.y)
                elif alloc.y + alloc.height > adj.get_value() + adj.get_page_size():
                    adj.set_value(alloc.y + alloc.height - adj.get_page_size())

    def on_entry_key(self, _w, ev):
        key = Gdk.keyval_name(ev.keyval)
        if key in ("Down", "Up", "Page_Down", "Page_Up"):
            self.move({"Down": 1, "Up": -1, "Page_Down": 8, "Page_Up": -8}[key])
            return True
        return False

    def on_destroy(self, *_):
        """Fechou (Esc, escolha ou janela-mãe): para o debounce e descarta a busca em andamento."""
        self.generation += 1
        if self.debounce:
            GLib.source_remove(self.debounce)
            self.debounce = None

    def on_key(self, _w, ev):
        if Gdk.keyval_name(ev.keyval) == "Escape":
            self.destroy()
            return True
        return False

    def choose_selected(self):
        row = self.listbox.get_selected_row() or self.listbox.get_row_at_index(0)
        if row:
            self.choose(row)

    def choose(self, row):
        payload = row.payload
        self.generation += 1
        self.destroy()
        GLib.idle_add(lambda: (self.on_choose(payload), False)[1])
