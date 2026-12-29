"""Ler em voz alta, um bloco do documento por vez: voz do Ubuntu (spd-say) ou a voz neural Faber (voice.py)."""
import queue
import shutil
import subprocess
import threading

import voice

SPD = shutil.which("spd-say")
MAX_CHARS = 4000  # o spd-say recebe o texto como argumento: blocos enormes são cortados
BLOCK_PAUSE = 0.4  # segundos de silêncio entre um bloco e outro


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
        self.speak_from(0)
        self.on_done()

    def speak_from(self, start):
        for i, text in enumerate(self.blocks[start:], start):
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

    def stop(self):
        self.stopped = True
        self.cancel_system()
        if self.proc and self.proc.poll() is None:
            self.proc.kill()

    def cancel_system(self):
        if not SPD:
            return
        try:
            subprocess.run([SPD, "-C"], capture_output=True, timeout=5)  # cancela o que estiver falando
        except (OSError, subprocess.SubprocessError):
            pass


class FaberReader(Reader):
    """O mesmo, com a voz Faber. Se ela falhar, avisa por on_fallback() e segue com a voz do Ubuntu."""

    def __init__(self, *args, on_fallback=None, **kw):
        super().__init__(*args, **kw)
        self.on_fallback = on_fallback
        self.synth = None
        self.system = False     # já caiu para a voz do Ubuntu
        self.audio = queue.Queue(maxsize=6)   # frases prontas à frente da que está tocando

    def run(self):
        failed_at = self.play()
        if failed_at is not None and not self.stopped:
            self.system = True
            voice.discard_if_broken()
            if self.on_fallback:
                self.on_fallback()
            if SPD:
                self.speak_from(failed_at)
        self.on_done()

    def put(self, item):
        while not self.stopped:
            try:
                self.audio.put(item, timeout=0.2)
                return
            except queue.Full:
                pass

    def generate(self):
        """Em outra thread: (bloco, amostras/s, áudio); áudio None = fim do bloco; bloco None = fim (ou falha)."""
        i = 0
        try:
            for i, text in enumerate(self.blocks):
                if self.stopped:
                    return
                text = " ".join(text.split())
                if not text:
                    continue
                for rate, pcm in self.synth.speak(text):
                    self.put((i, rate, pcm))
                self.put((i, 0, None))
            self.put((None, 0, None))
        except OSError:
            self.put((None, i, False))

    def play(self):
        """Toca tudo. Devolve None se terminou, ou o bloco em que a voz falhou."""
        current = 0
        try:
            self.synth = voice.Synth(self.rate)
            threading.Thread(target=self.generate, daemon=True).start()
            # um player só para a leitura toda: abrir um por bloco deixava segundos de silêncio entre eles
            sink, fresh = None, True
            while not self.stopped:
                try:
                    i, rate, pcm = self.audio.get(timeout=0.2)
                except queue.Empty:
                    continue
                if i is None:
                    if pcm is not None:
                        return rate                   # o Piper caiu neste bloco
                    if sink:
                        sink.stdin.close()
                        if sink.wait() != 0 and not self.stopped:
                            return current
                    return None
                if pcm is None:
                    fresh = True
                    continue
                if sink is None:
                    sink = self.proc = voice.player(rate)
                    if self.stopped:                  # parou enquanto o som abria
                        sink.kill()
                elif fresh:
                    voice.feed(sink, bytes(2 * int(rate * BLOCK_PAUSE)))
                if fresh:
                    current, fresh = i, False
                    self.on_block(i)
                voice.feed(sink, pcm)
            return None
        except OSError:
            return current
        finally:
            if self.synth:
                self.synth.close()
            if self.proc:
                if self.proc.poll() is None:
                    self.proc.kill()
                self.proc.wait()

    def stop(self):
        self.stopped = True
        if self.system:
            self.cancel_system()
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
