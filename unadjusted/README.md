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

## 探针记录 (2026-12-31, ST/昨收/涨跌停/停复牌补数)
- 真实昨收: 东财push2his kline f60涨跌额通, 昨收=close-f60 反推(derived_from_change_amount), 待除权日样本验证
- 每日ST: 深交所简称变更(akshare stock_info_sz_change_name 简称变更, 7525条带变更日期)通, 可推导深市ST区间; 上交所无同类免费历史接口, 东财F10 FORMERNAME只有名称序列无日期不够, 沪市ST暂缺
- 停复牌: 东财 stock_tfp_em(date=20160101) 返回3732条停牌事件(停牌时间/截止/期限/原因/市场), 覆盖2015-2026; 盘中停牌不等于全天停牌需分开标
- 涨跌停: 真实昨收+ST+板块规则齐备才派生, 沪市主板ST未知留空

## 补数2结果 (2026-12-31)
- pre_close_official (新增列, 不覆盖派生pre_close): 非除权日=前一交易日close; 除权除息日按东财分红送转事件(38516个, 2016-2026全部报告期)公式 (pre_close-每股现金分红)/(1+送转比例) 计算, 标注derived_from_corporate_actions_em_fhps, is_ex_div_event=1标记。覆盖10,778,792/10,784,016行(99.95%), 缺失为上市首日等无前收行。注意: 东财kline涨跌额f60实测=close-前日close, 不是官方除权昨收, 未采用; 配股等其他公司行为未含, 涉及日期参考价可能偏差。茅台2025-06-26除权: pre_close 1435.86 -> pre_close_official 1408.187。
- is_st: 深市由深交所简称变更历史(7525条带日期)推导ST区间(derived_from_szse_name_change), 无变更记录深市股按当前简称判定; 沪市无带日期的免费简称变更源, is_st留空。已知6,137,635行(56.91%, 即深市行), 其中is_st=1共155,432行。沪市ST仍缺。
- upper_limit/lower_limit: derived_rule, pre_close_official x (1±幅度)四舍五入2位。幅度: 科创板20%, 创业板2020-08-24起20%/此前ST5%非ST10%, 主板ST5%非ST10%; 新股特殊期(科创/创业板改革后前5日、主板首日)留空; 沪市主板因ST未知留空。覆盖6,899,242行(63.98%)。
- 停复牌confirmed: suspension_confirmed/按年文件, 东财停复牌事件3732条展开为每日31,797行(全天停牌30,786行, 盘中停牌单独is_full_day=0)。事件覆盖可能不完整(尤其早期), 未覆盖的缺行仍只标疑似停牌/未知(trading_status/)。
- supplemental/preclose_st_limits_YYYY.parquet 为上述字段按年补充文件; st_intervals_sz.parquet、ex_div_events.parquet、suspension_events_em_raw.csv、sz_name_change_raw.csv 为原始/中间证据。
- 仍缺: 沪市每日ST、沪市主板涨跌停价、配股等公司行为修正、上市退市名单与退市股行情、历史中信行业。

## 补数3结果 (2026-12-31: 沪市ST/退市行情/财报/股本市值)
探针结论: 交易所公布的逐日除权参考昨收无免费源(东财f60涨跌额=close-前日close已实测非官方昨收;腾讯/新浪历史接口无昨收字段),现有pre_close_official公式派生版即上限。~~配股影响可忽略:股本变更事件2016-2026无一例配股上市~~ **更正(2026-12-31审计):此结论错误**,股本变更用词为"配售A股上市";2016-2026实际配股82例,已修正见下"P0整合"与audit/rights_issue_validation.md。增发/债转股等不触发除权参考价调整。
- 沪市ST is_st: 东财F10 FORMERNAME只有名称序列无日期;改走巨潮资讯公告:沪市曾用名含ST/PT的416只逐只查"风险警示"公告3204条,剔除申请/可能/提示/预审计后821条实施/撤销事件(284只),生效日=公告后第2个交易日(停牌1天后复牌生效,derived_from_cninfo_announcement;全筑603030验证:2023-05-05起*ST、2024-07-11撤销,与公告一致)。曾ST但窗口内无公告的132只(多为2015年前ST)沪市行is_st留空。沪市行is_st已知4,358,164/4,646,381(93.8%)。st_intervals_sh.parquet/st_events_sh_cninfo.parquet为区间与原始事件。
- 涨跌停价: 沪市主板按is_st补派生(derived_rule),总覆盖10,488,217/10,784,016(97.26%);仍空为新股特殊期+沪市ST未知行。
- 退市名单与行情: 上交所退市名单163只(akshare stock_info_sh_delist,delist_date实为暂停上市日期,已标注source)补入stock_master(共5601行);2016年后退市/暂停上市276只(沪115+深161)腾讯不复权日线全部拿到,delisted_daily_unadjusted.parquet共420,618行(无amount/turnover/is_st)。幸存者偏差大幅收窄但未消除:2016年前退市股、退市整理期后转三板行情不在内。
- 财报 financial_income/balance/cashflow_core.parquet: 东财数据中心三表核心字段,2016Q1-2026Q3,利润表226,734行/资产负债表215,021行/现金流221,195行(含退市股),带REPORT_DATE/NOTICE_DATE(首次公告日)/UPDATE_DATE。**point-in-time缺口**: 数值为东财最新修订值(value_basis=latest_revised_em_not_original),不是首次公告原始值;UPDATE_DATE为东财最后更新日,不等于更正公告日期;原始值与更正链免费源拿不到(需逐份解析巨潮公告PDF),使用时禁止把修订值当当时可见值回测,NOTICE_DATE只能作可见时点下限参考。
- 每日总股本/总市值: 东财股本变更事件152,244条(share_change_events.parquet,END_DATE为变更生效日),每日total_shares=最近一次变更后总股本(derived_from_share_change_events,生效日之间沿用),total_mkt_cap=close×total_shares(derived)。覆盖10,641,135/10,784,016(98.67%),缺失为首个股本事件晚于上市初期行。supplemental/shares_st_limits_YYYY.parquet为按年补充。
- 仍缺: 官方逐日昨收(无免费源)、132只沪市曾ST股ST区间、财报原始值与更正链、退市股amount/turnover、历史中信行业。

