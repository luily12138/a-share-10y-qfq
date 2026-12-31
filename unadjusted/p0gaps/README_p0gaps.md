# P0 缺口补数（2026-12-31，仅新文件，未改 data_by_year/README/仓）

原则：真实数据、派生标注（basis/reason/source 列）、缺失留空、严禁估填。scratch/ 为探针与构建脚本及原始抓取（巨潮公告 JSON、PDF 文本、东财 IPO/F10 全量、巨潮分红逐股 JSONL），可复跑。

## 1. 无涨跌幅限制标志
- 文件：`no_price_limit_YYYY.parquet`（2016–2026，仅 flag=1，列 date,symbol,no_price_limit,reason,source_table）、`no_price_limit_stats.json`、`no_price_limit_rules.md`（规则来源日期与排除项）。
- 合计 6,948 行：科创板 IPO 前5日 3,114、创业板注册制 IPO 前5日 3,090、主板注册制 IPO 前5日 610、退市整理期首日（2021+）122、恢复上市首日 9、重新上市首日 3。IPO 类 data_by_year 行 6,784 与仓 README 既有派生数完全一致。
- **与任务书差异**：任务书「主板/创业板 2020-08-24 前首日无限制」不成立（2014-01-01 起首日 44%/-36% 限制，主板用到 2023-04-10、创业板用到 2020-08-24），未按任务书口径标记，详见 rules.md。退市整理期首日无限制为 2020-12-31 退市新规新增，2021 年前首日有限制（实测跌幅封顶约 -10%/-20%，2021 后深至 -96%），仅标 2021+。
- 科创板 list_date 用任务4补齐值，非首根K线近似（无 derived_first_bar 行）。
- 仍缺：「交易所认定的其他情形」个案无批量清单；4 只 B 股退市整理首日无K线行未出 flag（见 delisting_period.csv）。

## 2. 退市整理期
- 文件：`delisting_period.csv`（276 行 = stock_master delist_date>=2016 全部退市股，含 5 只无日线 B 股；列 symbol,code,period_start,period_end,source,basis）、`delisting_period_daily.parquet`（3,133 行，date,symbol,in_delisting_period，仅实际K线日；无K线的 B 股按交易日历展开）。
- 有整理期 160 只：136 只起止日直接解析巨潮进入退市整理期公告 PDF 并以K线根数（15/30）验证，18 只为 derived_first_bar_on_or_after_first_entry_announcement（公告后首根K线，根数恰为 15/30，basis 已标注），6 只 B 股同公司继承 A 股（basis 标注）。整理期长度 15 日 111 只、30 日 48 只、28 日 1 只（sz200018 源K线缺 2 根）。
- 无整理期 116 只全部有分类 basis 留空起止：交易类（面值）退市 91、吸收合并 15、主动退市 5、信威股东大会决议不进入 1、B 股同公司无整理期 4。未知 0 只。
- 来源：巨潮全市场公告检索「进入退市整理期/终止上市」2015–2026 全分页 + 公告 PDF 原文；东财/交易所退市名单只有终止/暂停上市日，无整理期起止字段（探针见 scratch）。

## 3. 公司行为统一事件表
- 文件：`corporate_actions.parquet`（38,606 行）、`corporate_actions_stats.json`（逐字段覆盖率）。
- 构成：ex_div_events 38,522 + fhps 独有 2（ex 2026-12-31）+ 配股 82。字段为任务书 16 列 + bonus_transfer_total_ratio（ex_div 送转合计，拆分见 bonus_ratio=送股/股、transfer_ratio=转增/股）+ announcement_date。
- 探针补数：巨潮 webapi 分红接口（p_sysapi1139）逐股抓 5,289 只代码全量 0 失败，得登记日/除权日/派息日/股份到账日/实施公告日；东财 datacenter RPT_SHAREBONUS_DET 无派息日/到账日字段（已探针确认字段表）。
- 覆盖率：record_date 100%、ex_date 100%、cash_per_share 99.79%（配股行为空）、cash_pay_date 97.20%（现金>0 行中 98.76%，缺口主要为 920 北交所代码巨潮无记录）、new_share_tradable_date 8.57% 全表 / 送转事件中 61.85%（巨潮股份到账日沪市早期多为空，留空未估填；配股为上市日）、bonus/transfer 拆分除配股行外全覆盖（0 为明确无送/转）、announcement_id/url 仅配股 82 行（分红实施公告巨潮检索约 5,502 条/年、全窗约 4 万条，逐条匹配成本/误配风险高，未批量填，announcement_date 已 100% 覆盖）。
- tax_basis：rule_text 通用文本（财税[2015]101号持有期差别化：<=1月全额、1月–1年50%、>1年免征、20%税率转让时扣收；送股按面值、转增不征），标注 rule_text_not_per_event，非逐笔。
- 数据冲突保留原样：3 行送转拆分与合计不一致（000409/002326 定向转增口径差、920821 fhps 送10转10 与 ex 合计 1.0 不一致），整合时需留意。

## 4. 科创板 list_date 与代码变更
- `star_list_dates.csv`：618/618 全覆盖。上交所股票列表（akshare stock_info_sh_name_code 科创板，619 行含 689009 九号公司 CDR 不在 stock_master 宇宙）与东财 datacenter RPTA_APP_IPOAPPLY LISTING_DATE 双源逐只一致。附带验证：东财 IPO 表与 stock_master 既有 list_date 匹配 4,582 只仅 1 只不一致（600018 上港集团，东财为 2006-10-26 整体上市日、master 为 2000-07-19 原上市日）。
- `code_changes.csv`（8 行带生效日期）+ `code_changes_probe.md`：巨潮「证券代码变更」全市场检索 2015–2026 得真实变更 4 例（601313→601360、000022/200022→001872/201872、000043→001914、300114→302132，PDF 核对启用日）+ 重新上市换代码 3 例。东财 F10 曾用名/深交所简称变更表均无代码变更日期（探针记录在 md）。

## 5. 开盘集合竞价成交量
- `auction_probe.md`：结论为历史无合法免费批量源。东财 trends2/腾讯分时 09:30 bar 只有当日竞价量（实测 2026-12-31 sh600000 竞价 3,223 手双源一致）；东财/腾讯/新浪历史日K与分钟K均无竞价字段或深度不足（新浪 5 分钟约 1 个月、东财 1 分钟恒当日且首根合并竞价量不可分离）；东财 datacenter 无竞价报表。未估填；历史量需付费源或自今起逐日采集当日 09:30 bar。
