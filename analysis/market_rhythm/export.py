import json,os,statistics as st,datetime
from datetime import date
OUT='/tmp/econ/out';os.makedirs(OUT,exist_ok=True)
CODE=[(n,open(f'/tmp/econ/{n}').read()) for n in ['load.py','groups.py','a1.py','a2.py','a3b.py','a4.py','a5.py','export.py']]
INPUT={"label":"Input","value":"data/prices/*.csv and data/prices-bg/*.csv from TobydracoX/forever-ah-tracker (hourly snapshots, US Normal Alliance AH 111), 25 Nov – 16 Dec 2026"}
def meta(names,extra=None):
  m=[{"label":n,"value":c,"type":"code","lang":"python"} for n,c in CODE if n in names]+[INPUT]
  return m+(extra or [])
def w(name,rows,names,extra=None):
  json.dump({"rows":rows,"meta":meta(names,extra)},open(f'{OUT}/{name}.json','w'),ensure_ascii=False)
T=json.load(open('time.json'))
lab=lambda h:f"{(h%12) or 12}{'am' if h<12 else 'pm'}"
hourly=[]
for h in range(24):
  s=str(h)
  hourly.append(dict(hour=h,label=lab(h),gold_bought=round(T['gold_bought']['avg'][s],3),gold_posted=round(T['gold_posted']['avg'][s],3),units_bought=round(T['units_bought']['avg'][s],3),units_posted=round(T['units_posted']['avg'][s],3),
    days_above=round(T['gold_bought']['above'][s],2),price_dev=round(T['price_dev_pct']['avg'][s],2),price_lo=round(T['price_dev_pct']['ci'][s][0],2),price_hi=round(T['price_dev_pct']['ci'][s][1],2)))
# re-centre price deviation on its 24h mean so 0 = the day's average
mu=st.mean(r['price_dev'] for r in hourly)
for r in hourly:
  for k in('price_dev','price_lo','price_hi'): r[k]=round(r[k]-mu,2)
w('hourly',hourly,['load.py','groups.py','a1.py','a2.py','export.py'],[{"label":"Days","value":f"{T['gold_bought']['ndays']} full days (Halifax time), {T['price_dev_pct']['nitems']} liquid items for prices"}])
WD=['Mon','Tue','Wed','Thu','Fri','Sat','Sun']
wd=[];pm=st.mean(v[0] for v in T['weekday_price'].values())
for i in range(7):
  s=str(i)
  wd.append(dict(day=WD[i],order=i,units_bought=round(T['weekday']['units_bought'][s][0],3),units_posted=round(T['weekday']['units_posted'][s][0],3),gold_bought=round(T['weekday']['gold_bought'][s][0],3),samples=T['weekday']['units_bought'][s][1],price_dev=round(T['weekday_price'][s][0]-pm,2)))
w('weekday',wd,['load.py','a2.py','export.py'])
E_=json.load(open('econ.json'))
idx=[]
for g,v in [('All tracked items',E_['index_all'])]+sorted(E_['index_group'].items()):
  if g=='Other': continue
  for d,x in zip(E_['days'],v): idx.append(dict(date=d,group=g,index=round(x,1)))
