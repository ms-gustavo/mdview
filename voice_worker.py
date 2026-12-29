"""Roda no ambiente do Piper (ver voice.py), nunca no app.

Entrada: uma linha JSON por texto. Saída: para cada frase, uma linha JSON com o tamanho e o áudio em seguida;
no fim do texto, {"end": true}.
"""
import json
import sys

from piper_tts import PiperVoice, SynthesisConfig


def main():
    out = sys.stdout.buffer
    voice = PiperVoice.load(sys.argv[1])
    for line in sys.stdin.buffer:
        req = json.loads(line)
        cfg = SynthesisConfig(length_scale=1 / req["speed"])
        for chunk in voice.synthesize(req["text"], syn_config=cfg):
            pcm = chunk.audio_int16_bytes
            out.write(json.dumps({"rate": chunk.sample_rate, "bytes": len(pcm)}).encode() + b"\n")
            out.write(pcm)
            out.flush()
        out.write(b'{"end": true}\n')
        out.flush()


main()
