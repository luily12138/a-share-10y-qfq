"""P0整合: 全表重算 pre_close_official/is_st三列/涨跌停, 回填退市amount/turnover, 修stock_master.
证据: rights_issue_*, audit_20261231_600734_st/, limit_audit/(含scratch v3 ST区间), equity/delisted, financial_pit(仅交付).
口径: 真实数据不编造; 派生标注; 未知留空; 参考价/涨跌停交易所四舍五入到分(half-up).
"""
import pandas as pd, numpy as np, json, bisect, os, glob
BASE='/home/hatch/workspace/a-share-unadjusted'; os.chdir(BASE)
from decimal import Decimal, ROUND_HALF_UP
def hu(x):  # half-up to cent, Decimal throughout (float hu lost 1 tick on
    # e.g. 16.95*0.9=15.255 -> 15.25 instead of 15.26; see fix_limit_decimal.py)
    arr = np.asarray(x, dtype=float)
    out = np.array([float(Decimal(str(v)).quantize(Decimal('0.01'),
                    rounding=ROUND_HALF_UP)) if np.isfinite(v) else np.nan
                    for v in arr.ravel()]).reshape(arr.shape)
    return out

# ---------- stock_master ----------
m=pd.read_csv('stock_master.csv',dtype=str,keep_default_na=False)
dup=pd.read_csv('limit_audit/stock_master_dup_fix.csv',dtype=str,keep_default_na=False)
for _,r in dup.iterrows():
    mask=(m.symbol==r['现symbol'])&(m.list_date==r['现list_date'])
    if mask.sum()==0: continue  # already fixed (idempotent rerun)
    assert mask.sum()==1,(r['现symbol'],r['现list_date'],mask.sum())
    m.loc[mask,['symbol','code','name','board','list_date']]=[r['建议symbol'],r['建议code'],r['建议name'],r['建议board'],r['建议list_date']]
m.loc[m.code=='302132','board']='ChiNext'
m['exchange']=m.exchange.str.upper()
m['delist_date_basis']=np.where(m.source=='akshare_sse_delist_suspend_date',
    'suspend_listing_date_not_delist_date','')
assert not m.duplicated('symbol').any()
m.to_csv('stock_master.csv',index=False)
board=dict(zip(m.symbol,m.board)); list_date=dict(zip(m.symbol,m.list_date))
print('stock_master',len(m),'dup fixed, 302132 ChiNext, suspend-basis rows',(m.delist_date_basis!='').sum())

# ---------- ST any intervals SH: v3 + manual ----------
# rebuild v3 intervals with corrected title classification:
#  '撤销实施退市风险警示'=off (600212/600721, v3 cls st_on was wrong -> 295 false conflicts)
#  '将被/可能被...提示性公告'=exclude (600760 etc, implementation announced later)
ev3_raw=pd.read_parquet('limit_audit/scratch/sh_st_events_v3.parquet')
def cls_fix(t):
    if '提示' in t and any(k in t for k in ['将被','可能被','存在被']): return 'exclude'
    if '撤销实施' in t: return 'st_off'
    if '撤销' in t and ('实施' in t or '继续' in t): return 'st_on'
    if '撤销' in t: return 'st_off'
    return 'st_on'
ev3_raw['cls']=ev3_raw.title.map(cls_fix)
ev3_raw=ev3_raw[ev3_raw.cls!='exclude'].sort_values(['code','effective_date','ann_date'])
_ivs=[]
for code,g in ev3_raw.groupby('code'):
    state=None; start=None
    for _,r in g.iterrows():
        new=1 if r.cls=='st_on' else 0
        if state is None:
            if new==1: state,start=1,r.effective_date
            else:
                _ivs.append(dict(code=code,start_date='2016-01-01',end_date_exclusive=r.effective_date,is_st=1,basis='v3_revoke_first_prior_unknown')); state=0
        elif new!=state:
            if state==1: _ivs.append(dict(code=code,start_date=start,end_date_exclusive=r.effective_date,is_st=1,basis='v3_cninfo_clsfix'))
            state=new; start=r.effective_date if new==1 else None
    if state==1: _ivs.append(dict(code=code,start_date=start,end_date_exclusive=None,is_st=1,basis='v3_cninfo_clsfix'))
