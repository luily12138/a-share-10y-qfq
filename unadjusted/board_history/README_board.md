# 板块变更生效日规则表（2027-01-01 P0可行项3）

派生口径标注：`basis=rule_derived_*`，由代码段+上市/退市日+规则生效日派生，非逐股公告原文。
真实数据留空不估填。

## 文件
- `board_history.csv/.parquet`：5,601 只证券、6,566 行板块区间
  （symbol,code,exchange,board,effective_start,effective_end_exclusive,basis）。
  effective_start=stock_master.list_date；effective_end_exclusive=stock_master.delist_date
  （沪市退市行该字段为暂停上市日口径，见 stock_master.delist_date_basis；存续股留空）。
- `board_rules.csv`：规则事件表。窗口内唯一板块级变更=深市中小板与主板合并
  **2021-04-06**（002 开头 973 只：合并前 SZSE_SME、合并日起 SZSE_MAIN；
  其中 8 只合并前已退市只有 SME 段）。创业板改革 2020-08-24、科创板开市 2019-07-22、
  主板注册制 2023-04-10、主板 ST 限幅 2026-07-06 不改变板块归属，仅作规则引用。
- `sse_delist_list_board_raw.csv`：上交所终止上市名单原始字段（163 行，
  query.sse.com.cn COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L，2027-01-01 拉取，
  LIST_BOARD/STOCK_TYPE：主板A 145、B股类 13、科创板 5）。
- `build_board_history.py` / `board_history_stats.json`。

## stock_master 回填
原 board='主板/科创板' 未细分 144 行按上交所 LIST_BOARD/STOCK_TYPE 细分：
SSE_MAIN 139 + STAR 5，source 追加 `+sse_delist_LIST_BOARD_20270101`。
回填后 board 分布：SSE_MAIN 1,845 / SZSE_MAIN 1,665 / ChiNext 1,455 / STAR 623 / B股 13，
未细分 0。注：深市 200 开头 B 股 23 只 stock_master.board 仍为 SZSE_MAIN（历史口径未改），
board_history 中按代码段标 SZSE_B，使用时以 board_history 为准。

## 校验
5,601 只全覆盖；002 开头 973 只全有 SZSE_SME 段；多段区间首尾相接无重叠（复算 bad=0）。
沪深之间/创业板·科创板转主板窗口内无案例（代码变更 8 行见 p0gaps/code_changes.csv）。
