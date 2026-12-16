import pickle,collections,statistics as st,math,json
D=pickle.load(open('rows2.pkl','rb'))
items=collections.defaultdict(list)
for d in D:
  if d['floor'] and d['lst'] and d['lst']>=20: items[d['item']].append(d)
B=lambda h:h//4  # 6 blocks of 4h
NAMES=['12–4am','4–8am','8am–12pm','12–4pm','4–8pm','8pm–12am']
out=[];allamp=[]
for it,v in items.items():
  v.sort(key=lambda d:d['t'])
  if len(v)<200: continue
  k=v[0]['k'];lv=v[0]['lv']
  fl=[d['floor'] for d in v]
  bd=collections.defaultdict(lambda:collections.defaultdict(list))
  for i,d in enumerate(v):
    lo=max(0,i-12);hi=min(len(v),i+13)
    m=st.median(fl[lo:hi]); x=math.log(d['floor']/m)
    if abs(x)>0.7: continue
    bd[d['hx'].date()][B(d['hx'].hour)].append(x)
  days=[{b:st.mean(x) for b,x in dd.items()} for dd in bd.values() if len(dd)==6]
  if len(days)<8: continue
  prof={b:st.mean(dd[b] for dd in days) for b in range(6)}
  lo_b=min(prof,key=prof.get);hi_b=max(prof,key=prof.get)
  amp=math.exp(prof[hi_b]-prof[lo_b])-1
  cons=sum(1 for dd in days if dd[hi_b]>dd[lo_b])/len(days)
  sold=sum(d['sold'] or 0 for d in v)/((v[-1]['t']-v[0]['t']).total_seconds()/86400)
  med=st.median(fl)
  allamp.append(amp)
  out.append(dict(item=it,k=k,lv=lv,amp=amp,lo=NAMES[lo_b],hi=NAMES[hi_b],cons=cons,days=len(days),sold=sold,med=med,net=(1+amp)*0.95-1))
print('items',len(out),'median 4h-block swing',round(st.median(allamp),3))
good=[o for o in out if o['med']>=2000 and o['sold']>=150 and o['cons']>=0.75 and o['lv']!='main' and o['k'] not in('Scroll','Quest / collectible','Little use')]
good.sort(key=lambda o:-o['amp'])
for o in good[:30]: print(f"{o['amp']:.0%} net{o['net']:+.0%} {o['item'][:30]:30} {o['k'][:18]:18} cheap {o['lo']:9} dear {o['hi']:9} {o['cons']:.0%}/{o['days']}d sold/d {o['sold']:.0f} {o['med']/100:.0f}s")
print('net>0:',sum(1 for o in good if o['net']>0),'of',len(good))
json.dump(good,open('cycles.json','w'))
# market-wide block profile share of items cheapest in each block
c=collections.Counter(o['lo'] for o in out if o['cons']>=0.75); d=collections.Counter(o['hi'] for o in out if o['cons']>=0.75)
print('cheapest block counts',c.most_common()); print('priciest block counts',d.most_common())