iv=pd.DataFrame(_ivs)
manual=[('600593','2021-07-22','2022-05-20'),('600556','2016-09-13','2020-04-21'),('600157','2020-09-29','2021-04-30')]
iv=iv[~iv.code.isin([x[0] for x in manual])]
iv=pd.concat([iv,pd.DataFrame([dict(code=a,start_date=b,end_date_exclusive=e,is_st=1,basis='manual_announcement') for a,b,e in manual])],ignore_index=True)
iv=iv.sort_values(['code','start_date']).reset_index(drop=True)
iv.to_parquet('st_intervals_sh.parquet',index=False)
ev3=ev3_raw
ev3.to_parquet('st_events_sh_cninfo.parquet',index=False)
print('st_intervals_sh v3+manual',len(iv),'codes',iv.code.nunique(),'events',len(ev3))

# ---------- slim daily all years ----------
parts=[]
for y in range(2016,2027):
    d=pd.read_parquet(f'data_by_year/daily_unadjusted_{y}.parquet',
        columns=['date','symbol','code','high','low','pre_close','pre_close_official','is_st','upper_limit','lower_limit','is_ex_div_event'])
    parts.append(d)
d=pd.concat(parts,ignore_index=True).sort_values(['symbol','date']).reset_index(drop=True)
del parts
import gc; gc.collect()
old={c:int(d[c].notna().sum()) for c in ['pre_close_official','is_st','upper_limit','lower_limit']}
old['is_st_1']=int((d.is_st==1).sum()); old['exdiv_flag']=int((d.is_ex_div_event==1).sum())
old['conflicts']=int(((d.high>d.upper_limit+0.005)|(d.low<d.lower_limit-0.005)).sum())
print('rows',len(d),'old',old)
d['board']=d.symbol.map(board); d['list_date']=d.symbol.map(list_date)
sym_codes,sym_uniques=pd.factorize(d.symbol.values)
starts=np.flatnonzero(np.r_[True,sym_codes[1:]!=sym_codes[:-1]])
d['bar_idx']=np.arange(len(d))-np.repeat(starts,np.diff(np.r_[starts,len(d)]))
unknown_sh=set(d.loc[d.is_st.isna()&(d.symbol.str[0:2]=='sh'),'code'])
d=d.drop(columns=['pre_close_official','is_st','upper_limit','lower_limit','is_ex_div_event']); gc.collect()
print('unknown SH codes (ever ST, no announcement)',len(unknown_sh))

# ---------- ST three columns ----------
star=np.full(len(d),np.nan); other=np.full(len(d),np.nan); anyv=np.full(len(d),np.nan)
# SZ from name intervals
sziv=pd.read_parquet('st_intervals_sz.parquet')
sziv['start']=pd.to_datetime(sziv.start_date).dt.strftime('%Y-%m-%d')
sziv['end']=pd.to_datetime(sziv.end_date_exclusive).dt.strftime('%Y-%m-%d')
def prefix(name):
    n=str(name).strip()
    return 'star' if n.startswith('*ST') else ('other' if n.startswith('ST') else 'none')
sziv['pref']=sziv.short_name.map(prefix)
sz_codes_with=set(sziv.code)
# SH type segments from transitions (effective date via v3 events by announcement_id)
tr=pd.read_csv('audit_20261231_600734_st/st_type_transitions.csv',dtype=str,keep_default_na=False)
tr=tr[tr.market=='SH'].copy()
eff_map=dict(zip(ev3.announcement_id,ev3.effective_date))
tr['eff']=tr.announcement_id.map(eff_map).fillna(tr.date_effective)
# manual type overrides: (code,start,end,star,other)
manual_type=[('600593','2021-07-22','2022-05-20',1.0,np.nan),
             ('600556','2016-09-13','2020-04-21',np.nan,1.0),
             ('600157','2020-09-29','2021-01-19',1.0,np.nan)]
