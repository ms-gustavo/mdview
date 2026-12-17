"""Janela "Novidades": o que mudou no mdview, a partir dos commits da main."""
import html

from gi.repository import Gdk, Gtk, WebKit2

import render
import updater
from docview import PageGuard, build_page, open_external


def changelog_markdown(since=None):
    rows = updater.changelog(since=since)
    h, d = updater.version()
    out = ["# Novidades do mdview", ""]
    if h:
        out.append(f"Versão em uso: `{h}` de {d}. O app se atualiza sozinho pela branch `main`.")
    if since and any(r["new"] for r in rows):
        n = sum(r["new"] for r in rows)
        out.append(f"\n> [!TIP]\n> {n} novidade{'s' if n > 1 else ''} desde a última vez que você abriu.")
    if not rows:
        out.append("\nSem histórico disponível: esta cópia não está num repositório git.")
    last_date = None
    for r in rows:
        if r["date"] != last_date:
            out += ["", f"## {r['date']}"]
            last_date = r["date"]
        badge = ' <span class="badge-new">novo</span>' if r["new"] else ""
        out += ["", f"### {html.escape(r['subject'])}{badge}", "", f"<small>`{r['hash']}`</small>"]
        if r["body"]:
            out += ["", r["body"]]
    return "\n".join(out) + "\n"


class ChangelogWindow(Gtk.Window):
    def __init__(self, app, since=None):
        super().__init__(title="Novidades — mdview")
        self.set_transient_for(app)
        self.set_default_size(820, 760)
        self.app = app
        doc = render.render_text(changelog_markdown(since))
        page = build_page(doc["body"], app.cfg["theme"], {"readonly": True})
        self.web = WebKit2.WebView()
        self.web.set_zoom_level(app.cfg["zoom"])
        self.guard = PageGuard(self.web)
        self.web.connect("decide-policy", self.on_policy)
        self.add(self.web)
        self.connect("key-press-event", lambda _w, ev: ev.keyval == Gdk.KEY_Escape and (self.destroy() or True))
        self.guard.load(page, "file:///")
        self.show_all()

    def on_policy(self, _web, decision, kind):
        if kind != WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            return False
        action = decision.get_navigation_action()
        if action.get_navigation_type() != WebKit2.NavigationType.LINK_CLICKED:
            if not self.guard.allow(action):
                decision.ignore()
                return True
            return False
        decision.ignore()
        uri = action.get_request().get_uri()
        if not uri.startswith(("file://", "about:")):
            open_external(uri, self)
        return True
