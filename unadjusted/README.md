# A股不复权日线 P0 补数包 (2016-2026)

生成日期: 2026-12-30。真实数据,缺失项明确标注,不编造、不回填。

## 交付

### 1. 不复权日线 data_by_year/daily_unadjusted_YYYY.parquet (2016-2026,按年)
- 来源: 腾讯财经不复权K线接口 (web.ifzq.gtimg.cn kline, adjustflag为空=不复权), 2026-12-30 拉取
- 范围: 沪深当前存续 5224 只, 2016-01-04 至 2026-12-30, 共 10,784,016 行, 失败 0 只
- 字段: date, symbol (sh600000), code, open, high, low, close (真实成交价,未复权), volume_shares (股; 非科创板原始手数x100, 科创板688/689原始即股)
- pre_close: 派生列 = 该股前一交易日 close (derived, 非交易所公布昨收; 除权日与官方昨收不同, 使用时注意)
- adjust_factor: 派生列 = 已有前复权close / 不复权close 逐日计算 (derived_qfq_ratio); 前复权数据缺失的1743行(2026年)为空
- amount / turnover / upper_limit / lower_limit: **缺失**, 空列。腾讯接口不提供; 东方财富接口限流未稳定获取, 未用估算冒充。涨跌停价需按板块/ST/新股规则自行推导时注意历史规则变化。

### 2. 股票名单 stock_master.csv (5438行)
- 当前存续 5224 只 (新浪名单2026-12-30) + 深市退市 214 只 (akshare/深交所退市名单, 其中2016-2026退市161只)
- list_date: 4606只当前股有上市日 (akshare上交所/深交所名单); 科创板等618只缺上市日
- **缺失**: 上市退市名单 (上交所接口超时, 未拿到); 退市股历史日线行情未包含 (仅名单); 每日ST/*ST/风险警示/停牌/退市整理期历史状态 **缺失** (免费源未拿到, 未用当前状态回填); 每日无涨跌幅限制标志缺失

### 3. 历史中信一级行业
- **缺失**。免费源无历史每日行业归属; 未用当前行业回填历史。

### 4. 交易日历与沪深300
- trading_calendar.csv: 2671个交易日, 2016-01-04 至 2026-12-30 (由已有行情全部date去重)
- index_hs300.csv: 沪深300 (sh000300) 不复权日线 2671行, 腾讯接口, 字段 date,open,close,high,low,volume

## 已知偏差
- 股票池为2026-12-30存续名单+深市退市名单, 上市退市股缺失, 仍有幸存者偏差
- 名称为当前名称, 历史曾用名未包含
- BaoStock云端连不上, 本包未使用; 本地可用 download_baostock_10y.py 补 amount/turnover/涨跌停/ST历史 (BaoStock adjustflag=3含这些字段)

## 补数更新 2026-12-31 (amount/turnover/交易状态)

### amount + turnover 已补齐
- 来源: 东方财富 push2his 不复权K线 f57成交额(元) f61换手率(%), 2026-12-30/31 拉取, 5224只全部成功失败0
- 口径验证: 贵州茅台 2026-12-01 amount=5,679,880,937元 (约56.8亿), turnover=0.31%
- supplemental/amount_turnover_YYYY.parquet: date,symbol,code,amount,turnover, 共10,784,588行
- 已回填 data_by_year 每年文件 amount/turnover 列: 与不复权行情10,784,016行同日期同证券对齐率100% (supplemental多出572行东财有而腾讯行情无的日期, 未回填, 保留在supplemental供核对)
- 新增 is_st 列: 空列 (见下)

### 每日ST / 停牌 / 涨跌停价: 条件缺失, 未强算
- ST历史: **缺失**。尝试 akshare stock_info_change_name 曾用名接口, 只有名称序列无生效日期, 无法可靠推导ST区间; 未用当前名称回填。is_st 保持空。
- 停牌: trading_status/trading_status_YYYY.parquet 只标 suspected_suspension_or_unknown=1 (疑似停牌/未知, 共147,783行), 口径=上市区间内交易日历有而该股无行情。**缺行不等于停牌确认**, 也可能是数据源缺失; interval_basis标注区间依据(list_date/first_bar)。2016-2018疑似行较多(股灾后长期停牌期+数据缺口), 使用时须甄别。
- 涨跌停价 upper_limit/lower_limit: **保持空**。派生需官方除权参考昨收+历史生效ST+板块规则, 本包 pre_close 为前日close派生非官方昨收, ST历史缺失, 条件不齐不强算, 避免除权日/ST日算错价。

### 仍缺失
- 每日ST/*ST/风险警示历史、官方除权参考昨收、实际涨跌停价、上市退市名单、退市股行情、历史中信一级行业、公司行为。本地 BaoStock (adjustflag=3, tradestatus/isST字段) 可补ST/交易状态。
