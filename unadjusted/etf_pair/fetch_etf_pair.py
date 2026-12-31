#!/usr/bin/env python3
"""159919 vs 510300 pair: unadjusted daily (sina full history + tencent snapshot 2026-12-31),
NAV (eastmoney/tiantian lsjz), dividends (tiantian fhsp page + sina cum + lsjz FHSP), fold events (cninfo announcements).
Real data only; missing stays blank. Tencent fqkline WAF 501 and eastmoney push2 rate-limit probed 2026-12-31."""
import requests, time, json, os, re
import pandas as pd
OUT=os.path.expanduser("~/workspace/a-share-unadjusted/work_next/etf_pair"); os.makedirs(OUT,exist_ok=True)
RAW="/tmp/etf_pair_raw"; os.makedirs(RAW,exist_ok=True)
CODES={"159919":("sz159919","嘉实沪深300ETF","SZ"),"510300":("sh510300","华泰柏瑞沪深300ETF","SH")}
s=requests.Session(); s.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
stats={}

# ---- NAV: eastmoney fund lsjz full pagination ----
nav_rows=[]
for code in CODES:
    page=1; total=None; got=0
    while True:
        r=s.get("https://api.fund.eastmoney.com/f10/lsjz",
                params={"fundCode":code,"pageIndex":page,"pageSize":100,"startDate":"","endDate":""},
                headers={"Referer":"https://fundf10.eastmoney.com/"},timeout=30)
        j=r.json(); total=j["TotalCount"]; lst=j["Data"]["LSJZList"]
        if not lst: break
        for x in lst:
            nav_rows.append(dict(date=x["FSRQ"],code=code,symbol=CODES[code][0],
                nav_unit=pd.to_numeric(x["DWJZ"],errors="coerce"),
                nav_cumulative=pd.to_numeric(x["LJJZ"],errors="coerce"),
                nav_change_pct=pd.to_numeric(x["JZZZL"],errors="coerce"),
                dividend_per_share_fhsp=pd.to_numeric(x["FHFCZ"],errors="coerce") if x.get("FHFCZ") else None,
                fhsp_text=x.get("FHSP",""),subscribe_status=x.get("SGZT",""),redeem_status=x.get("SHZT",""),
                source="eastmoney_fund_lsjz_api"))
        got+=len(lst); page+=1
        if got>=total: break
        time.sleep(0.4)
    stats[f"nav_{code}_totalcount"]=total; stats[f"nav_{code}_got"]=got
    print("nav",code,got,"/",total,flush=True); time.sleep(1)
nav=pd.DataFrame(nav_rows).drop_duplicates(["date","code"]).sort_values(["code","date"]).reset_index(drop=True)
nav.to_parquet(f"{OUT}/etf_nav_daily.parquet",index=False)
print(nav.groupby("code").agg(n=("date","size"),mn=("date","min"),mx=("date","max"),
      nav_na=("nav_unit",lambda x:x.isna().sum()),cum_na=("nav_cumulative",lambda x:x.isna().sum())))
print("FHSP rows:\n",nav[nav.fhsp_text!="" ][["date","code","nav_unit","dividend_per_share_fhsp","fhsp_text"]].to_string())

# ---- daily: sina (cached probe pickles, refetch if absent) + tencent qt snapshot for latest day ----
import akshare as ak
daily={}
for code,(sym,name,ex) in CODES.items():
    cache=f"{RAW}/sina_{sym}.pkl"
    if os.path.exists(cache): h=pd.read_pickle(cache)
    else:
        h=ak.fund_etf_hist_sina(symbol=sym); h.to_pickle(cache); time.sleep(2)
    h=h.copy(); h["date"]=h.date.astype(str)
    d=pd.DataFrame(dict(date=h.date,symbol=sym,code=code,open=h.open,high=h.high,low=h.low,close=h.close,
                        volume=h.volume.astype(float),amount=h.amount.astype(float),
                        post_volume=h.postVol,post_amount=h.postAmt,
                        source="sina_fund_etf_hist_sina_unadjusted"))
    daily[code]=d
