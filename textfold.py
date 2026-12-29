"""Texto sem acento e em minúsculas, para as buscas: "acao" encontra "Ação"."""
import unicodedata


class _Fold(dict):
    """Tabela do str.translate, preenchida conforme os caracteres aparecem."""

    def __missing__(self, code):
        ch = chr(code)
        base = unicodedata.normalize("NFD", ch)
        out = base[0] if all(unicodedata.combining(c) for c in base[1:]) else ch
        low = out.lower()
        self[code] = low if len(low) == 1 else out
        return self[code]


_TABLE = _Fold()


def nfc(text):
    """Junta letra + acento separados (comum em arquivos vindos do macOS) num caractere só."""
    return text if text.isascii() else unicodedata.normalize("NFC", text)


def fold(text):
    """Sem acento e em minúsculas. Para texto em NFC, cada posição corresponde à do original."""
    return text.lower() if text.isascii() else nfc(text).translate(_TABLE)
