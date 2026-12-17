"""Uma aba de documento: página WebKit, busca no documento, histórico, monitor de arquivo e barra de status."""
import base64
import html
import json
import os
import re
import secrets
import urllib.parse

from gi.repository import Gdk, Gio, GLib, Gtk, Pango, WebKit2

import gitinfo
import highlights
import remote
import render

MD_EXT = (".md", ".markdown", ".mdown", ".mkd")
_TASK_RE = re.compile(r"^(\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])")
ASSETS = render.ASSETS
TEXT_WIDTHS = {"narrow": "720px", "normal": "880px", "wide": "1120px", "full": "none"}


def file_uri(path):
    return Gio.File.new_for_path(path).get_uri()


def pretty(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def _read_asset(name):
    with open(os.path.join(ASSETS, name), encoding="utf-8") as f:
        return f.read()


STYLE = _read_asset("style.css") + "\n" + render.pygments_css()
SCRIPT = _read_asset("viewer.js")
KATEX_CSS = file_uri(os.path.join(ASSETS, "vendor/katex/katex.min.css"))
KATEX_JS = file_uri(os.path.join(ASSETS, "vendor/katex/katex.min.js"))
MERMAID_JS = file_uri(os.path.join(ASSETS, "vendor/mermaid/mermaid.min.js"))


def build_page(body, theme="auto", state=None, math=False, mermaid=False, html_class="", width="normal",
               extra_script=""):
    attrs = f' data-theme="{theme}"' if theme in ("light", "dark") else ""
    if html_class:
        attrs += f' class="{html_class}"'
    attrs += f' style="--maxw: {TEXT_WIDTHS.get(width, "880px")}"'
    # Só os scripts do app levam o nonce: <script>, onerror=… e afins vindos do .md não rodam.
    nonce = secrets.token_urlsafe(16)
    csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline' file: data:; "
           "img-src * data: file: blob:; media-src * data: file:; font-src file: data:; form-action 'none'")
    head = [f'<meta http-equiv="Content-Security-Policy" content="{csp}">', f"<style>{STYLE}</style>"]
    if math:
        head.append(f'<link rel="stylesheet" href="{KATEX_CSS}"><script nonce="{nonce}" src="{KATEX_JS}"></script>')
    if mermaid:
        head.append(f'<script nonce="{nonce}" src="{MERMAID_JS}"></script>')
    st = json.dumps(dict(state or {}, theme=theme)).replace("<", "\\u003c")
    return (
        f"<!doctype html><html{attrs}><head><meta charset='utf-8'>{''.join(head)}</head>"
        f"<body>{body}<script nonce=\"{nonce}\">window.__mdview={st};</script>"
        f"<script nonce=\"{nonce}\">{SCRIPT}</script>"
        + (f"<script nonce=\"{nonce}\">{extra_script}</script>" if extra_script else "")
        + "</body></html>"
    )


def katex_inline_css():
    """CSS do KaTeX com as fontes embutidas (para o HTML exportado funcionar fora do app)."""
    folder = os.path.join(ASSETS, "vendor/katex")
    css = _read_asset("vendor/katex/katex.min.css")

    def font(m):
        name = m.group(1)
        if not name.endswith(".woff2"):
            return "url()"
        try:
            with open(os.path.join(folder, "fonts", name), "rb") as f:
                return "url(data:font/woff2;base64," + base64.b64encode(f.read()).decode() + ")"
        except OSError:
            return "url()"

    css = re.sub(r"url\(fonts/([^)]+)\)", font, css)
    return re.sub(r",\s*url\(\)\s*format\(\"(?:woff|truetype)\"\)", "", css)


# ---------------------------------------------------------------------------
# links e navegação
# ---------------------------------------------------------------------------
SAFE_SCHEMES = ("http", "https", "mailto")
RUNNABLE_EXT = (".desktop", ".sh", ".bash", ".zsh", ".run", ".appimage", ".bin", ".exe", ".bat", ".cmd",
                ".com", ".jar", ".msi", ".deb", ".rpm", ".py", ".pl", ".rb")


