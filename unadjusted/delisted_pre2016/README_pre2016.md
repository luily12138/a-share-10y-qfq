# 2016前退市101只日线（2027-01-01 P0可行项4）

单独保存，不并入 2016–2026 主表。名单=stock_master 中 delist_date<2016-01-01 的
101 只（沪 48+深 53）。

## 文件
- `daily_by_year/delisted_pre2016_YYYY.parquet`（1991–2015 按年）：共 **248,009 行**，
  101/101 只全部拿到、失败 0。字段与 delisted_daily_unadjusted 一致：
  date,symbol,code,open,close,high,low,volume_raw(手),volume_shares(=raw×100),
  amount,turnover。
- `fetch_status.csv`：逐只 list/delist 日、行数、首末 K 线日。
- `fetch_stats.json` / `fetch_delisted_pre2016.py`。

## 来源与口径
- 腾讯财经不复权 K 线（web.ifzq.gtimg.cn，adjustflag 为空），2027-01-01 拉取，
  单请求上限 800 根、按 2 年分段 list_date~2015-12-31 去重。
- **amount/turnover 留空**：东财 push2his 出口 2027-01-01 实测 ProxyError
  连接重置（600001/000003 两样本均失败），未估填；出口恢复后可补拉。
- ST/停牌状态本批未做（逐只公告成本高），无 is_st 列，不用当前状态回填。
- 校验：重复 (symbol,date)=0；OHLC 空值 0；源数据 OHLC 自洽异常 8 行原样保留
  （如 sz200015@1993-07-30 close>high，腾讯源值，未修正）；末根 K 线均不晚于
  master delist_date（沪市该字段为暂停上市日口径）。
- PT 股时期为周五交易形态，K 线稀疏属真实形态（如 sz000003）。
