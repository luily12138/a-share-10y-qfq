#!/usr/bin/env python3
"""Gov-bond / gold / money ETF (55, incl. 6 delisted) partial-caliber pull.
Universe from 2027-01-01 probe (SSE historical snapshots + tiantian + F10 code sweep,
NOT selected by 2026 size/survival). Real unadjusted data only; gaps stay blank.
Stage1: master + daily_by_year (sina OHLCV/amount + tencent fqkline cross-check/fill)
        + no_bar_by_year (missing bar != suspension, never inferred) + trading rules.
Stage2: dividend/split events (tiantian fhsp) + money income_per_10k (pingzhongdata).
Turnover not re-pulled (blank column); eastmoney push2his returns empty for delisted.
"""
import sys, os, re, json, time, io, hashlib
import requests
import pandas as pd
import numpy as np

OUT = os.path.dirname(os.path.abspath(__file__))
RAW = "/tmp/asset_etf_raw"; os.makedirs(RAW, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
s = requests.Session(); s.headers.update(UA)

# code, name, category, tracking, inception(F10), probe_first, probe_last
UNIVERSE = [
 ("511010","国债ETF国泰","gov_bond","上证5年期国债指数","2013-03-05"),
 ("511020","国债ETF平安","gov_bond","中证5-10年期国债活跃券指数","2018-12-21"),
 ("511090","30年国债ETF鹏扬","gov_bond","中债-30年期国债财富(总值)指数","2023-05-19"),
 ("511100","国债ETF华夏","gov_bond","上证基准做市国债指数","2023-12-13"),
 ("511130","30年国债ETF博时","gov_bond","上证30年期国债指数","2024-03-20"),
 ("511160","国债ETF东财","gov_bond","中证1-3年国债指数","2024-12-20"),
 ("511260","十年国债ETF国泰","gov_bond","上证10年期国债指数","2017-08-04"),
 ("511580","国债ETF招商","gov_bond","中证国债及政策性金融债0-3年指数","2022-09-15"),
 ("511290","广发上证10年期国债ETF","gov_bond","该基金无跟踪标的","2018-03-26"),
 ("511310","富国中证10年期国债ETF","gov_bond","中证10年期国债指数","2018-03-19"),
 ("159926","嘉实中证中期国债ETF","gov_bond","中证金边中期国债指数","2013-05-10"),
 ("159812","黄金ETF前海开源","gold","黄金9999","2020-04-29"),
 ("159830","金ETF天弘","gold","上海金","2021-07-06"),
 ("159831","金ETF嘉实","gold","上海金","2022-03-23"),
 ("159834","金ETF南方","gold","上海金","2022-03-03"),
 ("159934","黄金ETF易方达","gold","黄金9999","2013-11-29"),
 ("159937","黄金ETF博时","gold","黄金9999","2014-08-13"),
 ("518600","金ETF广发","gold","上海金","2020-07-08"),
 ("518660","黄金ETF工银","gold","黄金9999","2020-04-24"),
 ("518680","金ETF富国","gold","上海金","2020-07-06"),
 ("518800","黄金ETF国泰","gold","黄金9999","2013-07-18"),
 ("518850","黄金ETF华夏","gold","黄金9999","2020-04-13"),
 ("518860","上海金ETF建信","gold","上海金","2020-08-05"),
 ("518880","黄金ETF华安","gold","黄金9999","2013-07-18"),
 ("518890","上海金ETF中银","gold","上海金","2020-08-28"),
 ("511600","华安日日鑫ETF","money","该基金无跟踪标的","2016-09-09"),
 ("511620","货币ETF国泰","money","该基金无跟踪标的","2017-08-04"),
 ("511650","货币ETF华夏","money","该基金无跟踪标的","2016-12-29"),
 ("511660","货币ETF建信","money","该基金无跟踪标的","2016-09-02"),
 ("511670","华泰天天金ETF","money","该基金无跟踪标的","2017-08-11"),
 ("511690","交易货币ETF大成","money","该基金无跟踪标的","2016-09-29"),
 ("511700","货币ETF平安","money","该基金无跟踪标的","2016-09-23"),
 ("511770","金鹰增益货币ETF","money","该基金无跟踪标的","2017-03-20"),
 ("511800","易方达货币ETF","money","该基金无跟踪标的","2014-11-21"),
 ("511810","货币ETF南方","money","该基金无跟踪标的","2014-12-05"),
 ("511820","鹏华添利ETF","money","该基金无跟踪标的","2016-01-29"),
 ("511830","货币ETF华泰柏瑞","money","该基金无跟踪标的","2015-07-14"),
 ("511850","招商财富宝ETF","money","该基金无跟踪标的","2016-06-30"),
 ("511860","货币ETF博时","money","该基金无跟踪标的","2014-11-25"),
 ("511880","银华日利ETF","money","该基金无跟踪标的","2013-04-01"),
 ("511900","富国货币ETF","money","该基金无跟踪标的","2015-11-24"),
 ("511910","融通货币ETF","money","该基金无跟踪标的","2016-06-20"),
 ("511920","货币ETF广发","money","该基金无跟踪标的","2016-03-09"),
 ("511930","货币ETF国联","money","该基金无跟踪标的","2015-11-30"),
 ("511950","添利货币ETF广发","money","该基金无跟踪标的","2016-11-22"),
 ("511960","货币ETF嘉实","money","该基金无跟踪标的","2015-12-28"),
 ("511970","国寿货币ETF","money","该基金无跟踪标的","2016-07-04"),
 ("511980","货币ETF汇添富","money","该基金无跟踪标的","2015-10-16"),
 ("511990","华宝添益ETF","money","该基金无跟踪标的","2012-12-27"),
 ("511680","安信保证金交易型货币","money","该基金无跟踪标的","2016-09-09"),
 ("511760","德邦现金宝E","money","该基金无跟踪标的","2016-11-28"),
 ("511890","景顺长城交易型货币","money","该基金无跟踪标的","2015-07-16"),
 ("159001","货币ETF易方达","money","该基金无跟踪标的","2013-03-29"),
 ("159003","招商快线ETF","money","该基金无跟踪标的","2013-05-17"),
 ("159005","快钱ETF汇添富","money","该基金无跟踪标的","2014-12-23"),
]
DELISTED = {  # delist_date from termination announcement where probed; blank = not verified
 "511290": "2020-10-30", "511310": "2023-03-08", "159926": "2022-06-22",
 "511680": "2018-10-30", "511760": "", "511890": "",
}
def sym(code): return ("sh" if code.startswith("5") else "sz") + code

def fetch_sina(code):
    cache = f"{RAW}/sina_{sym(code)}.pkl"
    if os.path.exists(cache): return pd.read_pickle(cache)
    import akshare as ak
    try:
        h = ak.fund_etf_hist_sina(symbol=sym(code))
    except Exception as e:
        print("sina err", code, type(e).__name__, str(e)[:120]); h = pd.DataFrame()
    if h is None or "date" not in getattr(h, "columns", []):
        h = pd.DataFrame(columns=["date","open","high","low","close","volume","amount"])
    h.to_pickle(cache); time.sleep(0.8); return h

def fetch_tencent(code):
    cache = f"{RAW}/tencent_{sym(code)}.json"
    if os.path.exists(cache): return json.load(open(cache))
    bars, failed = [], False
    for beg, end in [("2010-01-01","2018-12-31"),("2019-01-01","2022-12-31"),("2023-01-01","2026-12-31")]:
        ok = False
        for attempt in range(3):
            try:
                r = s.get("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
                          params={"param": f"{sym(code)},day,{beg},{end},2000,"},
                          headers={"Referer": "https://gu.qq.com/"}, timeout=25)
                node = r.json()["data"][sym(code)]
                seg = node.get("day") or []
                bars += seg; ok = True; break
            except Exception as e:
                print("tencent retry", code, beg, attempt, type(e).__name__, str(e)[:100]); time.sleep(3)
        failed = failed or not ok
        time.sleep(0.8)
    if not failed: json.dump(bars, open(cache, "w"))  # never cache WAF failures
    return bars

def stage1():
    # SZSE official list dates (current list only; delisted SZ absent -> blank)
    sz_list = {}
    try:
        r = s.get("https://fund.szse.cn/api/report/ShowReport",
                  params={"SHOWTYPE":"xlsx","CATALOGID":"1000_lf","TABKEY":"tab1","random":"0.07"},
                  headers={"Referer":"https://fund.szse.cn/marketdata/fundslist/index.html"}, timeout=60)
        df = pd.read_excel(io.BytesIO(r.content), dtype=str)
        for _, x in df.iterrows(): sz_list[str(x["基金代码"])] = str(x["上市日期"])[:10]
        print("szse list", len(sz_list))
    except Exception as e:
        print("szse list err", e)

    all_rows, master, diff_rows = [], [], []
    for code, name, cat, tracking, inception in UNIVERSE:
        h = fetch_sina(code)
        sina = pd.DataFrame()
        if len(h):
            sina = pd.DataFrame(dict(date=h.date.astype(str), open_s=h.open, high_s=h.high,
                low_s=h.low, close_s=h.close, volume=h.volume.astype(float),
                amount=h.amount.astype(float) if "amount" in h else np.nan))
        bars = fetch_tencent(code)
        ten = pd.DataFrame([dict(date=b[0], open_t=float(b[1]), close_t=float(b[2]),
            high_t=float(b[3]), low_t=float(b[4]), volume_lots=float(b[5])) for b in bars])
        if len(ten): ten = ten.drop_duplicates("date")
        m = pd.merge(sina, ten, on="date", how="outer") if (len(sina) and len(ten)) else (sina if len(sina) else ten)
        for c in ["open_s","high_s","low_s","close_s","volume","amount","open_t","high_t","low_t","close_t","volume_lots"]:
            if c not in m: m[c] = np.nan
        m = m.sort_values("date").reset_index(drop=True)
        # OHLC: tencent primary (sina early bond closes err vs tencent=eastmoney in probe),
        # except 2016-01-04 circuit-breaker day where tencent misses afternoon -> sina.
        use_sina = m.close_t.isna() | ((m.date == "2016-01-04") & m.close_s.notna())
        for f in ["open","high","low","close"]:
            m[f] = np.where(use_sina, m[f+"_s"], m[f+"_t"])
        m["volume_source"] = np.where(m.volume.notna(), "sina_shares", "tencent_lots_x100_truncated")
        m["volume"] = m.volume.fillna(m.volume_lots * 100)
        m["close_diff_sina_minus_tencent"] = m.close_s - m.close_t
        m["symbol"] = sym(code); m["code"] = code; m["category"] = cat
        m["turnover"] = np.nan
        m["is_suspended"] = np.nan  # no free bulk suspension source; never inferred from missing bars
        m["bar_status"] = np.where(m.volume.fillna(0) == 0, "zero_volume", "traded")
        m["source"] = np.where(use_sina & m.close_s.notna(), "sina_fund_etf_hist_sina_unadjusted",
                        np.where(m.close_s.notna(), "tencent_fqkline_unadjusted_ohlc+sina_volume_amount",
                                 "tencent_fqkline_unadjusted_only_amount_blank"))
        d = m[["date","symbol","code","category","open","high","low","close","volume","amount",
               "turnover","is_suspended","bar_status","volume_source",
               "close_diff_sina_minus_tencent","source"]]
        all_rows.append(d)
        both = m[m.close_diff_sina_minus_tencent.notna()]
        big = both[both.close_diff_sina_minus_tencent.abs() > 0.005]
        if len(big):
            diff_rows.append(big.assign(name=name)[["date","code","close_s","close_t","close_diff_sina_minus_tencent"]])
        master.append(dict(symbol=sym(code), code=code, name=name, category=cat,
            subcategory=("gov_policy_bank_mixed" if code == "511580" else cat),
            exchange=("SH" if code.startswith("5") else "SZ"), tracking_index=tracking,
            inception_date=inception,
            list_date_official=sz_list.get(code, ""),
            list_date_source=("szse_fund_list_1000_lf" if code in sz_list else "blank_no_bulk_official_source"),
            first_trade_date=d.date.min(), last_trade_date=d.date.max(),
            status=("delisted" if code in DELISTED else "listed"),
            delist_date=DELISTED.get(code, ""),
            settlement_type=("annual_dividend" if code == "511880" else
                             "daily_income_to_shares" if cat == "money" else ""),
            daily_rows=len(d), sina_rows=len(sina), tencent_rows=len(ten),
            amount_missing=int(d.amount.isna().sum()),
            close_diff_gt_0p005=int(len(big)),
            source="probe20270101_universe+sina+tencent+szse_list",
            notes=("511580 tracks gov+policy-bank bonds, not pure gov" if code == "511580" else
                   "delist announcement date not verified, blank" if code in DELISTED and not DELISTED[code] else "")))
        print(code, cat, "rows", len(d), d.date.min(), d.date.max(),
              "sina", len(sina), "ten", len(ten), "amt_na", int(d.amount.isna().sum()),
              "diff>0.005", len(big), flush=True)

    daily = pd.concat(all_rows).sort_values(["date","code"]).reset_index(drop=True)
    os.makedirs(f"{OUT}/daily_by_year", exist_ok=True)
    for y, g in daily.groupby(daily.date.str[:4]):
        g.to_parquet(f"{OUT}/daily_by_year/asset_etf_daily_{y}.parquet", index=False)
    pd.DataFrame(master).to_csv(f"{OUT}/asset_etf_master.csv", index=False)
    if diff_rows:
        pd.concat(diff_rows).sort_values(["code","date"]).to_csv(f"{OUT}/close_diff_sina_tencent.csv", index=False)

    # no-bar days 2016-2026 vs repo trading calendar: status unknown, NOT suspension
    cal = pd.read_csv(os.path.join(OUT, "..", "trading_calendar.csv"), dtype=str)
    cal_dates = sorted(cal.iloc[:, 0].astype(str).str[:10])
    nb = []
    for r in master:
        have = set(daily[daily.code == r["code"]].date)
        lo, hi = max(r["first_trade_date"], "2016-01-01"), min(r["last_trade_date"], "2026-12-31")
        for dt in cal_dates:
            if lo <= dt <= hi and dt not in have:
                nb.append(dict(date=dt, symbol=r["symbol"], code=r["code"], category=r["category"],
                    bar_status="no_bar", is_suspended=np.nan,
                    suspension_status="unknown_not_inferred_no_bar_may_be_no_trade_or_suspension_or_data_gap",
                    source="repo_trading_calendar_minus_daily_bars"))
    nb = pd.DataFrame(nb)
    os.makedirs(f"{OUT}/no_bar_by_year", exist_ok=True)
    if len(nb):
        for y, g in nb.groupby(nb.date.str[:4]):
            g.to_parquet(f"{OUT}/no_bar_by_year/asset_etf_no_bar_{y}.parquet", index=False)
    print("daily total", len(daily), daily.date.min(), daily.date.max(),
          "amount_na", int(daily.amount.isna().sum()), "zero_vol", int((daily.bar_status=="zero_volume").sum()),
          "no_bar", len(nb))

    rules = pd.DataFrame([
      dict(category=c, exchange=e, intraday_turnaround="T+0", min_lot_shares=100,
           tick_size_cny=0.001, price_limit_pct=10,
           source="sse_etf_faq+szse_fund_trading_rules_2022",
           source_url="https://www.sse.com.cn/assortment/fund/etf/question/ ; https://docs.static.szse.cn/www/lawrules/rule/fund/trade/W020220610536157903323.pdf",
           notes="bond/gold/money ETF same-day turnaround; sell proceeds usable same day, cash withdrawal T+1")
      for c in ["gov_bond","gold","money"] for e in ["SH","SZ"]])
    rules.to_csv(f"{OUT}/trading_rules.csv", index=False)
    stats = dict(stage=1, etfs=len(master), daily_rows=len(daily),
        date_min=daily.date.min(), date_max=daily.date.max(),
        amount_missing=int(daily.amount.isna().sum()),
        amount_missing_delisted=int(daily[daily.code.isin(DELISTED)].amount.isna().sum()),
        zero_volume_rows=int((daily.bar_status=="zero_volume").sum()),
        no_bar_rows=int(len(nb)),
        close_diff_gt_0p005=int((daily.close_diff_sina_minus_tencent.abs() > 0.005).sum()),
        list_date_official_filled=int(sum(1 for r in master if r["list_date_official"])))
    json.dump(stats, open(f"{OUT}/stage1_stats.json","w"), ensure_ascii=False, indent=1)
    print(stats)

def stage2():
    # --- dividend / split events: tiantian fhsp page (delisted still queryable) ---
    ev = []
    for code, name, cat, tracking, inception in UNIVERSE:
        cache = f"{RAW}/fhsp_{code}.html"
        if not os.path.exists(cache):
            r = s.get(f"https://fundf10.eastmoney.com/fhsp_{code}.html", timeout=25)
            open(cache, "wb").write(r.content); time.sleep(0.8)
        try:
            tables = pd.read_html(cache)
        except Exception as e:
            print("fhsp parse err", code, e); continue
        for t in tables:
            cols = [str(c) for c in t.columns]
            if any("每10份分红" in c for c in cols):
                for _, x in t.iterrows():
                    txt = str(x[[c for c in t.columns if "每10份分红" in str(c)][0]])
                    mm = re.search(r"派现金([\d.]+)元", txt)
                    if not mm: continue
                    get = lambda k: str(x[[c for c in t.columns if k in str(c)][0]])[:10] if any(k in str(c) for c in t.columns) else ""
                    ev.append(dict(code=code, symbol=sym(code), name=name, category=cat,
                        event_type="cash_dividend", record_date=get("权益登记日"),
                        ex_date=get("除息日"), pay_date=get("分红发放日"),
                        cash_per_share=float(mm.group(1))/10, split_ratio=np.nan,
                        event_text=txt, source="tiantian_fund_fhsp_page",
                        notes=("511880 fhsp ex_date may lag price drop by 1 trading day; verify vs price" if code=="511880" else "")))
            if any("拆分折算" in c for c in cols):
                for _, x in t.iterrows():
                    dcol = [c for c in t.columns if "拆分折算日" in str(c)]
                    rcol = [c for c in t.columns if "拆分折算比例" in str(c) or "折算比例" in str(c)]
                    if not dcol or "暂无" in str(x[dcol[0]]): continue
                    ratio_txt = str(x[rcol[0]]) if rcol else ""
                    mm = re.search(r"1\s*[:：]\s*([\d.]+)", ratio_txt)
                    ev.append(dict(code=code, symbol=sym(code), name=name, category=cat,
                        event_type="share_split_fold", record_date=str(x[dcol[0]])[:10],
                        ex_date=str(x[dcol[0]])[:10], pay_date="", cash_per_share=np.nan,
                        split_ratio=float(mm.group(1)) if mm else np.nan,
                        event_text=ratio_txt, source="tiantian_fund_fhsp_page", notes=""))
        print("fhsp", code, "events_so_far", len(ev), flush=True)
    ev = pd.DataFrame(ev).drop_duplicates().sort_values(["code","ex_date","event_type"]).reset_index(drop=True)
    ev.to_csv(f"{OUT}/asset_etf_events.csv", index=False)
    print(ev.groupby(["category","event_type"]).size())

    # --- money income per 10k: pingzhongdata (one file per fund, delisted included) ---
    rows = []
    for code, name, cat, tracking, inception in UNIVERSE:
        if cat != "money": continue
        cache = f"{RAW}/pingzhong_{code}.js"
        if not os.path.exists(cache):
            r = s.get(f"https://fund.eastmoney.com/pingzhongdata/{code}.js", timeout=25)
            open(cache, "wb").write(r.content); time.sleep(0.8)
        txt = open(cache, encoding="utf-8", errors="ignore").read()
        def arr(var):
            mm = re.search(var + r"\s*=\s*(\[.*?\]);", txt, re.S)
            return json.loads(mm.group(1)) if mm else []
        inc = {pd.Timestamp(ts, unit="ms", tz="Asia/Shanghai").strftime("%Y-%m-%d"): v
               for ts, v in arr("Data_millionCopiesIncome")}
        yld = {pd.Timestamp(ts, unit="ms", tz="Asia/Shanghai").strftime("%Y-%m-%d"): v
               for ts, v in arr("Data_sevenDaysYearIncome")}
        nav = {}
        for x in arr("Data_netWorthTrend"):
            if isinstance(x, dict):
                nav[pd.Timestamp(x["x"], unit="ms", tz="Asia/Shanghai").strftime("%Y-%m-%d")] = x.get("y")
        dates = sorted(set(inc) | set(yld) | (set(nav) if code == "511880" else set()))
        for dt in dates:
            rows.append(dict(date=dt, symbol=sym(code), code=code,
                income_per_10k_cny=inc.get(dt, np.nan),
                seven_day_yield_pct=yld.get(dt, np.nan),
                nav_unit=(nav.get(dt, np.nan) if code == "511880" else np.nan),
                settlement_type=("annual_dividend" if code == "511880" else "daily_income_to_shares"),
                source="eastmoney_pingzhongdata_millionCopiesIncome" if code != "511880"
                       else "eastmoney_pingzhongdata_netWorthTrend_income_blank_annual_dividend"))
        print("money", code, len(dates), dates[:1], dates[-1:], flush=True)
    mi = pd.DataFrame(rows)
    mi = mi[mi.date <= "2026-12-31"].sort_values(["date","code"]).reset_index(drop=True)  # clip holiday accrual rows past window
    os.makedirs(f"{OUT}/money_income_by_year", exist_ok=True)
    for y, g in mi.groupby(mi.date.str[:4]):
        g.to_parquet(f"{OUT}/money_income_by_year/money_income_{y}.parquet", index=False)
    stats = dict(stage=2, event_rows=len(ev),
        events_by_type=ev.groupby(["category","event_type"]).size().to_dict() if len(ev) else {},
        money_income_rows=len(mi), money_funds=int(mi.code.nunique()),
        money_date_min=mi.date.min(), money_date_max=mi.date.max(),
        income_missing=int(mi.income_per_10k_cny.isna().sum()))
    stats["events_by_type"] = {str(k): int(v) for k, v in stats["events_by_type"].items()}
    json.dump(stats, open(f"{OUT}/stage2_stats.json","w"), ensure_ascii=False, indent=1)
    print(stats)

def stage1b():
    """Eastmoney push2his fqt=0: fill amount/turnover blanks for surviving ETFs only.
    Delisted codes return data=null (probed) -> amount/turnover stay blank, not estimated.
    Also cross-check close vs merged daily."""
    import glob as globmod
    files = sorted(globmod.glob(f"{OUT}/daily_by_year/*.parquet"))
    daily = pd.concat([pd.read_parquet(f) for f in files]).reset_index(drop=True)
    em_rows, em_status = [], {}
    for code, name, cat, tracking, inception in UNIVERSE:
        cache = f"{RAW}/eastmoney_{code}.json"
        if os.path.exists(cache):
            klines = json.load(open(cache))
        else:
            klines = None
            for attempt in range(3):
                try:
                    r = s.get("https://push2his.eastmoney.com/api/qt/stock/kline/get",
                        params={"secid": ("1." if code.startswith("5") else "0.") + code,
                          "fields1":"f1,f2,f3,f4,f5,f6",
                          "fields2":"f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                          "klt":"101","fqt":"0","beg":"20100101","end":"20261231"},
                        headers={"Referer":"https://quote.eastmoney.com/"}, timeout=25)
                    data = r.json().get("data")
                    klines = data["klines"] if data else []
                    break
                except Exception as e:
                    print("em retry", code, attempt, type(e).__name__, str(e)[:100]); time.sleep(3)
            if klines is None: klines = []
            json.dump(klines, open(cache, "w")); time.sleep(0.8)
        em_status[code] = len(klines)
        for k in klines:  # date,open,close,high,low,vol_lots,amount,amp,pct,chg,turnover
            p = k.split(",")
            em_rows.append(dict(date=p[0], code=code, open_em=float(p[1]), close_em=float(p[2]),
                                high_em=float(p[3]), low_em=float(p[4]), vol_lots_em=float(p[5]),
                                amount_em=float(p[6]), turnover_em=float(p[10])))
        print("em", code, len(klines), flush=True)
    em = pd.DataFrame(em_rows)
    daily = daily.merge(em, on=["date","code"], how="left")
    daily["close_diff_daily_minus_eastmoney"] = daily.close - daily.close_em
    fill_amt = daily.amount.isna() & daily.amount_em.notna()
    daily.loc[fill_amt, "amount"] = daily.loc[fill_amt, "amount_em"]
    daily.loc[fill_amt, "source"] = daily.loc[fill_amt, "source"] + "+eastmoney_amount_fill"
    daily["turnover"] = daily.turnover_em
    # eastmoney-only bars (e.g. 511990 2013-01-28 listing segment, odd-lot days sina/tencent drop)
    cat_map = {c: cat for c, n, cat, t, i in UNIVERSE}
    merged_keys = set(zip(daily.date, daily.code))
    extra = em[[(d, c) not in merged_keys for d, c in zip(em.date, em.code)]].copy()
    if len(extra):
        extra = pd.DataFrame(dict(date=extra.date, symbol=extra.code.map(sym), code=extra.code,
            category=extra.code.map(cat_map), open=extra.open_em, high=extra.high_em,
            low=extra.low_em, close=extra.close_em, volume=extra.vol_lots_em * 100,
            amount=extra.amount_em, turnover=extra.turnover_em, is_suspended=np.nan,
            bar_status=np.where(extra.amount_em.fillna(0) > 0, "traded", "zero_volume"),
            volume_source="eastmoney_lots_x100_odd_lot_truncated",
            close_diff_sina_minus_tencent=np.nan,
            source="eastmoney_push2his_unadjusted_only",
            close_diff_daily_minus_eastmoney=0.0))
        daily = pd.concat([daily, extra], ignore_index=True)
        print("eastmoney-only rows added", len(extra), extra.groupby("code").size().to_dict())
    daily = daily.drop(columns=["open_em","high_em","low_em","close_em","vol_lots_em",
                                "amount_em","turnover_em"]).sort_values(["date","code"])
    for y, g in daily.groupby(daily.date.str[:4]):
        g.to_parquet(f"{OUT}/daily_by_year/asset_etf_daily_{y}.parquet", index=False)
    master = pd.read_csv(f"{OUT}/asset_etf_master.csv", dtype={"code": str})
    amt_na = daily.groupby("code").amount.apply(lambda x: int(x.isna().sum()))
    master["amount_missing"] = master.code.map(amt_na)
    agg = daily.groupby("code").agg(n=("date","size"), first=("date","min"), last=("date","max"))
    master["daily_rows"] = master.code.map(agg.n)
    master["first_trade_date"] = master.code.map(agg.first)
    master["last_trade_date"] = master.code.map(agg.last)
    master.to_csv(f"{OUT}/asset_etf_master.csv", index=False)
    # rebuild no_bar after eastmoney-only additions
    cal = pd.read_csv(os.path.join(OUT, "..", "trading_calendar.csv"), dtype=str)
    cal_dates = sorted(cal.iloc[:, 0].astype(str).str[:10]); nb = []
    for _, r in master.iterrows():
        have = set(daily[daily.code == r.code].date)
        lo, hi = max(r.first_trade_date, "2016-01-01"), min(r.last_trade_date, "2026-12-31")
        for dt in cal_dates:
            if lo <= dt <= hi and dt not in have:
                nb.append(dict(date=dt, symbol=r.symbol, code=r.code, category=r.category,
                    bar_status="no_bar", is_suspended=np.nan,
                    suspension_status="unknown_not_inferred_no_bar_may_be_no_trade_or_suspension_or_data_gap",
                    source="repo_trading_calendar_minus_daily_bars"))
    nb = pd.DataFrame(nb)
    for y, g in nb.groupby(nb.date.str[:4]):
        g.to_parquet(f"{OUT}/no_bar_by_year/asset_etf_no_bar_{y}.parquet", index=False)
    stats = json.load(open(f"{OUT}/stage1_stats.json"))
    stats.update(daily_rows=len(daily), date_min=daily.date.min(), no_bar_rows=int(len(nb)),
        amount_missing=int(daily.amount.isna().sum()),
        amount_missing_delisted=int(daily[daily.code.isin(DELISTED)].amount.isna().sum()),
        turnover_filled=int(daily.turnover.notna().sum()),
        eastmoney_rows_by_code=em_status,
        close_diff_vs_eastmoney_gt_0p005=int((daily.close_diff_daily_minus_eastmoney.abs() > 0.005).sum()))
    json.dump(stats, open(f"{OUT}/stage1_stats.json","w"), ensure_ascii=False, indent=1)
    print({k: v for k, v in stats.items() if k != "eastmoney_rows_by_code"})

if __name__ == "__main__":
    {"1": stage1, "1b": stage1b, "2": stage2}[sys.argv[1]]()
