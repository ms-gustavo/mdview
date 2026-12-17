<p align="center">
  <img src="assets/icon/mdview-256.png" width="128" alt="logo do mdview">
</p>

<h1 align="center">mdview</h1>

<p align="center">
Leitor de Markdown leve para Ubuntu (GTK3 + WebKit), no padrão de renderização do GitHub,<br>
com abas, visão lado a lado, links entre notas e integração com git.
</p>

## Instalar

```bash
git clone https://github.com/ms-gustavo/mdview.git && cd mdview && bash install.sh
```

O `install.sh` instala os pacotes do apt (lista em `apt-packages.txt`), clona o repositório em
`~/.local/share/mdview`, cria o comando `mdview`, o ícone e o atalho no menu de apps, e deixa o mdview
como app padrão para `.md`. A pasta onde você clonou pode ser apagada depois. A cópia instalada busca
atualizações por HTTPS (o repositório é público), então funciona aberta pelo menu, sem chave SSH carregada.

## Atualização automática

A cópia instalada acompanha a branch **main**: ao abrir, e a cada 6 horas, o mdview busca commits novos
em segundo plano e aplica (só avança, nunca sobrescreve mudanças locais). Quando atualiza, aparece uma barra
com o que mudou e o botão **Reiniciar agora**, que reabre o app com as mesmas abas.

- Menu → **Verificar atualizações** força a busca; **Atualizar automaticamente** liga/desliga
- Se a versão nova precisar de um pacote do apt que você não tem, a barra mostra o `sudo apt install` certo
- Pela linha de comando: `~/.local/share/mdview/updater.py --update`
- Para desenvolver: `bash install.sh --dev` faz o comando `mdview` usar a pasta do seu clone, sem atualização automática

## Uso

```bash
mdview notas.md   # abre o arquivo (a árvore começa na raiz do repo git, se houver)
mdview ~/notas    # abre a pasta
mdview            # pasta atual, ou a última sessão se rodar da home / pelo menu
```

Com o mdview já aberto, `mdview outro.md` abre o arquivo numa aba nova da janela que existe (uma instância só,
para as duas não sobrescreverem a configuração uma da outra).

**F1** mostra todos os atalhos. **Ctrl+Shift+P** abre a paleta com todos os comandos.

## Leitura

- Markdown no estilo GitHub: tabelas, ~~riscado~~, links automáticos, task lists, notas de rodapé
- Syntax highlighting nos blocos de código, com botão **Copiar**
- Diagramas ```` ```mermaid ```` e fórmulas `$...$` / `$$...$$` (KaTeX), funcionando offline
- Alerts do GitHub: `> [!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`
- Front matter YAML como tabela; as `tags` viram botões que listam as notas com a mesma tag
- Clique numa imagem para ampliar (clique de novo para ver no tamanho real)
- HTML dentro do `.md` é exibido, mas scripts dele não rodam e a página não navega sozinha
- Links: web e email abrem direto; outros protocolos (`ssh:`, `vscode:`…) pedem confirmação; arquivo executável
  ou `.desktop` não roda: abre a pasta onde ele está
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
| `updater.py` | Atualização automática pela main e integração com o desktop (lançador, ícone, atalho) |
| `install.sh`, `apt-packages.txt` | Instalação |
| `assets/` | CSS, JS da página, logo (`assets/icon/`) e bibliotecas locais (KaTeX, Mermaid, com suas licenças) |

## Licença

MIT. KaTeX e Mermaid, em `assets/vendor/`, têm as próprias licenças (MIT), incluídas nas pastas.
