# time of day / day of week
import pickle,collections,statistics as st,math,json,random
from datetime import timedelta,date
D=pickle.load(open('/tmp/econ/rows2.pkl','rb'))
DAYS=sorted({d['hx'].date() for d in D})
full=[x for x in DAYS if date(2026,11,26)<=x<=date(2026,12,15)]
# gold-weighted bought & posted by Halifax hour, normalised within each day
byday=collections.defaultdict(lambda:collections.defaultdict(lambda:[0,0,0,0]))
for d in D:
  if d['floor_v'] is None: continue
  day=d['hx'].date();h=d['hx'].hour
  a=byday[day][h]
  if d['sold']: a[0]+=d['sold']*d['floor_v']; a[2]+=d['sold']
  if d['posted']: a[1]+=d['posted']*d['floor_v']; a[3]+=d['posted']
def profile(idx,days):
  prof=[];
  for day in days:
    hs=byday[day]
    if len(hs)<22: continue
    tot=sum(v[idx] for v in hs.values())
    if not tot: continue
    mean=tot/len(hs)
    prof.append({h:hs[h][idx]/mean for h in hs})
  return prof
res={}
for name,idx in [('gold_bought',0),('gold_posted',1),('units_bought',2),('units_posted',3)]:
  P=profile(idx,full)
  hours={h:[p[h] for p in P if h in p] for h in range(24)}
  avg={h:st.mean(v) for h,v in hours.items()}
  # bootstrap CI over days
  ci={}
  for h in range(24):
    bs=[st.mean(random.choices(hours[h],k=len(hours[h]))) for _ in range(500)]
    bs.sort(); ci[h]=(bs[12],bs[487])
  # consistency: fraction of days where hour above daily mean
  above={h:sum(1 for x in hours[h] if x>1)/len(hours[h]) for h in range(24)}
  res[name]={'avg':avg,'ci':ci,'above':above,'ndays':len(P)}
  print(name,len(P),'days')
  print('  ',' '.join(f"{h}:{avg[h]:.2f}" for h in range(24)))
# price by hour: per liquid item, log(floor / item's 24h centred median) -> mean by hour
items=collections.defaultdict(list)
for d in D:
  if d['floor'] and d['lst'] and d['lst']>=20: items[d['item']].append(d)
dev=collections.defaultdict(list); devday=collections.defaultdict(lambda:collections.defaultdict(list))
for it,v in items.items():
  v.sort(key=lambda d:d['t'])
  if len(v)<100: continue
  fl=[d['floor'] for d in v]
  for i,d in enumerate(v):
    lo=max(0,i-12);hi=min(len(v),i+13)
    if hi-lo<20: continue
    m=st.median(fl[lo:hi])
    x=math.log(d['floor']/m)
    if abs(x)>0.7: continue
    dev[d['hx'].hour].append(x); devday[d['hx'].date()][d['hx'].hour].append(x)
pa={h:st.mean(dev[h])*100 for h in range(24)}
# day-level consistency of price trough
dayprof=[{h:st.mean(v) for h,v in hs.items()} for day,hs in devday.items() if len(hs)>=22]
pci={}
for h in range(24):
  vals=[p[h]*100 for p in dayprof if h in p]
  bs=sorted(st.mean(random.choices(vals,k=len(vals))) for _ in range(500)); pci[h]=(bs[12],bs[487])
res['price_dev_pct']={'avg':pa,'ci':pci,'ndays':len(dayprof),'nitems':len([1 for v in items.values() if len(v)>=100])}
print('price dev % by hour:',' '.join(f"{h}:{pa[h]:+.2f}" for h in range(24)))
# weekday: daily gold bought, posted, normalised by 7-day centred mean
daily={}
for day in DAYS:
  hs=byday[day]
  if len(hs)<22: continue
  daily[day]=[sum(v[i] for v in hs.values())*24/len(hs) for i in range(4)]
dl=sorted(daily)
wk=collections.defaultdict(lambda:collections.defaultdict(list))
for i,day in enumerate(dl):
  win=[daily[x] for x in dl[max(0,i-3):i+4]]
  if len(win)<7: continue
  for j,name in enumerate(['gold_bought','gold_posted','units_bought','units_posted']):
    wk[name][day.weekday()].append(daily[day][j]/st.mean(w[j] for w in win))
res['weekday']={n:{wd:(st.mean(v),len(v),v) for wd,v in d.items()} for n,d in wk.items()}
for n,d in wk.items(): print(n,{['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][wd]:round(st.mean(v),3) for wd,v in sorted(d.items())})
# weekday price: daily mean of price dev
wp=collections.defaultdict(list)
for day,hs in devday.items():
  allv=[x for v in hs.values() for x in v]
  if len(hs)>=22: wp[day.weekday()].append(st.mean(allv)*100)
res['weekday_price']={wd:(st.mean(v),len(v)) for wd,v in wp.items()}
print('weekday price dev',{wd:round(st.mean(v),2) for wd,v in sorted(wp.items())})
res['daily']={str(k):v for k,v in daily.items()}
json.dump(res,open('/tmp/econ/time.json','w'),default=str)
