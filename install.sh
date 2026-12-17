#!/usr/bin/env bash
# Instala o mdview em ~/.local e o define como app padrão para arquivos .md
set -e
cd "$(dirname "$0")"

sudo apt install -y python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 \
  python3-markdown-it python3-mdit-py-plugins python3-linkify-it python3-pygments python3-yaml git

DEST="$HOME/.local/share/mdview"
rm -rf "$DEST"
mkdir -p "$DEST" "$HOME/.local/bin" "$HOME/.local/share/applications"
cp -r ./*.py assets "$DEST"/

# substitui o script único da versão anterior por um lançador
rm -f "$HOME/.local/bin/mdview"
cat > "$HOME/.local/bin/mdview" <<EOF
#!/bin/sh
exec /usr/bin/python3 "$DEST/main.py" "\$@"
EOF
chmod 755 "$HOME/.local/bin/mdview"

cat > "$HOME/.local/share/applications/mdview.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=mdview
Comment=Leitor de Markdown
Exec=$HOME/.local/bin/mdview %f
Icon=text-x-generic
Terminal=false
Categories=Utility;TextTools;
MimeType=text/markdown;text/x-markdown;
EOF

update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
xdg-mime default mdview.desktop text/markdown
xdg-mime default mdview.desktop text/x-markdown

echo "Pronto. Rode: mdview arquivo.md  |  mdview ~/pasta  |  mdview"
