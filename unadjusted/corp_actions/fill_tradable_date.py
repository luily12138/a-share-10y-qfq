#!/usr/bin/env python3
"""送转上市可售日回填 (2027-01-01 P0可行项1)。
缺1882行(沪1864深18): 1824行已有巨潮URL直接取实施公告PDF解析相关日期
新增股份上市日(表头列序定位/列序变体, 禁止ex+1估填); 58行无URL补检索标题
变体(资本公积转增股本实施公告/权益分配实施公告等)按登记/除权日校验挑候选;
解析失败7行深市公告未载起始交易日且无单独上市公告, 留空标注。
另沪市已有9行旧值为巨潮到账日口径(多=除权日), 与公告上市日不一致, 一并按
PDF原文修正并在evidence留旧值。新增列 new_share_tradable_basis 标注来源。
用法: fill_tradable_date.py [pdf_cache_dir]  (需 pdftotext, pandas, pyarrow, requests)
"""
import re, subprocess, datetime, unicodedata

def disp_x(line, idx):
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in line[:idx])
def disp_w(s):
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in s)

DATE_RE = re.compile(r'(\d{4})\s*[/年-]\s*(\d{1,2})\s*[/月-]\s*(\d{1,2})\s*日?')

def norm(m):
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

def pdf_text(path):
    r = subprocess.run(['pdftotext', '-layout', path, '-'], capture_output=True, text=True, timeout=60)
    return r.stdout

