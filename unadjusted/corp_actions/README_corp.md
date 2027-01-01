# 企业行为 P0-1 v2（2026-12-31，沪深 2016–2026，省时口径）

原则：真实数据、无法确认留空、不估填。按 luily 省时原则：不逐条人工查 3.6 万条公告；
批量接口能自动拿的字段批量补，其余保留现有字段并标注未核实；只对回测实际持仓
命中的未核实事件做逐条核查（见 §5 持仓命中缺口）。

## 交付文件（仅本目录，未改其他文件、未提交 git）

- `corporate_actions_v2.parquet` / `.csv`：事件级 36,480 行（沪深；原 corporate_actions
  含北交所 920 代码 2,126 行已按范围剔除，整合时注意）。
- `holdings_hit_verified.csv`：已查证持仓命中事件 2 行（见 §5）。
- `corporate_actions_v2_stats.json`：逐字段覆盖率。
- 脚本与原始抓取：`probe*.py`、`fetch_ann_*.py`、`build_v2.py`、
  `ann_list_raw.jsonl`（按年抓，分页截断，勿单独用）、`ann_list_monthly.jsonl`（按月抓，正式源）。

## 1. 探针结论

- 东财 fhps（datacenter `RPT_SHAREBONUS_DET`，2026-12-31 实测 600000 字段表）：
  有登记日/除权日/预案公告日/最新公告日/送转拆分/每股现金，**无派息日、无送转上市日
  字段**。派息日/到账日只能靠巨潮分红接口（既有 `p_sysapi1139` 逐股全量，已在
  p0gaps corporate_actions 中）或实施公告原文。
- 巨潮实施公告批量解析可行性：公告清单可批量拿（见 §2），但逐条 PDF 内容解析
  3.6 万条成本高且按省时口径不做；清单自动匹配公告 ID/链接，未核实内容。
  巨潮 hisAnnouncement 分页坑（实测）：pageSize>30 时 pageNum 失效恒返第 1 页；
  按年查结果集分页到约第 110 页后回绕第 1 页（2024 年「权益分派实施公告」
  total=5,502、按年只拿到 1,320 条唯一公告）。**必须按月拆分、pageSize=30 抓**，
  按月抓后唯一公告 45,130 条、实施类标题 41,621 条，抓取失败 0 页。

## 2. 本次批量补齐

- 公告 ID/链接/标题：巨潮按月检索「权益分派实施公告/利润分配实施公告/分红派息
  实施公告」2015–2026（实施公告在除权前一年末的需含 2015），标题过滤实施类
  （排除可转债转股价格调整/进展公告），按 code+announcement_date 唯一匹配才填，
  歧义（497 行）与无匹配（398 行）留空。覆盖 35,585/36,480 = **97.55%**
  （原仅配股 82 行 0.21%）。`announcement_match_basis` 逐行标注匹配方式；
  匹配到的公告内容**未逐条核实**，`verification_status=unverified_batch_fields_only`。
  自洽校验：自动匹配结果与已查证 2 笔的公告 ID 一致；无一公告 ID 被重复指派给
  多个事件。
- 配股字段并入：`rights_actual_ratio`（实际配股数/配股前总股本）、
  `rights_pay_start_date/end_date`、`rights_listing_date`、`rights_issue_num`、
  `rights_total_shares_before`，82/82 = 100%（源 rights_issue_events，三源交叉
  已查证，`verification_status=verified_cross_source_existing_rights_check`；
  announcement_id 为上市公告书 ID）。
- 税基口径按事件构成拆分文本（现金税前差别化 / 送股面值 / 转增资本公积不征），
  `tax_basis_status=rule_text_not_per_event`，非逐条公告原文（已查证 2 笔除外）。

## 3. 覆盖率（沪深 36,480 行）