## P0整合 (2026-12-31: 五条审计线回填 + 全表重算派生列)
证据全部随仓交付于 `audit/`(配股/实达600734与ST转换/权益核查与退市补字段/涨跌停冲突归因/财报PIT验证);整合脚本 `integrate_p0.py`+`integrate_p0_writeback.py`,统计 `integrate_p0_stats.json`,报告 `audit/INTEGRATION_P0_20261231.md`。旧版本保留在git历史,未force。
- **冲突归零**: high>upper+0.005或low<lower-0.005的冲突行 13,014 -> **0**(全表复算验证)。
- **pre_close_official全表重算**(派生,交易所四舍五入到分): 非除权=前收;分红送转按fhps公式顺序结转(停牌期间除权结转至复牌首日397例,共应用36,371例);配股82例按名义比例公式 (登记收盘+配股价×比例)/(1+比例) 修正(实际认购比例备选口径在audit/rights_issue_events.parquet);600734重整转增特殊事件reference_price_override=1.23(不得按普通送转算,已入ex_div_events event_type=restructuring_*);特别分红/定向转增5例公告参考价入ex_div_events。is_ex_div_event=1含分红送转/配股/重整/特别事件及停牌结转行,共36,457行。覆盖10,778,669/10,784,016(99.95%)。待补参数124行置空(熔断基准58/复牌重置43/除权参数待核19/双重原因4),不编造。
- **is_st拆三列**: is_st_star(*ST退市风险)/is_st_other(ST其他风险)/is_st_any=max(两者),旧is_st=is_st_any兼容保留。深市由简称前缀(*ST期间other叠加不可见留空);沪市any由巨潮公告重建区间v3+人工补3只(st_intervals_sh.parquet已更新,basis标注;整合时修正v3标题分类两处:"撤销实施"判off、"将被…提示性"排除),类型由公告标题delta状态机+any反推。沪市*ST->ST 34次误标已修正(v3区间连续),600734 2022-06-16..2024-06-06共480行any/other=1。覆盖: any已知10,495,799(97.33%,=1共241,360行),star已知10,480,853(=1共131,495),other已知10,379,585(=1共120,524);未知留空不填0(沪市110只存续曾ST无公告any未知288,217行)。
- **upper/lower_limit全表重算**(派生,参考价到分后×(1±幅度)四舍五入到分,非银行家舍入): 科创板20%;创业板2020-08-24起20%(302132已修正为创业板)/此前ST5%非ST10%;主板ST 5%->**2026-07-06起10%**(与非ST同幅,故该日后主板ST未知行限价也可派生);新股前5日无限制置空(科创板/2020-08-24后创业板/2023-04-10后主板,共6,784行,科创板list_date缺失以首根K线推);配股9例名义参考价涨停被实际high突破(官方口径疑实际认购比例)限价置空待补,参考价保留名义值。覆盖10,498,536(97.35%,旧10,488,217)。
- **stock_master**: 6个重复symbol按audit/stock_master_dup_fix.csv改B股行字段保留B股证券(900952/900955/900907/900931/900930/900919)、A行board改SSE_MAIN;302132 board改ChiNext;新增delist_date_basis列,163行上交所退市行delist_date实为暂停上市日已标注suspend_listing_date_not_delist_date(含上述12行);exchange统一大写。仍有144行退市沪市board='主板/科创板'未细分。
- **退市表**: delisted_daily_unadjusted回填amount/turnover(271只420,618行全对齐无缺失);delisted_st_status.csv随仓(audit/,ST可判定240/271、停牌确认41/271,未判定留空)。退市日线仍无is_st/涨跌停派生列。两笔权益公告核查与ex_div_events无差异(audit/equity_announcements_check.md)。
- **财报PIT**: 仅随仓交付两家验证报告(audit/financial_pit_*),未批量;financial_*_core仍为东财最新修订值,禁止配首次公告日做PIT回测(实证差异见报告)。
- **仍未解决**: 官方逐日昨收无免费源(pre_close_official为公式派生);沪市110只曾ST股ST区间未知+20个首见撤销区间起点未知+撤销退市未提其他136次类型去向待核;待补参数124行+配股9行限价;配股参考价名义/实际口径差(≤约0.3元/股);财报原始值与更正链批量未做;科创板618只list_date缺失;600555 B股上市日1999-01-18待交易所页复核;退市股ST/停牌未判定部分;历史中信行业缺失;幸存者偏差残留(2016年前退市/转三板不在内)。

