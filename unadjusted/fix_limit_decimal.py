"""Decimal half-up recompute of upper/lower limits from stored
pre_close_official + board/ST/date pct rule (integrate_p0 logic).
Dry-run by default; --write updates parquet files in both repos."""
import pandas as pd, numpy as np, argparse, json
from decimal import Decimal, ROUND_HALF_UP
CENT=Decimal('0.01')
def dec_limit(ref, pct):
    return float((Decimal(str(ref))*(Decimal(1)+Decimal(str(pct)))).quantize(CENT, rounding=ROUND_HALF_UP))
# vectorised exact integer arithmetic: ref in cents (int), pct in {5,10,20}%
# limit_cents = floor((ref_cents*(100+p) + 50)/100)  == Decimal half-up
def limits_cents(ref_cents, pct_percent):
    return (ref_cents*(100+pct_percent)+50)//100

ap=argparse.ArgumentParser(); ap.add_argument('--write',action='store_true'); args=ap.parse_args()
BASES=['/home/hatch/workspace/a-share-unadjusted','/home/hatch/workspace/a-share-10y-qfq/unadjusted']
m=pd.read_csv(BASES[0]+'/stock_master.csv',dtype=str,keep_default_na=False)
board=dict(zip(m.symbol,m.board))
exc=pd.read_excel('/home/hatch/workspace/user/files/decimal_limit_exceptions_dev_1__2_p8xd.xlsx')
exc_keys=set(zip(pd.to_datetime(exc.date).dt.strftime('%Y-%m-%d'),exc.symbol))
total={'rows':0,'diff_up':0,'diff_down':0,'conf_before':0,'conf_after':0,
       'exc_still_wrong':0,'noncent_ref':0,'nan_pattern_changed':0}
per_year={}
for base in BASES:
  for y in range(2016,2027):
    path=f'{base}/data_by_year/daily_unadjusted_{y}.parquet'
    try: d=pd.read_parquet(path)
    except FileNotFoundError: continue
    b=d.symbol.map(board).values; dt=pd.to_datetime(d.date).dt.strftime('%Y-%m-%d').values; a=d.is_st_any.values
    pct=np.full(len(d),np.nan)
    is_star=b=='STAR'; is_chi=b=='ChiNext'; is_main=np.isin(b,['SSE_MAIN','SZSE_MAIN'])
    pct[is_star]=20
    chi_new=is_chi&(dt>='2020-08-24'); pct[chi_new]=20
    chi_old=is_chi&~chi_new; pct[chi_old]=np.where(a[chi_old]==1,5,np.where(a[chi_old]==0,10,np.nan))
    main_new=is_main&(dt>='2026-07-06'); pct[main_new]=10
    main_old=is_main&~main_new; pct[main_old]=np.where(a[main_old]==1,5,np.where(a[main_old]==0,10,np.nan))
    ref=d.pre_close_official.values.astype(float)
    ref_cents=np.round(ref*100)
    noncent=int(np.nansum(np.abs(ref*100-ref_cents)>1e-6))
    ok=np.isfinite(ref)&np.isfinite(pct)&d.upper_limit.notna().values
    up_new=d.upper_limit.values.copy(); dn_new=d.lower_limit.values.copy()
    rc=ref_cents[ok].astype(np.int64); p=pct[ok].astype(np.int64)
    up_new[ok]=limits_cents(rc,p)/100.0
    dn_new[ok]=limits_cents(rc,-p)/100.0
    # verify integer formula == Decimal on a sample incl exceptions
    if y==2016 and base==BASES[0]:
        for r_,p_ in [(16.95,10),(16.95,-10),(8.45,-10),(5.35,-5),(10.05,20)]:
            assert dec_limit(r_,p_/100)==limits_cents(int(round(r_*100)),p_)/100,(r_,p_)
    diff_up=int(np.nansum(np.abs(up_new-d.upper_limit.values)>1e-9))
    diff_dn=int(np.nansum(np.abs(dn_new-d.lower_limit.values)>1e-9))
    conf_b=int(((d.high>d.upper_limit+0.005)|(d.low<d.lower_limit-0.005)).sum())
    conf_a=int(((d.high.values>up_new+0.005)|(d.low.values<dn_new-0.005)).sum())
    # exception rows in this file
    exc_wrong=0
    if base==BASES[0]:
        key=list(zip(dt,d.symbol))
        idx=[i for i,k in enumerate(key) if k in exc_keys]
        if idx:
            exc['date']=pd.to_datetime(exc.date).dt.strftime('%Y-%m-%d'); sub=exc.set_index(['date','symbol'])
            for i in idx:
                e=sub.loc[key[i]]
                if abs(dn_new[i]-float(e.correct_derived_down_decimal))>1e-9 or abs(up_new[i]-float(e.correct_derived_up_decimal))>1e-9:
                    exc_wrong+=1
    per_year[f'{base.split("/")[-2]}/{y}']={'rows':len(d),'diff_up':diff_up,'diff_down':diff_dn,
        'conf_before':conf_b,'conf_after':conf_a,'exc_wrong':exc_wrong,'noncent_ref':noncent}
    if base==BASES[0]:
        total['rows']+=len(d); total['diff_up']+=diff_up; total['diff_down']+=diff_dn
        total['conf_before']+=conf_b; total['conf_after']+=conf_a
        total['exc_still_wrong']+=exc_wrong; total['noncent_ref']+=noncent
    if args.write and (diff_up or diff_dn):
        d['upper_limit']=up_new; d['lower_limit']=dn_new
        d.to_parquet(path,index=False)
print(json.dumps({'total_first_repo':total,'per_year':per_year},ensure_ascii=False,indent=1))
