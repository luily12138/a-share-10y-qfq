#!/usr/bin/env python3
"""板块历史规则表 (2027-01-01 P0可行项3)。
- 沪退市144行 board='主板/科创板' 用上交所终止上市名单 LIST_BOARD/STOCK_TYPE 细分回填 stock_master。
- board_history: 代码段+上市/退市日+规则生效日派生 (basis=rule_derived 标注, 非逐股公告)。
  窗口内唯一板块级变更: 深市中小板与主板合并 2021-04-06 (002开头973只)。
  其余改革 (创业板2020-08-24/科创板开市2019-07-22/主板注册制2023-04-10/ST限幅2026-07-06)
  不改变板块归属, 仅记入 board_rules.csv 供涨跌停等规则引用。
真实数据留空不估填: list_date 缺失时 effective_start 留空。
"""
import json
import pandas as pd
import requests

BASE = __file__.rsplit("/", 2)[0]  # unadjusted/
OUT = BASE + "/board_history"
SME_MERGE = "2021-04-06"

def fetch_sse_delist():
    url = "https://query.sse.com.cn/commonQuery.do"
    params = {"sqlId": "COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L", "isPagination": "true",
              "STOCK_CODE": "", "CSRC_CODE": "", "REG_PROVINCE": "",
              "STOCK_TYPE": "1,2,8", "COMPANY_STATUS": "3", "type": "inParams",
              "pageHelp.cacheSize": "1", "pageHelp.beginPage": "1",
              "pageHelp.pageSize": "500", "pageHelp.pageNo": "1", "pageHelp.endPage": "1"}
    r = requests.get(url, params=params, timeout=30,
                     headers={"Referer": "https://www.sse.com.cn/", "User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    rows = r.json().get("result") or []
    assert len(rows) >= 160, len(rows)
    df = pd.DataFrame(rows)[["COMPANY_CODE", "COMPANY_ABBR", "A_STOCK_CODE", "B_STOCK_CODE",
                             "LIST_BOARD", "STOCK_TYPE", "LIST_DATE", "DELIST_DATE", "STATE_CODE"]]
    df.to_csv(OUT + "/sse_delist_list_board_raw.csv", index=False)
    return df

def board_from_sse(list_board, stock_type):
    if str(stock_type) == "2":
        return "B股"
    if str(list_board) == "2" or str(stock_type) == "8":
        return "STAR"
    return "SSE_MAIN"

def main():
    sse = fetch_sse_delist()
    sm = pd.read_csv(BASE + "/stock_master.csv", dtype=str)
    # --- 144行细分回填 ---
    m = sm.board == "主板/科创板"
    assert m.sum() == 144, m.sum()
    lut = {r.COMPANY_CODE: board_from_sse(r.LIST_BOARD, r.STOCK_TYPE) for r in sse.itertuples()}
    # A/B双码公司 COMPANY_CODE=A股码; 144行均为A股码
    missing = [c for c in sm.loc[m, "code"] if c not in lut]
    assert not missing, missing
    sm.loc[m, "board"] = sm.loc[m, "code"].map(lut)
    sm.loc[m, "source"] = sm.loc[m, "source"] + "+sse_delist_LIST_BOARD_20270101"
    print("144细分:", sm.loc[m, "board"].value_counts().to_dict())
    sm.to_csv(BASE + "/stock_master.csv", index=False)

    # --- board_history 区间 ---
    rows = []
    for r in sm.itertuples():
        code, start, end = r.code, r.list_date, r.delist_date
        end_excl = end if isinstance(end, str) and end else None
        def add(board, s, e, basis):
            rows.append(dict(symbol=r.symbol, code=code, exchange=r.exchange, board=board,
                             effective_start=s, effective_end_exclusive=e, basis=basis))
        if code.startswith("002") and r.exchange == "SZ":
            if isinstance(start, str) and start >= SME_MERGE:
                add("SZSE_MAIN", start, end_excl, "rule_derived_listed_after_sme_merge_20210406")
            elif isinstance(end, str) and end and end < SME_MERGE:
                add("SZSE_SME", start, end_excl, "rule_derived_sme_delisted_before_merge_20210406")
            else:
                add("SZSE_SME", start, SME_MERGE, "rule_derived_sme_merge_20210406")
                add("SZSE_MAIN", SME_MERGE, end_excl, "rule_derived_sme_merge_20210406")
        elif code.startswith("200") and r.exchange == "SZ":
            add("SZSE_B", start, end_excl, "rule_derived_code_segment_200_b_share")
        elif code.startswith("900") and r.exchange == "SH":
            add("B股", start, end_excl, "rule_derived_code_segment_900_b_share")
        else:
            add(r.board, start, end_excl, "rule_derived_code_segment_current_board_no_change_in_window")
    bh = pd.DataFrame(rows)
    bh.to_csv(OUT + "/board_history.csv", index=False)
    bh.to_parquet(OUT + "/board_history.parquet", index=False)

    rules = pd.DataFrame([
        ["2021-04-06", "board_change", "SZSE_SME->SZSE_MAIN", "深市中小板与主板合并正式实施,原中小板(002开头)证券类别变更为主板A股,代码简称/交易机制不变"],
        ["2020-08-24", "trading_rule_not_board_change", "ChiNext", "创业板改革注册制首批上市,涨跌幅20%(板块归属不变)"],
        ["2019-07-22", "board_open", "STAR", "科创板开市(新设板块,无存量迁移)"],
        ["2023-04-10", "trading_rule_not_board_change", "SSE_MAIN/SZSE_MAIN", "主板注册制首批上市,新股前5日无涨跌幅(板块归属不变)"],
        ["2026-07-06", "trading_rule_not_board_change", "SSE_MAIN/SZSE_MAIN", "主板ST涨跌幅5%->10%(板块归属不变)"],
    ], columns=["effective_date", "rule_type", "scope", "note"])
    rules.to_csv(OUT + "/board_rules.csv", index=False)

    stats = dict(
        stock_master_rows=len(sm),
        board_counts=sm.board.value_counts().to_dict(),
        sse_delist_rows=len(sse),
        subdivided_144=sm.loc[m, "board"].value_counts().to_dict(),
        sme_002_stocks=int(sm.code.str.startswith("002").sum()),
        board_history_rows=len(bh),
        board_history_by_board=bh.board.value_counts().to_dict(),
        sme_intervals=int((bh.board == "SZSE_SME").sum()),
        list_date_missing_start_blank=int(bh.effective_start.isna().sum()),
    )
    json.dump(stats, open(OUT + "/board_history_stats.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