def parse_text(text, record_date=None, ex_date=None):
    """Return (tradable_date, method, detail). Header-column定位 for tables."""
    lines = text.splitlines()
    text = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff：])', '', text)
    # 1) inline: 新增...上市日：date  / 送转股份上市日: date
    for pat in [r'新增[^：:\n]{0,20}上市(?:流通)?日\s*[：:]\s*', r'(?:送股|转增|红股)[^：:\n]{0,12}上市(?:流通)?日\s*[：:]\s*',
                r'新增股份上市(?:流通)?日\s*[：:]\s*',
                r'(?:送（转）股|送转股|新增股份)[^。\n]{0,30}起始交易日\s*(?:为|是)?\s*[：:]?\s*',
                r'起始交易日\s*(?:为|是)\s*', r'转增股本上市日\s*(?:为|是)\s*',
                r'(?:A\s*股)?新增[^：:\n]{0,20}上市(?:流通)?日\s+']:
        for m in re.finditer(pat, text):
            dm = DATE_RE.search(text, m.end(), m.end() + 30)
            if dm:
                # 跳过B股行 (A股事件): 匹配前同行含 B股 且不含 A股
                line_start = text.rfind('\n', 0, m.start()) + 1
                prefix = text[line_start:m.start()]
                if 'B' in prefix and 'A' not in prefix:
                    continue
                if ex_date and norm(dm) < ex_date:
                    continue
                return norm(dm), 'inline', text[m.start():dm.end()].replace('\n', ' ')
            dm2 = re.search(r'(\d{1,2})\s*月\s*(\d{1,2})\s*日', text[m.end():m.end()+20])
            if dm2 and ex_date:
                y = int(ex_date[:4]); mo, da = int(dm2.group(1)), int(dm2.group(2))
                if mo < int(ex_date[5:7]) - 6:
                    y += 1
                return f"{y:04d}-{mo:02d}-{da:02d}", 'inline_no_year', text[m.start():m.end()+dm2.end()].replace('\n', ' ')
    # 2) table: 相关日期表头列序定位 (表头换行碎片使x锚点不可靠, 用列序+登记/除权校验)
    # 列序恒为 股权登记日 < 除权日 < 新增股份上市日, 现金发放日可在上市日前或后,
    # 由表头碎片 现金 vs 新增 的x位置判定先后。
    for i, line in enumerate(lines):
        if ('登记日' not in line and '股权' not in line) or '除权' not in ''.join(lines[max(0,i-3):i+5]):
            continue
        block = lines[max(0, i-3):i+5]
        joined = ''.join(block)
        if '上市' not in joined and '市日' not in joined:
            continue
        def frag_x(kw):
            for bl in block:
                if kw in bl:
                    return disp_x(bl, bl.find(kw))
            return None
        cash_x, trad_x = frag_x('现金'), frag_x('新增')
        if trad_x is None:
            trad_x = frag_x('上市日')
        has_cash = cash_x is not None
        if has_cash and trad_x is not None and cash_x < trad_x:
            cols = ['record', 'ex', 'cash', 'tradable']
        elif has_cash:
            cols = ['record', 'ex', 'tradable', 'cash']
        else:
            cols = ['record', 'ex', 'tradable']
        for dl in lines[i:i+10]:
            dates = [norm(m) for m in DATE_RE.finditer(dl)]
            if len(dates) < 3:
                continue
            for cand_cols in [cols, [c for c in cols if c != 'cash']]:
                if len(dates) != len(cand_cols):
                    continue
                assign = dict(zip(cand_cols, dates))
                if record_date and assign.get('record') != record_date:
                    continue
                if ex_date and assign.get('ex') != ex_date:
                    continue
                if 'tradable' in assign and assign['tradable'] >= (ex_date or assign['ex']):
                    return assign['tradable'], 'table_header_col', f"cols={cand_cols} assign={assign} row={dl.strip()}"
        # fallback: A/B双行日期换行时按列x位置归属 (表头碎片x+6)
        anchors = {}
        for kw, name in [('股权登记', 'record'), ('除权', 'ex'), ('新增', 'tradable'), ('现金', 'cash')]:
            x = frag_x(kw)
            if x is not None:
                anchors[name] = x + 6
        if len(anchors) >= 3 and 'tradable' in anchors:
            assign = {}
            for dl in lines[i:i+10]:
                if 'Ｂ股' in dl or 'B股' in dl:
                    break
                for m in DATE_RE.finditer(dl):
                    x = disp_x(dl, m.start()) + disp_w(m.group(0)) / 2
                    name = min(anchors, key=lambda k: abs(anchors[k] - x))
                    assign.setdefault(name, norm(m))
            if assign.get('record') == record_date and assign.get('ex') == ex_date and 'tradable' in assign:
                return assign['tradable'], 'table_x_assign', f"anchors={anchors} assign={assign}"
        # fallback2: A行日期块含record/ex/tradable/cash四值, 已知record/ex消去后
        # 剩余两值按x序与表头 新增/现金 先后对应
        if record_date and ex_date:
            pts = []
            for dl in lines[i:i+10]:
                if 'Ｂ股' in dl or 'B股' in dl:
                    break
                for m in DATE_RE.finditer(dl):
                    pts.append((disp_x(dl, m.start()), norm(m)))
            vals = [d for _, d in pts]
            if record_date in vals and ex_date in vals and len(pts) >= 3:
                rest = pts[:]
                for target in [record_date, ex_date]:
                    for j, (_, d) in enumerate(rest):
                        if d == target:
                            rest.pop(j); break
                rest.sort()
                if len(rest) == 1:
                    return rest[0][1], 'table_ab_rest', f"pts={pts}"
                if len(rest) == 2:
                    cash_first = (frag_x('现金') or 999) < (frag_x('新增') or 999)
                    pick = rest[1] if cash_first else rest[0]
                    return pick[1], 'table_ab_rest', f"pts={pts} cash_first={cash_first}"
    return None, 'fail', ''

import os, sys, time, json
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import requests

BASE = __file__.rsplit("/", 2)[0]
OUT = BASE + "/corp_actions"
CACHE = sys.argv[1] if len(sys.argv) > 1 else "/tmp/corp_action_pdfs"
os.makedirs(CACHE, exist_ok=True)
H = {"User-Agent": "Mozilla/5.0", "Referer": "http://www.cninfo.com.cn/"}
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0"
KEYS = ["资本公积转增股本实施公告", "转增股本实施公告", "送股实施公告",
        "权益分派实施公告", "利润分配实施公告", "分红派息实施公告",
        "实施公告", "权益分派", "利润分配", "转增股本"]

