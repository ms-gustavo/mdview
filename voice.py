"""Voz neural Faber (Piper), opcional: baixa sob demanda e gera a fala em outro processo.

Exceção combinada à regra do apt: o Piper não existe no apt do Ubuntu, então ele vem do PyPI para um
ambiente Python só dele em ~/.local/share/mdview-voz, sem tocar no Python do sistema. Sem o download,
a leitura continua com a voz do Ubuntu.
"""
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.request

DATA = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
DIR = os.path.join(DATA, "mdview-voz")
VENV_PY = os.path.join(DIR, "venv", "bin", "python")
MODEL = os.path.join(DIR, "pt_BR-faber-medium.onnx")
READY = os.path.join(DIR, "pronto")          # gravado no fim: download pela metade não conta como instalado
WORKER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "voice_worker.py")
PLAYER = "paplay"
PIPER = "piper-tts==1.9.3"
DOWNLOAD_MB = 140
# revisão fixa e conferida pelo sha256: o arquivo não muda sem passar pela main
MODEL_URL = ("https://huggingface.co/rhasspy/piper-voices/resolve/b35e8d70c72a6e090b48d2886a80bce91d8a9593/"
             "pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx")
FILES = [
    (MODEL_URL, MODEL, "75e913eb463db0b6ac7ddf68d3e4c9ac19ace36dc3b710a81039b448352b8ffc"),
    (MODEL_URL + ".json", MODEL + ".json", "6b6801319e5a70aa4d75c63343515f55d1cd671ecd1ac511586bc16216812261"),
]


def installed():
    return os.path.isfile(READY) and os.path.isfile(MODEL) and os.path.exists(VENV_PY)


def discard_if_broken():
    """Uma versão nova do Ubuntu troca o Python e quebra o ambiente: aí volta a oferecer o download."""
    try:
        ok = subprocess.run([VENV_PY, "-I", "-c", "import piper_tts"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    if not ok and os.path.exists(READY):
        os.remove(READY)


def missing_packages():
    """O que falta do apt para baixar ou tocar a voz."""
    missing = []
    if not shutil.which(PLAYER):
        missing.append("pulseaudio-utils")
    try:
        import ensurepip  # noqa: F401  (vem do python3-venv; sem ele o venv não tem pip)
    except ImportError:
        missing.append("python3-venv")
    return missing


class Cancelled(Exception):
    pass


class Installer:
    """Baixa tudo numa thread. on_progress(texto) e on_done(erro ou None) são chamados fora da thread do GTK."""

    def __init__(self, on_progress, on_done):
        self.on_progress, self.on_done = on_progress, on_done
        self.cancelled = False
        self.proc = None
        self.thread = threading.Thread(target=self.run, daemon=True)

    def start(self):
        self.thread.start()

    def cancel(self):
        self.cancelled = True
        if self.proc and self.proc.poll() is None:
            self.proc.kill()

    def run(self):
        error = None
        try:
            self.install()
        except Cancelled:
            return
        except (OSError, ValueError) as e:
            error = str(e)
        if not self.cancelled:
            self.on_done(error)

    def install(self):
        os.makedirs(DIR, exist_ok=True)
        if os.path.exists(READY):
            os.remove(READY)
        self.on_progress("preparando")
        self.command([sys.executable, "-m", "venv", "--clear", os.path.join(DIR, "venv")])
        self.on_progress("programa de voz (78 MB)")
        self.command([VENV_PY, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                      "--no-cache-dir", "--only-binary", ":all:", PIPER])
        for url, path, sha in FILES:
            self.fetch(url, path, sha)
        with open(READY, "w", encoding="utf-8") as f:
            f.write(PIPER + "\n")

    def command(self, args):
        self.check()
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                     env=dict(os.environ, PIP_USER="0"))
        err = self.proc.communicate()[1]
        self.check()
        if self.proc.returncode != 0:
            lines = [ln for ln in err.strip().splitlines() if ln.strip()]
            raise OSError(lines[-1] if lines else f"{os.path.basename(args[0])} falhou")

    def fetch(self, url, path, sha):
        tmp, digest, done, shown = path + ".tmp", hashlib.sha256(), 0, None
        with urllib.request.urlopen(url, timeout=30) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while chunk := r.read(1 << 18):
                self.check()
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                pct = done * 100 // total if total else None
                if total > 1 << 20 and pct != shown:
                    shown = pct
                    self.on_progress(f"{pct}% de {total >> 20} MB")
        if digest.hexdigest() != sha:
            os.remove(tmp)
            raise ValueError("o arquivo da voz chegou diferente do esperado; tente de novo")
        os.replace(tmp, path)

    def check(self):
        if self.cancelled:
            raise Cancelled


class Synth:
    """Processo do Piper: recebe um texto e devolve o áudio frase a frase."""

    def __init__(self, rate=0):
        self.speed = 2 ** (max(-100, min(100, rate)) / 100)   # -100 = metade da velocidade, 100 = dobro
        self.proc = subprocess.Popen([VENV_PY, "-I", WORKER, MODEL], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def speak(self, text):
        """Gera (amostras por segundo, áudio PCM de 16 bits mono); OSError se o Piper cair."""
        try:
            self.proc.stdin.write(json.dumps({"text": text, "speed": self.speed}).encode() + b"\n")
            self.proc.stdin.flush()
            while True:
                head = json.loads(self.proc.stdout.readline() or b"null")
                if head is None:
                    raise OSError("o Piper parou")
                if head.get("end"):
                    return
                pcm = self.proc.stdout.read(head["bytes"])
                if len(pcm) != head["bytes"]:
                    raise OSError("o Piper parou")
                yield head["rate"], pcm
        except ValueError as e:
            raise OSError(str(e)) from e

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()


def player(rate):
    """paplay lendo o áudio da entrada, com pouca folga: assim o destaque na página acompanha o som."""
    proc = subprocess.Popen([PLAYER, "--raw", "--latency-msec=100", "--format=s16le", "--channels=1", f"--rate={rate}",
                             "--client-name=mdview", "--stream-name=Leitura em voz alta"],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        fcntl.fcntl(proc.stdin, fcntl.F_SETPIPE_SZ, 4096)
    except (OSError, AttributeError):   # F_SETPIPE_SZ só existe do Python 3.10 em diante
        pass
    return proc


def feed(proc, pcm):
    """Entrega o áudio ao player; volta quando quase tudo já tocou."""
    proc.stdin.write(pcm)
    proc.stdin.flush()