## 固定补数清单8项验收对照 (2026-12-31, 本表为完整验收范围, 不再加项)

分母: data_by_year 10,784,016行 (5224只存续, 2016-2026); 退市276只另表420,618行。已补好的日线/成交额/换手率/股本市值未重拉。

| # | 项目 | 覆盖率/规模 | 来源/口径 | 仍缺(留空不估填) |
|---|---|---|---|---|
| P0-1 | 实际昨收/除权参考价 | pre_close_official 99.95% | 非除权=前收; 除权日分红送转/配股82例/重整公式派生标注 | 交易所逐日官方参考价无免费源, 派生版为上限 |
| P0-1 | 涨停/跌停价 | 97.35%, 与OHLC冲突0 | 规则派生(昨收+ST+板块+规则日期) | ST未知/待补参数行置空 |
| P0-1 | 无涨跌幅限制标志 | p0gaps/no_price_limit_YYYY 6,948行 | 科创/创业/主板注册制前5日+退市整理首日(2021+)+恢复/重新上市首日; 注:2014起新股首日44%/-36%有限制, 非无限制 | 交易所个案认定无批量清单 |
| P0-2 | 每日ST/*ST | is_st_any已知97.33%(=1共241,360), star/other三列 | 深交所简称变更+巨潮沪市公告推导, 生效日标注 | 沪市110只曾ST any未知288,217行 |
| P0-2 | 停复牌 | suspension_confirmed每日31,797行; 缺行只标疑似 | 东财停复牌事件3,732条展开 | 早期事件可能不完整 |
| P0-2 | 退市整理状态 | p0gaps/delisting_period.csv 276只全分类, 每日3,133行 | 巨潮进入公告PDF+K线根数验证; 无整理期116只分类留空 | — |
| P0-3 | 公司行为统一表 | p0gaps/corporate_actions.parquet 38,606行; record/ex 100%, 现金到账97.20%, 新股可交易送转中61.85% | 东财分红送转+巨潮派息/到账日+配股82例四源+重整override; 税务为财税[2015]101号rule_text非逐笔 | 沪市早期到账日源为空; 分红announcement_id未逐条匹配(announcement_date 100%) |
| P0-4 | 历史股票名单 | stock_master 5,601行, list_date已补齐(科创618双源一致), delist 377 | 新浪/交易所/akshare+上交所/东财IPO | 2016前退市/转三板不在内, 幸存者偏差残留 |
| P0-4 | 历史代码变更 | p0gaps/code_changes.csv 8行带生效日 | 巨潮实施公告PDF核对 | 无批量免费源, 仅核实个案 |
| P0-4 | 退市股每日状态 | 行情/amount/turnover全量; ST可判定240/271, 停牌确认41/271 | 腾讯+东财+公告推导 | 未判定31只留空 |
| P0-5 | 开盘集合竞价量 | 无历史数据 | p0gaps/auction_probe.md探针: 仅当日09:30 bar可得 | 无合法免费批量源; 回测继续保守开盘撮合假设, 明确不是实际成交, 不估填 |
| P1-6 | 原始财报PIT | p1/announcement_index 159,315条/3,175家(2016-2022主板); p1/financial_pit_pilot 60家试点1,804行(原始1,532/更正等272, 提取ok 1,491) | 巨潮公告索引+PDF合并报表提取, 带公告日/ID/链接, 原始与更正分行 | 批量未做(约3,450家/8.8万份PDF), 按年分批推进; 东财三表为修订值禁止配首次公告日回测 |
| P1-7 | 历史行业分类 | p1/industry_history.csv 34,815行/3,050家多标准带生效日 | 巨潮p_stock2110(申万新旧/证监会/巨潮等12标准) | 退市+B股125家无记录; 中信无免费源; 申万新旧拼接有断点须标注 |
| P1-7 | 历史流通/总股本 | 总股本/市值98.68%; p1/float_shares_by_year 2016-2022按年 | 东财股本变更事件沿用派生标注 | 流通股本2023-2026未展开(事件表在仓可推) |
| P2-8 | ETF日线/费用/分红 | p2/etf_master 160只(宽基63+行业97, 费率160/160); 日线226,647行160/160; 分红98条/22只 | 交易所清单+天天基金+腾讯/东财/新浪不复权 | 已退市ETF无源(幸存者偏差); 沪市93只list_date留空; turnover仅12只有 |
| P2-8 | 沪深300全收益 | p2/index_hs300_total_return.csv 2,671行2016-2026 | 中证官网H00300 | 仅close, OHLC源站null留空 |

P1/P2不阻断现有价量策略回测。P0无法取得项已明确标注缺失, 严禁估填。
