# P2 ETF + 沪深300全收益（2026-12-31 抓取）

真实数据、缺失留空、未估填。只新增本目录文件。

## 文件
- `etf_master.csv`：160只（宽基63+行业97，56类）。列含 symbol/code/name/exchange/category_type/category/tracking_index/list_date/inception_date/management_fee_pct_per_year/custody_fee_pct_per_year/manager/custodian/fund_type/shares_current/shares_asof/source/notes。
- `etf_daily_unadjusted.parquet`：226,647行，160/160只，2016-01-04~2026-12-31。列 date,symbol,code,open,high,low,close,volume,amount,turnover,source。volume 单位：份（腾讯/东财手×100）；amount 单位：元；turnover 单位：%（仅东财12只有值，其余留空）。
- `etf_daily_failed.csv`：空（仅表头），最终无失败只。
- `etf_dividends.csv`：98条，22只。列 code,name,record_date,ex_date,pay_date,cash_per_share,source。
- `etf_share_split_events_sina.csv`：42条/36只份额折算类事件（新浪累计分红不变，非现金分红，勿当分红用；不复权价在该日有跳变需处理）。
- `index_hs300_total_return.csv`：H00300全收益 2,671行，2016-01-04~2026-12-30，与已有价格指数 index_hs300.csv 日期完全对齐。open/high/low 源站为 null 故留空，只有 close/change/change_pct/trading_vol_raw/trading_value_raw（源字段原值，单位未在接口标注，未断言）。
- `p2_stats.json`、`fetch_p2.py`、`fill_fallbacks.py`：统计与抓取脚本。

## 筛选口径（重要，非全市场ETF）
- 全集：上交所ETF列表（2026-12-29，955只）+深交所ETF列表（789只）=1,744只当前上市ETF；已退市/清盘ETF不在源列表内，未覆盖（幸存者偏差）。
- 按天天基金简称分类：宽基（沪深300/中证500/1000/2000/800/A500/A50/全指、上证50/180/380/指数、深证100/50、深成、创业板指/50、科创50/100/200、科创创业50、国证1000/2000、MSCI中国A50）+主要行业（医药、半导体、军工、银行、证券保险、地产、消费、食品酒、新能源、光伏、锂电、汽车、计算机AI、传媒游戏、通信、电子、家电、钢铁、有色、煤炭、化工、建材、机械、电力、农业、环保、基建、交运、旅游、石油石化、材料、机器人、互联网、金融科技等）。
- 排除：跨境/港股/QDII、债券、货币、黄金商品、REIT、增强/红利/价值/成长/低波等策略因子类。
- 每类按当前基金份额取前3（份额非规模，价格不同类内排序为近似；新上市大份额ETF会入选、历史短）。如需全量或按规模/上市时长选，需另定口径重跑。

## 来源与探针记录
- 清单/份额/深市上市日：上交所 ak.fund_etf_scale_sse(date=20261229)、深交所 ak.fund_etf_scale_szse。沪市列表无上市日字段，93只沪市 list_date 留空（inception_date 为天天基金成立日，不等于上市日，勿混用）。
- 名称/跟踪指数/管理费/托管费/成立日/管理人/托管人：天天基金 ak.fund_name_em + ak.fund_overview_em，160/160成功，跟踪指数与费率无缺失。费率是当前基金资料值，历史费率变更未追溯。
- 日线：腾讯 fqkline 不复权（146只，206,514行）+新浪 ak.fund_etf_hist_sina 补 amount；腾讯WAF封IP（501）后东财 ak.fund_etf_hist_em 不复权补12只（18,289行，含amount/turnover）；东财push2间歇限流下最后2只（159857、588170）用新浪不复权日线兜底（1,844行，source列明示，到2026-12-30）。新浪与腾讯/东财收盘价抽查：510050/510300全历史仅10/3日差0.001~0.005（舍入级）。
- amount 缺失168行：2026-12-31新浪未更新146行 + 2017-07-03~07-17两只（159952、512580）新浪早期无amount 22行，均留空。
- 分红：天天基金 ak.fund_fh_em 逐年2016~2026（指数型-股票）筛清单内，98条；与新浪累计分红差分逐条核对，金额/除息日全一致。新浪多出的42行累计不变事件为份额折算，单列 split 表。其余138只在源内无现金分红记录（不等于保证从未分红，以源为准）。
- 全收益：中证指数官网 csindex-home/perf/index-perf?indexCode=H00300（带Referer），请求20151201~20261231后按已有 trading_calendar.csv 过滤（剔除2018-06-18等假期占位行），2,671行。注意起点若直接设20160101首行是假期克隆行，已避开。

## 仍缺/待验证
- 已退市ETF、沪市上市日、历史费率、146+2只turnover、168行amount、2026-12-31两只新浪兜底日线与146行amount。
- 每只日线起始日=源返回首根K线（个别为转型/新成立基金，如530060自2026-02-10），不等于上市日。
- shares_current 为抓取时点份额（沪2026-12-29/深2026-12-31），非历史序列。
