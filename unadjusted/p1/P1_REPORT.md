# A股补数 P1 报告（2026-12-31）

原则：真实数据、缺失留空、不用东财修订值冒充原始值。所有新文件只写在 `p1/` 下，未改动其他文件；整合由主任务做。
Universe：`stock_master.csv` 中 board ∈ {SSE_MAIN, SZSE_MAIN} 且与 2016-2022 有交集（list_date ≤ 2022-12-31 且未在 2016-01-01 前退市），共 **3175 家**（SH 1618 / SZ 1557，含退市 125 家、含 B 股 13 家——stock_master 将其 board 标为 SZSE_MAIN）。

## 1. 公告索引 `announcement_index.parquet`

- 来源：巨潮 `POST cninfo.com.cn/new/hisAnnouncement/query`，6 并发、断点续拉（`work/index_raw.jsonl` 检查点）、失败 0 家。
  - 定期报告：category=年报/中报/一季报/三季报，公告日 2016-01-01~2023-06-30（覆盖 2022 年报披露期），只保留报告期 2016-2022（标题无年份无法解析报告期的 257 份保留、report_period 留空）。
  - 更正：关键词「更正 / 会计差错 / 追溯调整」三路扫全量公告，公告日窗口延至 **2024-12-31**（2016-2022 报告期的更正可晚至 2023/2024 年，见 financial_pit_validation.md 中 002197 教训；整合时可按 announcement_date 过滤回 2023-06-30）。
- 覆盖：**159,315 份 / 3175 家全覆盖**（每家至少 1 份定期报告）。
  - doc_type：定期报告 138,799 / 修订（标题含更新后/修订版的定期报告）4,566 / 更正 15,950。
  - 定期报告中摘要 40,246、英文版 848、已取消 3,059；非摘要非英文全文类 102,446 份，覆盖 77,821 个 code×报告期（按上市/退市时点粗算应有约 77,884 个，缺口约 0.1%，含标题解析失败与源头缺公告）。
  - 更正中 `financial_relevant=true`（标题含财务报表/会计差错/追溯调整/年报等且非专项审核类）6,011 份 / 1,887 家；其余为股东大会通知、激励计划等非财务更正，保留在索引中靠标志位过滤（标志为标题启发式，有少量误判，见试点核查）。
- 列：`code, report_period, announcement_date, announcement_id, title, url, doc_type` + `symbol, name, exchange, board, report_periods_all, doc_subtype, is_summary, is_english, is_cancelled, is_updated, financial_relevant, adjunct_size_kb, source_query`。
  - `report_period` 为标题解析的第一个报告期；多期更正（如「更正后 2017-2021 年度财务报表」）全量在 `report_periods_all`（分号分隔）；标题无期间信息（如「前期会计差错更正公告」）留空，不猜。
  - 全文类 PDF 总量约 168GB（adjunct_size 合计），批量提取须流式下载-提取-丢弃。
- 仍缺：更正关键词三路之外的表述（如仅「补充公告」含财务更正）未扫；报告期标题解析失败 257 份需人工/公告日推断（未做推断填充）。

## 2. 60 家分层试点 `financial_pit_pilot.parquet` + `pilot_companies.csv`