class PageGuard:
    """Deixa o WebView carregar só a página que o app montou; o resto (meta refresh, location=…) é barrado."""

    def __init__(self, web):
        self.web = web
        self.base = None
        self.pending = []  # cargas pedidas pelo app e ainda não liberadas (duas seguidas não se atropelam)

    def load(self, page, base):
        self.base = base
        self.pending = (self.pending + [base])[-2:]
        self.web.load_html(page, base)

    def allow(self, action):
        """Navegação que não é clique em link: só a carga que o próprio app pediu."""
        uri = action.get_request().get_uri()
        if uri in self.pending:
            self.pending.remove(uri)
            return True
        return False


def open_external(uri, parent=None):
    """Abre um link que não é nota: web e email direto; arquivo executável mostra a pasta; resto pergunta."""
    scheme = (GLib.uri_parse_scheme(uri) or "").lower()
    if scheme in SAFE_SCHEMES:
        _launch(uri, parent)
    elif scheme == "file":
        path = Gio.File.new_for_uri(uri).get_path() or ""
        if not os.path.exists(path):
            _launch(uri, parent)  # o próprio GIO avisa que não existe
        elif os.path.isfile(path) and (path.lower().endswith(RUNNABLE_EXT) or os.access(path, os.X_OK)):
            _launch(file_uri(os.path.dirname(path)), parent)  # nunca executa: só mostra onde está
        else:
            _launch(uri, parent)  # imagens, PDFs… → app padrão
    elif scheme in ("javascript", "data", "about", "blob", ""):
        return
    else:
        dlg = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.NONE, text="Abrir este link em outro aplicativo?")
        dlg.format_secondary_text(uri if len(uri) <= 300 else uri[:300] + "…")
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Abrir", Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.CANCEL)
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        if ok:
            _launch(uri, parent)


def _launch(uri, parent):
    try:
        Gio.AppInfo.launch_default_for_uri(uri, None)
    except GLib.Error as e:
        if parent is not None and hasattr(parent, "toast"):
            parent.toast(f"Não consegui abrir: {e.message}")


EMPTY_MSG = "Escolha um arquivo .md na barra lateral  ·  Ctrl+P para buscar  ·  F1 mostra os atalhos"


class TabLabel(Gtk.EventBox):
    """Título da aba com botão de fechar; clique do meio também fecha."""

    def __init__(self, doc):
        super().__init__(visible_window=False)
        self.doc = doc
        self.text = "Nova aba"
        box = Gtk.Box(spacing=4)
        self.icon = Gtk.Image.new_from_icon_name("document-open-recent-symbolic", Gtk.IconSize.MENU)
        self.icon.set_no_show_all(True)
        self.label = Gtk.Label(label="Nova aba", ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=26,
                               width_chars=8)
        close = Gtk.Button(relief=Gtk.ReliefStyle.NONE, focus_on_click=False, tooltip_text="Fechar aba (Ctrl+W)")
        close.add(Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU))
        close.connect("clicked", lambda *_: doc.app.close_tab(doc))
        box.pack_start(self.icon, False, False, 0)
        box.pack_start(self.label, True, True, 0)
        box.pack_start(close, False, False, 0)
        self.add(box)
        self.connect("button-press-event", self.on_press)
        self.show_all()

    def on_press(self, _w, ev):
        if ev.button == 2:
            self.doc.app.close_tab(self.doc)
            return True
        return False

    def set_text(self, text, tooltip=None, snapshot=False):
        self.text = text
        self.label.set_text(text)
        self.label.set_width_chars(min(len(text), 26))  # sem isso o GTK encolhe o título para "…"
        self.set_tooltip_text(tooltip)
        self.icon.set_visible(snapshot)


