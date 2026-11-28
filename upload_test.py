import glob, json, app, uploader
out = glob.glob('output/OS*')[0]
segs = json.load(open(out + '/transcricao.json', encoding='utf-8'))
r = json.load(open(out + '/relatorio_cortes.json', encoding='utf-8'))
ch = [{'start': c['inicio_s'], 'end': c['fim_s']} for c in r['cortes']]
t, d = app.make_metadata(ch, segs, 'Os Simpsons')
print('Enviando como PRIVADO:', t, flush=True)
print('URL:', uploader.upload(out + '/compilacao.mp4', t, d, ['humor', 'shorts'], 'private'), flush=True)