tr_by={c:g.sort_values(['eff','ann_date']) for c,g in tr.groupby('code')}
def sh_type_segments(code):
    g=tr_by.get(code)
    if g is None: return [],[],(np.nan,np.nan)
    if len(g)==0: return [],[],(np.nan,np.nan)
    # pre-first inference
    f=g.iloc[0]; ps=np.nan; po=np.nan
    if f.star_delta=='off': ps=1.0
    elif f.star_delta=='on': ps=0.0
    if f.other_delta=='off': po=1.0
    elif f.other_delta=='on': po=0.0
    elif f.other_delta=='cont': po=1.0
    if '未分' in f.transition_type: ps,po=np.nan,np.nan
    s,o=ps,po; bps=[]; vals=[]
    for eff,gg in g.groupby('eff',sort=True):
        for _,r in gg.iterrows():
            if '未分' in r.transition_type:
                s,o=np.nan,np.nan; continue
            if r.star_delta=='on': s=1.0
            elif r.star_delta=='off': s=0.0
            if r.other_delta in ('on','cont'): o=1.0
            elif r.other_delta=='off': o=0.0
            elif r.transition_type.startswith('撤销退市(标题未提其他'): o=np.nan
        bps.append(eff); vals.append((s,o))
    return bps,vals,(ps,po)

iv_by={c:g for c,g in iv.groupby('code')}
sz_by={c:g for c,g in sziv.groupby('code')}
sym_slices={sym_uniques[i]:np.arange(starts[i],starts[i+1] if i+1<len(starts) else len(d)) for i in range(len(sym_uniques))}
for sym,idx in sym_slices.items():
    idx=np.asarray(idx); dates=d.date.values[idx]; code=d.code.values[idx][0]
    if sym.startswith('sz'):
        g=sz_by.get(code)
        if g is None:
            star[idx]=0; other[idx]=0; anyv[idx]=0; continue
        for _,r in g.iterrows():
            hit=(dates>=r.start)&((dates<r.end) if isinstance(r.end,str) else True)
            if r.pref=='star': star[idx[hit]]=1; anyv[idx[hit]]=1  # other unknown (叠加不可见)
            elif r.pref=='other': star[idx[hit]]=0; other[idx[hit]]=1; anyv[idx[hit]]=1
            else: star[idx[hit]]=0; other[idx[hit]]=0; anyv[idx[hit]]=0
    else:
        if code in unknown_sh: continue  # all NaN
        a=np.zeros(len(idx))
        g=iv_by.get(code)
        if g is not None:
            for _,r in g.iterrows():
                hit=(dates>=r.start_date)&((dates<r.end_date_exclusive) if isinstance(r.end_date_exclusive,str) else True)
                a[hit]=1
        anyv[idx]=a
        bps,vals,pre=sh_type_segments(code)
        if not bps:
            star[idx]=0; other[idx]=0
        else:
            pos=np.searchsorted(np.array(bps),dates,side='right')-1
            sv=np.array([v[0] for v in vals]); ov=np.array([v[1] for v in vals])
            star[idx]=np.where(pos<0,pre[0],sv[np.maximum(pos,0)])
            other[idx]=np.where(pos<0,pre[1],ov[np.maximum(pos,0)])
        for c,st_,en,sv,ov in manual_type:
            if c==code:
                hit=(dates>=st_)&(dates<en); star[idx[hit]]=sv; other[idx[hit]]=ov
# reconcile any/star/other
m0=anyv==0; star[m0]=0; other[m0]=0
m1=(anyv==1)&(star==0); other[m1]=1
m2=(anyv==1)&(other==0); star[m2]=1
# type=1 but any=0 already zeroed above (any timing from v3 wins); count pre-reconcile not kept
d['is_st_star']=star; d['is_st_other']=other; d['is_st_any']=anyv
print('ST known star/other/any',int(np.isfinite(star).sum()),int(np.isfinite(other).sum()),int(np.isfinite(anyv).sum()),
      'any1',int((anyv==1).sum()),'star1',int((star==1).sum()),'other1',int((other==1).sum()))

