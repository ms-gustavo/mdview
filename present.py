"""Modo apresentação: o documento vira slides (separados por ---) numa janela em tela cheia."""
import json
import os

from gi.repository import Gtk, WebKit2

import render
from docview import PageGuard, build_page, file_uri, open_external


class Presenter(Gtk.Window):
    def __init__(self, app, path=None, text=None):
        super().__init__(title="Apresentação — mdview")
        self.set_transient_for(app)
        self.set_default_size(1280, 800)
        if text is None:
            text, _ = render.read_text(path)
        deck = render.render_slides(text, path, app.resolve_wikilink)
        body = "".join(f'<section class="slide">{s}</section>' for s in deck["slides"])
        page = build_page(body, app.cfg["theme"], {"present": True}, deck["math"], deck["mermaid"],
                          html_class="present", width="full")

        ucm = WebKit2.UserContentManager()
        ucm.register_script_message_handler("mdview")
        ucm.connect("script-message-received::mdview", self.on_message)
        self.web = WebKit2.WebView.new_with_user_content_manager(ucm)
        self.guard = PageGuard(self.web)
        self.web.connect("decide-policy", self.on_policy)
        self.add(self.web)
        base = file_uri(os.path.dirname(path)) + "/" if path else "file:///"
        self.guard.load(page, base)
        self.show_all()
        self.fullscreen()
        self.web.grab_focus()

    def on_message(self, _ucm, result):
        try:
            value = result.get_js_value() if hasattr(result, "get_js_value") else result
            msg = json.loads(value.to_string())
        except Exception:  # noqa: BLE001
            return
        if msg.get("type") == "exit":
            self.destroy()

    def on_policy(self, _web, decision, kind):
        if kind != WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            return False
        action = decision.get_navigation_action()
        if action.get_navigation_type() != WebKit2.NavigationType.LINK_CLICKED:
            if not self.guard.allow(action):
                decision.ignore()
                return True
            return False
        uri = action.get_request().get_uri()
        decision.ignore()
        if uri.startswith(("file://", "mdview://")):
            return True  # na apresentação, links locais não navegam
        open_external(uri, self.get_transient_for())
        return True
