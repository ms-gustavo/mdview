"""Ler em voz alta com o Speech Dispatcher do Ubuntu (spd-say), um bloco do documento por vez."""
import shutil
import subprocess
import threading

SPD = shutil.which("spd-say")
MAX_CHARS = 4000  # o spd-say recebe o texto como argumento: blocos enormes são cortados


def available():
    return SPD is not None


class Reader:
    """Fala uma lista de textos em sequência; on_block(i) antes de cada um e on_done() no fim."""

    def __init__(self, blocks, on_block, on_done, language="pt-BR", rate=0):
        self.blocks = blocks
        self.on_block, self.on_done = on_block, on_done
        self.language, self.rate = language, rate
        self.stopped = False
        self.proc = None
        self.thread = threading.Thread(target=self.run, daemon=True)

    def start(self):
        self.thread.start()

    def run(self):
        for i, text in enumerate(self.blocks):
            if self.stopped:
                break
            text = " ".join(text.split())[:MAX_CHARS]
            if not text:
                continue
            self.on_block(i)
            # -w espera terminar de falar; o timeout evita travar se o áudio não responder
            words = len(text.split())
            try:
                self.proc = subprocess.Popen([SPD, "-w", "-l", self.language, "-r", str(self.rate), "--", text],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.proc.wait(timeout=10 + words)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            except OSError:
                break
        self.on_done()

    def stop(self):
        self.stopped = True
        try:
            subprocess.run([SPD, "-C"], capture_output=True, timeout=5)  # cancela o que estiver falando
        except (OSError, subprocess.SubprocessError):
            pass
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