# ---------- pre_close_official recompute ----------
ref=d.pre_close.values.astype(float).copy(); flag=np.zeros(len(d),dtype=int)
# index per symbol
sym_idx=sym_slices
sym_dates={s:d.date.values[i].tolist() for s,i in sym_idx.items()}
ex=pd.read_parquet('ex_div_events.parquet')
# add special events to ex_div_events file (600734 + manual5), event_type/override columns
special=[dict(ex_date='2022-02-15',code='600734',cash_per_share=0.0,bonus_ratio=np.nan,
              event_type='restructuring_capital_reserve_conversion',reference_price_override=1.23,restructuring_ratio=2.5),
 dict(ex_date='2017-04-24',code='000409',cash_per_share=0.0,bonus_ratio=0.0808569,event_type='directional_capital_reserve_conversion',reference_price_override=12.54,restructuring_ratio=np.nan),
 dict(ex_date='2018-03-27',code='000550',cash_per_share=2.317,bonus_ratio=0.0,event_type='special_cash_dividend',reference_price_override=17.33,restructuring_ratio=np.nan),
 dict(ex_date='2019-09-30',code='002326',cash_per_share=0.0,bonus_ratio=0.075274,event_type='directional_capital_reserve_conversion',reference_price_override=8.98,restructuring_ratio=np.nan),
 dict(ex_date='2025-03-31',code='002955',cash_per_share=1.2680143,bonus_ratio=0.0,event_type='special_cash_dividend',reference_price_override=25.67,restructuring_ratio=np.nan),
 dict(ex_date='2017-05-31',code='300110',cash_per_share=0.015,bonus_ratio=0.5,event_type='dividend_bonus_fhps_missing',reference_price_override=8.26,restructuring_ratio=np.nan)]
if 'event_type' not in ex.columns:
    ex['event_type']='dividend_bonus'; ex['reference_price_override']=np.nan; ex['restructuring_ratio']=np.nan
    ex=pd.concat([ex,pd.DataFrame(special)],ignore_index=True).sort_values(['ex_date','code']).reset_index(drop=True)
    ex.to_parquet('ex_div_events.parquet',index=False)
print('ex_div_events',len(ex),ex.event_type.value_counts().to_dict())
code2sym={}
for s in sym_idx: code2sym.setdefault(s[2:],s)
applied=0; carried=0
for _,r in ex[ex.event_type=='dividend_bonus'].sort_values(['code','ex_date']).iterrows():
    sym=code2sym.get(r.code)
    if sym is None: continue
    dates=sym_dates[sym]; pos=bisect.bisect_left(dates,r.ex_date)
    if pos>=len(dates): continue
    gi=sym_idx[sym][pos]
    if pos==0: continue  # event at/before first bar: already reflected, no prev close in window
    if np.isnan(ref[gi]): continue
    ref[gi]=float((Decimal(str(ref[gi]))-Decimal(str(r.cash_per_share)))
                  /(Decimal(1)+Decimal(str(r.bonus_ratio)))); flag[gi]=1; applied+=1
    if dates[pos]!=r.ex_date: carried+=1
print('exdiv applied',applied,'carried-over-suspension',carried)
# special overrides + rights nominal
for sp in special:
    sym=code2sym[sp['code']]; pos=bisect.bisect_left(sym_dates[sym],sp['ex_date'])
    gi=sym_idx[sym][pos]; assert sym_dates[sym][pos]==sp['ex_date']
    ref[gi]=sp['reference_price_override']; flag[gi]=1
ri=pd.read_parquet('rights_issue_events.parquet')
rights_keys=set()
for _,r in ri.iterrows():
    sym=r.symbol; pos=bisect.bisect_left(sym_dates[sym],r.ex_trading_date)
    gi=sym_idx[sym][pos]; assert sym_dates[sym][pos]==r.ex_trading_date,(sym,r.ex_trading_date)
    ref[gi]=r.reference_price_nominal; flag[gi]=1; rights_keys.add((r.ex_trading_date,sym))
print('rights applied',len(rights_keys))
ref_r=hu(ref); ref_r[np.isnan(ref)]=np.nan
# blank-param rows from limit_fixes, minus rights/shida now supplied
lf=pd.read_csv('limit_audit/limit_fixes.csv',dtype=str,keep_default_na=False)
blank=set(map(tuple,lf[lf['处理状态']=='置空-待补参数'][['date','symbol']].drop_duplicates().values))
blank_final=blank-rights_keys-{('2022-02-15','sh600734')}
print('blank param 166 -> final',len(blank_final))
for date,sym in blank_final:
    pos=bisect.bisect_left(sym_dates[sym],date); assert sym_dates[sym][pos]==date,(date,sym)
    ref_r[sym_idx[sym][pos]]=np.nan