w('index',idx,['load.py','groups.py','a1.py','a4.py','export.py'],[{"label":"Panel","value":f"{len([1 for _ in E_['index_all']])} days; items present every day since 26 Nov; groups: "+", ".join(f"{g} ({n})" for g,n in E_['group_n'].items())}])
turn=[dict(date=d,gold_bought=round(a),gold_bought_panel=round(p),value_listed=round(s),units_bought=u) for d,a,p,s,u in zip(E_['days'],E_['gold_all'],E_['gold_panel'],E_['stock_panel'],E_['units_panel'])]
w('turnover',turn,['load.py','a4.py','export.py'])
S=json.load(open('sells.json'))
groups=[dict(group=g,share_pre=round(v[1]/S['T1']*100,1),share_raid=round(v[0]/S['T2']*100,1),gold_pre=round(v[1]),gold_raid=round(v[0]),sell_through=round(v[2]/v[3]*100) if v[3] else None) for g,v in S['groups'].items() if g!='Other']
groups.sort(key=lambda r:-r['share_raid'])
w('groups',groups,['load.py','groups.py','a1.py','a5.py','export.py'])
top=[dict(item=r['item'],group=r['g'],gold_day=round(r['gold2']),units_day=round(r['units2']),sell_through=round(r['st2']*100) if r['st2'] else None,change=round((r['units2']/r['units1']-1)*100) if r.get('units1') else None) for r in S['top'][:20]]
w('top_items',top,['load.py','groups.py','a5.py','export.py'])
sh=[dict(item=r['item'],group=r['g'],before=round(r['units1']),after=round(r['units2']),change=round((r['grow']-1)*100),dir='Growing') for r in S['grow'][:12]]+[dict(item=r['item'],group=r['g'],before=round(r['units1']),after=round(r['units2']),change=round((r['grow']-1)*100),dir='Shrinking') for r in S['shrink'][::-1][:8]]
w('demand_shifts',sh,['load.py','groups.py','a5.py','export.py'])
C=json.load(open('cycles.json'))
cyc=[dict(item=o['item'],kind=o['k'],cheapest=o['lo'],priciest=o['hi'],swing=round(o['amp']*100),after_cut=round(o['net']*100),consistent=round(o['cons']*100),days=o['days'],bought_day=round(o['sold']),price=round(o['med'])) for o in C if o['net']>0][:20]
w('cycles',cyc,['load.py','a3b.py','export.py'])
# facts
hb=max(hourly,key=lambda r:r['gold_bought']);hl=min(hourly,key=lambda r:r['gold_bought'])
pl=min(hourly,key=lambda r:r['price_dev']);ph=max(hourly,key=lambda r:r['price_dev'])
ia=E_['index_all'];pk=max(range(len(ia)),key=lambda i:ia[i])
gi=E_['index_group']
F=[dict(key='busiest_hour',value=hb['label']),dict(key='busiest_level',value=round(hb['gold_bought'],2)),dict(key='quietest_hour',value=hl['label']),dict(key='quietest_level',value=round(hl['gold_bought'],2)),
   dict(key='cheapest_hour',value=pl['label']),dict(key='cheapest_dev',value=pl['price_dev']),dict(key='priciest_hour',value=ph['label']),dict(key='priciest_dev',value=ph['price_dev']),dict(key='swing',value=round(ph['price_dev']-pl['price_dev'],1)),
   dict(key='index_peak',value=round(ia[pk],1)),dict(key='index_peak_date',value=E_['days'][pk]),dict(key='index_now',value=round(ia[-1],1)),dict(key='index_drop',value=round((ia[-1]/ia[pk]-1)*100,1)),
   dict(key='herbs_now',value=round(gi['Herbs'][-1])),dict(key='potions_now',value=round(gi['Potions, elixirs & flasks'][-1])),dict(key='elemental_now',value=round(gi['Elemental'][-1])),dict(key='food_now',value=round(gi['Food & drink'][-1])),
   dict(key='potion_share_pre',value=[g for g in groups if g['group'].startswith('Potions')][0]['share_pre']),dict(key='potion_share_raid',value=[g for g in groups if g['group'].startswith('Potions')][0]['share_raid']),
   dict(key='gold_first',value=turn[0]['gold_bought_panel']),dict(key='gold_peak',value=max(t['gold_bought_panel'] for t in turn)),dict(key='gold_last',value=turn[-1]['gold_bought_panel']),
   dict(key='cycle_items',value=len(cyc))]
w('facts',F,['load.py','a2.py','a3b.py','a4.py','a5.py','export.py'])
for f in sorted(os.listdir(OUT)): print(f,os.path.getsize(f'{OUT}/{f}'))
print(json.dumps(F))
