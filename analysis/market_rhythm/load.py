import csv,glob,json,pickle
from datetime import datetime,timezone,timedelta
info=json.load(open('data/lab/item_info.json'))
rows={}
for f in sorted(glob.glob('data/prices/*.csv')+glob.glob('data/prices-bg/*.csv')):
  for r in csv.DictReader(open(f)):
    rows[(r['item'],r['ts'])]=r
I=lambda x:int(x) if x not in ('',None) else None
data=[]
for (it,ts),r in rows.items():
  t=datetime.fromisoformat(ts.replace('Z','+00:00'))
  fl=I(r.get('floor')) or I(r['min'])
  data.append(dict(item=it,t=t,floor=fl,med=I(r['median']),qty=I(r['qty']),lst=I(r['listings']),sold=I(r['est_sold']),posted=I(r.get('posted')),k=info.get(it,{}).get('k',''),lv=info.get(it,{}).get('lv'),c=info.get(it,{}).get('c','')))
pickle.dump(data,open('/tmp/econ/rows.pkl','wb'))
ts=sorted({d['t'] for d in data});items={d['item'] for d in data}
print(len(data),'rows',len(items),'items',len(ts),'snapshots',ts[0],ts[-1])
import collections
c=collections.Counter(d['t'].date() for d in data);print(sorted(c.items())[:3],sorted(c.items())[-3:])
print(collections.Counter(info.get(i,{}).get('k','?') for i in items).most_common(20))
# snapshot gaps
gaps=[(a,b) for a,b in zip(ts,ts[1:]) if (b-a)>timedelta(hours=1.6)];print('gaps',len(gaps),gaps[:8])