print('blank applied',len(blank_final))
d['pre_close_official_new']=ref_r; d['is_ex_div_event_new']=flag

# ---------- limits ----------
pct=np.full(len(d),np.nan)
b=d.board.values; dt=d.date.values; a=anyv
is_star_board=b=='STAR'; is_chi=b=='ChiNext'; is_main=np.isin(b,['SSE_MAIN','SZSE_MAIN'])
pct[is_star_board]=0.20
chi_new=is_chi&(dt>='2020-08-24'); pct[chi_new]=0.20
chi_old=is_chi&~chi_new; pct[chi_old]=np.where(a[chi_old]==1,0.05,np.where(a[chi_old]==0,0.10,np.nan))
main_new=is_main&(dt>='2026-07-06'); pct[main_new]=0.10
main_old=is_main&~main_new; pct[main_old]=np.where(a[main_old]==1,0.05,np.where(a[main_old]==0,0.10,np.nan))
# IPO no-limit
first_bar=np.repeat(d.date.values[starts],np.diff(np.r_[starts,len(d)]))
ipo=np.zeros(len(d),dtype=bool)
ld=d.list_date.values; bi=d.bar_idx.values
ipo|=is_star_board&(bi<5)&(first_bar>'2016-01-10')
ipo|=is_chi&(bi<5)&(np.array([isinstance(x,str) and x>='2020-08-24' for x in ld]))
ipo|=is_main&(bi<5)&(np.array([isinstance(x,str) and x>='2023-04-10' for x in ld]))
print('ipo no-limit rows',int(ipo.sum()))
upper=hu(ref_r*(1+pct)); lower=hu(ref_r*(1-pct))
bad=np.isnan(ref_r)|np.isnan(pct)|ipo
upper[bad]=np.nan; lower[bad]=np.nan
# rights nominal exceed: blank limits only (official口径待补), keep reference
exceed=[]
for (date,sym) in rights_keys:
    idx=sym_idx[sym]; pos=bisect.bisect_left(sym_dates[sym],date); gi=idx[pos]
    if (d.high.values[gi]>upper[gi]+0.005) or (d.low.values[gi]<lower[gi]-0.005):
        exceed.append((date,sym)); upper[gi]=np.nan; lower[gi]=np.nan
print('rights exceed nominal -> limits blanked',len(exceed),sorted(exceed))
d['upper_new']=upper; d['lower_new']=lower
conf=int(((d.high>upper+0.005)|(d.low<lower-0.005)).sum())
print('CONFLICTS after recompute',conf)
if conf:
    c=d[(d.high>upper+0.005)|(d.low<lower-0.005)]
    print(c[['date','symbol','code','board','high','low','pre_close','pre_close_official_new','is_st_any','upper_new','lower_new']].head(50).to_string())
new=dict(pre_close_official=int(np.isfinite(ref_r).sum()),is_st_any=int(np.isfinite(anyv).sum()),
         is_st_star=int(np.isfinite(star).sum()),is_st_other=int(np.isfinite(other).sum()),
         is_st_any_1=int((anyv==1).sum()),is_st_star_1=int((star==1).sum()),is_st_other_1=int((other==1).sum()),
         upper_limit=int(np.isfinite(upper).sum()),exdiv_flag=int(flag.sum()),conflicts=conf,
         blank_param_final=len(blank_final),rights_limits_blanked=len(exceed),ipo_nolimit=int(ipo.sum()),
         exdiv_applied=applied,exdiv_carried=carried,rows=len(d))
json.dump({'old':old,'new':new,'rights_exceed':sorted(exceed)},open('integrate_p0_stats.json','w'),ensure_ascii=False,indent=1)
print(json.dumps({'old':old,'new':new},ensure_ascii=False,indent=1))
d[['date','symbol','pre_close_official_new','is_ex_div_event_new','is_st_star','is_st_other','is_st_any','upper_new','lower_new']].to_parquet('/tmp/integrate_p0_derived.parquet',index=False)
print('derived saved')
