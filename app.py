"""CortaCena AI - interface web local e controle do pipeline.  Execute: python app.py"""
import json, re, shutil, threading, traceback, webbrowser
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory, abort

import transcriber, clip_selector, video_editor

BASE = Path(__file__).parent
INPUT, OUTPUT = BASE / "input", BASE / "output"
INPUT.mkdir(exist_ok=True); OUTPUT.mkdir(exist_ok=True)
EXTS = {".mp4", ".mkv", ".mov"}
app = Flask(__name__)
JOB = {"state": "idle", "progress": 0, "message": "", "error": None, "clips": [], "candidates": [],
       "outdir": None, "video": None, "segments": None}
LOCK = threading.Lock()


def setj(**kw):
    with LOCK:
        JOB.update(kw)


def make_metadata(chosen, segs, series=""):
    """Título e descrição automáticos: gancho = fala-punchline do corte de abertura;
    descrição com capítulos (tempo na compilação + fala marcante de cada corte)."""
    def lines_of(c):
        return [x["text"].strip() for x in segs if x["start"] >= c["start"] - 0.5 and x["end"] <= c["end"] + 0.5]

    def punch(c):
        ls = [l for l in lines_of(c) if len(l) > 8] or lines_of(c) or [""]
        # prefere a fala mais curta e marcante entre as últimas (a piada costuma ser o fecho)
        tail = ls[-3:]
        return min(tail, key=lambda l: abs(len(l) - 40))

    hook = punch(chosen[0]).strip(" .,;:-")
    if len(hook) > 62:
        hook = hook[:61].rsplit(" ", 1)[0] + "…"
    tag = f" {series}" if series else ""
    title = f"“{hook}” 😂{tag} #Shorts"[:100]
    t, chap = 0.0, []
    for c in chosen:
        m, sec = divmod(int(t), 60)
        chap.append(f"{m}:{sec:02d} {punch(c).strip(' .,;:-')[:60]}")
        t += c["end"] - c["start"]
    desc = "\n".join([
        "Os momentos mais engraçados em uma compilação rápida. Qual fez você rir mais? Comenta aí!",
        "",
        *chap,
        "",
        "Inscreva-se para mais cortes de humor.",
        "",
        "#Shorts #Humor #Comedia #CortesEngracados"])
    return title, desc


def render_all(chosen):
    video, segs, outdir = Path(JOB["video"]), JOB["segments"], Path(JOB["outdir"])
    # o corte mais engraçado (maior nota) abre o vídeo; os demais seguem em ordem cronológica
    top = max(chosen, key=lambda c: c["score"])
    chosen = [top] + sorted((c for c in chosen if c is not top), key=lambda c: c["start"])
    report = []
    parts = outdir / "cortes_individuais"
    parts.mkdir(exist_ok=True)
    files = []
    for n, c in enumerate(chosen, 1):
        setj(state="rendering", message=f"Renderizando corte {n}/{len(chosen)}",
             progress=0.5 + 0.45 * (n - 1) / len(chosen))
        name = f"corte_{n:02d}"
        mode = video_editor.render_clip(video, c["start"], c["end"], segs,
                                        parts / f"{name}.mp4", parts / f"{name}.srt",
                                        title=JOB.get("title"))
        files.append(parts / f"{name}.mp4")
        report.append({"arquivo": f"{name}.mp4", "legenda": f"{name}.srt", "inicio_s": round(c["start"], 2),
                       "fim_s": round(c["end"], 2), "duracao_s": round(c["end"] - c["start"], 1),
                       "pontuacao": c["score"], "justificativa": c["reasons"] or ["diálogo contínuo"],
                       "enquadramento": mode})
    setj(message="Juntando os cortes em um único vídeo...", progress=0.96)
    video_editor.concat_clips(files, outdir / "compilacao.mp4")
    (outdir / "relatorio_cortes.json").write_text(json.dumps(
        {"episodio": video.name, "compilacao": "compilacao.mp4", "cortes": report},
        ensure_ascii=False, indent=2), encoding="utf-8")
    setj(state="done", progress=1, message="Concluído: compilacao.mp4", clips=report, yt_url=None, yt_error=None)
    yt = JOB.get("yt")
    if yt and yt.get("enabled"):
        try:
            import uploader
            setj(message="Enviando ao YouTube...")
            auto_t, auto_d = make_metadata(chosen, segs, JOB.get("title") or "")
            url = uploader.upload(outdir / "compilacao.mp4", yt.get("title") or auto_t,
                                  (yt.get("description") or auto_d),
                                  yt.get("tags"), yt.get("privacy", "private"))
            setj(message="Concluído e enviado ao YouTube (" + yt.get("privacy", "private") + ")", yt_url=url)
        except Exception as e:
            traceback.print_exc()
            setj(yt_error=f"{type(e).__name__}: {e}", message="Vídeo pronto, mas o envio ao YouTube falhou")


