# 国债ETF / 黄金ETF / 货币ETF（2027-01-01 按部分能口径拉取）

真实数据、缺失留空、不估填。名单 55 只（国债 11 含 511580 国债+政金债混合、黄金 14、货币 30），
含退市 6 只（511290/511310/159926/511680/511760/511890），由上交所历史规模快照+天天基金+F10
逐码探空重构，**非按 2026 存续/规模倒选**。深市无历史快照源，深市退市同类完整性未证明（残留幸存者偏差风险）。

## 文件
- `asset_etf_master.csv`：55 只。列含 symbol/code/name/category/subcategory/exchange/tracking_index/
  inception_date（F10 成立日≠上市日）/list_date_official（仅深市存续 9 只为深交所官方上市日，其余留空，
  无批量官方源）/first_trade_date/last_trade_date（合并日线首末根）/status/delist_date
  （4 只为终止上市公告日，511760/511890 未核公告留空）/settlement_type/行数与缺失计数/source/notes。
- `daily_by_year/asset_etf_daily_YYYY.parquet`：2013-2026 按年，110,829 行（2016 起 104,391 行；国债 13,818 / 黄金 27,300 / 货币 69,711）。
  列 date,symbol,code,category,open,high,low,close（不复权真实价）,volume（份）,amount（元）,
  turnover（%）,is_suspended（全空，见下）,bar_status（traded/zero_volume）,volume_source,
  close_diff_sina_minus_tencent,close_diff_daily_minus_eastmoney,source。
- `no_bar_by_year/asset_etf_no_bar_YYYY.parquet`：2016-2026 交易日历内首末交易日之间无 K 线的日期，
  5,256 行。`suspension_status=unknown_not_inferred...`：**缺行≠停牌**（无成交/停牌/数据洞未分），
  无免费批量停牌源实测通过，is_suspended 不推断、留空。回测成交判定用 volume>0 / 有 bar。
- `trading_rules.csv`：三类×沪深，T+0 当日回转、最小 100 份、tick 0.001 元、涨跌幅 10%，附官方链接。
- `close_diff_sina_tencent.csv`：新浪与腾讯收盘差 >0.005 元的 24 行清单。
- `asset_etf_events.csv`：94 条（天天基金 fhsp 页，退市只可查）。现金分红 41 条
  （国债 27：511010×8/511020×5/511090×5/511130×3/511260×6；货币 511880 年结转×14；黄金 0），
  列 record/ex/pay_date、cash_per_share（元/份）；份额折算 53 条含 split_ratio，
  其中交易期内折算 5 条（159830/159934/518600/518680/518800，2024-2026，比例约 0.94-0.96，
  不复权价当日跳变须处理），其余为上市前初始折算。
  **511880 除息语义**：fhsp ex_date 当日收盘仍含息、次一交易日才跌回约 100.1（14 次全史逐条核对一致），
  回测扣减时点以价格跳变日（ex_date 次一交易日）为准，勿在 ex_date 当日扣。
- `money_income_by_year/money_income_YYYY.parquet`：2012-2026 按年 97,993 行，货币 30 只全覆盖（含退市 3 只）。
  列 date,symbol,code,income_per_10k_cny（每万份收益，元）,seven_day_yield_pct,nav_unit,settlement_type,source。
  源为东财 pingzhongdata（与 lsjz 接口抽查逐日一致）；含周末/假期计提行，假期后首行含多日累计
  （最大值 20.99 元为假期累计，非单日），与交易日对齐须按计提日处理、不可简单过滤假期行。
  日结转型价格恒≈100 不含收益，收益靠本表转份额建模；511880 为年结转型，income 留空、
  nav_unit 为单位净值、收益走分红事件。511770 有 1 行负收益（2019-10-09，-0.0302 元）为源原值保留。
  起始日为基金成立后计提日（早于上市交易日），回测须以 first_trade_date 截断可交易区间。
- `fetch_asset_etf.py`（阶段 1/1b/2）、`stage1_stats.json`、`stage2_stats.json`、`SHA256SUMS.txt`。

## 来源与合并口径（差异校验）
- 日线三源：新浪 `fund_etf_hist_sina`（OHLC+volume 份+amount，退市 511680 已删、511760 仅 17 行）、
  腾讯 fqkline 不复权（退市保留，volume 为手截断零股）、东财 push2his fqt=0（存续只 amount/turnover，
  **退市 6 只返回空**）。
- OHLC 以腾讯为主（探针证新浪早期债券收盘有误、腾讯=东财），2016-01-04 熔断日腾讯缺下午段改用新浪；
  volume/amount 以新浪为主，缺失行东财填 amount/turnover、腾讯手×100 填 volume（volume_source 标注）；
  东财独有 95 行补入（511990 2013-01-28 上市段 42 行、511950/511930/511620 零股日 53 行，source 标注）。
- 校验：合并后收盘与东财差 >0.005 元为 **0 行**；新浪-腾讯差 >0.005 共 24 行（2016-01-04 熔断 9 行、
  511260 早期 12 行、511010 3 行等，清单见 close_diff 文件）；OHLC 逻辑冲突 0；(date,code) 重复 0。
- amount 缺失 569 行，全部为退市只腾讯独有行（511680 413 + 511760 125 + 511890 31），留空不估填；
  其余退市只（511290/511310/159926）新浪 amount 完整。turnover 已填 107,029 行，退市只全空、
  存续只 6 行东财缺该日留空。
- zero_volume 119 行（腾讯零量平价填充为主，bar_status 标注，不可当成交）。
- 首根 K 线早于探针新浪口径多只（如 511620 2017-09-07、511850 2016-07-18、159937 2014-09-01
  与深交所官方上市日一致）：新浪截断早期行，腾讯/东财有真实成交量，合并口径为准。
  成立日与首交易日可差数年（货币 ETF 先场内申赎后上市交易），勿用成立日当可交易起始。

## 缺口（留空标注）
- 停牌标记：无批量源，is_suspended 全空、no_bar 只标未知，不推断。
- 官方上市日：仅深市存续 9 只；沪市 45 只+深市退市 159926 留空，first_trade_date 为近似且已分列。
- 退市成交额/换手率：569 行 amount + 退市 turnover 全空（东财退市返回空、新浪 klc 未解码）。
- 511760/511890 终止上市公告日未核，delist_date 留空（last_trade_date 分别 2018-01-25/2017-12-22）。
- 深市历史退市同类 ETF 完整性未证明。
