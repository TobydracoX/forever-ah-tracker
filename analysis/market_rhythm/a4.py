import pickle,collections,statistics as st,math,json
from datetime import date
D=pickle.load(open('rows2.pkl','rb'))
days=sorted({d['hx'].date() for d in D if date(2026,11,26)<=d['hx'].date()<=date(2026,12,15)})
# per item per day medians
pd=collections.defaultdict(lambda:collections.defaultdict(list))
meta={}
for d in D:
  if d['floor_v']: pd[d['item']][d['hx'].date()].append(d); meta[d['item']]=d['g']
dm={it:{dy:st.median(x['floor_v'] for x in v) for dy,v in dd.items()} for it,dd in pd.items()}
panel=[it for it,dd in dm.items() if sum(1 for x in days if x in dd)>=len(days)-1]
print('panel',len(panel))
def chain(items):
  idx=[100.0]
  for a,b in zip(days,days[1:]):
    ch=[math.log(dm[i][b]/dm[i][a]) for i in items if a in dm[i] and b in dm[i]]
    idx.append(idx[-1]*math.exp(st.median(ch)) if ch else idx[-1])
  return idx
res={'days':[str(x) for x in days],'index_all':chain(panel)}
grp=collections.defaultdict(list)
for it in panel: grp[meta[it]].append(it)
res['index_group']={g:chain(v) for g,v in grp.items() if len(v)>=5}
res['group_n']={g:len(v) for g,v in grp.items()}
# gold traded per day: panel only (consistent) and all; listed value per day (daily mean of qty*floor_v at snapshots)
gt_p=[];gt_a=[];stock=[];gg=collections.defaultdict(lambda:[0]*len(days));units_p=[]
ps=set(panel)
for i,dy in enumerate(days):
  a=p=u=0
  snaps=collections.defaultdict(float)
  for it,dd in pd.items():
    for x in dd.get(dy,[]):
      if x['sold']:
        v=x['sold']*x['floor_v']/10000; a+=v; gg[meta[it]][i]+=v
        if it in ps: p+=v; u+=x['sold']
      if it in ps and x['qty']: snaps[x['t']]+=x['qty']*x['floor_v']/10000
  gt_a.append(a);gt_p.append(p);units_p.append(u);stock.append(st.mean(snaps.values()) if snaps else 0)
res.update(gold_all=gt_a,gold_panel=gt_p,units_panel=units_p,stock_panel=stock,gold_group={g:v for g,v in gg.items()})
json.dump(res,open('econ.json','w'))
print(' '.join(f"{d.strftime('%m-%d')}:{x:.1f}" for d,x in zip(days,res['index_all'])))
for g,v in res['index_group'].items(): print(f"{g[:24]:24} n={res['group_n'][g]:3} first {v[0]:.0f} 12-02 {v[6]:.0f} 12-08 {v[12]:.0f} last {v[-1]:.0f}")
print('gold panel/day',[round(x) for x in gt_p]); print('gold all/day',[round(x) for x in gt_a]); print('stock panel',[round(x) for x in stock]);print('units panel',units_p)