def pipeline(video, model, device, profile="humor", title=""):
    try:
        video = Path(video)
        if not video.is_file() or video.suffix.lower() not in EXTS:
            raise ValueError("Arquivo inválido. Use MP4, MKV ou MOV.")
        outdir = OUTPUT / re.sub(r"[^\w\-. ]", "_", video.stem)
        outdir.mkdir(parents=True, exist_ok=True)
        need = video.stat().st_size * 2 + 500_000_000
        if shutil.disk_usage(outdir).free < need:
            raise OSError("Espaço em disco insuficiente para processar este episódio.")
        setj(state="transcribing", message="Transcrevendo áudio (Whisper local)...", progress=0.02,
             outdir=str(outdir), video=str(video), title=title, error=None, clips=[], candidates=[])
        segs, dur = transcriber.transcribe(video, outdir, model, device,
                                           progress=lambda p: setj(progress=0.02 + 0.4 * p))
        if not segs:
            raise RuntimeError("Nenhuma fala detectada no vídeo.")
        (outdir / "transcricao.json").write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
        energy = transcriber.rms_profile(outdir / "audio.wav")
        (outdir / "audio.wav").unlink(missing_ok=True)
        setj(segments=segs, state="selecting", message="Analisando trechos...", progress=0.45)
        chosen, manual, pool = clip_selector.select(segs, profile=profile, energy=energy)
        if manual:
            setj(state="manual", progress=0.45, candidates=pool, message=(
                f"Só {len(chosen)} trechos com pontuação alta. Escolha manualmente os cortes abaixo."
                if pool else "Não foi possível formar trechos de 30–60 s com a transcrição."))
            return
        render_all(chosen)
    except Exception as e:
        traceback.print_exc()
        setj(state="error", error=f"{type(e).__name__}: {e}", message="Falha no processamento")


@app.get("/")
def index():
    return PAGE


@app.get("/api/files")
def files():
    return jsonify([p.name for p in sorted(INPUT.iterdir()) if p.suffix.lower() in EXTS])


@app.post("/api/upload")
def upload():
    f = request.files.get("file")
    if not f or Path(f.filename).suffix.lower() not in EXTS:
        return jsonify(error="Envie um arquivo MP4, MKV ou MOV."), 400
    dest = INPUT / Path(f.filename).name
    try:
        f.save(dest)
    except OSError as e:
        return jsonify(error=f"Erro ao salvar (espaço em disco?): {e}"), 500
    return jsonify(name=dest.name)


@app.post("/api/start")
def start():
    if JOB["state"] in ("transcribing", "selecting", "rendering"):
        return jsonify(error="Já existe um processamento em andamento."), 409
    d = request.json or {}
    p = Path(d.get("path") or INPUT / d.get("name", ""))
    setj(yt=d.get("youtube"))
    threading.Thread(target=pipeline, args=(p, d.get("model", "small"), d.get("device", "cpu"), d.get("profile", "humor"), d.get("title", "")),
                     daemon=True).start()
    return jsonify(ok=True)


