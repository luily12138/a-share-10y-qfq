#!/usr/bin/env python3
"""退市ST未知3只判定回填 (2027-01-01 P0可行项2)。
600705/000979/200054 共4,812行: 巨潮全历史(1990-2026)检索「风险警示/特别处理」
+ 撤销公告PDF原文核对生效日 -> 三只撤销生效日均在2016窗口前且其后无实施公告,
窗口内非ST (basis=derived_cninfo_revocation_pdf_no_later_implementation)。
证据写入 st_unknown3_evidence.csv; 回填 delisting_period_daily_status 三列=0,
delisting_period_status.st_determination 与 audit/delisted_st_status.csv。
"""
import datetime, re, subprocess, tempfile, os
import pandas as pd
import requests

BASE = __file__.rsplit("/", 2)[0]
H = {"User-Agent": "Mozilla/5.0", "Referer": "http://www.cninfo.com.cn/"}
# PDF原文已核字段 (pdftotext 提取, 见 evidence csv key_text)
VERIFIED = {
    "600705": dict(revoke_id="62108740", revoke_ann_date="2013-02-04",
                   effective="2013-02-06", kind="其他风险警示",
                   key_text="公司股票将于2013年2月5日继续停牌一天,2013年2月6日复牌,简称由ST航投变更;涨跌幅限制恢复为10%"),
    "000979": dict(revoke_id="57690535", revoke_ann_date="2010-03-15",
                   effective="2010-03-17", kind="退市风险警示",
                   key_text="公司股票自2010年3月17日起撤销退市风险警示,简称变更为科苑集团;2010年3月16日停牌一天,3月17日恢复交易涨跌幅变为10%"),
    "200054": dict(revoke_id="64046923", revoke_ann_date="2014-05-20",
                   effective="2014-05-22", kind="退市风险警示及其他风险警示",
                   key_text="公司股票交易自2014年5月22日开市时起撤销退市风险警示及其他风险警示,简称由*ST建摩B变更为建摩B,涨跌幅由5%变为10%"),
}

def search(code, key):
    plate = "sse" if code[0] in "69" else "szse"
    r = requests.post("http://www.cninfo.com.cn/new/information/topSearch/query",
                      data={"keyWord": code, "maxSecNum": "10"}, headers=H, timeout=25)
    org = [x for x in r.json() if x.get("code") == code][0]["orgId"]
    anns, page = [], 1
    while True:
        data = {"pageNum": page, "pageSize": 30, "column": plate, "tabName": "fulltext",
                "plate": plate, "stock": f"{code},{org}", "searchkey": key, "secid": "",
                "category": "", "trade": "", "seDate": "1990-01-01~2026-12-31",
                "sortName": "", "sortType": "", "isHLtitle": "true"}
        j = requests.post("http://www.cninfo.com.cn/new/hisAnnouncement/query",
                          data=data, headers=H, timeout=25).json()
        batch = j.get("announcements") or []
        anns += batch
        if not batch or len(anns) >= (j.get("totalAnnouncement") or 0):
            break
        page += 1
    out = []
    for a in anns:
        out.append(dict(code=code, searchkey=key,
                        ann_date=str(datetime.datetime.fromtimestamp(a["announcementTime"] / 1000).date()),
                        announcement_id=str(a["announcementId"]),
                        title=re.sub("<[^>]+>", "", a["announcementTitle"]),
                        adjunct_url=a["adjunctUrl"]))
    return out

def main():
    rows = []
    for code in VERIFIED:
        for key in ["风险警示", "特别处理"]:
            rows += search(code, key)
    ev = pd.DataFrame(rows).drop_duplicates(["code", "announcement_id"]).sort_values(["code", "ann_date"])
    # 断言: 撤销公告存在且其后无实施类公告 (实行/实施/将被实施, 排除申请/撤销/提示)
    for code, v in VERIFIED.items():
        sub = ev[ev.code == code]
        assert v["revoke_id"] in set(sub.announcement_id), code
        later = sub[sub.ann_date > v["revoke_ann_date"]]
        impl = later[later.title.str.contains("实行|实施", na=False)
                     & ~later.title.str.contains("申请|撤销", na=False)]
        assert impl.empty, (code, impl)
        print(code, "announcements", len(sub), "later_impl", len(impl))
    ev["pdf_verified_effective"] = ev.apply(
        lambda r: VERIFIED[r.code]["effective"] if r.announcement_id == VERIFIED[r.code]["revoke_id"] else None, axis=1)
    ev["pdf_key_text"] = ev.apply(
        lambda r: VERIFIED[r.code]["key_text"] if r.announcement_id == VERIFIED[r.code]["revoke_id"] else None, axis=1)
    ev.to_csv(BASE + "/trading_status/st_unknown3_evidence.csv", index=False)

    basis = "derived_cninfo_revocation_pdf_no_later_implementation_window_non_st"
    daily = pd.read_parquet(BASE + "/trading_status/delisting_period_daily_status.parquet")
    m = daily.code.isin(VERIFIED)
    assert m.sum() == 4812 and daily.loc[m, "is_st_any"].isna().all()
    daily.loc[m, ["is_st_any", "is_st_star", "is_st_other"]] = 0.0
    daily.loc[m, "st_basis"] = basis
    daily.to_parquet(BASE + "/trading_status/delisting_period_daily_status.parquet", index=False)
    print("daily any known", daily.is_st_any.notna().sum(), "/", len(daily))

    for path in [BASE + "/trading_status/delisting_period_status.csv"]:
        s = pd.read_csv(path, dtype=str)
        sm_ = s.code.isin(VERIFIED)
        s.loc[sm_, "st_determination"] = "non_st_window_" + basis
        s.to_csv(path, index=False)
        s.to_parquet(path.replace(".csv", ".parquet"), index=False)

    a = pd.read_csv(BASE + "/audit/delisted_st_status.csv", dtype=str)
    for code, v in VERIFIED.items():
        i = a.index[a.code == code][0]
        a.loc[i, "source"] = f"cninfo_revocation_pdf_{v['revoke_id']}+full_history_search_no_later_implementation"
        a.loc[i, "notes"] = (f"撤销{v['kind']}生效{v['effective']}(公告{v['revoke_id']} PDF原文已核);"
                             f"巨潮1990-2026全历史检索其后无实施公告;2016+窗口内非ST(derived)")
    a.to_csv(BASE + "/audit/delisted_st_status.csv", index=False)

if __name__ == "__main__":
    main()
