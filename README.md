# mdview

Leitor de Markdown leve para Ubuntu (GTK3 + WebKit), no padrão de renderização do GitHub,
com abas, visão lado a lado, links entre notas e integração com git.

## Instalar

```bash
bash install.sh
```

Instala em `~/.local/share/mdview`, cria o comando `mdview` e vira o app padrão para `.md`.
Dependências (via apt): `python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-webkit2-4.1`, `python3-markdown-it`,
`python3-mdit-py-plugins`, `python3-linkify-it`, `python3-pygments`, `python3-yaml` e `git` (opcional).

## Uso

```bash
mdview notas.md   # abre o arquivo (a árvore começa na raiz do repo git, se houver)
mdview ~/notas    # abre a pasta
mdview            # pasta atual, ou a última sessão se rodar da home / pelo menu
```

**F1** mostra todos os atalhos. **Ctrl+Shift+P** abre a paleta com todos os comandos.

## Leitura

- Markdown no estilo GitHub: tabelas, ~~riscado~~, links automáticos, task lists, notas de rodapé
- Syntax highlighting nos blocos de código, com botão **Copiar**
- Diagramas ```` ```mermaid ```` e fórmulas `$...$` / `$$...$$` (KaTeX), funcionando offline
- Alerts do GitHub: `> [!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`
- Front matter YAML como tabela; as `tags` viram botões que listam as notas com a mesma tag
- Clique numa imagem para ampliar (clique de novo para ver no tamanho real)
- Barra de status com palavras, tempo de leitura e situação no git
- Largura do texto, tema e **modo foco** (F11: tela cheia, sem barras) no menu **Visual**

## Notas ligadas (estilo Obsidian)

- `[[nota]]`, `[[pasta/nota]]`, `[[nota#Título]]`, `[[nota|texto do link]]` e `[[#Título]]`
- A nota é procurada pelo nome em toda a pasta raiz; se houver duas com o mesmo nome, vale a mais próxima
- Links para notas que não existem aparecem em vermelho tracejado
- Aba **Links** (Ctrl+3): quais notas citam a nota aberta, por `[[wikilink]]` ou `[link](nota.md)`

## Abas e lado a lado

- **Na árvore e nos links:** clique abre na aba atual; `Ctrl+clique` ou botão do meio abre em nova aba;
  `Ctrl+Shift+clique` abre do outro lado; botão direito na árvore mostra todas as opções
- Arraste abas para reordenar ou mudar de lado
- **Rolagem sincronizada** (`Ctrl+Shift+\`): rolar um lado rola o outro na mesma proporção
- As abas abertas (dos dois lados) voltam na próxima sessão

## Git

- **Mudanças não commitadas** aparecem na margem: verde = linha nova, azul = alterada,
  triângulo vermelho = algo foi removido ali (liga/desliga em Menu → Git)
- **Histórico do arquivo** (`Ctrl+Shift+H`): escolha um commit e a versão antiga abre ao lado,
  somente leitura, para comparar (combine com a rolagem sincronizada)

## Compartilhar

- **Copiar documento formatado** (`Ctrl+Shift+C`): cola com formatação no Docs, Slack, email…
- **Exportar PDF** (`Ctrl+Shift+E`) em A4, e **exportar HTML** num arquivo único
  (fórmulas e diagramas já renderizados; imagens continuam como caminhos relativos)
- **Apresentar** (`Ctrl+Shift+A`): o documento vira slides divididos por `---`, em tela cheia.
  Setas, espaço ou clique avançam; `Esc` sai

## Atalhos principais

| Atalho | Ação |
|---|---|
| `F1` | Todos os atalhos |
| `Ctrl+Shift+P` | Paleta de comandos |
| `Ctrl+P` / `Ctrl+Shift+F` | Buscar arquivo pelo nome / texto em todos os `.md` |
| `Ctrl+F` / `Ctrl+G` | Buscar no documento / ir para título |
| `Ctrl+T` / `Ctrl+W` / `Ctrl+Shift+T` | Nova aba / fechar / reabrir |
| `Ctrl+\` | Lado a lado |
| `Alt+←` / `Alt+→` / `Alt+↑` | Voltar / avançar / subir pasta |
| `Ctrl+B`, `Ctrl+1/2/3` | Barra lateral; abas Arquivos / Sumário / Links |
| `Ctrl+E` | Abrir no editor |
| `F11` | Modo foco |
| `Ctrl+Q` | Fechar o app |

Botão direito na página → **Inspecionar** abre o DevTools do WebKit.

## Configuração

`~/.config/mdview/config.json` guarda janela, zoom, tema, largura do texto, abas, favoritos e recentes.
Para escolher o editor do `Ctrl+E`, defina por exemplo `"editor": "code"`.
Sem isso ele usa o primeiro que achar: VS Code, VSCodium, GNOME Text Editor, gedit, Kate…

Erros ficam em `~/.cache/mdview.log` quando o app é aberto fora do terminal.

## Estrutura

| Arquivo | O que faz |
|---|---|
| `main.py` | Janela: abas, lado a lado, árvore, sumário, links, menus, modo foco |
| `docview.py` | Uma aba: página WebKit, busca, histórico, status, exportação |
| `render.py` | Markdown → HTML (markdown-it-py + Pygments), wikilinks, slides |
| `notes.py` | Índice das notas: resolve `[[wikilinks]]`, backlinks e tags |
| `gitinfo.py` | Mudanças desde o último commit, histórico e versões antigas |
| `commands.py` | Tabela única de comandos e atalhos (teclado, paleta e janela de atalhos) |
| `palette.py` | Janela de busca genérica |
| `present.py` | Modo apresentação |
| `config.py` | Estado salvo |
| `assets/` | CSS, JS da página e bibliotecas locais (KaTeX, Mermaid, com suas licenças) |

## Licença

MIT. KaTeX e Mermaid, em `assets/vendor/`, têm as próprias licenças (MIT), incluídas nas pastas.