# tencent snapshot (qt.gtimg.cn): fields 3=close 5=open 6=volume(lots) 30=datetime 33=high 34=low, "price/vol/amount" at 35
snap={}
for code,(sym,name,ex) in CODES.items():
    r=s.get("https://qt.gtimg.cn/q="+sym,headers={"Referer":"https://gu.qq.com/"},timeout=20)
    txt=r.content.decode("gbk","ignore"); snap[sym]=txt
    f=txt.split('"')[1].split("~")
    dt=f[30]; date=f"{dt[:4]}-{dt[4:6]}-{dt[6:8]}"
    amt=float(f[35].split("/")[2])
    row=dict(date=date,symbol=sym,code=code,open=float(f[5]),high=float(f[33]),low=float(f[34]),
             close=float(f[3]),volume=float(f[6])*100,amount=amt,post_volume=None,post_amount=None,
             source="tencent_qt_snapshot_unadjusted")
    print("snapshot",sym,row)
    if date not in set(daily[code].date):
        daily[code]=pd.concat([daily[code],pd.DataFrame([row])],ignore_index=True)
json.dump(snap,open(f"{RAW}/tencent_snapshot.json","w"),ensure_ascii=False)
for code,d in daily.items():
    d=d.drop_duplicates("date").sort_values("date").reset_index(drop=True)
    d.to_parquet(f"{OUT}/etf_{code}_daily.parquet",index=False); daily[code]=d
    print(code,len(d),d.date.min(),d.date.max(),"amount_na",int(d.amount.isna().sum()),"vol_na",int(d.volume.isna().sum()))

# ---- events: tiantian fhsp page (record/ex/pay + fold table) ----
# NOTE: ak.fund_fh_em by year probed 2012/2013 (very slow full-market pagination, aborted);
# per-fund fhsp page gives same tiantian record/ex/pay fields. Precise fold ratios from cninfo announcements.
precise={("159919","2012-11-30"):0.38221954,("159919","2019-01-11"):1.110680861,("510300","2012-05-11"):0.37094933}
notes={("159919","2012-11-30"):"折算处理日停牌,2012-12-03复牌;折算后净值2.1396;最小申赎单位200万->90万份",
       ("159919","2019-01-11"):"折算日停牌,2019-01-14复牌;折算后净值3.0938",
       ("510300","2012-05-11"):"上市前折算(2012-05-14变更登记,2012-05-28上市);不影响上市后市价序列"}
import numpy as np
rows=[]
for code,(sym,name,ex) in CODES.items():
    r=s.get(f"https://fundf10.eastmoney.com/fhsp_{code}.html",timeout=30)
    open(f"{RAW}/fhsp_{code}.html","wb").write(r.content)
    tables=pd.read_html(f"{RAW}/fhsp_{code}.html"); div,split=tables[1],tables[2]
    for _,x in div.iterrows():
        cash=float(re.search(r"派现金([\d.]+)元",str(x["每10份分红"])).group(1))/10
        rows.append(dict(code=code,symbol=sym,name=name+"ETF" if not name.endswith("ETF") else name,
            event_type="cash_dividend",record_date=x["权益登记日"],ex_date=x["除息日"],pay_date=x["分红发放日"],
            cash_per_share=cash,split_ratio=np.nan,event_text=x["每10份分红"],
            source="tiantian_fund_fhsp_page+lsjz_FHSP+sina_cum_dividend_check",notes=""))
    for _,x in split.iterrows():
        d=str(x["拆分折算日"])
        rows.append(dict(code=code,symbol=sym,name=name+"ETF" if not name.endswith("ETF") else name,
            event_type="share_fold",record_date=d,ex_date=d,pay_date="",cash_per_share=np.nan,
            split_ratio=precise.get((code,d)),event_text=f"份额折算 1:{precise.get((code,d))}",
            source="cninfo_announcement+tiantian_fund_fhsp_page+lsjz_FHSP",notes=notes.get((code,d),"")))
    time.sleep(1)
ev=pd.DataFrame(rows).sort_values(["code","ex_date","event_type"]).reset_index(drop=True)
ev.to_csv(f"{OUT}/etf_pair_events.csv",index=False); print(ev.to_string())
# turnover: eastmoney push2 rate-limited at fetch time -> blank column (p2 schema compatibility)
for code in CODES:
    d=pd.read_parquet(f"{OUT}/etf_{code}_daily.parquet")
    if "turnover" not in d: d.insert(9,"turnover",np.nan)
    d=d[["date","symbol","code","open","high","low","close","volume","amount","turnover","post_volume","post_amount","source"]]
    d.to_parquet(f"{OUT}/etf_{code}_daily.parquet",index=False)
print("done",stats)
