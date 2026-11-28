"""Corte, enquadramento 9:16 preservando rostos, legendas embutidas e exportação."""
import subprocess
from pathlib import Path
import cv2
import numpy as np
from transcriber import ffmpeg_exe

W, H = 1080, 1920


def _ts(t, sep=","):
    ms = int(round(t * 1000))
    h, r = divmod(ms, 3600000)
    m, r = divmod(r, 60000)
    s, ms = divmod(r, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def subtitle_lines(segments, start, end, max_chars=28):
    """Linhas curtas via timestamps de palavras, relativas ao início do corte."""
    lines, cur = [], []
    for s in segments:
        if s["end"] <= start or s["start"] >= end:
            continue
        words = s["words"] or [{"s": s["start"], "e": s["end"], "w": s["text"]}]
        for w in words:
            if w["e"] <= start or w["s"] >= end:
                continue
            cur.append(w)
            txt = " ".join(x["w"].strip() for x in cur)
            if len(txt) >= max_chars or w["w"].strip()[-1:] in (".", "!", "?"):
                lines.append((max(cur[0]["s"], start) - start, min(w["e"], end) - start, txt))
                cur = []
    if cur:
        lines.append((max(cur[0]["s"], start) - start, min(cur[-1]["e"], end) - start,
                      " ".join(x["w"].strip() for x in cur)))
    return lines


def write_srt(lines, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, (a, b, t) in enumerate(lines, 1):
            f.write(f"{i}\n{_ts(a)} --> {_ts(b)}\n{t}\n\n")


def write_ass(lines, path, duration, title=None, watermark=None, cap_top=1280, title_bottom=1330):
    hdr = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
           "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,"
           "BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,"
           "Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
           # legenda: branca, negrito, contorno preto, logo abaixo do vídeo (alinhamento 8 = topo central)
           f"Style: Default,Arial,66,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,5,0,8,50,50,{cap_top},1\n"
           # título: amarelo, negrito, contorno preto, acima do vídeo (alinhamento 2 = base central)
           f"Style: Title,Arial,84,&H0000FFFF,&H000000FF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,6,0,2,50,50,{title_bottom},1\n"
           # marca d'água: branca semitransparente, canto superior esquerdo
           "Style: Mark,Arial,40,&H80FFFFFF,&H000000FF,&H80000000,&H80000000,1,0,0,0,100,100,0,0,1,2,0,7,50,50,90,1\n\n"
           "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    end = _ts(duration, '.')[:-1]
    with open(path, "w", encoding="utf-8") as f:
        f.write(hdr)
        if title:
            f.write(f"Dialogue: 0,0:00:00.00,{end},Title,,0,0,0,,{title.upper()}\n")
        if watermark:
            f.write(f"Dialogue: 0,0:00:00.00,{end},Mark,,0,0,0,,{watermark}\n")
        for a, b, t in lines:
            f.write(f"Dialogue: 1,{_ts(a, '.')[:-1]},{_ts(b, '.')[:-1]},Default,,0,0,0,,{t.upper()}\n")


def video_size(video):
    cap = cv2.VideoCapture(str(video))
    w, h = int(cap.get(3)), int(cap.get(4))
    cap.release()
    return w, h


def detect_faces(video, start, end, n=8):
    """(x_central, largura) normalizados dos rostos, ou None se não houver rostos."""
    cap = cv2.VideoCapture(str(video))
    det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    xs, ws = [], []
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_MSEC, (start + (end - start) * (k + .5) / n) * 1000)
        ok, fr = cap.read()
        if not ok:
            continue
        sc = 640 / fr.shape[1]
        g = cv2.cvtColor(cv2.resize(fr, None, fx=sc, fy=sc), cv2.COLOR_BGR2GRAY)
        fs = det.detectMultiScale(g, 1.1, 5, minSize=(30, 30))
        if len(fs):
            x0 = min(f[0] for f in fs)
            x1 = max(f[0] + f[2] for f in fs)
            xs.append((x0 + x1) / 2 / g.shape[1])
            ws.append((x1 - x0) / g.shape[1])
    cap.release()
    if len(xs) < max(2, n // 4):
        return None
    return float(np.median(xs)), float(max(ws))


BAND_CENTER = 930  # centro vertical da faixa de vídeo (estilo "cortes" de Shorts)


def render_clip(video, start, end, segments, out_mp4, out_srt, title=None, watermark="CortaCena AI"):
    """Gera MP4 1080x1920 (H.264/AAC): faixa de vídeo central sobre fundo desfocado, título amarelo
    acima, legenda branca abaixo e marca d'água. Retorna o modo de enquadramento."""
    out_mp4, out_srt = Path(out_mp4), Path(out_srt)
    vw, vh = video_size(video)
    lines = subtitle_lines(segments, start, end, max_chars=16)
    write_srt(lines, out_srt)
    ass = out_mp4.with_suffix(".ass")
    if vw > vh:
        fg_h = round(W * vh / vw / 2) * 2
        top = BAND_CENTER - fg_h // 2
        write_ass(lines, ass, end - start, title, watermark,
                  cap_top=top + fg_h + 30, title_bottom=H - top + 40)
        # vídeo inteiro (sem cortar nada) em faixa 1080 de largura, fundo = mesmo vídeo desfocado
        vf = (f"split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"boxblur=25:5,eq=brightness=-0.12[bg];[b]scale={W}:{fg_h}[fg];[bg][fg]overlay=0:{top}")
        mode = "faixa central 16:9 sobre fundo desfocado"
    else:
        # fonte já vertical: quadro cheio, texto sobre a imagem
        write_ass(lines, ass, end - start, title, watermark, cap_top=1380, title_bottom=H - 200)
        vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2"
        mode = "quadro vertical original"
    vf += f",setsar=1,ass={ass.name}"
    cmd = [ffmpeg_exe(), "-y", "-ss", f"{start:.3f}", "-i", str(Path(video).resolve()),
           "-t", f"{end - start:.3f}", "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_mp4.name]
    r = subprocess.run(cmd, cwd=out_mp4.parent, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("FFmpeg falhou: " + r.stderr[-800:])
    ass.unlink(missing_ok=True)
    return mode


def concat_clips(files, out_mp4):
    """Junta os cortes (mesmo codec/resolução) em um único MP4."""
    out_mp4 = Path(out_mp4)
    lst = out_mp4.with_suffix(".txt")
    lst.write_text("".join(f"file '{Path(f).resolve().as_posix()}'\n" for f in files), encoding="utf-8")
    r = subprocess.run([ffmpeg_exe(), "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out_mp4)],
                       capture_output=True, text=True)
    lst.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError("FFmpeg falhou ao juntar os cortes: " + r.stderr[-800:])
