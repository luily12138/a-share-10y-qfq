#!/usr/bin/env python3
"""2016前退市101只腾讯不复权日线 (2027-01-01 P0可行项4)。
源: web.ifzq.gtimg.cn kline adjustflag为空=不复权, 单请求上限800根, 按2年分段
list_date~2015-12-31 拉取去重。amount/turnover: 东财push2his出口2027-01-01实测
ProxyError连接重置(2/2), 留空列标注, 不估填。volume_raw=腾讯原始量(手),
volume_shares=原始x100 (本批无科创板; B股同口径手x100股)。
单独保存 daily_by_year/delisted_pre2016_YYYY.parquet + fetch_status.csv。
"""
import json, time
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import requests

BASE = __file__.rsplit("/", 2)[0]
OUT = BASE + "/delisted_pre2016"
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0"

def fetch(row):
    sym, rows = row.symbol, {}
    start_y = int(str(row.list_date)[:4]) if isinstance(row.list_date, str) else 1990
    segs = [(f"{y}-01-01", f"{min(y+1,2015)}-12-31") for y in range(start_y, 2016, 2)]
    for a, b in segs:
        ok = False
        for att in range(4):
            try:
                u = f"https://web.ifzq.gtimg.cn/appstock/app/kline/kline?param={sym},day,{a},{b},800,"
                d = S.get(u, timeout=25).json()
                for r in (d["data"][sym].get("day") or []):
                    if r[0] <= "2015-12-31":
                        rows[r[0]] = r
                ok = True; break
            except Exception:
                time.sleep(1.5 * (att + 1))
        if not ok:
            return sym, "fail_seg", []
    recs = [dict(date=dt, symbol=sym, code=sym[2:], open=float(r[1]), close=float(r[2]),
                 high=float(r[3]), low=float(r[4]), volume_raw=float(r[5]),
                 volume_shares=float(r[5]) * 100, amount=None, turnover=None)
            for dt, r in sorted(rows.items())]
    return sym, ("ok" if recs else "empty"), recs

def main():
    sm = pd.read_csv(BASE + "/stock_master.csv", dtype=str)
    pre = sm[sm.delist_date < "2016-01-01"].copy()
    assert len(pre) == 101, len(pre)
    all_recs, status = [], {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(fetch, r): r for r in pre.itertuples()}
        for fu in as_completed(futs):
            sym, st, recs = fu.result()
            status[sym] = (st, len(recs),
                           recs[0]["date"] if recs else None,
                           recs[-1]["date"] if recs else None)
            all_recs += recs
            print(sym, st, len(recs), flush=True)
    df = pd.DataFrame(all_recs).sort_values(["symbol", "date"])
    df["amount"] = df["amount"].astype("float64"); df["turnover"] = df["turnover"].astype("float64")
    for y, g in df.groupby(df.date.str[:4]):
        g.to_parquet(f"{OUT}/daily_by_year/delisted_pre2016_{y}.parquet", index=False)
    pre["fetch_status"] = pre.symbol.map(lambda s: status[s][0])
    pre["daily_rows"] = pre.symbol.map(lambda s: status[s][1])
    pre["first_bar"] = pre.symbol.map(lambda s: status[s][2])
    pre["last_bar"] = pre.symbol.map(lambda s: status[s][3])
    pre.to_csv(OUT + "/fetch_status.csv", index=False)
    stats = dict(stocks=len(pre), ok=int((pre.fetch_status == "ok").sum()),
                 empty=pre[pre.fetch_status != "ok"][["symbol", "code", "name", "delist_date", "fetch_status"]].to_dict("records"),
                 total_rows=len(df),
                 years={str(y): int(n) for y, n in df.groupby(df.date.str[:4]).size().items()},
                 amount_turnover="null_eastmoney_push2his_proxy_error_20270101_not_estimated")
    json.dump(stats, open(OUT + "/fetch_stats.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
