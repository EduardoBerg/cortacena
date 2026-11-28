"""Transcrição local com Whisper (faster-whisper, modelos OpenAI Whisper)."""
import subprocess, shutil, wave
import numpy as np
from pathlib import Path
import imageio_ffmpeg


def ffmpeg_exe():
    return shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()


def extract_audio(video, wav):
    r = subprocess.run([ffmpeg_exe(), "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                        str(wav)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("Falha ao extrair áudio: " + r.stderr[-500:])


def _load_wav(path):
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0


def transcribe(video, workdir, model_size="small", device="cpu", progress=None):
    """Retorna (segments, duration). segments = [{start,end,text,words:[{s,e,w}]}]."""
    from faster_whisper import WhisperModel
    wav = Path(workdir) / "audio.wav"
    extract_audio(video, wav)
    compute = "float16" if device == "cuda" else "int8"
    model = WhisperModel(model_size, device=device, compute_type=compute)
    it, info = model.transcribe(_load_wav(wav), language="pt", word_timestamps=True,
                                vad_filter=True, beam_size=5)
    segs = []
    for s in it:
        segs.append({"start": s.start, "end": s.end, "text": s.text.strip(),
                     "words": [{"s": w.start, "e": w.end, "w": w.word} for w in (s.words or [])]})
        if progress:
            progress(min(s.end / max(info.duration, 1), 1.0))
    return segs, info.duration


def rms_profile(wav, step=0.25):
    """Energia RMS a cada `step` segundos (para detectar risadas/claque em pausas de fala)."""
    with wave.open(str(wav)) as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    n = int(sr * step)
    k = len(a) // n
    return {"step": step, "rms": np.sqrt((a[:k * n].reshape(k, n) ** 2).mean(1)).tolist()}
