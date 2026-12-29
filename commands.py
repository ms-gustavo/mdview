"""Tabela única de comandos: alimenta o teclado, a paleta de comandos (Ctrl+Shift+P) e a janela de atalhos."""
from xml.sax.saxutils import escape

from gi.repository import Gdk, Gio, Gtk

# (seção, id, título, atalhos no formato do GTK)
COMMANDS = [
    ("Geral", "commands", "Paleta de comandos", ["<Ctrl><Shift>p"]),
    ("Geral", "shortcuts", "Atalhos do teclado", ["F1", "<Ctrl><Shift>question", "<Ctrl>question"]),
    ("Geral", "focus", "Modo foco (tela cheia, sem barras)", ["F11"]),
    ("Geral", "quit", "Fechar o app", ["<Ctrl>q"]),
    ("Geral", "check-updates", "Verificar atualizações", []),
    ("Geral", "changelog", "Novidades do mdview", []),
    ("Geral", "about", "Sobre o mdview", []),

    ("Arquivos", "quick-open", "Buscar arquivo pelo nome", ["<Ctrl>p"]),
    ("Arquivos", "search-all", "Buscar texto em todos os .md", ["<Ctrl><Shift>f"]),
    ("Arquivos", "filter", "Filtrar notas por tag e front matter", ["<Ctrl><Shift>l"]),
    ("Arquivos", "tags", "Listar tags", []),
    ("Arquivos", "graph", "Grafo das notas", ["<Ctrl><Shift>g"]),
    ("Arquivos", "broken-links", "Relatório de links quebrados", []),
    ("Arquivos", "open-url", "Abrir Markdown de uma URL (GitHub)…", ["<Ctrl>l"]),
    ("Arquivos", "open-file", "Abrir arquivo…", ["<Ctrl>o"]),
    ("Arquivos", "open-folder", "Abrir pasta…", ["<Ctrl><Shift>o"]),
    ("Arquivos", "go-up", "Subir uma pasta", ["<Alt>Up"]),
    ("Arquivos", "refresh", "Recarregar", ["F5", "<Ctrl>r"]),

    ("Documento", "find", "Buscar no documento", ["<Ctrl>f"]),
    ("Documento", "goto-heading", "Ir para título", ["<Ctrl>g"]),
    ("Documento", "back", "Voltar", ["<Alt>Left"]),
    ("Documento", "forward", "Avançar", ["<Alt>Right"]),
    ("Documento", "live-next", "Próxima mudança feita com o arquivo aberto", ["F8"]),
    ("Documento", "live-prev", "Mudança anterior feita com o arquivo aberto", ["<Shift>F8"]),
    ("Documento", "live-seen", "Marcar mudanças como vistas", ["<Ctrl>F8"]),
    ("Documento", "editor", "Abrir no editor", ["<Ctrl>e"]),
    ("Documento", "copy-rich", "Copiar documento formatado", ["<Ctrl><Shift>c"]),
    ("Documento", "pdf", "Exportar PDF…", ["<Ctrl><Shift>e"]),
    ("Documento", "html", "Exportar HTML…", []),
    ("Documento", "present", "Apresentar como slides (divididos por ---)", ["<Ctrl><Shift>a"]),
    ("Documento", "read-aloud", "Ler em voz alta (de novo para parar)", ["<Ctrl><Shift>r"]),
    ("Documento", "voice-faber", "Voz da leitura: Faber (neural)", []),
    ("Documento", "voice-system", "Voz da leitura: a do Ubuntu", []),
    ("Documento", "highlights", "Meus destaques (todas as notas)", ["<Ctrl><Shift>m"]),

    ("Abas", "new-tab", "Nova aba", ["<Ctrl>t"]),
    ("Abas", "close-tab", "Fechar aba", ["<Ctrl>w"]),
    ("Abas", "reopen-tab", "Reabrir aba fechada", ["<Ctrl><Shift>t"]),
    ("Abas", "next-tab", "Próxima aba", ["<Ctrl>Tab", "<Ctrl>Page_Down"]),
    ("Abas", "prev-tab", "Aba anterior", ["<Ctrl><Shift>ISO_Left_Tab", "<Ctrl>Page_Up"]),
    ("Abas", "split", "Lado a lado (abrir do outro lado / juntar)", ["<Ctrl>backslash"]),
    ("Abas", "sync-scroll", "Rolagem sincronizada entre os lados", ["<Ctrl><Shift>bar", "<Ctrl><Shift>backslash"]),

    ("Git", "git-marks", "Destacar mudanças não commitadas", []),
    ("Git", "git-history", "Histórico do arquivo (abrir versão antiga ao lado)", ["<Ctrl><Shift>h"]),
    ("Git", "git-compare", "Comparar com uma versão (mudanças marcadas no texto)", ["<Ctrl><Shift>d"]),

    ("Visual", "sidebar", "Mostrar/ocultar barra lateral", ["<Ctrl>b"]),
    ("Visual", "tab-files", "Barra lateral: Arquivos", ["<Ctrl>1"]),
    ("Visual", "tab-outline", "Barra lateral: Sumário", ["<Ctrl>2"]),
    ("Visual", "tab-links", "Barra lateral: Links (quem cita esta nota)", ["<Ctrl>3"]),
    ("Visual", "tab-tasks", "Barra lateral: Tarefas de todas as notas", ["<Ctrl>4"]),
    ("Visual", "zoom-in", "Aumentar zoom", ["<Ctrl>plus", "<Ctrl><Shift>plus", "<Ctrl>equal", "<Ctrl>KP_Add"]),
    ("Visual", "zoom-out", "Diminuir zoom", ["<Ctrl>minus", "<Ctrl>KP_Subtract"]),
    ("Visual", "zoom-reset", "Zoom normal", ["<Ctrl>0", "<Ctrl>KP_0"]),
    ("Visual", "theme-auto", "Tema: automático", []),
    ("Visual", "theme-light", "Tema: claro", []),
    ("Visual", "theme-dark", "Tema: escuro", []),
    ("Visual", "live-marks", "Destacar mudanças ao vivo (liga/desliga)", []),
    ("Visual", "link-preview", "Prévia ao parar o mouse num link (liga/desliga)", []),
    ("Visual", "width-narrow", "Largura do texto: estreita", []),
    ("Visual", "width-normal", "Largura do texto: normal", []),
    ("Visual", "width-wide", "Largura do texto: larga", []),
    ("Visual", "width-full", "Largura do texto: tela toda", []),
]