| 字段 | 覆盖 | 说明 |
|---|---|---|
| cash_pay_date（现金>0 的 35,952 行） | 35,947 = 99.99% | 缺 5 行：002487@2025-10-28、301080/002518/688799/600519@2026-12（巨潮分红接口未回填，公告 ID 已匹配到、留空未估填） |
| new_share_tradable_date（送转>0 的 4,842 行） | 2,960 = 61.13% | 深市 2,951/2,969=99.39%；**沪市仅 9/1,873=0.48%**（巨潮股份到账日沪市基本为空，留空未按除权日估填） |
| announcement_id/url | 35,585 = 97.55% | 歧义 497 + 无匹配 398 留空 |
| bonus/transfer_funding_source（已核实） | 仅已查证 2 行（且为不适用） | 其余留空；`funding_source_unverified_hint` 仅字段定义提示（送股=未分配利润/盈余公积未拆分、转增通常资本公积），**未逐条核实、不可当已确认来源用** |
| 配股实际比例/缴款起止/上市日 | 82/82 = 100% | 已交叉查证 |
| tax_basis | 100% 有文本 | 除 2 笔外为通用规则文本，非逐条 |

## 4. 验证状态分布

- `verified_announcement_pdf_existing_check`：2 行（000521@2021-06-11、
  002271@2017-06-01，源 equity_announcements_check，公告原文已查、与 ex_div 无差异；
  本次未重复查）。
- `verified_cross_source_existing_rights_check`：82 行配股。
- `unverified_batch_fields_only`：36,396 行。字段来自 ex_div_events + 东财 fhps +
  巨潮分红 webapi + 巨潮公告清单自动匹配，未逐条读公告原文。

## 5. 持仓命中核查：清单缺口（需协调者补）

- 已在 `a-share-unadjusted/`、`a-share-10y-qfq/unadjusted/audit/`、`stock-backtest/`、
  `susu-quant-lab/` 及记忆中查找「实际持仓命中清单」与「已独立查证 5 笔」：
  **只找到已查证 2 笔**（equity_announcements_check 的 000521/002271），
  未找到持仓命中清单文件，也未找到其余 3 笔已查证记录。本地
  `stock-backtest/trades.csv`（2026-11~12）持仓区间与企业行为事件零命中，
  与已查证 2 笔（2017/2021 年）不属同一回测，命中清单应在外部回测（刀盾 V4 等）侧。
- 因此本次**未对命中事件做新增逐条核查**（无清单可查、不编造命中）。
  协调者提供命中清单（code+record_date/ex_date 即可）后，对其中
  `verification_status=unverified_batch_fields_only` 的事件逐条读实施公告 PDF
  补派息日/送转上市日/资金来源/税基并升级验证状态；已有公告 ID 覆盖 97.55%，
  逐条核查可直接按 announcement_url 取原文。

## 6. 仍缺 / 整合注意

- 沪市送转上市可售日 1,864 行缺失为最大缺口；若持仓命中含沪市送转事件，
  按 §5 逐条查公告补，不批量估填（深市到账日≈除权日不等于沪市口径已证）。
- 送转资金来源逐条未核实（hint 列不可作已确认值）；税基为通用规则文本。
- 公告 ID 歧义 497 行多为同日多份实施类公告（A/B 股、更正等），留空；
  命中其中时人工挑。
- 北交所 2,126 行已剔除（范围沪深）；如整合需要保留，源 p0gaps corporate_actions。
- 既有数据冲突原样保留：3 行送转拆分与合计不一致（见 p0gaps README）。

## 7. 送转上市可售日回填 (2027-01-01 P0可行项1)
缺1,882行(沪1,864深18): 1,824行已有巨潮URL取实施公告PDF解析相关日期新增
股份上市日(表头列序定位,现金发放日在上市日前/后两种列序+A/B双行+上市流通日/
起始交易日等变体,登记/除权日校验,禁止ex+1估填);58行无URL补检索标题变体
(资本公积转增股本实施公告/权益分配实施公告/利润分配及转增股本公告等)回收
58/58并回填announcement_id/url/title/date。共填1,875行;深市7行实施公告未载
起始交易日且无单独上市公告(002753/002416/000736/002932/000833/301097/
001301)留空标注basis。覆盖:送转>0共4,842行已知4,835=99.86%(沪1,873/1,873
=100%,深2,962/2,969=99.76%;原61.13%/沪0.48%)。沪市原有9行旧值为巨潮到账
日口径(8行=除权日),按PDF上市日修正7行、确认2行。新增列
new_share_tradable_basis逐行标注解析方法;证据tradable_date_evidence.csv
(1,891行含9行复核,重解析与回填值一致1,884/1,884非空行);脚本
fill_tradable_date.py;统计tradable_date_stats.json。announcement_id覆盖率
97.55%->97.71%。