- 选样：沪/深各 30；市值五分位（2022 年 total_mkt_cap 中位数，缺失用最近年份）Q1-Q5 各 11-12 家（退市 3 家无市值）；上市年限 ≤2000 / 2001-2010 / 2011-2016 / 2017-2022 = 18/18/14/10；申万一级行业（2022 年末 as-of，仅作分层）覆盖 31 个行业；强制含 002168/002197（验证锚点）、工商银行+建设银行、中国人寿、中信证券、退市 3 家。清单与分层变量在 `pilot_companies.csv`。
- 文档：每家 2016-2022 定期报告全文（非摘要/非英文，含已取消版与更新后版分行；正文/全文重复只取全文，H股公告不取）+ financial_relevant 更正公告（至 2024 年），共 1,784 份 PDF 流式下载、pdftotext 提取、原文不落盘。
- 字段：与 `financial_*_core` 对齐的 33 个合并报表核心字段（利润表 13 / 资产负债表 13 / 现金流量表 7，字段名为东财英文名），一行 = code × 报告期 × 版本（公告日期/ID/链接/version_type/is_first_version）。更正后多期报表一份拆多行；更正公告影响表（无完整三表）保留行、字段留空、extract_status 标注，未用影响表数值冒充完整报表。
- 结果：1,784 份目标文档成功提取 1,781 份（3 份大文件下载超时/解析异常未入表：600030 2022 中报、601939 2022 年报及一份无报告期标题的半年报），产出 **1,788 行**（原始 1,519 / 原始已取消 48 / 更新后 74 / 更正公告 129 / 更正后报表 18，多期更正后报表拆行、H股重复版本已剔除）。
- 填充率：首次版本 1,540 行平均填 28.95/33 字段；核心五字段填充率 营业收入 92.3%、归母净利润 82.7%、总资产 95.4%、总负债 95.4%、经营现金流净额 87.7%。更正公告行平均 4.37/33（多为影响表、无完整三表，属预期）。
- 与东财最新修订值对照（同 code+报告期逐字段，`work/pilot_em_compare_long.csv`）：可比字段 46,637 个，东财缺失 1,115 个；逐分一致（|差|<0.01 元）89.3%，相对差 >1% 的 4,301 个（9.2%）、>10% 的 3,047 个（6.5%）。首次版本口径相近（一致 89.2%、>1% 9.2%）。差异含三类：真实修订（原始值≠东财现值，PIT 目标本身）、口径差（如 2018 年前管理费用含研发、金融业科目映射）、解析误差（个别极端值，如 INVENTORY 一例相对差 21902 倍，整合前应做量级异常过滤）。管理费用/营业利润一致率最低（约 75.6%），与研发费用口径年代差吻合。
- 已知失败模式：①个别公司 PDF 中文字体无 ToUnicode（pdftotext 只出数字，如 000534 13 期、002767 9 期），整份提取为 0、字段留空，需 OCR 兜底（本机无 OCR）；②银行/保险季报（601398 12 期、601628 14 期首次版本零填充）三表标题/版式未覆盖或季报无完整三表；③银行/保险/证券报表格式无存货/营业成本等行，缺失为格式本身无此行；④单位以表头「单位：」为准换算（元/千元/万元/百万元），单位读不到的在 units 列标注 null、数值按原文保留。

## 3. 历史行业分类 `industry_history.csv` + `industry_probe.md`

- 交付：巨潮 `webapi.cninfo.com.cn/api/stock/p_stock2110` 行业归属变动（带变更日期），**34,815 行 / 3050 家**，12 种分类标准分行（申万新/旧、证监会 2001/2012、巨潮新/旧、中证新/旧、新财富、上市公司协会、恒生、GICS），列 `code, industry, industry_l1..l4, industry_code, effective_date, source, standard, ...`。
- 缺口：退市 112 家 + B 股 13 家巨潮返回空（已下线）；申万口径全程 as-of 需旧标准（至 2021-07）+新标准（2021-07-30 起）拼接且体系有断点；证监会 2012 标准单标准可覆盖全程。
- 探针未交付：申万官网历史文件（StockClassifyUse_stock.xls）本机代理连不上；东财/新浪只有当前归属（不冒充历史）；中信无免费带日期源。详情见 `industry_probe.md`。

## 4. 历史流通股本 `float_shares_by_year/float_shares_{2016..2022}.parquet`

- 方法：`share_change_events.LISTED_A_SHARES`（>0 有效事件 121,143 条/5583 家，同日重复去重）按日 as-of 展开到 `data_by_year/daily_unadjusted_YYYY` 全部行（与 total_shares 同一展开口径；已验证 2022 年 as-of TOTAL_SHARES 与 daily total_shares 100% 一致）。`float_mkt_cap = close × float_shares`（与 total_mkt_cap 公式一致）。
- 列：`date, symbol, code, float_shares, float_mkt_cap, share_event_date, change_reason, float_shares_basis`（basis 标注 derived_asof）。
- 覆盖率（float_shares 非空 / 当年 daily 行）：2016 96.53% / 2017 97.35% / 2018 97.79% / 2019 98.09% / 2020 98.35% / 2021 98.61% / 2022 98.83%；主板子集 95.77%→98.38%。缺口为 share_change_events 中无 ≤当日事件的公司（多为老股，事件表始于 2010 年且部分公司首条事件很晚），留空未用未来事件回填。float_shares ≤ total_shares 恒成立（0 行违反）。
- 注意：事件日期 end_date 为股本变动/报告期末日，非公告日；定期报告类事件的数值在报告期末后才公告，PIT 严格口径需另加公告滞后（与现有 total_shares 同此口径）。

## 文件清单

- `p1/announcement_index.parquet`（159,315 行）
- `p1/financial_pit_pilot.parquet` + `p1/pilot_companies.csv`（60 家）
- `p1/industry_history.csv`（34,815 行）+ `p1/industry_probe.md`
- `p1/float_shares_by_year/float_shares_2016..2022.parquet`（合计约 5.90M 行）
- `p1/work/`：抓取/构建脚本与检查点原始 jsonl（index_raw 116MB、industry_raw、pilot_raw、pilot_docs.csv、pilot_em_compare_long.csv、float_stats.json），可断点续跑/复现。
