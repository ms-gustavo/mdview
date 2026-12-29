#!/usr/bin/python3
"""mdview — leitor de Markdown para Ubuntu (GTK3 + WebKit2), com abas e visão lado a lado."""
# Usa o Python do sistema de propósito: pyenv/conda/asdf/uv não enxergam o PyGObject do apt.
import os
import sys

# Quando aberto pelo gerenciador de arquivos não há terminal: manda erros para um log.
if not sys.stderr or not sys.stderr.isatty():
    _log = os.path.expanduser("~/.cache/mdview.log")
    os.makedirs(os.path.dirname(_log), exist_ok=True)
    sys.stderr = open(_log, "a", buffering=1)

import html  # noqa: E402
import json  # noqa: E402
import shlex  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("WebKit2", "4.1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, WebKit2  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import commands as cmds  # noqa: E402
import config  # noqa: E402
import gitinfo  # noqa: E402
import highlights  # noqa: E402
import remote  # noqa: E402
import speech  # noqa: E402
import voice  # noqa: E402
import tasks  # noqa: E402
import updater  # noqa: E402
from changelog import ChangelogWindow  # noqa: E402
from docview import MD_EXT, DocView, file_uri, pretty  # noqa: E402
from graph import GraphWindow  # noqa: E402
from notes import NoteIndex  # noqa: E402
from palette import Item, Palette  # noqa: E402
from present import Presenter  # noqa: E402
import render  # noqa: E402

IGNORED_DIRS = {"node_modules", "__pycache__"}
ICON_SVG = os.path.join(os.path.dirname(os.path.realpath(__file__)), "assets", "icon", "mdview.svg")
ICON_PNG = os.path.join(os.path.dirname(ICON_SVG), "mdview-512.png")


def load_logo(size):
    """Logo como pixbuf: SVG se o sistema tiver o leitor de SVG, senão o PNG."""
    for path in (ICON_SVG, ICON_PNG):
        try:
            return GdkPixbuf.Pixbuf.new_from_file_at_size(path, size, size)
        except GLib.Error:
            continue
    return None
UPDATE_EVERY_SECONDS = 6 * 60 * 60
EDITORS = ["code", "codium", "gnome-text-editor", "gedit", "kate", "mousepad", "xed", "pluma"]

APP_CSS = b"""
notebook.mdview-inactive > header tab label { color: alpha(currentColor, 0.45); }
notebook.mdview-inactive > header tab:checked { box-shadow: none; }
notebook > header tab { padding: 2px 4px 2px 10px; }
notebook > header tab button { padding: 0; min-height: 20px; min-width: 20px; }
.mdview-status label { font-size: 0.85em; }
.mdview-live { background: alpha(@theme_selected_bg_color, 0.18); padding: 2px 6px 2px 0; }
.mdview-live button { padding: 2px 8px; min-height: 22px; }
stackswitcher.mdview-switcher > button.text-button { min-width: 0; padding-left: 6px; padding-right: 6px; }
.mdview-task-done { text-decoration: line-through; opacity: 0.55; }
.mdview-links-title { font-weight: bold; padding: 8px 10px 4px; }
"""


def project_root(path):
    """Pasta do arquivo, ou a raiz do repositório git que o contém (sem subir além da home)."""
    folder = os.path.dirname(os.path.abspath(path))
    home = os.path.expanduser("~")
    d = folder
    while d != home and d != os.path.dirname(d):
        if os.path.exists(os.path.join(d, ".git")):
            return d
        d = os.path.dirname(d)
    return folder


def is_url(text):
    return text.lower().startswith(("http://", "https://", "github.com/", "www.github.com/"))


def gtk_theme_exists(name):
    if name == "Adwaita":
        return True
    dirs = [os.path.expanduser("~/.themes"), os.path.expanduser("~/.local/share/themes"), "/usr/share/themes"]
    return any(os.path.isdir(os.path.join(d, name, "gtk-3.0")) for d in dirs)


# colunas das árvores
ICON, NAME, PATH, IS_DIR = range(4)
O_TITLE, O_ID = range(2)
MAX_TASK_ROWS = 500


class Viewer(Gtk.Window):
    def __init__(self, application, target=None, cwd=None):
        super().__init__(application=application)
        self.cwd = cwd or os.getcwd()
        self.cfg = config.load()
        self.root = None
        self.active = None          # DocView da aba em foco
        self.dir_monitors = {}
        self.tree_refresh_id = None
        self.norm_id = None
        self.outline_index = {}
        self.spy_lock = False
        self.restoring = False
        self.closed_tabs = []       # para Ctrl+Shift+T
        self.focus_mode = False
        self.pre_focus = None
        self.index = None           # NoteIndex da pasta raiz
        self.links_gen = 0
        self.tasks_gen = 0
        self.tasks_shown = None     # o que está na lista: evita remontar sem mudança
        self.tasks_kept = set()     # marcadas agora: continuam visíveis até sair da aba
        self.tasks_timer = None
        self.updating = False
        self.reader = None          # leitura em voz alta em andamento: (DocView, speech.Reader)
        self.voice_installer = None  # download da voz Faber em andamento
        self.graph_window = None

        provider = Gtk.CssProvider()
        provider.load_from_data(APP_CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.orig_gtk_theme = Gtk.Settings.get_default().get_property("gtk-theme-name") or "Adwaita"
        self.set_default_size(self.cfg["width"], self.cfg["height"])
        if self.cfg["maximized"]:
            self.maximize()

        self.build_actions()
        self.build_header()
        self.build_body()
        self.apply_theme(self.cfg["theme"], rerender=False)

        self.connect("key-press-event", self.on_key)
        self.connect("delete-event", self.on_close)
        self.connect("focus-in-event", lambda *_: self.schedule_tasks() and False)

        self.start(target)

    # =====================================================================
    # construção da interface
    # =====================================================================
    def build_actions(self):
        self.actions = Gio.SimpleActionGroup()
        self.insert_action_group("win", self.actions)
        self.handlers = {
            "commands": self.palette_commands,
            "shortcuts": self.show_shortcuts,
            "focus": self.toggle_focus,
            "quit": self.close,
            "quick-open": self.palette_files,
            "search-all": self.palette_content,
            "tags": self.palette_tags,
            "filter": self.palette_filter,
            "graph": self.show_graph,
            "broken-links": self.broken_links,
            "open-url": self.ask_url,
            "read-aloud": self.toggle_read_aloud,
            "voice-faber": lambda: self.set_voice("faber"),
            "voice-system": lambda: self.set_voice("system"),
            "highlights": self.palette_highlights,
            "git-compare": self.git_compare,
            "changelog": self.show_changelog,
            "open-file": lambda: self.choose(folder=False),
            "open-folder": lambda: self.choose(folder=True),
            "go-up": self.go_up,
            "refresh": self.refresh,
            "find": lambda: self.active and self.active.show_find(),
            "goto-heading": self.palette_headings,
            "back": lambda: self.go_history(-1),
            "forward": lambda: self.go_history(1),
            "editor": self.open_in_editor,
            "copy-rich": self.copy_rich,
            "pdf": self.export_pdf,
            "html": self.export_html,
            "present": self.present,
            "new-tab": lambda: self.new_tab().show_empty(),
            "close-tab": lambda: self.active and self.close_tab(self.active),
            "reopen-tab": self.reopen_closed,
            "next-tab": lambda: self.cycle_tab(1),
            "prev-tab": lambda: self.cycle_tab(-1),
            "split": self.toggle_split,
            "sync-scroll": lambda: self.set_sync(not self.cfg["sync_scroll"]),
            "live-next": lambda: self.active and self.active.live_go(1),
            "live-prev": lambda: self.active and self.active.live_go(-1),
            "live-seen": lambda: self.active and self.active.live_seen(),
            "live-marks": lambda: self.set_live_marks(not self.cfg["live_marks"]),
            "git-marks": lambda: self.set_git_marks(not self.cfg["git_marks"]),
            "git-history": self.git_history,
            "sidebar": lambda: self.btn_side.set_active(not self.btn_side.get_active()),
            "tab-files": lambda: self.show_sidebar_tab("files"),
            "tab-outline": lambda: self.show_sidebar_tab("outline"),
            "tab-links": lambda: self.show_sidebar_tab("links"),
            "tab-tasks": lambda: self.show_sidebar_tab("tasks"),
            "link-preview": lambda: self.set_link_preview(not self.cfg["link_preview"]),
            "zoom-in": lambda: self.set_zoom(self.cfg["zoom"] + 0.1),
            "zoom-out": lambda: self.set_zoom(self.cfg["zoom"] - 0.1),
            "zoom-reset": lambda: self.set_zoom(1.0),
            "theme-auto": lambda: self.apply_theme("auto"),
            "theme-light": lambda: self.apply_theme("light"),
            "theme-dark": lambda: self.apply_theme("dark"),
            "width-narrow": lambda: self.set_text_width("narrow"),
            "width-normal": lambda: self.set_text_width("normal"),
            "width-wide": lambda: self.set_text_width("wide"),
            "width-full": lambda: self.set_text_width("full"),
            "check-updates": lambda: self.check_updates(manual=True),
            "about": self.show_about,
        }

        def act(name, cb, param=None):
            a = Gio.SimpleAction.new(name, param)
            a.connect("activate", cb)
            self.actions.add_action(a)

        act("cmd", lambda _a, v: self.run_command(v.get_string()), GLib.VariantType.new("s"))
        act("open-path", lambda _a, v: self.open_path(v.get_string()), GLib.VariantType.new("s"))
        act("clear-recent", lambda *_: self.clear_recent())

        def stateful(name, vtype, value, cb):
            a = Gio.SimpleAction.new_stateful(name, GLib.VariantType.new(vtype) if vtype else None, value)
            a.connect("activate", cb)
            self.actions.add_action(a)
            return a

        self.theme_action = stateful("theme", "s", GLib.Variant("s", self.cfg["theme"]),
                                     lambda a, v: self.apply_theme(v.get_string()))
        self.width_action = stateful("width", "s", GLib.Variant("s", self.cfg["text_width"]),
                                     lambda a, v: self.set_text_width(v.get_string()))
        self.fav_action = stateful("fav", None, GLib.Variant("b", False), lambda *_: self.toggle_favorite())
        self.sync_action = stateful("sync", None, GLib.Variant("b", self.cfg["sync_scroll"]),
                                    lambda *_: self.set_sync(not self.cfg["sync_scroll"]))
        self.git_action = stateful("gitmarks", None, GLib.Variant("b", self.cfg["git_marks"]),
                                   lambda *_: self.set_git_marks(not self.cfg["git_marks"]))
        self.live_action = stateful("livemarks", None, GLib.Variant("b", self.cfg["live_marks"]),
                                    lambda *_: self.set_live_marks(not self.cfg["live_marks"]))
        self.preview_action = stateful("linkpreview", None, GLib.Variant("b", self.cfg["link_preview"]),
                                       lambda *_: self.set_link_preview(not self.cfg["link_preview"]))
        self.voice_action = stateful("voice", "s", GLib.Variant("s", self.cfg["speech_voice"] or "system"),
                                     lambda a, v: self.set_voice(v.get_string()))
        self.autoupdate_action = stateful("autoupdate", None, GLib.Variant("b", self.cfg["auto_update"]),
                                          lambda *_: self.set_auto_update(not self.cfg["auto_update"]))

    def run_command(self, cid):
        handler = self.handlers.get(cid)
        if handler:
            handler()

    def icon_button(self, icon, tip, cb, toggle=False):
        b = Gtk.ToggleButton() if toggle else Gtk.Button()
        b.set_tooltip_text(tip)
        b.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
        b.connect("toggled" if toggle else "clicked", cb)
        return b

    def build_header(self):
        self.header = Gtk.HeaderBar(show_close_button=True, title="mdview")
        self.set_titlebar(self.header)

        self.btn_side = self.icon_button("sidebar-show-symbolic", "Barra lateral (Ctrl+B)",
                                         lambda b: self.sidebar.set_visible(b.get_active()), toggle=True)
        self.header.pack_start(self.btn_side)

        nav = Gtk.Box()
        nav.get_style_context().add_class("linked")
        self.btn_back = self.icon_button("go-previous-symbolic", "Voltar (Alt+←)", lambda *_: self.go_history(-1))
        self.btn_fwd = self.icon_button("go-next-symbolic", "Avançar (Alt+→)", lambda *_: self.go_history(1))
        nav.add(self.btn_back)
        nav.add(self.btn_fwd)
        self.header.pack_start(nav)
        self.header.pack_start(self.icon_button("go-up-symbolic", "Pasta acima (Alt+↑)", lambda *_: self.go_up()))

        self.menu_button = Gtk.MenuButton(tooltip_text="Menu")
        self.menu_button.add(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
        self.menu_button.set_use_popover(True)
        self.header.pack_end(self.menu_button)
        self.header.pack_end(self.icon_button("document-edit-symbolic", "Abrir no editor (Ctrl+E)",
                                              lambda *_: self.open_in_editor()))
        self.btn_split = self.icon_button("view-dual-symbolic", "Lado a lado (Ctrl+\\)",
                                          lambda *_: self.toggle_split())
        self.header.pack_end(self.btn_split)
        self.header.pack_end(self.icon_button("system-search-symbolic", "Buscar arquivo (Ctrl+P)",
                                              lambda *_: self.palette_files()))
        self.rebuild_menu()

    def rebuild_menu(self):
        def cmd_item(menu, cid, text=None):
            acc = cmds.label(cid)
            item = Gio.MenuItem.new(f"{text or cmds.title(cid)}" + (f"   ({acc})" if acc else ""), None)
            item.set_action_and_target_value("win.cmd", GLib.Variant("s", cid))
            menu.append_item(item)

        def radio(menu, action, label, value):
            item = Gio.MenuItem.new(label, None)
            item.set_action_and_target_value(action, GLib.Variant("s", value))
            menu.append_item(item)

        menu = Gio.Menu()

        sec = Gio.Menu()
        cmd_item(sec, "commands")
        cmd_item(sec, "shortcuts", "Atalhos")
        menu.append_section(None, sec)

        sec = Gio.Menu()
        cmd_item(sec, "new-tab")
        cmd_item(sec, "split", "Lado a lado")
        sec.append("Rolagem sincronizada", "win.sync")
        menu.append_section(None, sec)

        sec = Gio.Menu()
        cmd_item(sec, "open-file")
        cmd_item(sec, "open-folder")
        cmd_item(sec, "quick-open", "Buscar arquivo")
        cmd_item(sec, "search-all", "Buscar em todos os .md")
        cmd_item(sec, "filter", "Filtrar notas (tag, status…)")
        cmd_item(sec, "open-url", "Abrir de uma URL…")
        menu.append_section(None, sec)

        sec = Gio.Menu()
        cmd_item(sec, "graph")
        cmd_item(sec, "broken-links", "Links quebrados")
        cmd_item(sec, "highlights", "Meus destaques")
        menu.append_section(None, sec)

        sec = Gio.Menu()
        favs = Gio.Menu()
        for p in self.cfg["favorites"]:
            item = Gio.MenuItem.new(pretty(p), None)
            item.set_action_and_target_value("win.open-path", GLib.Variant("s", p))
            favs.append_item(item)
        fav_toggle = Gio.Menu()
        fav_toggle.append("Pasta atual nos favoritos", "win.fav")
        favs.append_section(None, fav_toggle)
        sec.append_submenu("Favoritos", favs)

        recent = Gio.Menu()
        for p in self.cfg["recent"]:
            item = Gio.MenuItem.new(f"{os.path.basename(p)}  —  {pretty(os.path.dirname(p))}", None)
            item.set_action_and_target_value("win.open-path", GLib.Variant("s", p))
            recent.append_item(item)
        if self.cfg["recent"]:
            clear = Gio.Menu()
            clear.append("Limpar recentes", "win.clear-recent")
            recent.append_section(None, clear)
        sec.append_submenu("Recentes", recent)
        menu.append_section(None, sec)

        sec = Gio.Menu()
        cmd_item(sec, "editor")
        cmd_item(sec, "copy-rich")
        cmd_item(sec, "pdf")
        cmd_item(sec, "html")
        cmd_item(sec, "present", "Apresentar como slides")
        cmd_item(sec, "read-aloud", "Ler em voz alta")
        voices = Gio.Menu()
        radio(voices, "win.voice", "Faber (neural)", "faber")
        radio(voices, "win.voice", "A do Ubuntu", "system")
        sec.append_submenu("Voz da leitura", voices)
        menu.append_section(None, sec)

        sec = Gio.Menu()
        git = Gio.Menu()
        git.append("Destacar mudanças não commitadas", "win.gitmarks")
        cmd_item(git, "git-history", "Histórico do arquivo…")
        cmd_item(git, "git-compare", "Comparar com uma versão…")
        sec.append_submenu("Git", git)
        view = Gio.Menu()
        themes = Gio.Menu()
        for label, val in (("Automático", "auto"), ("Claro", "light"), ("Escuro", "dark")):
            radio(themes, "win.theme", label, val)
        view.append_section("Tema", themes)
        widths = Gio.Menu()
        for label, val in (("Estreita", "narrow"), ("Normal", "normal"), ("Larga", "wide"), ("Tela toda", "full")):
            radio(widths, "win.width", label, val)
        view.append_section("Largura do texto", widths)
        live = Gio.Menu()
        live.append("Destacar mudanças ao vivo", "win.livemarks")
        live.append("Prévia ao parar o mouse num link", "win.linkpreview")
        view.append_section(None, live)
        focus = Gio.Menu()
        cmd_item(focus, "focus", "Modo foco")
        view.append_section(None, focus)
        sec.append_submenu("Visual", view)
        menu.append_section(None, sec)

        sec = Gio.Menu()
        cmd_item(sec, "changelog", "Novidades")
        cmd_item(sec, "check-updates")
        sec.append("Atualizar automaticamente", "win.autoupdate")
        cmd_item(sec, "about")
        menu.append_section(None, sec)

        self.menu_button.set_menu_model(menu)

    def build_body(self):
        # ---- árvore de arquivos ----
        self.store = Gtk.TreeStore(str, str, str, bool)
        self.tree = Gtk.TreeView(model=self.store, headers_visible=False, enable_search=True, search_column=NAME)
        col = Gtk.TreeViewColumn()
        r_icon, r_text = Gtk.CellRendererPixbuf(), Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
        col.pack_start(r_icon, False)
        col.pack_start(r_text, True)
        col.add_attribute(r_icon, "icon-name", ICON)
        col.add_attribute(r_text, "text", NAME)
        self.tree.append_column(col)
        self.tree.connect("test-expand-row", self.on_expand)
        self.tree.connect("row-activated", self.on_row_activated)
        self.tree.connect("button-press-event", self.on_tree_button)
        self.tree.get_selection().connect("changed", self.on_tree_select)
        files_sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        files_sw.add(self.tree)

        # ---- sumário ----
        self.ostore = Gtk.TreeStore(str, str)
        self.otree = Gtk.TreeView(model=self.ostore, headers_visible=False, enable_search=True, search_column=O_TITLE)
        r = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
        self.otree.append_column(Gtk.TreeViewColumn("", r, text=O_TITLE))
        self.otree.get_selection().connect("changed", self.on_outline_select)
        self.otree.connect("row-activated", lambda tv, p, c: self.active and self.active.goto_heading(self.ostore[p][O_ID]))
        out_sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        out_sw.add(self.otree)

        # ---- links: notas que citam a nota aberta ----
        self.links_title = Gtk.Label(xalign=0, wrap=True)
        self.links_title.get_style_context().add_class("mdview-links-title")
        self.links_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.links_list.connect("row-activated", lambda _lb, row: self.open_file(row.path, find=row.find))
        links_sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        links_sw.add(self.links_list)
        links_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        links_box.pack_start(self.links_title, False, False, 0)
        links_box.pack_start(links_sw, True, True, 0)

        # ---- tarefas de todas as notas ----
        self.tasks_title = Gtk.Label(xalign=0, wrap=True)
        self.tasks_title.get_style_context().add_class("mdview-links-title")
        self.tasks_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.tasks_list.connect("row-activated", self.on_task_row)
        self.tasks_sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.tasks_sw.add(self.tasks_list)
        done = Gtk.CheckButton(label="Mostrar concluídas", active=self.cfg["tasks_done"], margin=8)
        done.connect("toggled", self.on_tasks_done)
        tasks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        tasks_box.pack_start(self.tasks_title, False, False, 0)
        tasks_box.pack_start(self.tasks_sw, True, True, 0)
        tasks_box.pack_start(done, False, False, 0)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_titled(files_sw, "files", "Arquivos")
        self.stack.add_titled(out_sw, "outline", "Sumário")
        self.stack.add_titled(links_box, "links", "Links")
        self.stack.add_titled(tasks_box, "tasks", "Tarefas")
        self.stack.connect("notify::visible-child-name", lambda *_: self.on_sidebar_tab())
        switcher = Gtk.StackSwitcher(stack=self.stack, halign=Gtk.Align.CENTER, margin=6)
        switcher.get_style_context().add_class("mdview-switcher")

        self.sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.sidebar.pack_start(switcher, False, False, 0)
        self.sidebar.pack_start(self.stack, True, True, 0)

        # ---- duas áreas de abas (a direita só aparece no modo lado a lado) ----
        self.left = self.make_notebook()
        self.right = self.make_notebook()
        self.docs_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.docs_paned.pack1(self.left, resize=True, shrink=False)
        self.docs_paned.pack2(self.right, resize=True, shrink=False)

        self.paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, position=self.cfg["pane"])
        self.paned.pack1(self.sidebar, resize=False, shrink=False)
        self.paned.pack2(self.docs_paned, resize=True, shrink=False)

        self.infobar = Gtk.InfoBar(message_type=Gtk.MessageType.INFO, show_close_button=True)
        self.infobar_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.infobar.get_content_area().add(self.infobar_label)
        self.infobar_restart = self.infobar.add_button("Reiniciar agora", 1)
        self.infobar.connect("response", self.on_infobar_response)
        self.infobar.set_no_show_all(True)
        self.infobar_label.show()

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.pack_start(self.infobar, False, False, 0)
        outer.pack_start(self.paned, True, True, 0)
        self.add(outer)

    def make_notebook(self):
        nb = Gtk.Notebook(scrollable=True, show_border=False, group_name="mdview-docs")
        nb.connect("switch-page", lambda _nb, page, _n: self.set_active(page))
        nb.connect("page-added", lambda *_: self.schedule_normalize())
        nb.connect("page-removed", lambda *_: self.schedule_normalize())
        plus = Gtk.Button(relief=Gtk.ReliefStyle.NONE, tooltip_text="Nova aba (Ctrl+T)")
        plus.add(Gtk.Image.new_from_icon_name("list-add-symbolic", Gtk.IconSize.MENU))
        plus.connect("clicked", lambda *_: self.new_tab(nb).show_empty())
        plus.show_all()
        nb.set_action_widget(plus, Gtk.PackType.END)
        return nb

    # =====================================================================
    # início e sessão
    # =====================================================================
    def start(self, target):
        self.show_all()
        self.right.hide()
        self.sidebar.set_visible(self.cfg["sidebar"])
        self.btn_side.set_active(self.cfg["sidebar"])
        self.stack.set_visible_child_name(self.cfg["sidebar_tab"])

        if self.cfg["auto_update"] and updater.is_managed():
            GLib.timeout_add_seconds(8, lambda: (self.check_updates(), False)[1])
            GLib.timeout_add_seconds(UPDATE_EVERY_SECONDS, lambda: (self.check_updates(), True)[1])
        GLib.timeout_add(600, lambda: (self.changelog_if_new(), False)[1])

        if target == "--restore":  # reinício depois de uma atualização
            if self.restore_session():
                return
            target = None
        if target and is_url(target):
            if not self.restore_session():
                self.set_root(self.cwd)
                self.new_tab().show_empty()
            self.open_url(target, where="tab")
            return
        if target:
            target = os.path.join(self.cwd, os.path.expanduser(target))
        else:
            cwd = self.cwd
            if cwd not in (os.path.expanduser("~"), "/"):
                target = cwd  # rodou "mdview" dentro de uma pasta
            elif self.restore_session():
                return
            else:
                target = cwd

        if os.path.isdir(target):
            self.set_root(target)
            self.new_tab().show_empty()
        elif os.path.isfile(target):
            self.set_root(project_root(target))
            self.new_tab().open(target)
        else:
            self.set_root(os.path.expanduser("~"))
            self.new_tab().show_empty(f"Arquivo não encontrado: {html.escape(target)}")

    def open_from_command_line(self, target, cwd):
        """Outro "mdview arquivo.md" com o app já aberto: abre aqui, numa aba nova."""
        if target and is_url(target):
            self.open_url(target, where="tab")
        elif target and target != "--restore":
            path = os.path.abspath(os.path.join(cwd, os.path.expanduser(target)))
            if os.path.isdir(path):
                self.set_root(path)
            elif os.path.isfile(path):
                empty = self.active and not self.active.path and not self.active.snapshot
                self.open_file(path, where="here" if empty else "tab")
            else:
                self.toast(f"Arquivo não encontrado: {pretty(path)}")
        Gtk.Window.present(self)  # self.present é o modo apresentação

    def restore_session(self):
        tabs = self.cfg.get("tabs") or {}
        root = self.cfg["last_root"]
        if not root or not os.path.isdir(root):
            return False
        left = [p for p in tabs.get("left", []) if os.path.isfile(p)]
        right = [p for p in tabs.get("right", []) if os.path.isfile(p)]
        if not left and self.cfg["last_file"] and os.path.isfile(self.cfg["last_file"]):
            left = [self.cfg["last_file"]]  # sessão salva pela versão sem abas

        self.restoring = True
        self.set_root(root)
        spots = tabs.get("pos") or {}  # o mesmo arquivo pode estar dos dois lados, cada um num ponto
        for p in left:
            self.new_tab(self.left).open(p, pos=(spots.get("left") or {}).get(p))
        if not left:
            self.new_tab(self.left).show_empty()
        for p in right:
            self.new_tab(self.right).open(p, pos=(spots.get("right") or {}).get(p))
        self.restoring = False

        def finish():
            self.flush_normalize()
            if right:
                self.right.show()
                self.docs_paned.set_position(tabs.get("split") or self.docs_paned.get_allocated_width() // 2)
            for nb, key in ((self.left, "left_index"), (self.right, "right_index")):
                idx = tabs.get(key, 0)
                if 0 <= idx < nb.get_n_pages():
                    nb.set_current_page(idx)
            side = self.right if (tabs.get("active_side") == "right" and right) else self.left
            self.active = None
            self.set_active(side.get_nth_page(side.get_current_page()))
            return False

        GLib.idle_add(finish)
        return True

    def session_state(self):
        def paths(nb):
            return [d.path for d in self.docs(nb) if d.path]

        split = self.right.get_visible() and self.right.get_n_pages() > 0
        active_nb = self.active.get_parent() if self.active else self.left
        return {
            "pos": {side: {d.path: d.pos for d in self.docs(nb) if d.path and d.pos}
                    for side, nb in (("left", self.left), ("right", self.right))},
            "left": paths(self.left),
            "right": paths(self.right) if split else [],
            "left_index": self.left.get_current_page(),
            "right_index": self.right.get_current_page(),
            "active_side": "right" if active_nb is self.right else "left",
            "split": self.docs_paned.get_position() if split else None,
        }

    # =====================================================================
    # abas
    # =====================================================================
    def docs(self, nb=None):
        books = [nb] if nb else [self.left, self.right]
        return [b.get_nth_page(i) for b in books for i in range(b.get_n_pages())]

    def new_tab(self, nb=None):
        nb = nb or (self.active.get_parent() if self.active and self.active.get_parent() else self.left)
        doc = DocView(self)
        pos = nb.get_current_page() + 1 if nb.get_n_pages() else 0
        idx = nb.insert_page(doc, doc.tab_label, pos)
        nb.set_tab_reorderable(doc, True)
        nb.set_tab_detachable(doc, True)
        if nb is self.right:
            self.show_split()
        nb.set_current_page(idx)
        self.set_active(doc)
        return doc

    def focus_doc(self, doc):
        nb = doc.get_parent()
        nb.set_current_page(nb.page_num(doc))
        self.set_active(doc)
        doc.web.grab_focus()

    def find_doc(self, path, nb=None):
        for d in self.docs(nb):
            if d.path == path:
                return d
        return None

    def other_notebook(self, doc=None):
        doc = doc or self.active
        return self.right if doc and doc.get_parent() is self.left else self.left

    def close_tab(self, doc):
        nb = doc.get_parent()
        if nb is None:
            return
        if doc.path:
            self.closed_tabs.append(doc.path)
        if self.reader and self.reader[0] is doc:
            self.stop_read_aloud()
        doc.cleanup()
        nb.remove_page(nb.page_num(doc))
        doc.destroy()
        if self.active is doc:
            self.active = None
        self.flush_normalize()

    def reopen_closed(self):
        while self.closed_tabs:
            p = self.closed_tabs.pop()
            if os.path.isfile(p):
                self.open_file(p, where="tab")
                return

    def cycle_tab(self, delta):
        if not self.active:
            return
        nb = self.active.get_parent()
        n = nb.get_n_pages()
        if n > 1:
            nb.set_current_page((nb.get_current_page() + delta) % n)
            self.active.web.grab_focus()

    def move_tab(self, doc, to_nb):
        from_nb = doc.get_parent()
        if from_nb is to_nb:
            return
        label = doc.tab_label
        from_nb.detach_tab(doc)
        to_nb.append_page(doc, label)
        to_nb.set_tab_reorderable(doc, True)
        to_nb.set_tab_detachable(doc, True)

    def show_split(self):
        if not self.right.get_visible():
            self.right.show()
            width = self.docs_paned.get_allocated_width()
            self.docs_paned.set_position(width // 2 if width > 100 else 500)

    def toggle_split(self):
        if self.right.get_visible() and self.right.get_n_pages():
            for d in self.docs(self.right):
                self.move_tab(d, self.left)
            self.flush_normalize()
            return
        src = self.active
        doc = self.new_tab(self.right)
        if src and src.path:
            doc.open(src.path, pos=src.pos)
        else:
            doc.show_empty()

    def schedule_normalize(self):
        if not self.norm_id:
            self.norm_id = GLib.idle_add(self.normalize_tabs)

    def flush_normalize(self):
        if self.norm_id:
            GLib.source_remove(self.norm_id)
        self.normalize_tabs()

    def normalize_tabs(self):
        """Mantém as abas coerentes depois de fechar, arrastar ou juntar lados."""
        self.norm_id = None
        if self.left.get_n_pages() == 0 and self.right.get_n_pages() > 0:
            for d in self.docs(self.right):
                self.move_tab(d, self.left)
        if self.right.get_n_pages() == 0:
            self.right.hide()
        elif not self.right.get_visible():
            self.show_split()
        if self.left.get_n_pages() == 0:
            self.new_tab(self.left).show_empty()
        if self.active not in self.docs():
            self.active = None
            nb = self.left
            self.set_active(nb.get_nth_page(nb.get_current_page()))
        self.update_active_ui()
        return False

    def set_active(self, doc):
        if doc is None or doc is self.active or not isinstance(doc, DocView):
            return
        self.active = doc
        self.update_active_ui()
        self.refresh_links()
        if doc.path and not self.restoring:
            self.reveal(doc.path)

    def doc_changed(self, doc, changed):
        """Chamado pela aba quando abre/recarrega um arquivo."""
        if changed and doc.path and not self.restoring:
            self.add_recent(doc.path)
        if changed and self.reader and self.reader[0] is doc:
            self.stop_read_aloud()
        self.schedule_tasks()
        if doc is not self.active:
            return
        if changed and self.graph_window and doc.path:
            self.graph_window.follow(doc.path)
        if changed and doc.path and not self.restoring:
            if not doc.path.startswith(self.root.rstrip(os.sep) + os.sep):
                self.set_root(project_root(doc.path))  # arquivo fora da pasta atual: muda a raiz
            else:
                self.reveal(doc.path)
        self.update_active_ui()
        if changed:
            self.refresh_links()

    def update_active_ui(self):
        doc = self.active
        self.header.set_title(doc.tab_label.text if doc and (doc.path or doc.snapshot) else "mdview")
        self.fill_outline(doc.headings if doc else [])
        self.btn_back.set_sensitive(bool(doc and doc.can_go(-1)))
        self.btn_fwd.set_sensitive(bool(doc and doc.can_go(1)))
        split = self.right.get_visible() and self.right.get_n_pages() > 0
        active_nb = doc.get_parent() if doc else self.left
        for nb in (self.left, self.right):
            ctx = nb.get_style_context()
            if split and nb is not active_nb:
                ctx.add_class("mdview-inactive")
            else:
                ctx.remove_class("mdview-inactive")

    def open_file(self, path, where="here", find=None, source=None, anchor=None, line=None):
        """where: here (aba atual) | tab (nova aba) | side (do outro lado)."""
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            self.toast(f"Arquivo não encontrado: {pretty(path)}")
            return
        base = source or self.active
        if where == "here" and base:
            doc = base
            if doc is not self.active:
                self.focus_doc(doc)
            if line is not None and doc.path == path:
                doc.goto_line(line)
                return
        elif where == "side":
            nb = self.other_notebook(base)
            doc = self.find_doc(path, nb)
            if doc:
                self.focus_doc(doc)
                if find:
                    doc.show_find(find)
                if anchor:
                    doc.goto_heading(anchor)
                return
            doc = self.new_tab(nb)
        else:
            doc = self.find_doc(path)
            if doc and where == "tab":
                self.focus_doc(doc)
                if find:
                    doc.show_find(find)
                if anchor:
                    doc.goto_heading(anchor)
                return
            doc = self.new_tab(base.get_parent() if base else None)
        doc.open(path, find=find, anchor=anchor, line=line)

    def go_history(self, delta):
        if self.active:
            self.active.go_history(delta)

    # =====================================================================
    # árvore de arquivos
    # =====================================================================
    def set_root(self, folder):
        self.root = os.path.abspath(folder)
        self.index = NoteIndex(self.root, IGNORED_DIRS, MD_EXT)
        for m in self.dir_monitors.values():
            m.cancel()
        self.dir_monitors = {}
        self.store.clear()
        self.populate(None, self.root)
        self.header.set_subtitle(pretty(self.root))
        self.schedule_tasks()
        self.fav_action.set_state(GLib.Variant("b", self.root in self.cfg["favorites"]))
        if self.active and self.active.path:
            self.reveal(self.active.path)

    def populate(self, parent, folder):
        self.watch_dir(folder)
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        dirs, files = [], []
        for e in entries:
            if e.name.startswith("."):
                continue
            try:
                if e.is_dir():
                    if e.name not in IGNORED_DIRS:
                        dirs.append(e)
                elif e.name.lower().endswith(MD_EXT):
                    files.append(e)
            except OSError:
                continue
        for e in sorted(dirs, key=lambda e: e.name.lower()):
            it = self.store.append(parent, ["folder-symbolic", e.name, e.path, True])
            self.store.append(it, ["", "", "", False])  # placeholder: carrega só ao expandir
        for e in sorted(files, key=lambda e: e.name.lower()):
            self.store.append(parent, ["text-x-generic-symbolic", e.name, e.path, False])

    def watch_dir(self, folder):
        if folder in self.dir_monitors:
            return
        try:
            mon = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error:
            return
        mon.connect("changed", self.on_dir_changed)
        self.dir_monitors[folder] = mon

    def on_dir_changed(self, _mon, _file, _other, event):
        structural = (Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.DELETED, Gio.FileMonitorEvent.MOVED_IN,
                      Gio.FileMonitorEvent.MOVED_OUT, Gio.FileMonitorEvent.RENAMED)
        self.schedule_tasks()
        if event in structural:
            if self.tree_refresh_id:
                GLib.source_remove(self.tree_refresh_id)
            self.tree_refresh_id = GLib.timeout_add(300, self.rebuild_tree)

    def rebuild_tree(self):
        """Recria a árvore mantendo as pastas abertas e a seleção."""
        self.tree_refresh_id = None
        if self.index:
            self.index.invalidate()
        expanded = []
        self.tree.map_expanded_rows(lambda tv, p, _d: expanded.append(self.store[p][PATH]), None)
        vadj = self.tree.get_vadjustment()
        scroll = vadj.get_value() if vadj else 0
        self.store.clear()
        self.populate(None, self.root)
        for folder in sorted(expanded, key=lambda p: p.count(os.sep)):
            it = self.find_iter(folder)
            if it is not None:
                self.tree.expand_row(self.store.get_path(it), False)
        if self.active and self.active.path:
            it = self.find_iter(self.active.path)
            if it is not None:
                self.tree.get_selection().select_iter(it)
        if vadj:
            GLib.idle_add(vadj.set_value, scroll)
        return False

    def find_iter(self, path, expand=False):
        if not path.startswith(self.root.rstrip(os.sep) + os.sep):
            return None
        it = None
        for part in os.path.relpath(path, self.root).split(os.sep):
            child = self.store.iter_children(it)
            while child is not None and self.store[child][NAME] != part:
                child = self.store.iter_next(child)
            if child is None:
                return None
            if expand and self.store[child][IS_DIR] and self.store[child][PATH] != path:
                self.tree.expand_row(self.store.get_path(child), False)
            it = child
        return it

    def reveal(self, file):
        it = self.find_iter(file, expand=True)
        if it is None:
            self.tree.get_selection().unselect_all()
            return
        tp = self.store.get_path(it)
        self.tree.get_selection().select_path(tp)
        self.tree.scroll_to_cell(tp, None, True, 0.3, 0)

    def on_expand(self, _tree, it, _path):
        child = self.store.iter_children(it)
        if child is not None and self.store[child][PATH] == "":
            self.store.remove(child)
            self.populate(it, self.store[it][PATH])
        return False

    def on_row_activated(self, tree, tpath, _col):
        if self.store[tpath][IS_DIR]:
            if tree.row_expanded(tpath):
                tree.collapse_row(tpath)
            else:
                tree.expand_row(tpath, False)

    def on_tree_select(self, sel):
        _m, it = sel.get_selected()
        if it is None:
            return
        row = self.store[it]
        current = self.active.path if self.active else None
        if not row[IS_DIR] and row[PATH] and row[PATH] != current:
            self.open_file(row[PATH])

    def on_tree_button(self, tree, ev):
        if ev.type != Gdk.EventType.BUTTON_PRESS:
            return False
        hit = tree.get_path_at_pos(int(ev.x), int(ev.y))
        if not hit:
            return False
        row = self.store[hit[0]]
        path, is_dir = row[PATH], row[IS_DIR]
        if not path:
            return False
        ctrl = bool(ev.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(ev.state & Gdk.ModifierType.SHIFT_MASK)
        if ev.button == 3:
            self.tree_menu(path, is_dir, ev)
            return True
        if is_dir:
            return False
        if ev.button == 2 or (ev.button == 1 and ctrl and not shift):
            self.open_file(path, where="tab")
            return True
        if ev.button == 1 and ctrl and shift:
            self.open_file(path, where="side")
            return True
        return False

    def tree_menu(self, path, is_dir, ev):
        menu = Gtk.Menu()

        def item(label, cb):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda *_: cb())
            menu.append(mi)

        if is_dir:
            item("Usar como pasta raiz", lambda: self.set_root(path))
        else:
            item("Abrir", lambda: self.open_file(path))
            item("Abrir em nova aba", lambda: self.open_file(path, where="tab"))
            item("Abrir ao lado", lambda: self.open_file(path, where="side"))
            item("Abrir no editor", lambda: self.open_in_editor(path))
        menu.append(Gtk.SeparatorMenuItem())
        item("Copiar caminho", lambda: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(path, -1))
        item("Mostrar no gerenciador de arquivos",
             lambda: Gio.AppInfo.launch_default_for_uri(file_uri(path if is_dir else os.path.dirname(path)), None))
        menu.show_all()
        menu.attach_to_widget(self.tree, None)
        menu.popup_at_pointer(ev)

    def go_up(self):
        parent = os.path.dirname(self.root)
        if parent != self.root:
            self.set_root(parent)

    # =====================================================================
    # sumário
    # =====================================================================
    def fill_outline(self, headings):
        self.ostore.clear()
        self.outline_index = {}
        stack = []  # (nível, iter)
        for level, text, hid in headings:
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent = stack[-1][1] if stack else None
            it = self.ostore.append(parent, [text, hid])
            self.outline_index[hid] = self.ostore.get_path(it).to_string()
            stack.append((level, it))
        self.otree.expand_all()

    def on_outline_select(self, sel):
        if self.spy_lock or not self.active:
            return
        _m, it = sel.get_selected()
        if it is not None:
            self.active.goto_heading(self.ostore[it][O_ID])

    def outline_spy(self, hid):
        tp = self.outline_index.get(hid)
        if tp is None:
            return
        self.spy_lock = True
        self.otree.get_selection().select_path(Gtk.TreePath.new_from_string(tp))
        self.otree.scroll_to_cell(Gtk.TreePath.new_from_string(tp), None, False, 0, 0)
        self.spy_lock = False

    # =====================================================================
    # integração
    # =====================================================================
    def open_path(self, path):
        if os.path.isdir(path):
            self.set_root(path)
        elif os.path.isfile(path):
            self.open_file(path)
        else:
            self.toast(f"Não encontrado: {pretty(path)}")


    def editor_command(self):
        if self.cfg["editor"].strip():
            return shlex.split(self.cfg["editor"])
        for e in EDITORS:
            if shutil.which(e):
                return [e]
        return None

    def open_in_editor(self, path=None):
        path = path or (self.active.path if self.active else None)
        if not path:
            return
        cmd = self.editor_command()
        if not cmd:
            self.toast('Nenhum editor encontrado. Defina "editor" em ~/.config/mdview/config.json')
            return
        try:
            subprocess.Popen(cmd + [path], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.toast(f"Não consegui abrir o editor: {e}")

    def export_pdf(self):
        doc = self.active
        if not doc or not doc.path:
            return
        dlg = Gtk.FileChooserDialog(title="Exportar PDF", parent=self, action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Exportar", Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_folder(os.path.dirname(doc.path))
        dlg.set_current_name(os.path.splitext(os.path.basename(doc.path))[0] + ".pdf")
        out = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        if out:
            self.print_to_pdf(doc, out)

    def print_to_pdf(self, doc, out):
        if doc.web.is_loading():  # imprimir no meio do carregamento gera página em branco
            GLib.timeout_add(200, lambda: self.print_to_pdf(doc, out) and False)
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        settings = Gtk.PrintSettings()
        settings.set_printer(GLib.dgettext("gtk30", "Print to File"))  # o GTK traduz o nome da impressora
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, file_uri(out))
        setup = Gtk.PageSetup()
        setup.set_paper_size(Gtk.PaperSize.new(Gtk.PAPER_NAME_A4))
        for side in ("top", "bottom", "left", "right"):
            getattr(setup, f"set_{side}_margin")(18, Gtk.Unit.MM)
        op = WebKit2.PrintOperation.new(doc.web)
        op.set_print_settings(settings)
        op.set_page_setup(setup)
        op.connect("finished", lambda *_: self.flash(f"PDF salvo em {pretty(out)}"))
        op.connect("failed", lambda _o, err: self.toast(f"Falha ao exportar: {err.message}"))
        op.print_()

    def apply_theme(self, theme, rerender=True):
        self.cfg["theme"] = theme
        self.theme_action.set_state(GLib.Variant("s", theme))
        settings = Gtk.Settings.get_default()
        base = self.orig_gtk_theme[:-5] if self.orig_gtk_theme.endswith("-dark") else self.orig_gtk_theme
        name = self.orig_gtk_theme
        if theme == "dark" and gtk_theme_exists(base + "-dark"):
            name = base + "-dark"
        elif theme == "light" and gtk_theme_exists(base):
            name = base
        settings.set_property("gtk-theme-name", name)
        settings.set_property("gtk-application-prefer-dark-theme", theme == "dark")
        if rerender:
            for d in self.docs():
                d.reload_keep_scroll()

    def set_zoom(self, level):
        level = max(0.3, min(3.0, level))
        self.cfg["zoom"] = round(level, 2)
        for d in self.docs():
            d.set_zoom(level)

    def toggle_favorite(self):
        favs = self.cfg["favorites"]
        if self.root in favs:
            favs.remove(self.root)
        else:
            favs.append(self.root)
        self.fav_action.set_state(GLib.Variant("b", self.root in favs))
        self.rebuild_menu()
        config.save(self.cfg)

    def add_recent(self, path):
        rec = [p for p in self.cfg["recent"] if p != path]
        self.cfg["recent"] = [path] + rec[:9]
        self.rebuild_menu()

    def clear_recent(self):
        self.cfg["recent"] = []
        self.rebuild_menu()

    def toast(self, text):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.INFO,
                                buttons=Gtk.ButtonsType.OK, text=text)
        dlg.run()
        dlg.destroy()

    def choose(self, folder=False):
        action = Gtk.FileChooserAction.SELECT_FOLDER if folder else Gtk.FileChooserAction.OPEN
        dlg = Gtk.FileChooserDialog(title="Abrir pasta" if folder else "Abrir Markdown", parent=self, action=action)
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Abrir", Gtk.ResponseType.OK)
        dlg.set_current_folder(self.root)
        if not folder:
            flt = Gtk.FileFilter()
            flt.set_name("Markdown")
            for ext in MD_EXT + (".txt",):
                flt.add_pattern("*" + ext)
            dlg.add_filter(flt)
        chosen = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        if chosen:
            self.open_path(chosen)

    # =====================================================================
    # paletas, links, git, visual
    # =====================================================================
    def resolve_wikilink(self, name, from_path):
        return self.index.resolve(name, from_path) if self.index else None

    def refresh(self):
        self.rebuild_tree()
        self.schedule_tasks()
        if self.active:
            self.active.reload_keep_scroll()

    def show_sidebar_tab(self, name):
        self.btn_side.set_active(True)
        self.stack.set_visible_child_name(name)

    def flash(self, text, doc=None):
        """Mensagem rápida na barra de status da aba (sem diálogo)."""
        doc = doc or self.active
        if not doc:
            return
        doc.status.set_markup(f"<b>{GLib.markup_escape_text(text)}</b>")
        GLib.timeout_add(2500, lambda: (doc.update_status(), False)[1])

    def palette_files(self):
        items = [Item(os.path.basename(p), os.path.dirname(os.path.relpath(p, self.root)) or ".", p,
                      os.path.relpath(p, self.root)) for p in self.index.files]
        Palette(self, self.open_file, items, "Buscar arquivo pelo nome…")

    def palette_content(self):
        Palette(self, lambda pq: self.open_file(pq[0], find=pq[1]), placeholder="Buscar texto em todos os .md…",
                content_files=self.index.files, root=self.root)

    def palette_commands(self):
        items = [Item(title, f"{sec}" + (f"  ·  {cmds.label(cid)}" if cmds.label(cid) else ""), cid, title)
                 for sec, cid, title, _a in cmds.COMMANDS if cid != "commands"]
        Palette(self, self.run_command, items, "Digite um comando…")

    def palette_headings(self):
        doc = self.active
        if not doc or not doc.headings:
            self.flash("Este documento não tem títulos")
            return
        items = [Item(("    " * (lvl - 1)) + text, f"H{lvl}", hid, text) for lvl, text, hid in doc.headings]
        Palette(self, doc.goto_heading, items, "Ir para título…", keep_order=True)

    def palette_tags(self):
        tags = self.index.tags()
        if not tags:
            self.flash("Nenhuma tag encontrada no front matter das notas desta pasta")
            return
        items = [Item(f"#{t}", f"{len(ps)} nota{'s' if len(ps) > 1 else ''}", t)
                 for t, ps in sorted(tags.items(), key=lambda kv: (-len(kv[1]), kv[0].lower()))]
        Palette(self, self.show_tag, items, "Filtrar por tag…")

    def show_tag(self, tag):
        self.palette_filter(f"tag:{tag} " if " " not in tag else f'tag:"{tag}" ')

    def palette_filter(self, initial=""):
        """Filtra as notas pelo front matter: tag:ct status:aberto -status:fechado #ideia texto."""
        index = self.index
        index.meta()  # lê o front matter uma vez antes de abrir

        def describe(data):
            parts = []
            tags = render.tags_from_front_matter(data)
            if tags:
                parts.append(" ".join("#" + t for t in tags))
            for k, v in data.items():
                if str(k).lower() in render.TAG_KEYS:
                    continue
                if isinstance(v, (list, tuple)):
                    v = ", ".join(str(x) for x in v)
                if isinstance(v, (dict,)) or v in (None, ""):
                    continue
                parts.append(f"{k}: {v}")
            return "   ·   ".join(parts)[:200]

        def query(text):
            if not text.strip():
                return []
            items = []
            for p, d in index.query(text):
                sub = [x for x in (os.path.dirname(os.path.relpath(p, self.root)), describe(d) if d else "") if x]
                items.append(Item(os.path.basename(p), "   —   ".join(sub), p))
            return items

        Palette(self, self.open_file, placeholder="tag:ct status:aberto  ·  -status:fechado  ·  #ideia  ·  nome",
                query_fn=query, initial=initial, empty_text="Nenhuma nota",
                hint="chave:valor no front matter · tag: ou #tag · - na frente exclui")

    def git_versions(self, title, on_choose):
        """Palette com os commits do arquivo ativo; on_choose(doc, path, full, date, subject, rel)."""
        doc = self.active
        path = doc.path if doc else None
        if not path:
            self.flash("Abra um arquivo para ver o histórico")
            return
        rows = gitinfo.log_with_paths(path)
        if rows is None:
            self.flash("Este arquivo não está num repositório git")
            return
        if not rows:
            self.flash("Este arquivo ainda não tem commits")
            return
        items = [Item(subject, f"{short}  ·  {date}  ·  {author}", (full, date, subject, rel), f"{subject} {short}")
                 for full, short, date, author, subject, rel in rows]
        Palette(self, lambda pl: on_choose(doc, path, *pl), items, title, keep_order=True)

    def git_compare(self):
        def chosen(doc, path, full, date, subject, rel):
            old = gitinfo.show(path, full, rel)
            if old is None:
                self.flash("Não consegui ler essa versão")
                return
            try:
                new, _ = render.read_text(path)
            except OSError as e:
                self.flash(f"Não consegui ler o arquivo: {e}")
                return
            side = self.new_tab(self.other_notebook(doc))
            side.open_diff(path, old, new, full, date, subject)

        self.git_versions("Comparar a versão atual com…", chosen)

    # ---------- grafo, links quebrados, destaques ----------
    def show_graph(self):
        if self.graph_window:
            Gtk.Window.present(self.graph_window)
            return
        self.graph_window = GraphWindow(self)

    def broken_links(self):
        self.flash("Procurando links quebrados…")
        index = self.index

        def work():
            found = index.broken_links()
            GLib.idle_add(self.show_broken_links, found)

        threading.Thread(target=work, daemon=True).start()

    def show_broken_links(self, found):
        if not found:
            self.flash("Nenhum link quebrado nesta pasta 🎉")
            return False
        items = []
        for p, n, line, target, kind in found:
            title = (f"<b>{GLib.markup_escape_text(os.path.relpath(p, self.root))}</b>"
                     f"<span alpha='60%'>:{n}</span>   →   <span foreground='#d1242f'>"
                     f"{GLib.markup_escape_text(target)}</span>   <span alpha='60%'>({kind})</span>")
            items.append(Item(title, GLib.markup_escape_text(line), (p, target), f"{p} {target} {kind}",
                              markup=True))
        nfiles = len({f[0] for f in found})
        Palette(self, lambda pt: self.open_file(pt[0], find=pt[1]), items,
                f"{len(found)} links quebrados em {nfiles} nota{'s' if nfiles > 1 else ''} — filtrar…",
                keep_order=True)
        return False

    def palette_highlights(self):
        found = highlights.all_items()
        if not found:
            self.flash("Nenhum destaque ainda: selecione um trecho numa nota e clique em Destacar")
            return
        items = [Item(h["text"].replace("\n", " ")[:160],
                      f"{os.path.relpath(p, self.root) if p.startswith(self.root + os.sep) else pretty(p)}"
                      f"  ·  {h.get('created', '')}", (p, h["id"]), f"{h['text']} {p}")
                 for p, h in found]
        Palette(self, lambda ph: self.open_file(ph[0], where="tab", anchor="hl-" + ph[1]), items,
                "Meus destaques — filtrar…", keep_order=True)

    # ---------- abrir de URL ----------
    def ask_url(self):
        dlg = Gtk.Dialog(title="Abrir Markdown de uma URL", transient_for=self, modal=True)
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Abrir", Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_spacing(8)
        box.set_margin_start(14)
        box.set_margin_end(14)
        box.set_margin_top(12)
        box.set_margin_bottom(8)
        hint = Gtk.Label(xalign=0, wrap=True, max_width_chars=60,
                         label="Link de um .md no GitHub, de um repositório (abre o README) ou de qualquer .md na web.")
        hint.get_style_context().add_class("dim-label")
        entry = Gtk.Entry(activates_default=True, width_chars=60,
                          placeholder_text="https://github.com/dono/repo/blob/main/docs/guia.md")
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text() or ""
        if is_url(clip.strip()):
            entry.set_text(clip.strip())
            entry.select_region(0, -1)
        box.pack_start(hint, False, False, 0)
        box.pack_start(entry, False, False, 0)
        dlg.show_all()
        url = entry.get_text().strip() if dlg.run() == Gtk.ResponseType.OK else ""
        dlg.destroy()
        if url:
            self.open_url(url, where="tab")

    def open_url(self, url, where="tab", source=None):
        self.flash("Baixando…")

        def work():
            try:
                raw, text, path = remote.fetch(url)
                GLib.idle_add(self.show_remote, raw, text, path, where, source)
            except (OSError, ValueError) as e:
                msg = f"Não consegui abrir {url}: {e}"
                GLib.idle_add(lambda: (self.toast(msg), False)[1])

        threading.Thread(target=work, daemon=True).start()

    def show_remote(self, raw, text, path, where, source):
        base = source if source in self.docs() else self.active
        empty = base and not base.path and not base.snapshot
        if where == "here" and base or empty:
            doc = base
        elif where == "side":
            doc = self.new_tab(self.other_notebook(base))
        else:
            doc = self.new_tab(base.get_parent() if base else None)
        doc.open_remote(raw, text, path)
        self.focus_doc(doc)
        return False

    # ---------- ler em voz alta ----------
    def toggle_read_aloud(self):
        if self.reader:
            self.stop_read_aloud()
            self.flash("Leitura parada")
            return
        doc = self.active
        if not doc or not (doc.path or doc.snapshot):
            return
        faber = self.cfg["speech_voice"] != "system" and voice.installed()
        if not faber and self.cfg["speech_voice"] != "system" and not self.voice_installer and self.offer_voice():
            return
        if not faber and not speech.available():
            self.toast("Para ler em voz alta, instale o leitor de voz do Ubuntu:\n\nsudo apt install speech-dispatcher")
            return

        def got(web, result):
            try:
                texts = json.loads(web.evaluate_javascript_finish(result).to_string())
            except Exception:  # noqa: BLE001
                texts = []
            if not texts:
                self.flash("Nada para ler aqui")
                return

            def on_block(i):
                GLib.idle_add(lambda: (doc.run_js(f"window.mdviewSpeakAt({i})"), False)[1])

            def on_done():
                GLib.idle_add(self.read_aloud_finished, reader)

            args = (texts, on_block, on_done, self.cfg["speech_language"], self.cfg["speech_rate"])
            if faber:
                reader = speech.FaberReader(*args, on_fallback=lambda: GLib.idle_add(self.voice_failed))
            else:
                reader = speech.Reader(*args)
            self.reader = (doc, reader)
            reader.start()
            self.flash("Lendo em voz alta — Ctrl+Shift+R para parar", doc)

        doc.web.evaluate_javascript("window.mdviewSpeechBlocks()", -1, None, None, None, got)

    def stop_read_aloud(self):
        if not self.reader:
            return
        doc, reader = self.reader
        self.reader = None
        reader.stop()
        if doc in self.docs():
            doc.run_js("window.mdviewSpeakAt && window.mdviewSpeakAt(null)")

    def read_aloud_finished(self, reader):
        if self.reader and self.reader[1] is reader:
            doc = self.reader[0]
            self.reader = None
            if doc in self.docs():
                doc.run_js("window.mdviewSpeakAt && window.mdviewSpeakAt(null)")
        return False

    def set_voice(self, name):
        if name == "faber" and not voice.installed():
            self.offer_voice()
            return
        self.cfg["speech_voice"] = name
        self.voice_action.set_state(GLib.Variant("s", name))
        config.save(self.cfg)
        self.flash("Voz da leitura: " + ("Faber" if name == "faber" else "a do Ubuntu"))

    def offer_voice(self):
        """Pergunta se baixa a voz Faber. True se o download começou (ou já estava em andamento)."""
        if self.voice_installer:
            self.flash("A voz Faber ainda está baixando")
            return True
        missing = voice.missing_packages()
        dlg = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.NONE, text="Usar a voz neural Faber na leitura?")
        if missing:
            dlg.format_secondary_text("Antes, instale pelo terminal e tente de novo:\n\nsudo apt install "
                                      + " ".join(missing))
            dlg.add_buttons("Fechar", Gtk.ResponseType.CANCEL)
        else:
            dlg.format_secondary_text(
                f"Ela é bem menos robótica que a do Ubuntu. O download tem cerca de {voice.DOWNLOAD_MB} MB "
                "(do PyPI e do Hugging Face) e acontece uma vez só; depois a leitura funciona sem internet.")
            dlg.add_buttons("Ficar com a do Ubuntu", Gtk.ResponseType.NO, "Baixar", Gtk.ResponseType.YES)
            dlg.set_default_response(Gtk.ResponseType.YES)
        answer = dlg.run()
        dlg.destroy()
        if answer == Gtk.ResponseType.NO:
            self.set_voice("system")
        if answer != Gtk.ResponseType.YES:
            return False
        self.voice_installer = voice.Installer(lambda t: GLib.idle_add(self.voice_progress, t),
                                               lambda err: GLib.idle_add(self.voice_installed, err))
        self.show_infobar("Baixando a voz Faber…")
        self.voice_installer.start()
        return True

    def voice_progress(self, text):
        # só atualiza a própria mensagem: a barra pode ter sido fechada ou estar com outro aviso
        if self.infobar_label.get_text().startswith("Baixando a voz Faber"):
            self.infobar_label.set_text(f"Baixando a voz Faber… {text}")
        return False

    def voice_installed(self, error):
        self.voice_installer = None
        if error:
            self.show_infobar(f"Não consegui baixar a voz Faber: {error}", Gtk.MessageType.WARNING)
        else:
            self.set_voice("faber")
            self.show_infobar(f"Voz Faber pronta. {cmds.label('read-aloud')} começa a leitura.")
        return False

    def voice_failed(self):
        self.show_infobar("A voz Faber não funcionou agora" + (", então a leitura seguiu com a voz do Ubuntu."
                          if speech.available() else "."), Gtk.MessageType.WARNING)
        return False

    # ---------- novidades ----------
    def show_changelog(self, since=None):
        ChangelogWindow(self, since)

    def changelog_if_new(self):
        """Depois de uma atualização, abre as Novidades uma vez com o que entrou desde a última versão vista."""
        h, _d = updater.version()
        if not h:
            return
        seen = self.cfg.get("seen_version") or updater.previous_version()
        if seen != h:
            self.cfg["seen_version"] = h
            config.save(self.cfg)
            if seen and updater.is_managed():
                self.show_changelog(since=seen)

    def git_history(self):
        def chosen(doc, path, full, date, subject, rel):
            text = gitinfo.show(path, full, rel)
            if text is None:
                self.flash("Não consegui ler essa versão")
                return
            side = self.new_tab(self.other_notebook(doc))
            side.open_snapshot(path, text, full, date, subject)

        self.git_versions("Histórico: escolha uma versão para abrir ao lado…", chosen)

    def refresh_links(self):
        """Atualiza a aba Links (backlinks) em segundo plano, só quando ela está visível."""
        self.links_gen += 1
        if self.stack.get_visible_child_name() != "links":
            return
        doc = self.active
        for child in self.links_list.get_children():
            self.links_list.remove(child)
        if not doc or not doc.path:
            self.links_title.set_text("Abra uma nota para ver quem cita ela")
            return
        self.links_title.set_text("Procurando…")
        gen, target, index = self.links_gen, doc.path, self.index

        def work():
            found = index.backlinks(target, cancelled=lambda: gen != self.links_gen)
            if found is not None:
                GLib.idle_add(self.show_links, gen, target, found)

        threading.Thread(target=work, daemon=True).start()

    def show_links(self, gen, target, found):
        if gen != self.links_gen:
            return False
        name = os.path.basename(target)
        files = sorted({p for p, _n, _l in found})
        self.links_title.set_text(f"{len(files)} nota{'s' if len(files) != 1 else ''} cita{'m' if len(files) != 1 else ''} {name}"
                                  if files else f"Nenhuma nota cita {name}")
        for p, n, line in found:
            row = Gtk.ListBoxRow()
            row.path, row.find = p, None
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=10, margin_end=10,
                          margin_top=5, margin_bottom=5)
            t = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
            t.set_markup(f"<b>{GLib.markup_escape_text(os.path.basename(p))}</b> "
                         f"<span alpha='60%'>:{n}</span>")
            sub = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, label=line)
            sub.get_style_context().add_class("dim-label")
            box.pack_start(t, False, False, 0)
            box.pack_start(sub, False, False, 0)
            row.add(box)
            row.set_tooltip_text(pretty(p))
            self.links_list.add(row)
        self.links_list.show_all()
        return False

    # ---------- painel de tarefas ----------
    def on_sidebar_tab(self):
        self.refresh_links()
        self.tasks_kept.clear()
        self.refresh_tasks()

    def schedule_tasks(self):
        if self.stack.get_visible_child_name() == "tasks" and not self.tasks_timer:
            self.tasks_timer = GLib.timeout_add(250, self.refresh_tasks)
        return False

    def refresh_tasks(self):
        """Relê as tarefas das notas em segundo plano, só com o painel visível."""
        if self.tasks_timer:
            GLib.source_remove(self.tasks_timer)
            self.tasks_timer = None
        self.tasks_gen += 1
        if self.stack.get_visible_child_name() != "tasks" or not self.index:
            return False
        if self.tasks_shown is None:
            self.tasks_title.set_text("Procurando…")
        gen, index = self.tasks_gen, self.index

        def work():
            found = index.tasks(cancelled=lambda: gen != self.tasks_gen)
            if found is not None:
                GLib.idle_add(self.show_tasks, gen, index.root, found)

        threading.Thread(target=work, daemon=True).start()
        return False

    def show_tasks(self, gen, root, found):
        if gen != self.tasks_gen:
            return False
        n_open = sum(not done for _p, _n, done, _l in found)
        files = len({p for p, _n, done, _l in found if not done})
        self.tasks_title.set_text(
            f"{n_open} tarefa{'s' if n_open != 1 else ''} aberta{'s' if n_open != 1 else ''} em {files} "
            f"nota{'s' if files != 1 else ''}" if n_open else
            "Nenhuma tarefa aberta nesta pasta" if found else 'Nenhuma tarefa "- [ ]" nas notas desta pasta')
        rows = [t for t in found if not t[2] or self.cfg["tasks_done"] or (t[0], tasks.label(t[3])) in self.tasks_kept]
        extra, rows = len(rows) - MAX_TASK_ROWS, rows[:MAX_TASK_ROWS]
        if (root, rows, extra) == self.tasks_shown:
            return False
        same_root = self.tasks_shown and self.tasks_shown[0] == root
        self.tasks_shown = (root, rows, extra)
        scroll = self.tasks_sw.get_vadjustment().get_value() if same_root else 0
        for child in self.tasks_list.get_children():
            self.tasks_list.remove(child)
        last = None
        for p, line, done, raw in rows:
            if p != last:
                last = p
                self.tasks_list.add(self.task_header(p, root))
            self.tasks_list.add(self.task_row(p, line, done, raw))
        if extra > 0:
            row = Gtk.ListBoxRow(activatable=False)
            row.add(Gtk.Label(label=f"e mais {extra} tarefas", xalign=0, margin=10))
            self.tasks_list.add(row)
        self.tasks_list.show_all()
        GLib.idle_add(lambda: (self.tasks_sw.get_vadjustment().set_value(scroll), False)[1])
        return False

    def task_header(self, path, root):
        row = Gtk.ListBoxRow(tooltip_text=pretty(path))
        row.path, row.line = path, None
        rel = os.path.splitext(os.path.relpath(path, root))[0]
        label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.START, margin_start=10, margin_end=10,
                          margin_top=8, margin_bottom=2)
        label.set_markup(f"<b>{GLib.markup_escape_text(rel)}</b>")
        row.add(label)
        return row

    def task_row(self, path, line, done, raw):
        row = Gtk.ListBoxRow()
        row.path, row.line = path, line
        box = Gtk.Box(spacing=6, margin_start=10, margin_end=10, margin_top=2, margin_bottom=2)
        check = Gtk.CheckButton(active=done, valign=Gtk.Align.START)
        label = Gtk.Label(label=tasks.label(raw), xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        if done:
            label.get_style_context().add_class("mdview-task-done")
        check.connect("toggled", lambda c: self.on_task_check(path, line, c.get_active(), raw))
        box.pack_start(check, False, False, 0)
        box.pack_start(label, True, True, 0)
        row.add(box)
        return row

    def on_task_row(self, _lb, row):
        if getattr(row, "path", None):
            self.open_file(row.path, line=row.line)

    def on_task_check(self, path, line, checked, raw):
        self.tasks_kept.add((path, tasks.label(raw)))
        if not self.toggle_task(path, line, checked, raw):
            self.tasks_shown = None  # a caixa mudou na tela mas não no arquivo: remonta a lista
        self.schedule_tasks()

    def on_tasks_done(self, button):
        self.cfg["tasks_done"] = button.get_active()
        self.tasks_kept.clear()
        self.refresh_tasks()

    def toggle_task(self, path, line, checked, expected=None):
        try:
            old, new = tasks.toggle(path, line, checked, expected)
        except (OSError, ValueError) as e:
            self.flash(f"Não consegui salvar a tarefa: {e}")
            return False
        for d in self.docs():
            if d.path == path:
                d.task_saved(line, old, new)
        return True

    # ---------- criar nota pelo [[link]] vermelho ----------
    def create_note(self, name, doc, where="here"):
        """Cria a nota que o link cita (nunca sobrescreve), mostra aqui e abre no editor."""
        source = doc.path or doc.snapshot["path"]
        parts = [p.strip() for p in name.strip().strip("/").split("/")]
        if any(not p or p.startswith(".") or not p.isprintable() for p in parts):
            self.flash(f"Não dá para criar uma nota com o nome “{name}”", doc)
            return
        # [[pasta/nota]] conta a partir da raiz; [[nota]] nasce ao lado de quem cita
        path = os.path.join(self.root if len(parts) > 1 else os.path.dirname(source), *parts)
        if not path.lower().endswith(MD_EXT):
            path += ".md"
        title = os.path.splitext(parts[-1])[0] if parts[-1].lower().endswith(MD_EXT) else parts[-1]
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "x", encoding="utf-8") as f:
                f.write(f"# {title}\n\n")
        except FileExistsError:
            pass  # criada por fora enquanto a página estava aberta: só abre
        except OSError as e:
            self.flash(f"Não consegui criar a nota: {e}", doc)
            return
        self.rebuild_tree()
        self.open_file(path, where=where, source=doc)
        for d in self.docs():
            if d.path != path and "[[" in ((d.snapshot or {}).get("text") or d.text or ""):
                d.reload_keep_scroll()  # o link deixa de ser vermelho
        if self.editor_command():
            self.open_in_editor(path)
        self.flash(f"Nota criada: {pretty(path)}")

    def set_link_preview(self, on):
        self.cfg["link_preview"] = on
        self.preview_action.set_state(GLib.Variant("b", on))
        for d in self.docs():
            d.reload_keep_scroll()

    def sync_scroll(self, doc, ratio):
        if not self.cfg["sync_scroll"] or not (self.right.get_visible() and self.right.get_n_pages()):
            return
        nb = doc.get_parent()
        if nb is None:
            return
        other = self.right if nb is self.left else self.left
        target = other.get_nth_page(other.get_current_page())
        if target is not None and target is not doc:
            target.set_scroll_ratio(ratio)

    def set_sync(self, on):
        self.cfg["sync_scroll"] = on
        self.sync_action.set_state(GLib.Variant("b", on))
        self.flash("Rolagem sincronizada ligada" if on else "Rolagem sincronizada desligada")

    def set_git_marks(self, on):
        self.cfg["git_marks"] = on
        self.git_action.set_state(GLib.Variant("b", on))
        for d in self.docs():
            d.reload_keep_scroll()

    def set_live_marks(self, on):
        self.cfg["live_marks"] = on
        self.live_action.set_state(GLib.Variant("b", on))
        if not on:
            for d in self.docs():
                d.live_seen()
        self.flash("Mudanças ao vivo destacadas" if on else "Mudanças ao vivo sem destaque")

    def set_text_width(self, width):
        self.cfg["text_width"] = width
        self.width_action.set_state(GLib.Variant("s", width))
        for d in self.docs():
            d.reload_keep_scroll()

    def toggle_focus(self):
        self.focus_mode = not self.focus_mode
        if self.focus_mode:
            self.pre_focus = {"sidebar": self.btn_side.get_active(), "maximized": self.is_maximized()}
            self.sidebar.hide()
            self.header.hide()
            self.fullscreen()
        else:
            self.unfullscreen()
            self.header.show()
            self.sidebar.set_visible(self.pre_focus["sidebar"] if self.pre_focus else True)
        for nb in (self.left, self.right):
            nb.set_show_tabs(not self.focus_mode)
        for d in self.docs():
            d.statusbar.set_visible(not self.focus_mode)
        if self.focus_mode:
            self.flash("Modo foco — Esc ou F11 para sair")

    def copy_rich(self):
        if self.active and (self.active.path or self.active.snapshot):
            self.active.copy_rich()
            self.flash("Documento copiado com formatação — cole no Docs, Slack, email…")

    def export_html(self):
        doc = self.active
        if not doc:
            return
        src = doc.path or (doc.snapshot["path"] if doc.snapshot else None)
        if not src:
            return
        dlg = Gtk.FileChooserDialog(title="Exportar HTML", parent=self, action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Exportar", Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_folder(os.path.dirname(src))
        dlg.set_current_name(os.path.splitext(os.path.basename(src))[0] + ".html")
        out = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        if out:
            if not out.lower().endswith((".html", ".htm")):
                out += ".html"
            doc.export_html(out, lambda ok, info: self.flash(f"HTML salvo em {pretty(info)}", doc) if ok
                            else self.toast(f"Falha ao exportar: {info}"))

    def present(self):
        doc = self.active
        if not doc:
            return
        if doc.snapshot:
            Presenter(self, doc.snapshot["path"], doc.snapshot["text"])
        elif doc.path:
            Presenter(self, doc.path)

    def show_shortcuts(self):
        cmds.shortcuts_window(self).show_all()

    # =====================================================================
    # atalhos e fechamento
    # =====================================================================
    def on_key(self, _w, ev):
        if Gdk.keyval_name(ev.keyval) == "Escape":
            if self.active and self.active.find_open():
                self.active.hide_find()
                return True
            if self.focus_mode:
                self.toggle_focus()
                return True
            return False
        cid = cmds.match(ev)
        if cid:
            self.run_command(cid)
            return True
        return False

    # =====================================================================
    # atualização automática e "sobre"
    # =====================================================================
    def check_updates(self, manual=False):
        if self.updating:
            return
        if not updater.is_managed():
            if manual:
                self.show_infobar("Esta cópia não se atualiza sozinha: ela não foi instalada pelo install.sh "
                                  "(ou foi instalada com --dev).", Gtk.MessageType.WARNING)
            return
        self.updating = True
        if manual:
            self.flash("Procurando atualizações…")

        def work():
            result = updater.check_and_update()
            GLib.idle_add(self.on_update_result, result, manual)

        threading.Thread(target=work, daemon=True).start()

    def on_update_result(self, r, manual):
        self.updating = False
        st = r["status"]
        if st == "updated":
            lines = [f"<b>mdview atualizado</b> ({r['old']} → {r['new']}). Reinicie para usar a versão nova."]
            if r["changes"]:
                lines.append("  •  " + "\n  •  ".join(GLib.markup_escape_text(c) for c in r["changes"]))
            if r["missing"]:
                lines.append("<b>A versão nova precisa de pacotes:</b> <tt>sudo apt install "
                             + " ".join(r["missing"]) + "</tt>")
            self.show_infobar("\n".join(lines), Gtk.MessageType.INFO, restart=True, markup=True)
        elif manual and st == "uptodate":
            h, d = updater.version()
            self.flash(f"Você já está na versão mais nova ({h}, {d})" if h else "Você já está na versão mais nova")
        elif manual:
            self.show_infobar(f"Atualização não aplicada: {r.get('reason', '')}", Gtk.MessageType.WARNING)
        elif st == "error":
            print("mdview: atualização falhou:", r.get("reason"), file=sys.stderr)
        return False

    def show_infobar(self, text, kind=Gtk.MessageType.INFO, restart=False, markup=False):
        self.infobar.set_message_type(kind)
        if markup:
            self.infobar_label.set_markup(text)
        else:
            self.infobar_label.set_text(text)
        self.infobar_restart.set_visible(restart)
        self.infobar.show()

    def on_infobar_response(self, bar, response):
        bar.hide()
        if response == 1:
            self.restart()

    def restart(self):
        """Reabre o app com a versão nova, restaurando abas e pastas."""
        self.stop_read_aloud()
        if self.voice_installer:
            self.voice_installer.cancel()
        self.save_state()
        for d in self.docs():
            d.cleanup()
        main_py = os.path.join(updater.APP_DIR, "main.py")
        os.execv(sys.executable, [sys.executable, main_py, "--restore"])

    def set_auto_update(self, on):
        self.cfg["auto_update"] = on
        self.autoupdate_action.set_state(GLib.Variant("b", on))
        config.save(self.cfg)
        if on:
            self.check_updates()

    def show_about(self):
        h, d = updater.version()
        dlg = Gtk.AboutDialog(transient_for=self, modal=True, program_name="mdview",
                              version=f"{h} · {d}" if h else "dev",
                              comments="Leitor de Markdown para Ubuntu: abas, links entre notas, git e mais.",
                              website=updater.REPO_WEB, website_label="github.com/ms-gustavo/mdview",
                              license_type=Gtk.License.MIT_X11, authors=["Gustavo"])
        logo = load_logo(128)
        if logo:
            dlg.set_logo(logo)
        else:
            dlg.set_logo_icon_name("mdview")
        dlg.run()
        dlg.destroy()

    def save_state(self):
        cfg = self.cfg
        cfg["maximized"] = self.is_maximized()
        if not cfg["maximized"]:
            cfg["width"], cfg["height"] = self.get_size()
        cfg["pane"] = self.paned.get_position()
        cfg["sidebar"] = self.pre_focus["sidebar"] if self.focus_mode and self.pre_focus else self.btn_side.get_active()
        cfg["sidebar_tab"] = self.stack.get_visible_child_name() or "files"
        cfg["last_root"] = self.root
        cfg["last_file"] = self.active.path if self.active else None
        cfg["tabs"] = self.session_state()
        config.save(cfg)

    def on_close(self, *_):
        self.stop_read_aloud()
        if self.voice_installer:
            self.voice_installer.cancel()
        self.save_state()
        for d in self.docs():
            d.cleanup()
        return False


APP_ID = "io.github.ms_gustavo.mdview"


class App(Gtk.Application):
    """Uma instância só: um segundo "mdview arquivo.md" manda o arquivo para a janela que já existe,
    e assim só um processo grava o config.json (antes o último a fechar apagava os favoritos do outro)."""

    def __init__(self):
        # cópia de desenvolvimento (fora do install.sh) não se mistura com a instalada
        app_id = APP_ID if updater.is_managed() else APP_ID + ".Dev"
        super().__init__(application_id=app_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None

    def do_command_line(self, cmdline):
        args = cmdline.get_arguments()[1:]
        target = args[0] if args else None
        cwd = cmdline.get_cwd() or os.getcwd()
        if self.window is None:
            self.window = Viewer(self, target, cwd)
        else:
            self.window.open_from_command_line(target, cwd)
        return 0


def main():
    GLib.set_prgname("mdview")       # liga a janela ao mdview.desktop (ícone certo na dock)
    GLib.set_application_name("mdview")
    icons = [p for p in (load_logo(s) for s in (256, 64, 32)) if p]
    if icons:
        Gtk.Window.set_default_icon_list(icons)
    else:
        Gtk.Window.set_default_icon_name("mdview")
    sys.exit(App().run(sys.argv))


if __name__ == "__main__":
    main()