@app.post("/api/render")
def render_manual():
    idx = (request.json or {}).get("indices", [])
    chosen = [JOB["candidates"][i] for i in idx if 0 <= i < len(JOB["candidates"])]
    if JOB["state"] != "manual" or not chosen:
        return jsonify(error="Nenhum trecho selecionado."), 400

    def run():
        try:
            render_all(chosen)
        except Exception as e:
            traceback.print_exc()
            setj(state="error", error=f"{type(e).__name__}: {e}")
    threading.Thread(target=run, daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    return jsonify({k: v for k, v in JOB.items() if k not in ("segments",)})


@app.post("/api/youtube")
def youtube():
    """Envia a compilação ao YouTube, somente quando o usuário clica em Publicar (padrão: privado)."""
    import uploader
    d = request.json or {}
    od = JOB.get("outdir")
    f = Path(od or "") / "compilacao.mp4"
    if not od or not f.is_file():
        return jsonify(error="Nenhuma compilação gerada ainda."), 400
    if not d.get("title"):
        return jsonify(error="Informe um título."), 400
    try:
        url = uploader.upload(f, d["title"], d.get("description", ""), d.get("tags"),
                              d.get("privacy", "private"))
    except Exception as e:
        return jsonify(error=f"{type(e).__name__}: {e}"), 500
    return jsonify(url=url)


@app.get("/out/<path:p>")
def out(p):
    od = JOB.get("outdir")
    if not od:
        abort(404)
    return send_from_directory(od, p)


PAGE = """<!doctype html><html lang=pt-br><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>CortaCena AI</title><style>
:root{--bg:#0f1115;--card:#181b22;--tx:#e8eaf0;--mu:#8b92a5;--ac:#7c5cff}
body{margin:0;font:15px system-ui;background:var(--bg);color:var(--tx)}main{max-width:900px;margin:auto;padding:24px}
h1{margin:0 0 4px}.card{background:var(--card);border-radius:14px;padding:18px;margin:16px 0}
button,select,input{font:inherit;border-radius:8px;border:1px solid #2a2f3a;background:#222633;color:var(--tx);padding:9px 12px}
button.p{background:var(--ac);border:0;cursor:pointer}.bar{height:10px;background:#222633;border-radius:6px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--ac);width:0;transition:.3s}.err{color:#ff6b6b}.mu{color:var(--mu)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px}video{width:100%;border-radius:10px}
label{display:block;margin:6px 0}</style><main>
<h1>CortaCena AI</h1><div class=mu>Cortes verticais 9:16 com legendas, 100% local.</div>
<div class=card><b>1. Episódio</b><br><br>
<select id=sel></select> <button onclick=load()>Atualizar</button>
<input type=file id=up accept=".mp4,.mkv,.mov"> <button onclick=upl()>Enviar para input/</button><br><br>
Modelo <select id=model><option>tiny<option>base<option selected>small<option>medium</select>
Estilo <select id=prof><option value=humor selected>Humor (piadas)<option value=geral>Geral</select>
Título <input id=title value="MELHORES CORTES" size=22><br><br>
<label><input type=checkbox id=ayt> Enviar ao YouTube automaticamente quando ficar pronto</label>
<input id=ytt size=40 placeholder="Título (vazio = Claude/auto escolhe)">
<select id=ytp><option value=private>Privado (recomendado)<option value=unlisted>Não listado<option value=public>Público</select><br><br>
Dispositivo <select id=dev><option>cpu<option>cuda</select>
<button class=p onclick=go()>Processar</button></div>
<div class=card><b id=msg>Aguardando</b><div class=bar style="margin:10px 0"><i id=pb></i></div><div id=err class=err></div></div>
<div id=man class=card style=display:none></div><div id=res class=grid></div></main><script>
const $=i=>document.getElementById(i);
async function load(){const f=await(await fetch('/api/files')).json();$('sel').innerHTML=f.map(x=>`<option>${x}`).join('')}
async function upl(){const f=$('up').files[0];if(!f)return;const fd=new FormData();fd.append('file',f);
$('msg').textContent='Enviando...';const r=await fetch('/api/upload',{method:'POST',body:fd});const j=await r.json();
$('err').textContent=j.error||'';$('msg').textContent='Arquivo enviado';load()}
async function go(){const r=await fetch('/api/start',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({name:$('sel').value,model:$('model').value,device:$('dev').value,profile:$('prof').value,title:$('title').value,youtube:{enabled:$('ayt').checked,title:$('ytt').value,privacy:$('ytp').value}})});
if(!r.ok)$('err').textContent=(await r.json()).error}
function fmt(s){return Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0')}
let shown='';
async function poll(){const s=await(await fetch('/api/status')).json();
$('msg').textContent=(s.message||s.state)+(s.yt_url?' → '+s.yt_url:'');$('pb').style.width=(s.progress*100)+'%';$('err').textContent=s.error||s.yt_error||'';
if(s.state=='manual'&&shown!='m'+s.candidates.length){shown='m'+s.candidates.length;
$('man').style.display='block';$('man').innerHTML='<b>Seleção manual</b><p class=mu>'+s.message+'</p>'+
s.candidates.map((c,i)=>`<label><input type=checkbox value=${i}> ${fmt(c.start)}–${fmt(c.end)} · nota ${c.score} · ${c.reasons.join(', ')||'diálogo'}</label>`).join('')+
'<br><button class=p onclick=rend()>Renderizar selecionados</button>'}
if(s.state!='manual')$('man').style.display='none';
if(s.state=='done'&&shown!='d'){shown='d';$('res').innerHTML=s.clips.map(c=>`<div class=card><video controls src="/out/${c.arquivo}"></video>
<div><b>${c.arquivo}</b> <span class=mu>${fmt(c.inicio_s)}–${fmt(c.fim_s)} (${c.duracao_s}s)</span></div>
<div class=mu>${c.justificativa.join('; ')}<br>${c.enquadramento}</div></div>`).join('')+
'<div class=mu>Arquivos em: '+s.outdir+'</div>'+
`<div class=card style="grid-column:1/-1"><b>Publicar no YouTube</b><br><br>
<input id=yt style="width:90%" placeholder="Título (inclua #Shorts)" value="Os melhores momentos engraçados #Shorts"><br><br>
<textarea id=yd rows=3 style="width:90%;background:#222633;color:#e8eaf0;border-radius:8px" placeholder="Descrição"></textarea><br><br>
<select id=yp><option value=private>Privado (recomendado)<option value=unlisted>Não listado<option value=public>Público</select>
<button class=p onclick=pub()>Enviar</button> <span id=yr class=mu></span></div>`}}
async function pub(){if(!confirm('Enviar a compilação ao YouTube agora?'))return;$('yr').textContent='Enviando...';
const r=await fetch('/api/youtube',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({title:$('yt').value,description:$('yd').value,privacy:$('yp').value})});
const j=await r.json();$('yr').textContent=j.url||j.error}
async function rend(){const ix=[...document.querySelectorAll('#man input:checked')].map(e=>+e.value);
const r=await fetch('/api/render',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({indices:ix})});
if(!r.ok)$('err').textContent=(await r.json()).error;shown=''}
load();setInterval(poll,1500)</script></html>"""

if __name__ == "__main__":
    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run("127.0.0.1", 5000, threaded=True)
