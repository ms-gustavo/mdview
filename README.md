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
- Depois de atualizar, a janela **Novidades** abre sozinha uma vez com o que mudou (os commits novos marcados).
  Ela também fica em Menu → Novidades
- Para desenvolver: `bash install.sh --dev` faz o comando `mdview` usar a pasta do seu clone, sem atualização automática

## Uso

```bash
mdview notas.md   # abre o arquivo (a árvore começa na raiz do repo git, se houver)
mdview ~/notas    # abre a pasta
mdview            # pasta atual, ou a última sessão se rodar da home / pelo menu
mdview https://github.com/dono/repo   # abre o README (ou qualquer .md de uma URL)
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
- **Checklists clicáveis:** marcar um `- [ ]` salva o `[x]` direto no arquivo
- **Tabelas interativas:** clique no título de uma coluna para ordenar (números e datas na ordem certa);
  passando o mouse aparecem **Filtrar linhas** e **Copiar CSV** (só as linhas visíveis)
- **Destaques pessoais:** selecione um trecho e clique em **Destacar**. Ele fica guardado no mdview
  (`~/.local/share/mdview/highlights.json`), o `.md` não muda. Clique no destaque para remover;
  `Ctrl+Shift+M` lista os destaques de todas as notas
- **Continua de onde parou:** reabrir o app, voltar a uma nota ou usar **Voltar** abre no ponto em que a leitura
  estava. Fica em `~/.local/share/mdview/positions.json` (as 500 notas mais recentes)
- **Mudanças ao vivo:** quando um editor ou uma IA altera o arquivo aberto, o que entrou fica em verde, o que foi
  alterado em amarelo e uma linha tracejada marca onde algo saiu (passe o mouse para ver o texto de antes).
  `F8` / `Shift+F8` pulam entre as mudanças e `Ctrl+F8` marca como vistas. Não precisa de git.
  Liga/desliga em Menu → Visual
- **Ler em voz alta** (`Ctrl+Shift+R`, de novo para parar): lê a partir da seleção ou do que está na tela,
  marcando o parágrafo atual. Na primeira vez oferece a voz neural **Faber** (Piper), que baixa cerca de 140 MB
  para `~/.local/share/mdview-voz` e depois funciona sem internet. Sem ela, usa a voz do Ubuntu
  (`speech-dispatcher`). Para trocar: Menu → Voz da leitura. Velocidade em `speech_rate` (-100 a 100) e idioma da
  voz do Ubuntu em `speech_language`, no `config.json`
- **Abrir de uma URL** (`Ctrl+L`): link de um `.md` no GitHub, de um repositório (abre o README) ou de qualquer
  `.md` na web. Imagens e links relativos funcionam, e links para outros `.md` abrem no próprio mdview.
  Repositório privado não funciona por aqui

## Notas ligadas (estilo Obsidian)

- `[[nota]]`, `[[pasta/nota]]`, `[[nota#Título]]`, `[[nota|texto do link]]` e `[[#Título]]`
- A nota é procurada pelo nome em toda a pasta raiz; se houver duas com o mesmo nome, vale a mais próxima
- Links para notas que não existem aparecem em vermelho tracejado; **clicar cria a nota** e abre no seu editor.
  `[[nota]]` nasce ao lado de quem cita, `[[pasta/nota]]` a partir da pasta raiz
- **Embutir:** `![[nota]]` ou `![[nota#Título]]` sozinho no parágrafo mostra o conteúdo ali mesmo, e
  `![[imagem.png]]` ou `![[imagem.png|300]]` (largura) mostra a imagem. No meio de um texto, a nota vira só um link
- **Prévia:** pare o mouse num link para outra nota (ou numa nota de rodapé) para ver o começo dela, ou a seção
  citada, sem sair da página. Liga/desliga em Menu → Visual
- Aba **Tarefas** (Ctrl+4): os `- [ ]` de todas as notas da pasta, agrupados por nota. Marcar ali salva no arquivo;
  clicar no texto abre a nota na tarefa
- Aba **Links** (Ctrl+3): quais notas citam a nota aberta, por `[[wikilink]]` ou `[link](nota.md)`
- **Grafo das notas** (`Ctrl+Shift+G`): quem cita quem, com zoom, arrastar e clique para abrir.
  A chave "Só ao redor da nota aberta" mostra só as notas a até dois passos da atual
- **Filtrar notas** (`Ctrl+Shift+L`) pelo front matter: `tag:ct status:aberto`, `#ideia`, `-status:fechado`
  (o `-` exclui), `prazo:2026` ou um pedaço do nome do arquivo. Clicar numa tag abre esse filtro
- **Links quebrados** (Menu): lista os `[[wikilinks]]`, links e imagens que apontam para algo que não existe

As buscas ignoram acentos e maiúsculas: `acao` encontra "Ação".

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
- **Comparar com uma versão** (`Ctrl+Shift+D`): abre ao lado o arquivo atual com as mudanças desde aquele
  commit marcadas no texto: palavras que entraram em verde, que saíram riscadas em vermelho, e uma barra na
  margem de cada bloco novo, removido ou alterado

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
| `Ctrl+B`, `Ctrl+1/2/3/4` | Barra lateral; abas Arquivos / Sumário / Links / Tarefas |
| `F8` / `Shift+F8` / `Ctrl+F8` | Próxima mudança ao vivo / anterior / marcar como vistas |
| `Ctrl+E` | Abrir no editor |
| `Ctrl+Shift+L` / `Ctrl+Shift+G` | Filtrar notas / grafo das notas |
| `Ctrl+Shift+D` / `Ctrl+Shift+H` | Comparar com uma versão do git / abrir versão antiga |
| `Ctrl+Shift+R` / `Ctrl+Shift+M` | Ler em voz alta / meus destaques |
| `Ctrl+L` | Abrir Markdown de uma URL |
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
| `notes.py` | Índice das notas: resolve `[[wikilinks]]`, backlinks, tags, filtro, links quebrados e grafo |
| `gitinfo.py` | Mudanças desde o último commit, histórico e versões antigas |
| `mddiff.py` | Diff entre duas versões marcado no próprio Markdown |
| `graph.py`, `assets/graph.js` | Janela do grafo das notas |
| `livediff.py` | O que mudou no arquivo enquanto ele está aberto |
| `tasks.py` | Tarefas `- [ ]`: achar nas notas e marcar no arquivo |
| `positions.py` | Onde a leitura de cada nota parou |
| `textfold.py` | Busca sem acento |
| `highlights.py` | Destaques pessoais (fora do `.md`) |
| `speech.py` | Ler em voz alta (voz do Ubuntu ou Faber) |
| `voice.py`, `voice_worker.py` | Voz neural Faber: download e geração da fala com o Piper |
| `remote.py` | Abrir `.md` de uma URL (GitHub) |
| `changelog.py` | Janela Novidades, a partir dos commits |
| `commands.py` | Tabela única de comandos e atalhos (teclado, paleta e janela de atalhos) |
| `palette.py` | Janela de busca genérica |
| `present.py` | Modo apresentação |
| `config.py` | Estado salvo |
| `updater.py` | Atualização automática pela main e integração com o desktop (lançador, ícone, atalho) |
| `install.sh`, `apt-packages.txt` | Instalação |
| `assets/` | CSS, JS da página, logo (`assets/icon/`) e bibliotecas locais (KaTeX, Mermaid, com suas licenças) |

## Licença

MIT. KaTeX e Mermaid, em `assets/vendor/`, têm as próprias licenças (MIT), incluídas nas pastas.