def download(aid, url):
    path = f"{CACHE}/{aid}.pdf"
    if os.path.exists(path) and os.path.getsize(path) > 10000:
        return path
    for att in range(4):
        try:
            r = S.get(url, timeout=40)
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                open(path, "wb").write(r.content)
                return path
        except Exception:
            pass
        time.sleep(1.5 * (att + 1))
    return None

def parse_pdf(aid, url, record, ex):
    path = download(aid, url)
    if not path:
        return None, "download_fail", ""
    try:
        return parse_text(pdf_text(path), record, ex)
    except Exception as e:
        return None, "parse_error", str(e)

def search(code, key, d0, d1):
    plate = "sse" if code[0] in "69" else "szse"
    r = requests.post("http://www.cninfo.com.cn/new/information/topSearch/query",
                      data={"keyWord": code, "maxSecNum": "10"}, headers=H, timeout=25)
    cand = [x for x in r.json() if x.get("code") == code]
    if not cand:
        return []
    data = {"pageNum": 1, "pageSize": 30, "column": plate, "tabName": "fulltext",
            "plate": plate, "stock": f"{code},{cand[0]['orgId']}", "searchkey": key,
            "secid": "", "category": "", "trade": "", "seDate": f"{d0}~{d1}",
            "sortName": "", "sortType": "", "isHLtitle": "true"}
    j = requests.post("http://www.cninfo.com.cn/new/hisAnnouncement/query",
                      data=data, headers=H, timeout=25).json()
    return j.get("announcements") or []

def candidate_search(row):
    """无URL/解析失败行: 标题变体检索, 候选PDF按登记/除权校验解析, 择优。"""
    exd = datetime.date.fromisoformat(row.ex_date)
    d0, d1 = str(exd - datetime.timedelta(days=120)), str(exd + datetime.timedelta(days=30))
    cands = {}
    for key in KEYS:
        try:
            for a in search(row.code, key, d0, d1):
                title = re.sub("<[^>]+>", "", a["announcementTitle"])
                if ("实施" in title or "转增股本公告" in title or "转增股本的公告" in title) and "可转债" not in title and "进展" not in title:
                    cands[str(a["announcementId"])] = (
                        title, a["adjunctUrl"],
                        str(datetime.datetime.fromtimestamp(a["announcementTime"] / 1000).date()))
        except Exception:
            pass
        time.sleep(0.1)
    scored = []
    for aid, (title, url, adate) in cands.items():
        d, method, detail = parse_pdf(aid, "http://static.cninfo.com.cn/" + url,
                                      row.record_date, row.ex_date)
        if not d:
            continue
        score = 0
        if "实施公告" in title or "实施的公告" in title or "实施方案" in title:
            score += 4
        if any(w in title for w in ["调整", "结果", "预案", "更正"]):
            score -= 4
        if adate <= row.ex_date:
            score += 2
        if method in ("table_header_col", "inline"):
            score += 1
        scored.append((score, aid, title, url, adate, d, method, detail))
    if not scored:
        return None
    scored.sort(reverse=True)
    _, aid, title, url, adate, d, method, detail = scored[0]
    return dict(announcement_id=aid, title=title,
                url="http://static.cninfo.com.cn/" + url, ann_date=adate,
                tradable=d, method=method, detail=detail)

