import pickle,collections,statistics as st,json
from datetime import date
D=pickle.load(open('rows2.pkl','rb'))
W1=(date(2026,12,2),date(2026,12,8));W2=(date(2026,12,9),date(2026,12,15))
agg=collections.defaultdict(lambda:{'w1':[0,0,0,set()],'w2':[0,0,0,set()]})
meta={}
for d in D:
  dy=d['hx'].date()
  w='w1' if W1[0]<=dy<=W1[1] else 'w2' if W2[0]<=dy<=W2[1] else None
  if not w or not d['floor_v']: continue
  a=agg[d['item']][w]; meta[d['item']]=(d['g'],d['k'],d['lv'])
  a[0]+=(d['sold'] or 0)*d['floor_v']/10000; a[1]+=d['sold'] or 0; a[2]+=d['posted'] or 0; a[3].add(dy)
rows=[]
for it,v in agg.items():
  w1,w2=v['w1'],v['w2']
  if len(w2[3])<6: continue
  rows.append(dict(item=it,g=meta[it][0],k=meta[it][1],lv=meta[it][2],gold2=w2[0]/7,units2=w2[1]/7,post2=w2[2]/7,gold1=w1[0]/7 if len(w1[3])>=6 else None,units1=w1[1]/7 if len(w1[3])>=6 else None,st2=(w2[1]/w2[2]) if w2[2] else None))
rows.sort(key=lambda r:-r['gold2'])
print('TOP BY GOLD/day raid week');[print(f"{r['gold2']:8.0f}g {r['units2']:7.0f}u st {r['st2'] or 0:.2f} {r['item'][:30]:30} {r['g'][:22]}") for r in rows[:25]]
# group shares
gs=collections.defaultdict(lambda:[0,0,0,0])
for r in rows:
  g=gs[r['g']]; g[0]+=r['gold2']; g[1]+=r['gold1'] or 0; g[2]+=r['units2']; g[3]+=r['post2']
T2=sum(v[0] for v in gs.values());T1=sum(v[1] for v in gs.values())
print('GROUP share raid week / pre-raid, sell-through');
for g,v in sorted(gs.items(),key=lambda x:-x[1][0]): print(f"{g[:30]:30} {v[0]/T2:.1%} vs {v[1]/T1:.1%}  gold/day {v[0]:.0f} vs {v[1]:.0f}  sellthrough {v[2]/v[3] if v[3] else 0:.2f}")
# growth
gr=[r for r in rows if r['units1'] and r['units1']>=100 and r['gold2']>=300 and r['lv']!='main' and r['k'] not in('Scroll','Quest / collectible')]
for r in gr: r['grow']=r['units2']/r['units1']
gr.sort(key=lambda r:-r['grow'])
print('FASTEST GROWING units bought');[print(f"{r['grow']:.2f}x {r['units1']:.0f}->{r['units2']:.0f}/day {r['item'][:30]:30} {r['g']}") for r in gr[:15]]
print('FASTEST SHRINKING');[print(f"{r['grow']:.2f}x {r['units1']:.0f}->{r['units2']:.0f}/day {r['item'][:30]:30} {r['g']}") for r in gr[-12:]]
json.dump(dict(top=rows[:40],groups={g:v for g,v in gs.items()},T1=T1,T2=T2,grow=gr[:15],shrink=gr[-12:]),open('sells.json','w'),default=list)