class DocView(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app = app
        self.path = None
        self.snapshot = None        # versão antiga do git: {"text", "path", "commit", "date", "subject"}
        self.history, self.hidx = [], -1
        self.monitor = None
        self.pending_find = None
        self.headings = []
        self.info = {}
        self.tab_label = TabLabel(self)

        ucm = WebKit2.UserContentManager()
        ucm.register_script_message_handler("mdview")
        ucm.connect("script-message-received::mdview", self.on_js_message)
        self.web = WebKit2.WebView.new_with_user_content_manager(ucm)
        self.web.get_settings().set_enable_developer_extras(True)  # botão direito → Inspecionar
        self.web.set_zoom_level(app.cfg["zoom"])
        self.guard = PageGuard(self.web)
        self.web.connect("decide-policy", self.on_policy)
        self.web.connect("load-changed", self.on_load_changed)
        self.web.connect("button-press-event", self.on_mouse_button)
        self.web.connect("focus-in-event", lambda *_: app.set_active(self) and False)

        # ---- busca no documento ----
        self.find = self.web.get_find_controller()
        self.find.connect("counted-matches", lambda _f, n: self.find_label.set_text(f"{n} encontrados"))
        self.find.connect("failed-to-find-text", lambda *_: self.find_label.set_text("Nada encontrado"))
        self.find_entry = Gtk.SearchEntry(width_chars=22)
        self.find_entry.connect("search-changed", self.on_find_changed)
        self.find_entry.connect("activate", lambda *_: self.find.search_next())
        self.find_entry.connect("key-press-event", self.on_find_key)
        self.find_entry.connect("stop-search", lambda *_: self.hide_find())
        self.find_label = Gtk.Label()
        self.find_label.get_style_context().add_class("dim-label")
        fbox = Gtk.Box(spacing=6)
        fbox.pack_start(self.find_entry, False, False, 0)
        for icon, tip, cb in (("go-up-symbolic", "Anterior (Shift+Enter)", lambda *_: self.find.search_previous()),
                              ("go-down-symbolic", "Próximo (Enter)", lambda *_: self.find.search_next())):
            b = Gtk.Button(tooltip_text=tip)
            b.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
            b.connect("clicked", cb)
            fbox.pack_start(b, False, False, 0)
        fbox.pack_start(self.find_label, False, False, 6)
        self.findbar = Gtk.SearchBar(show_close_button=True)
        self.findbar.add(fbox)
        self.findbar.connect_entry(self.find_entry)
        self.findbar.connect("notify::search-mode-enabled", self.on_findbar_toggled)

        # ---- barra de status ----
        self.status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, margin_start=12, margin_end=12,
                                margin_top=3, margin_bottom=3)
        self.status.get_style_context().add_class("dim-label")
        self.statusbar = Gtk.Box()
        self.statusbar.get_style_context().add_class("mdview-status")
        self.statusbar.pack_start(self.status, True, True, 0)

        self.pack_start(self.findbar, False, False, 0)
        self.pack_start(self.web, True, True, 0)
        self.pack_start(Gtk.Separator(), False, False, 0)
        self.pack_start(self.statusbar, False, False, 0)
        self.show_all()
        self.findbar.set_search_mode(False)
        self.findbar.hide()  # escondida não ocupa largura (senão as duas áreas lado a lado não cabem)
        self.statusbar.set_visible(not app.focus_mode)

    # =====================================================================
    # conteúdo
    # =====================================================================
    def page(self, doc, scroll=0, anchor=None, git=None, marks=None):
        state = {"scroll": scroll, "anchor": anchor, "git": git or [], "readonly": not self.path}
        if marks is not None:
            state["highlights"] = marks
        cfg = self.app.cfg
        return build_page(doc["body"], cfg["theme"], state, doc["math"], doc["mermaid"], width=cfg["text_width"])

    def show_empty(self, msg=EMPTY_MSG):
        self.path = None
        self.snapshot = None
        self.headings = []
        self.info = {}
        self.tab_label.set_text("Nova aba")
        if self.monitor:
            self.monitor.cancel()
            self.monitor = None
        self.guard.load(build_page(f"<p class='empty'>{msg}</p>", self.app.cfg["theme"]), "file:///")
        self.update_status()
        self.app.doc_changed(self, False)

    def open(self, path, push=True, scroll=0, find=None, anchor=None):
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            self.app.toast(f"Arquivo não encontrado: {pretty(path)}")
            return
        try:
            doc = render.render(path, self.app.resolve_wikilink)
        except Exception as e:  # noqa: BLE001 — qualquer erro vira mensagem na página
            doc = {"body": f"<p class='truncated'>Erro ao ler o arquivo: {html.escape(str(e))}</p>",
                   "headings": [], "math": False, "mermaid": False, "words": 0, "minutes": 0, "tags": []}

        changed = path != self.path or self.snapshot is not None
        self.path = path
        self.snapshot = None
        self.pending_find = find
        self.headings = doc["headings"]
        git = gitinfo.changes(path) if self.app.cfg["git_marks"] else None
        self.info = {"words": doc["words"], "minutes": doc["minutes"], "git": git}
        self.tab_label.set_text(os.path.basename(path), pretty(path))
        marks = highlights.for_file(path)
        self.guard.load(self.page(doc, scroll, anchor, git, marks), file_uri(os.path.dirname(path)) + "/")
        if changed:
            if push:
                self.push_history(path)
            self.watch(path)
        self.update_status()
        self.app.doc_changed(self, changed)

    def open_snapshot(self, path, text, commit, date, subject, scroll=0):
        """Mostra uma versão antiga do arquivo (somente leitura, sem monitor)."""
        name = os.path.basename(path)
        self.show_virtual({
            "kind": "git", "path": path, "text": text, "commit": commit,
            "label": f"{name} @ {commit[:7]}", "tooltip": f"{pretty(path)}\n{commit[:7]} · {date} · {subject}",
            "status": f"Versão de {date} ({commit[:7]}): {subject}  ·  somente leitura",
        }, scroll)

    def open_diff(self, path, old_text, new_text, commit, date, subject, scroll=0):
        """O arquivo atual com o que mudou desde uma versão do git marcado no texto."""
        import mddiff
        text, st = mddiff.diff_markdown(old_text, new_text)
        name = os.path.basename(path)
        resumo = ", ".join(f"{n} {label}" for n, label in ((st["add"], "adicionado(s)"), (st["mod"], "alterado(s)"),
                                                          (st["del"], "removido(s)")) if n) or "nenhuma mudança"
        self.show_virtual({
            "kind": "diff", "path": path, "text": text, "commit": commit,
            "label": f"{name} Δ {commit[:7]}", "tooltip": f"{pretty(path)}\nMudanças desde {commit[:7]} · {date} · {subject}",
            "status": f"Mudanças desde {commit[:7]} ({date}): {resumo}  ·  verde entrou, vermelho saiu",
        }, scroll)

    def open_remote(self, url, text, cache_path, scroll=0):
        """Markdown baixado de uma URL (somente leitura)."""
        self.show_virtual({
            "kind": "remote", "path": cache_path, "text": text, "url": url, "commit": "",
            "label": os.path.basename(cache_path), "tooltip": remote.web_url(url),
            "status": f"{remote.web_url(url)}  ·  somente leitura",
        }, scroll)

    def show_virtual(self, snap, scroll=0):
        is_remote = snap["kind"] == "remote"
        doc = render.render_text(snap["text"], None if is_remote else snap["path"],
                                 None if is_remote else self.app.resolve_wikilink)
        if is_remote:
            doc["body"] = render.absolutize(doc["body"], snap["url"])
        self.path = None
        self.snapshot = snap
        self.headings = doc["headings"]
        self.info = {"words": doc["words"], "minutes": doc["minutes"], "git": None}
        if self.monitor:
            self.monitor.cancel()
            self.monitor = None
        self.tab_label.set_text(snap["label"], snap["tooltip"], snapshot=True)
        self.guard.load(self.page(doc, scroll), file_uri(os.path.dirname(snap["path"])) + "/")
        self.update_status()
        self.app.doc_changed(self, True)

    def update_status(self):
        parts = []
        if self.snapshot:
            parts.append(self.snapshot["status"])
        if self.info.get("words"):
            parts.append(f"{self.info['words']:,} palavras".replace(",", ".") + f"  ·  ~{self.info['minutes']} min de leitura")
        git = self.info.get("git")
        if git is not None and self.path:
            n = len(git)
            parts.append("Git: sem mudanças desde o último commit" if n == 0 else
                         f"Git: {n} trecho{'s' if n > 1 else ''} alterado{'s' if n > 1 else ''}")
        if self.path:
            parts.append(pretty(self.path))
        self.status.set_text("    ·    ".join(parts) if parts else "")

    def watch(self, path):
        if self.monitor:
            self.monitor.cancel()
        self.monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.monitor.connect("changed", self.on_file_changed)

    def on_file_changed(self, _mon, _file, _other, event):
        if event in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED):
            self.reload_keep_scroll()

    def reload_keep_scroll(self):
        if not self.path and not self.snapshot:
            self.show_empty()
            return
        path, snap = self.path, self.snapshot

        def done(web, result):
            try:
                y = int(web.evaluate_javascript_finish(result).to_double())
            except Exception:  # noqa: BLE001
                y = 0
            if snap and self.snapshot is snap:
                self.show_virtual(snap, y)
            elif path and self.path == path:
                self.open(path, push=False, scroll=y)

        self.web.evaluate_javascript("window.scrollY", -1, None, None, None, done)

    def on_load_changed(self, _web, event):
        if event == WebKit2.LoadEvent.FINISHED and self.pending_find:
            text, self.pending_find = self.pending_find, None
            self.show_find(text)

    def goto_heading(self, hid):
        self.run_js(f"window.mdviewGoto({json.dumps(hid)})")

    def run_js(self, code):
        self.web.evaluate_javascript(code, -1, None, None, None, None)

    def set_scroll_ratio(self, ratio):
        self.run_js(f"window.mdviewSetScrollRatio && window.mdviewSetScrollRatio({float(ratio)})")

    def on_js_message(self, _ucm, result):
        try:
            value = result.get_js_value() if hasattr(result, "get_js_value") else result
            msg = json.loads(value.to_string())
        except Exception:  # noqa: BLE001
            return
        kind = msg.get("type")
        if kind == "copy":
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(msg.get("text", ""), -1)
            if msg.get("flash"):
                self.app.flash(str(msg["flash"]), self)
        elif kind == "task":
            self.toggle_task(msg.get("line"), bool(msg.get("checked")))
        elif kind == "hl-add" and self.path:
            highlights.add(self.path, msg.get("id", ""), msg.get("text", ""), msg.get("prefix", ""),
                           msg.get("suffix", ""))
            self.app.flash("Trecho destacado (fica só no mdview, o arquivo não muda)", self)
        elif kind == "hl-remove" and self.path:
            highlights.remove(self.path, msg.get("id", ""))
        elif kind == "spy" and self.app.active is self:
            self.app.outline_spy(msg.get("id"))
        elif kind == "scroll":
            self.app.sync_scroll(self, msg.get("ratio", 0))

    def toggle_task(self, line, checked):
        """Marca/desmarca a tarefa "- [ ]" da linha `line` (0-based) direto no arquivo."""
        if not self.path or not isinstance(line, int):
            return
        try:
            if os.path.getsize(self.path) > render.MAX_BYTES:
                raise ValueError("arquivo grande demais")
            with open(self.path, encoding="utf-8", newline="") as f:
                lines = f.read().splitlines(keepends=True)
            m = _TASK_RE.match(lines[line]) if 0 <= line < len(lines) else None
            if not m:
                raise ValueError("não achei a tarefa nessa linha (o arquivo mudou?)")
            lines[line] = m.group(1) + ("x" if checked else " ") + m.group(3) + lines[line][m.end():]
            with open(self.path, "w", encoding="utf-8", newline="") as f:
                f.write("".join(lines))
        except (OSError, ValueError, UnicodeDecodeError) as e:
            self.app.flash(f"Não consegui salvar a tarefa: {e}", self)
            self.reload_keep_scroll()

    def set_zoom(self, level):
        self.web.set_zoom_level(level)

    def cleanup(self):
        if self.monitor:
            self.monitor.cancel()
            self.monitor = None

    # ---------- copiar / exportar ----------
    def copy_rich(self):
        """Copia o documento inteiro com formatação (cola formatado no Docs, Slack, email…)."""
        self.web.execute_editing_command(WebKit2.EDITING_COMMAND_SELECT_ALL)
        self.web.execute_editing_command(WebKit2.EDITING_COMMAND_COPY)
        GLib.timeout_add(100, lambda: (self.run_js("getSelection().removeAllRanges()"), False)[1])

    def export_html(self, out, done):
        js = """(() => {
          const root = document.documentElement.cloneNode(true);
          root.querySelectorAll('script, .copy, .lightbox, .table-tools, .hl-pop').forEach(e => e.remove());
          root.querySelectorAll('.speaking').forEach(e => e.classList.remove('speaking'));
          root.querySelectorAll('[data-line]').forEach(e => e.removeAttribute('data-line'));
          root.querySelectorAll('.git-add, .git-mod, .git-del').forEach(e => e.classList.remove('git-add', 'git-mod', 'git-del'));
          return '<!doctype html>\\n' + root.outerHTML;
        })()"""

        def finished(web, result):
            try:
                page = web.evaluate_javascript_finish(result).to_string()
            except Exception as e:  # noqa: BLE001
                done(False, str(e))
                return
            if KATEX_CSS in page:
                page = re.sub(r'<link rel="stylesheet" href="[^"]*katex\.min\.css">',
                              lambda _m: f"<style>{katex_inline_css()}</style>", page)
            title = os.path.splitext(os.path.basename(self.path or self.snapshot["path"]))[0]
            page = page.replace("<head>", f"<head><title>{html.escape(title)}</title>", 1)
            try:
                with open(out, "w", encoding="utf-8") as f:
                    f.write(page)
                done(True, out)
            except OSError as e:
                done(False, str(e))

        self.web.evaluate_javascript(js, -1, None, None, None, finished)

    # ---------- histórico ----------
    def push_history(self, path):
        if self.hidx >= 0 and self.history[self.hidx] == path:
            return
        del self.history[self.hidx + 1:]
        self.history.append(path)
        self.hidx = len(self.history) - 1

    def go_history(self, delta):
        i = self.hidx + delta
        while 0 <= i < len(self.history):
            if os.path.isfile(self.history[i]):
                self.hidx = i
                self.open(self.history[i], push=False)
                return
            i += delta

    def can_go(self, delta):
        return 0 <= self.hidx + delta < len(self.history)

    def on_mouse_button(self, _w, ev):
        if ev.button in (8, 9):
            self.go_history(-1 if ev.button == 8 else 1)
            return True
        return False

    # ---------- busca no documento ----------
    def show_find(self, text=None):
        self.findbar.show()
        self.findbar.set_search_mode(True)
        if text is not None:
            self.find_entry.set_text(text)
            self.on_find_changed(self.find_entry)
        self.find_entry.grab_focus()

    def hide_find(self):
        self.findbar.set_search_mode(False)

    def find_open(self):
        return self.findbar.get_search_mode()

    def on_findbar_toggled(self, bar, _p):
        if not bar.get_search_mode():
            self.find.search_finish()
            self.find_label.set_text("")
            self.findbar.hide()
            self.web.grab_focus()

    def on_find_changed(self, entry):
        text = entry.get_text()
        if not text:
            self.find.search_finish()
            self.find_label.set_text("")
            return
        opts = WebKit2.FindOptions.CASE_INSENSITIVE | WebKit2.FindOptions.WRAP_AROUND
        self.find.count_matches(text, opts, 9999)
        self.find.search(text, opts, 9999)

    def on_find_key(self, _w, ev):
        if Gdk.keyval_name(ev.keyval) in ("Return", "KP_Enter") and ev.state & Gdk.ModifierType.SHIFT_MASK:
            self.find.search_previous()
            return True
        return False

    # ---------- links ----------
    def on_policy(self, _web, decision, kind):
        if kind != WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            return False
        action = decision.get_navigation_action()
        if action.get_navigation_type() != WebKit2.NavigationType.LINK_CLICKED:
            if not self.guard.allow(action):
                decision.ignore()  # meta refresh, location = … vindos do .md
                return True
            return False
        uri = action.get_request().get_uri()
        decision.ignore()

        mods = action.get_modifiers()
        ctrl = bool(mods & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(mods & Gdk.ModifierType.SHIFT_MASK)
        where = "side" if (ctrl and shift) else "tab" if (ctrl or action.get_mouse_button() == 2) else "here"

        if uri.startswith("mdview://tag/"):
            self.app.show_tag(urllib.parse.unquote(uri[len("mdview://tag/"):]))
            return True
        if (self.snapshot and self.snapshot["kind"] == "remote" and uri.startswith(("http://", "https://"))
                and remote.looks_like_markdown_url(uri.partition("#")[0])):
            self.app.open_url(uri.partition("#")[0], where=where, source=self)
            return True

        target, _, anchor = uri.partition("#")
        anchor = GLib.uri_unescape_string(anchor, None) if anchor else None
        base = self.path or (self.snapshot["path"] if self.snapshot else None)
        here = file_uri(os.path.dirname(base)) + "/" if base else None
        if target.startswith("file://") and target.lower().endswith(MD_EXT):
            path = Gio.File.new_for_uri(target).get_path()
            if path == self.path and anchor and where == "here":
                self.goto_heading(anchor)
            else:
                self.app.open_file(path, where=where, source=self, anchor=anchor)
        elif anchor and target in ("", here, "about:blank"):
            self.goto_heading(anchor)
        elif target.startswith("file://") and os.path.isdir(Gio.File.new_for_uri(target).get_path() or ""):
            self.app.set_root(Gio.File.new_for_uri(target).get_path())
        else:
            open_external(uri, self.get_toplevel())
        return True