def main():
    ca = pd.read_parquet(OUT + "/corporate_actions_v2.parquet")
    if "new_share_tradable_basis" not in ca.columns:
        ca["new_share_tradable_basis"] = None
    bt_mask = (ca.bonus_transfer_total_ratio.fillna(0) > 0) | (ca.transfer_ratio.fillna(0) > 0)
    missing = ca[bt_mask & ca.new_share_tradable_date.isna()]
    sh_known = ca[bt_mask & ca.new_share_tradable_date.notna() & ca.symbol.str.startswith("sh") & ca.new_share_tradable_basis.isna()]
    print("missing", len(missing), "sh_known_recheck", len(sh_known), flush=True)
    evidence = []

    def work(row):
        if isinstance(row.announcement_url, str) and row.announcement_url:
            d, method, detail = parse_pdf(str(row.announcement_id), row.announcement_url,
                                          row.record_date, row.ex_date)
            if d:
                return row.Index, dict(tradable=d, method=method, detail=detail,
                                       announcement_id=str(row.announcement_id),
                                       title=row.announcement_title, url=row.announcement_url,
                                       ann_date=row.announcement_date, via="existing_url")
        got = candidate_search(row)
        if got:
            got["via"] = "title_variant_search"
            return row.Index, got
        return row.Index, None

    todo = pd.concat([missing, sh_known])
    results = {}
    # 有URL行并发下载解析; 无URL/失败行在work内串行检索 (并发8)
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(work, r) for r in todo.itertuples()]
        for i, fu in enumerate(as_completed(futs)):
            idx, got = fu.result()
            results[idx] = got
            if i % 200 == 0:
                print(i, sum(1 for v in results.values() if v), flush=True)

    filled = corrected = 0
    for idx, got in results.items():
        row = ca.loc[idx]
        old = row.new_share_tradable_date
        if got:
            ca.loc[idx, "new_share_tradable_date"] = got["tradable"]
            ca.loc[idx, "new_share_tradable_basis"] = \
                f"cninfo_announcement_pdf_{got['method']}_{got['via']}_20270101"
            if got["via"] == "title_variant_search":
                ca.loc[idx, "announcement_id"] = got["announcement_id"]
                ca.loc[idx, "announcement_url"] = got["url"]
                ca.loc[idx, "announcement_title"] = got["title"]
                ca.loc[idx, "announcement_date"] = got["ann_date"]
                ca.loc[idx, "announcement_match_basis"] = \
                    "cninfo_title_variant_search_record_ex_validated_20270101"
            if pd.isna(old):
                filled += 1
            elif old != got["tradable"]:
                corrected += 1
            status = "filled" if pd.isna(old) else ("corrected" if old != got["tradable"] else "confirmed")
        else:
            ca.loc[idx, "new_share_tradable_basis"] = \
                "announcement_no_tradable_date_no_separate_listing_announcement_blank_20270101"
            status = "blank_announcement_omits_date"
        evidence.append(dict(idx=idx, code=row.code, symbol=row.symbol,
                             record_date=row.record_date, ex_date=row.ex_date,
                             old_tradable=old,
                             new_tradable=got["tradable"] if got else None,
                             status=status,
                             method=got["method"] if got else None,
                             via=got["via"] if got else None,
                             announcement_id=got["announcement_id"] if got else row.announcement_id,
                             announcement_title=got["title"] if got else row.announcement_title,
                             announcement_url=got["url"] if got else row.announcement_url,
                             detail=(got.get("detail") or "")[:300] if got else ""))
    ev = pd.DataFrame(evidence).sort_values("idx")
    ev.to_csv(OUT + "/tradable_date_evidence.csv", index=False)
    ca.to_parquet(OUT + "/corporate_actions_v2.parquet", index=False)
    ca.to_csv(OUT + "/corporate_actions_v2.csv", index=False)

    bt = ca[bt_mask]
    def cov(df):
        return dict(denom=len(df), non_null=int(df.new_share_tradable_date.notna().sum()),
                    pct=round(100 * df.new_share_tradable_date.notna().mean(), 2))
    stats = dict(filled=filled, corrected_sh_known=corrected,
                 blank=int(ev.status.str.startswith("blank").sum()),
                 coverage_all=cov(bt),
                 coverage_sh=cov(bt[bt.symbol.str.startswith("sh")]),
                 coverage_sz=cov(bt[bt.symbol.str.startswith("sz")]),
                 announcement_id_coverage=cov(ca.assign(
                     new_share_tradable_date=ca.announcement_id)),
                 method_counts=ev.method.value_counts(dropna=False).to_dict(),
                 blank_rows=ev[ev.status.str.startswith("blank")][
                     ["code", "symbol", "ex_date", "announcement_id"]].to_dict("records"))
    json.dump(stats, open(OUT + "/tradable_date_stats.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