# dicas de mouse mostradas na janela de atalhos
MOUSE_HINTS = [
    "Ctrl+clique ou botão do meio: abrir em nova aba (árvore e links)",
    "Ctrl+Shift+clique: abrir do outro lado",
    "Botão direito na árvore: mais opções",
    "Arrastar uma aba: reordenar ou mudar de lado",
    "Botões laterais do mouse: voltar / avançar",
    "Clique numa imagem: ampliar",
    "Selecionar texto: botão Destacar (clique no destaque para remover)",
    "Clique no título de uma tabela: ordenar",
    "Parar o mouse num link para outra nota ou numa nota de rodapé: prévia",
    "Clique num [[link]] vermelho: cria a nota e abre no editor",
    "Clique numa tarefa [ ]: marca e salva no arquivo",
]

_MASK = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.MOD1_MASK


def _parse_all():
    table = []
    for _sec, cid, _title, accels in COMMANDS:
        for a in accels:
            key, mods = Gtk.accelerator_parse(a)
            if key:
                table.append((Gdk.keyval_to_lower(key), mods & _MASK, cid))
    return table


_KEYS = None


def match(event):
    """id do comando que corresponde à tecla pressionada, ou None."""
    global _KEYS
    if _KEYS is None:
        _KEYS = _parse_all()
    kv = Gdk.keyval_to_lower(event.keyval)
    mods = event.state & _MASK
    for key, m, cid in _KEYS:
        if key == kv and m == mods:
            return cid
    return None


def label(cid):
    """Texto do primeiro atalho do comando, ex.: 'Ctrl+Shift+P'."""
    for _sec, c, _title, accels in COMMANDS:
        if c == cid and accels:
            key, mods = Gtk.accelerator_parse(accels[0])
            parts = [name for flag, name in ((Gdk.ModifierType.CONTROL_MASK, "Ctrl"),
                                             (Gdk.ModifierType.SHIFT_MASK, "Shift"),
                                             (Gdk.ModifierType.MOD1_MASK, "Alt")) if mods & flag]
            return "+".join(parts + [Gtk.accelerator_get_label(key, 0)])
    return ""


def title(cid):
    return next((t for _s, c, t, _a in COMMANDS if c == cid), cid)


def shortcuts_window(parent):
    """Monta a Gtk.ShortcutsWindow (a tela de atalhos padrão do GNOME) a partir da tabela."""
    groups = {}
    for sec, cid, ttl, accels in COMMANDS:
        if accels:
            groups.setdefault(sec, []).append((ttl, " ".join(accels[:2])))
    parts = ['<interface><object class="GtkShortcutsWindow" id="win"><property name="modal">1</property>'
             '<child><object class="GtkShortcutsSection"><property name="visible">1</property>'
             '<property name="section-name">main</property><property name="max-height">12</property>']
    for sec, rows in groups.items():
        parts.append(f'<child><object class="GtkShortcutsGroup"><property name="visible">1</property>'
                     f'<property name="title">{escape(sec)}</property>')
        for ttl, accel in rows:
            parts.append('<child><object class="GtkShortcutsShortcut"><property name="visible">1</property>'
                         f'<property name="accelerator">{escape(accel)}</property>'
                         f'<property name="title">{escape(ttl)}</property></object></child>')
        parts.append("</object></child>")
    parts.append('<child><object class="GtkShortcutsGroup" id="mouse"><property name="visible">1</property>'
                 '<property name="title">Mouse</property></object></child>')
    parts.append("</object></child></object></interface>")
    builder = Gtk.Builder.new_from_string("".join(parts), -1)
    win = builder.get_object("win")
    mouse = builder.get_object("mouse")
    for hint in MOUSE_HINTS:
        sc = Gtk.ShortcutsShortcut(visible=True, title=hint, shortcut_type=Gtk.ShortcutType.GESTURE,
                                   icon=Gio.ThemedIcon.new("input-mouse-symbolic"))
        mouse.add(sc)
    win.set_title("Atalhos do teclado")
    win.set_transient_for(parent)
    return win
