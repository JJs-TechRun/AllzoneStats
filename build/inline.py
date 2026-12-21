import json,os
H=os.path.dirname(os.path.abspath(__file__))
t=open(os.path.join(H,'site','index.src.html')).read()
d=open(os.path.join(H,'site','data.json')).read()
json.loads(d)
d=d.replace('</','<\\/')
out=t.replace('__PWHL_DATA__',d)
open(os.path.join(H,'site','index.html'),'w').write(out)
print('index.html', len(out.encode()), 'bytes')
