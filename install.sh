#!/usr/bin/env bash
# Instala o mdview como um clone do repositório em ~/.local/share/mdview.
# Dali ele se atualiza sozinho a cada commit novo na branch main.
#
#   bash install.sh          instala/atualiza a partir do GitHub (recomendado)
#   bash install.sh --dev    usa ESTA pasta direto, sem atualização automática (para desenvolver)
set -e
cd "$(dirname "$0")"
HERE="$(pwd)"

grep -v '^\s*#' apt-packages.txt | xargs sudo apt install -y

if [ "$1" = "--dev" ]; then
  /usr/bin/python3 "$HERE/updater.py" --integrate
else
  # HTTPS de propósito: o repositório é público e a atualização em segundo plano não depende de chave SSH
  REPO_URL="${MDVIEW_REPO:-https://github.com/ms-gustavo/mdview.git}"
  DEST="$HOME/.local/share/mdview"
  if [ -d "$DEST/.git" ]; then
    git -C "$DEST" remote set-url origin "$REPO_URL"
    git -C "$DEST" fetch origin main
    git -C "$DEST" checkout -q main
    git -C "$DEST" merge --ff-only origin/main || echo "Aviso: a cópia instalada tem mudanças locais; não atualizei."
  else
    rm -rf "$DEST"   # instalação antiga (cópia sem git)
    git clone --branch main "$REPO_URL" "$DEST"
  fi
  touch "$DEST/.mdview-managed"
  /usr/bin/python3 "$DEST/updater.py" --integrate
fi

xdg-mime default mdview.desktop text/markdown
xdg-mime default mdview.desktop text/x-markdown

echo "Pronto. Rode: mdview arquivo.md  |  mdview ~/pasta  |  mdview"
