import glob, json, app, video_editor
from pathlib import Path
f = glob.glob(r'C:\Users\W10\Downloads\OS SIMPSONS DUBLADO*')[0]
out = Path(glob.glob('output/OS SIMPSONS*')[0])
segs = json.load(open(out / 'transcricao.json', encoding='utf-8'))
# momentos engraçados escolhidos lendo a transcrição (início, fim aproximados em s)
picks = [(28,39),(134,148),(466,479),(523,537),(539,554),(573,583),(721,729),
         (939,952),(1006,1021),(1171,1183),(1390,1400),(1419,1430)]
chosen = []
for a, b in picks:
    ss = [s for s in segs if s['start'] >= a - 0.6 and s['end'] <= b + 0.6]
    while len(ss) > 1 and ss[-1]['end'] + 0.3 - (ss[0]['start'] - 0.15) > 15.0:
        ss.pop()  # remove a última fala para respeitar o limite de 15 s
    st, en = max(ss[0]['start'] - 0.15, 0), ss[-1]['end'] + 0.3
    assert en - st <= 15.0, (a, b, en - st)
    chosen.append({'start': st, 'end': en, 'score': 100 if a == 721 else 0, 'reasons': ['escolhido por leitura da transcrição (momento engraçado)']})
app.JOB.update(video=f, segments=segs, outdir=str(out), title='OS SIMPSONS')
app.render_all(chosen)
print(sum(c['end'] - c['start'] for c in chosen))
