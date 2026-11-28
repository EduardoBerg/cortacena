import glob,json,app
f=glob.glob(r'C:\Users\W10\Downloads\OS SIMPSONS DUBLADO*')[0]
app.pipeline(f,'small','cpu','humor','OS SIMPSONS')
j={k:v for k,v in app.JOB.items() if k!='segments'}
json.dump(j,open('output/_result.json','w'),ensure_ascii=False,indent=1)
