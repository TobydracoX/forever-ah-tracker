import pickle,collections,statistics as st,math,json,sys
sys.path.insert(0,'/tmp/econ');from groups import group
from datetime import timedelta
D=pickle.load(open('/tmp/econ/rows.pkl','rb'))
for d in D:
  d['hx']=d['t']-timedelta(hours=4); d['g']=group(d['item'],d['k'],d['c'])
print(collections.Counter(d['g'] for d in {d['item']:d for d in D}.values()))
pickle.dump(D,open('/tmp/econ/rows2.pkl','wb'))
