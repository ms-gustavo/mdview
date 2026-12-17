"""Janela com o grafo das notas: quem cita quem, a partir de [[wikilinks]] e links para .md."""
import json
import os
import threading

from gi.repository import Gdk, GLib, Gtk, WebKit2

import docview
from docview import PageGuard, build_page

GRAPH_JS = docview._read_asset("graph.js")
LOCAL_DEPTH = 2


class GraphWindow(Gtk.Window):
    def __init__(self, app):
        super().__init__(title="Grafo das notas — mdview")
        self.app = app
        self.set_transient_for(app)
        self.set_default_size(1000, 720)
        self.data = None
        self.gen = 0

        header = Gtk.HeaderBar(show_close_button=True, title="Grafo das notas")
        self.set_titlebar(header)
        box = Gtk.Box(spacing=6)
        box.pack_start(Gtk.Label(label="Só ao redor da nota aberta"), False, False, 0)
        self.local = Gtk.Switch(active=False, valign=Gtk.Align.CENTER)
        self.local.connect("notify::active", lambda *_: self.render())
        box.pack_start(self.local, False, False, 0)
        header.pack_start(box)
        center = Gtk.Button(label="Centralizar na nota", tooltip_text="Centraliza o grafo na nota aberta")
        center.connect("clicked", lambda *_: self.web.evaluate_javascript("window.mdviewGraphCenter()", -1, None, None, None, None))
        header.pack_end(center)

        ucm = WebKit2.UserContentManager()
        ucm.register_script_message_handler("mdview")
        ucm.connect("script-message-received::mdview", self.on_message)
        self.web = WebKit2.WebView.new_with_user_content_manager(ucm)
        self.guard = PageGuard(self.web)
        self.web.connect("decide-policy", self.on_policy)
        self.add(self.web)
        self.connect("destroy", self.on_destroy)
        self.connect("key-press-event", lambda _w, ev: Gdk.keyval_name(ev.keyval) == "Escape" and (self.destroy() or True))
        self.show_all()
        self.load()

    def current_path(self):
        doc = self.app.active
        return doc.path if doc else None

    def load(self):
        """Lê as ligações em segundo plano (pode levar um tempo em pastas grandes)."""
        self.gen += 1
        gen, index = self.gen, self.app.index
        self.show_message("Montando o grafo…")

        def work():
            result = index.graph(cancelled=lambda: gen != self.gen)
            if result is not None:
                GLib.idle_add(self.loaded, gen, result)

        threading.Thread(target=work, daemon=True).start()

    def loaded(self, gen, result):
        if gen != self.gen:
            return False
        self.data = result
        self.render()
        return False

    def show_message(self, text):
        self.guard.load(build_page(f"<p class='empty'>{text}</p>", self.app.cfg["theme"]), "file:///")

    def render(self):
        if not self.data:
            return
        files, edges = self.data
        cur = self.current_path()
        if self.local.get_active():
            if not cur or cur not in files:
                self.show_message("Abra uma nota desta pasta para ver as ligações dela")
                return
            adj = {}
            for a, b in edges:
                adj.setdefault(a, set()).add(b)
                adj.setdefault(b, set()).add(a)
            keep, frontier = {cur}, {cur}
            for _ in range(LOCAL_DEPTH):
                frontier = {n for f in frontier for n in adj.get(f, ())} - keep
                keep |= frontier
            files = [f for f in files if f in keep]
            edges = [(a, b) for a, b in edges if a in keep and b in keep]
        idx = {p: i for i, p in enumerate(files)}
        root = self.app.root
        nodes = [{"path": p, "label": os.path.splitext(os.path.basename(p))[0],
                  "rel": os.path.relpath(p, root), "current": p == cur} for p in files]
        data = {"nodes": nodes, "links": [[idx[a], idx[b]] for a, b in edges]}
        if not nodes:
            self.show_message("Nenhuma nota nesta pasta")
            return
        page = build_page('<canvas id="graph"></canvas><div id="hud"></div>', self.app.cfg["theme"],
                          {"graph": data}, html_class="graph", width="full", extra_script=GRAPH_JS)
        self.guard.load(page, "file:///")

    def follow(self, path):
        """A nota aberta mudou: destaca no grafo (no modo local, redesenha ao redor dela)."""
        if self.local.get_active():
            self.render()
        else:
            self.web.evaluate_javascript(f"window.mdviewGraphCurrent && window.mdviewGraphCurrent({json.dumps(path)})",
                                         -1, None, None, None, None)

    def on_message(self, _ucm, result):
        try:
            value = result.get_js_value() if hasattr(result, "get_js_value") else result
            msg = json.loads(value.to_string())
        except Exception:  # noqa: BLE001
            return
        if msg.get("type") == "open" and msg.get("path"):
            self.app.open_file(msg["path"], where="tab" if msg.get("tab") else "here")

    def on_policy(self, _web, decision, kind):
        if kind != WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            return False
        if not self.guard.allow(decision.get_navigation_action()):
            decision.ignore()
            return True
        return False

    def on_destroy(self, *_):
        self.gen += 1
        if getattr(self.app, "graph_window", None) is self:
            self.app.graph_window = None
