# 财务 PIT 批量提取 Batch1（P2-5）

生成：2026-12-31。原则：真实数据；原始公告与更正/更新版本分开保留；不用东财最新修订值冒充当时已知值；解析不到留空并标注，不虚构。PDF 流式下载→解析→丢弃，不存全量 PDF（仅存提取行、原文行、公告 ID/链接）。

## 交付文件

- `financial_pit_batch1.parquet` / `financial_pit_batch1.csv`：1,724 行 × 39 列，一行 = 一份公告在一个报告期的核心字段提取结果。
- `batch1_companies.csv`：本批 60 家公司清单；`batch1_docs.csv`：选入的 1,724 份公告清单（源自 `p1/announcement_index.parquet`）。
- `batch1_stats.json`：成功率/填充率/东财对照统计；`em_compare_diffs_batch1.csv`：与东财修订值不一致的逐字段明细（1,328 行）。
- `fetch_batch1.py`（断点续跑，`--offset/--n-companies` 继续下一批）、`pdf_extract_core.py`（解析器）、`build_batch1.py`（版本链+对照+统计）、`batch1_raw.jsonl`（原始提取行）、`batch1_fetch.log`。
- `probe_raw.jsonl`：批量前 131 份探针（旧解析器，仅作吞吐/失败模式证据，不并入 batch1）；`batch1_raw_v1.jsonl`：定向重抽前的旧版行，已被取代，勿用。

## 覆盖范围（本批定义）

- 试点 60 家之外首批 60 家：深/沪主板代码各按代码排序后交错取序（避免先深后沪的板块偏差），试点公司剔除，取前 60（深市 30 + 沪市 30，含银行等金融业与退市/ST 公司，如 000001 平安银行、600000 浦发银行、000004 国华退）。与试点合计已覆盖 120 家。
- 报告期 2016-01-01 至 2022-12-31 的年报/中报/一季报/三季报全文（摘要、英文版、季报正文重复件剔除，同日同版本优先全文），加索引中 `doc_type=修订` 与财务相关 `doc_type=更正` 公告。共选入 1,724 份：定期报告 1,632、修订 48、更正 44；公告日期范围 2016-04-15 至 2023-06-16（2022 年报及后续更正公告在 2023 年披露）。
- 未按示例做满 500 家/2016-2017 全池：实测下载带宽约 0.57–0.69 MB/s（探针与首轮批量），500 家约 14,152 份/25.9GB（索引 adjunct 口径）需约 10 小时量级；本批 60 家先交付并给出剩余估算，脚本可断点续跑扩批。后期重抽时速率升至约 0.7–1.3 份/秒，带宽波动大，剩余工时只能给区间。

## 字段与口径

核心字段（合并报表，单位统一换算为元；`units` 列记录各表原始单位）：
`TOTAL_OPERATE_INCOME` 营业总收入、`OPERATE_INCOME` 营业收入、`NETPROFIT` 净利润、`PARENT_NETPROFIT` 归母净利润、`TOTAL_ASSETS` 总资产、`TOTAL_LIABILITIES` 总负债、`TOTAL_PARENT_EQUITY` 归母权益、`TOTAL_EQUITY` 股东权益合计、`NETCASH_OPERATE` 经营现金流净额、`CAPEX_CASH_PAID` 资本开支（购建固定资产、无形资产和其他长期资产支付的现金；银行/保险以括号列示的流出已取正值，原文行保留括号）。

每行带 `announcement_date`（实际公告日期，巨潮口径）、`announcement_id`、`url`（巨潮 PDF 直链）、`title`、`doc_type/doc_subtype`、`version_type`（原始 / 原始(已取消) / 更新后/修订版 / 更正公告）、版本链字段 `version_seq/version_count/is_first_version/first_announcement_date/superseded_by_announcement_id/superseded_by_date`（按 code+report_period 内公告日期排序）、`extract_status`、`statements_found`、`field_fill_count`、`qc_flags`、`raw_lines`（各字段原文行，可复核）、`value_basis=original_pdf_extracted_cninfo`。
PIT 使用：按 `announcement_date <= 交易日` 取当时最新 `version_seq`；`is_first_version` 为市场首次看到的版本（含已取消版）。

## 结果（实测）

- 下载：1,724/1,724 份成功（10 次失败尝试经重试全部成功，缺失 0）；实际下载 4.31GB，首轮全量约 6,700 秒（0.26 份/秒、0.64 MB/s，6 并发；含一次后台进程被终止后断点续跑）。
- 解析：`ok` 1,595 行（92.5%）；`no_consolidated_statements_found` 129 行，其中更正公告 40 行（多为影响表/说明型公告，无完整三表，字段留空保留行）、定期报告 88 行、更新后 1 行。失败行不回填。
- 字段填充率（ok 行内）：总资产 98.9%、股东权益 98.7%、净利润 98.1%、总负债 98.1%、归母权益 96.6%、经营现金流 96.2%、资本开支 95.2%、归母净利润 93.6%、营业收入 91.7%、营业总收入 88.4%。全行口径见 `batch1_stats.json`。营业总收入/营业收入缺失多为金融业报表无此行或标签变体（如 600007、000002），留空未推算。
- 版本链：1,614 个 code×报告期中 62 个有多版本；原始 1,587 行、原始(已取消) 45、更新后/修订版 48、更正公告 44。本批无「更正后完整报表」型文档被选入（更正均为公告型）。
- 资产负债恒等式校验：1,561 行三项齐全中 99.8% 满足 |资产−负债−权益|/资产 < 0.1%（3 行失败已标 `balance_identity_fail`）。
- `qc_flags`：无标记 1,498 行；`no_consolidated_statements` 129；`unit_unknown_for_some_statement` 56（含组合标记，值按印刷数未缩放，使用前须核 `units/raw_lines`）；`suspect_small_value` 少量。

## 与东财修订值差异抽查（全量对照，非抽样）

口径：首版（`is_first_version` 且 ok）提取值 vs `financial_income/balance/cashflow_core.parquet` 同 code+报告期现值（最新修订值），容差 max(1 元, 1e-6×|东财值|)。资本开支东财 core 无此字段，未对照。

| 字段 | 可比数 | 一致 | 有差异 | 差异率 | 东财缺失 |
|---|---|---|---|---|---|
| 营业总收入 | 1,353 | 1,179 | 174 | 12.9% | 0 |
| 营业收入 | 1,407 | 1,219 | 188 | 13.4% | 0 |
| 净利润 | 1,503 | 1,276 | 227 | 15.1% | 0 |
| 归母净利润 | 1,433 | 1,197 | 236 | 16.5% | 0 |
| 总资产 | 1,425 | 1,342 | 83 | 5.8% | 92 |
| 总负债 | 1,418 | 1,345 | 73 | 5.1% | 88 |
| 归母权益 | 1,422 | 1,344 | 78 | 5.5% | 60 |
| 股东权益 | 1,423 | 1,343 | 80 | 5.6% | 92 |
| 经营现金流 | 1,406 | 1,217 | 189 | 13.4% | 71 |

解读：差异含真实后续修订（更正/追溯调整）与残余解析误差两部分，不能全部归因于修订。差异明细在 `em_compare_diffs_batch1.csv`；其中相对差异 <1% 的占相当比例（小额修订/口径差），也有大额个例（如 600035 2016 中报、600029/600027 经营现金流）疑似解析取错列/单位，已保留原值并可凭 `raw_lines+url` 复核，未用东财值修正。东财 balance/cashflow 本身有缺期（总资产等 60–92 个首版值东财无对应行）。

## 解析难点与已修复项（探针+首轮发现，定向重抽 641+463+40 份）

- 沪市三季报单季+累计四列同表（7-9月/1-9月）：取累计列（第 3 个金额列），此前误取单季。
- 续表无单位行：继承同表首页单位；大沪市公司「人民币/百万元」分行表头单位识别。
- `所有者权益（或股东权益）：实收资本` 表头行误作权益合计：别名收紧。
- 资本开支/归母净利润长标签换行、值在首行右侧：片段回退匹配；编号 `1.` 误作数值已修。
- 合并及银行/本行标题、编号裸标题（`1、资产负债表`）、标题带 `单位：元` 后缀、银行归属行（`归属于：本行股东`）。

## 缺失与未做

- 更正公告影响表（调整前/后）未单独解析：44 份更正公告中 40 份无完整三表，字段留空；版本链只记录其存在与时点。后续需影响表专用解析路径。
- 88 份定期报告未找到合并三表（扫描版/标题变体/季报简式等），留空标注，未 OCR、未回填。
- 56 行某张表单位未识别，值未缩放，靠 `qc_flags` 标记。
- 残余解析误差仍存在（见东财大额差异个例）；入库前建议对 `qc_flags` 非空与东财大额差异行人工复核原文。
- 公告索引本身的完整性（巨潮分类/关键词召回）沿用 P1，未在本批重验；索引外更正公告可能漏选。

## 批量规模与剩余估算

- 全池（索引口径）：3,175 家、2016–2022 报告期选入规则下约 84,579 份、adjunct 合计约 155.2GB。试点+本批已覆盖 120 家、约 3,508 份。
- 剩余约 3,055 家、约 81,071 份；按本批实际平均 2.5MB/份估下载量约 200GB（adjunct 口径约 148GB，实际大于 adjunct 标注）。
- 工时区间：按首轮 0.64 MB/s 约 88 小时；按后期重抽约 1.2–1.7 MB/s 约 33–47 小时。单机 6 并发流式处理，建议按 `--offset` 分批（如每批 60–120 家）断点续跑，每批复用本解析器并做恒等式+东财对照质检；更正影响表解析与 OCR 兜底另行预算。
- 复跑命令：`~/workspace/stock-backtest/.venv/bin/python fetch_batch1.py --mode batch1 --n-companies 60 --offset 60 --workers 6`（offset 递增；注意 build 脚本的 docs/companies 文件名固定为 batch1，扩批时需改名隔离）。

## Batch1 v2 审计修复重提取（2026-12-31，刀盾审计 3c1a479）

- 口径：双门槛（公告日 ≤2022-12-31 且报告期 2016–2022）1661 份文档、1662 行（000010 更正拆 Q1/H1 两行）；原 PDF 巨潮流式下载不存全量；未知 NULL；不用东财修订值纠正原报；无后视 version_seq/version_count/superseded_by 字段。
- 修复：单位绑定每个原始数字格（连续表继承、后续确认回算、只乘一次、单位未知/冲突/非 CNY 置 NULL+flag）；四列按物理列/x 位置+表头含义（0/横杠/空白不移位、表头不明 NULL 不回退第一列）；更正拆实际影响期逐字段更正前后、未解析更正阻断回退、同日多版按首完整交易日收盘后可知（pit_snapshot helper）。
- 字段 22 个：补回利润总额/所得税/经营流入/流出，F1 独立字段（销售实收/应付票据/应付账款/应付票据及应付账款/预收/合同负债/其他经营收付/扣非归母）。
- 产物：financial_pit_batch1_v2.parquet/csv（宽表）、financial_pit_batch1_v2_cells.parquet（伴随长表：code/announcement_id/date/report_period/period_start/end/scope/statement_type/page_num/table_id/row_label/column_label/column_index/printed_token/original_unit/currency/scale_to_cny/value_yuan/value_status/adjustment_basis/version_event/source_file_sha256）、batch1_v2_stats.json（覆盖/填充/扫描/SHA256）。
- 结果：ok 1532、no_consolidated 86（含 600028 2018H1 扫描版无文本层）、correction_parsed 2 行（000010 Q1/H1）、correction_unparsed 42 行（保留未知、PIT 阻断回退）。锚点 600028 四项百万元精确、600029 累计 4175/16457/248935 百万及上年 CFO 调整前 17163/后 17124 分开、000557 CFO 30,738,092.89 防放大、000010 合同负债更正前后拆期，单测 15/15。
- 全批次扫描与分层盲抽见 batch1_v2_stats.json / batch1_v2_blind_summary.json。

## Batch1 v3 重抽（2027-01-01，luily 拍板重抽不留空）

- 口径：同 60 家，选集 1,776 份（定期 1,632 + 修订 48 + 更正 96），报告期 2016–2022、公告日 ≤2023-06-30（纳入 2022 年报 62 行与 2023 年更正；公告日 >2022-12-31 共 67 行）。防未来靠查询层门控：开发快照冻结 `announcement_date <= 2022-12-31`，取数用 `available_at_close`（首个 >公告日交易日，收盘后可知）/`earliest_trade_open_date`（其下一交易日开盘），**废止 v1「announcement_date <= 交易日取最新」口径**（会泄漏 1–2 个交易日）。公告时刻只有日精度（`announcement_timestamp_precision=day`），不伪造时分。
- 字段 25 个：新增 `INVENTORY` 存货（填充 1,345/1,777）、`TOTAL_SHARES` 报表股本金额元（填充 1,434；面值 1 元时数值=股数，带 flag `share_capital_amount_yuan_not_verified_share_count`，非独立核实股数）。解析器修复中文数字附注号（存货（七））与裸标题续页 scope 继承，单测 23/23。
- 更正：97 行（parsed 2、unparsed 95）；无报告期更正一并纳入，影响期不明 52 行 `report_period=NA + blocks_prior_scope=unknown_period`，不猜不丢；未解析更正 `blocks_prior_scope=all` 阻断回退旧值。原始首次披露与每次更正分行保留实际公告日/原件 url/announcement_id，绝不用最新修订值回填，无法核实留 NA。
- PIT 列：`available_at_close`、`earliest_trade_open_date`、`same_day_group_size`（同日多版 47 组，顺序不明 fail-closed）、`row_id`；无 version_seq/superseded_by 等后视字段。`pit_snapshot` NaN 合并 bug 已修，同日组含未解析更正全字段阻断。
- 结果：1,777 行，ok 1,590 / no_consolidated 90；cells 145,138，token×单位不一致 0、疑漏乘 0、期间不符 0；资产恒等式 1,410/1,421 通过。产物 `financial_pit_batch1_v3.parquet/csv`、`financial_pit_batch1_v3_cells.parquet`、`batch1_v3_stats.json`（含 SHA256）、`fetch_pit_v3.py`/`build_pit_v3.py`（通用分批：`--offset 60 --n-companies 60 --out-prefix batch2_v3` 续跑主板剩余）。
- 主板剩余：3,055 家 / 51 批，双门槛口径 77,604 份、v3 口径约 80,985 份+无报告期更正，总工时约 32–83 小时（实测 Batch1 v3 约 0.5 份/秒），分批推送不等待全部完成。

## Batch2 v3（2027-01-01，offset 60 续跑主板剩余）

- 口径与 Batch1 v3 完全一致：下 60 家（与 Batch1 零重叠，深沪交错确定序），选集 1,863 份、1,864 行，公告日 2016-03-31–2023-06-21（公告日 >2022-12-31 共 68 行，含 2022 年报 64 行），防未来靠 `available_at_close`/`earliest_trade_open_date` 门控，开发快照冻结 `announcement_date <= 2022-12-31`。抓取 1863/1863、fail=0。
- 字段 25 个含 `INVENTORY`（填充 1,593/1,864，85.5%）、`TOTAL_SHARES`（1,590，85.3%，报表股本金额元口径同 Batch1 v3）；总资产填充 89.9%、营收总收入 83.7%、扣非归母 13.9%（低填充如实保留，未回填）。
- 更正 93 行（parsed 2、unparsed 91，未解析阻断回退旧值）；无报告期行 49；同日多版 54 组 fail-closed；原始首次披露与每次更正分行保留实际公告日/原件 url/announcement_id，绝不用最新修订值回填，无法核实留 NA。extract_status：ok 1,747 / no_consolidated 24。
- 校验：cells 162,618，token×单位不一致 0、疑漏乘 0、期间不符 0、非 CNY 0；资产恒等式 1,628/1,634 通过（6 行失败未逐条定性，保留原值）；unit_unknown cells 3,635、unit_conflict 10（置 NULL+flag 口径同 v3）。
- 产物 `financial_pit_batch2_v3.parquet/csv`、`financial_pit_batch2_v3_cells.parquet`、`batch2_v3_companies.csv`、`batch2_v3_docs.csv`、`batch2_v3_stats.json`（含 SHA256）。累计覆盖 Batch1+2 共 120 家；主板剩余约 2,995 家按 `--offset 120 --n-companies 60 --out-prefix batch3_v3` 分批续跑推送。

## Batch3 v3（2027-01-01，offset 120 续跑）

- 口径同 Batch1/2 v3：下 60 家（与前两批零重叠），选集 1,837 份全部抓取成功（首跑 2 份因 /tmp 满盘失败，改 TMPDIR 后断点补抓 fail=0），1,839 行，公告日 2016-03-15–2023-05-27（公告日 >2022-12-31 共 68 行，含 2022 年报 62 行）。后续批次抓取须设 TMPDIR 到工作区磁盘，/tmp 为 512MB tmpfs 易满。
- 字段 25 个：`INVENTORY` 填充 1,513/1,839（82.3%）、`TOTAL_SHARES` 1,570（85.4%）、总资产 88.8%、营业总收入 81.1%、扣非归母 15.6%（低填充如实保留）。
- 更正 99 行（parsed 2、unparsed 97 阻断回退）；无报告期行 51；同日多版 58 组 fail-closed；ok 1,681 / no_consolidated 59。原始首次披露与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 156,707，token×单位不一致 0、疑漏乘 0、期间不符 0；资产恒等式 1,582/1,584（2 行失败保留原值）。产物 `financial_pit_batch3_v3.parquet/csv`、`financial_pit_batch3_v3_cells.parquet`、`batch3_v3_*`（stats 含 SHA256）。累计 180 家；剩余约 2,935 家按 `--offset 180 --out-prefix batch4_v3` 分批续跑。

## Batch4 v3（2027-01-01，offset 180 续跑）

- 口径同前：下 60 家（与前三批零重叠），选集 1,818 份全部抓取成功、1,818 行，公告日 2016-03-01–2023-06-27（公告日 >2022-12-31 共 75 行，含 2022 年报 66 行）。
- 字段 25 个：`INVENTORY` 填充 1,621/1,818（89.2%）、`TOTAL_SHARES` 1,643（90.4%）、总资产 92.7%、营业总收入 88.6%、扣非归母 13.8%。
- 更正 76 行（parsed 2、unparsed 74 阻断回退）；无报告期行 38；同日多版 41 组 fail-closed；ok 1,706 / no_consolidated 36。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 159,863，token×单位不一致 0、疑漏乘 0、期间不符 0；资产恒等式 1,666/1,666 全过。过程异常：抓取中途进程被 SIGTERM 截断 cells.gz，逐 gzip member 打捞 159,543 条唯一 cells、去重 raw 重复 3 份、断点补抓 cells 丢失的 5 份 ok 文档与 1 份下载中断文档（fail=0），重建后校验如上；损坏原件留本地 `.corrupt.bak` 未入仓。
- 产物 `financial_pit_batch4_v3.parquet/csv`、`financial_pit_batch4_v3_cells.parquet`、`batch4_v3_*`（stats 含 SHA256）。累计 240 家；剩余约 2,875 家按 `--offset 240 --out-prefix batch5_v3` 分批续跑。

## Batch5 v3（2027-01-01，offset 240 续跑）

- 口径同前：下 60 家（零重叠），选集 1,886 份全部抓取成功、1,888 行，公告日 2016-04-12–2023-06-22（公告日 >2022-12-31 共 81 行，含 2022 年报 70 行）。首跑中途被 SIGTERM（949/1,886），打捞重写 cells 无 ok 文档丢失后断点续跑 fail=0。
- 字段 25 个：`INVENTORY` 1,600/1,888（84.8%）、`TOTAL_SHARES` 1,633（86.5%）、总资产 91.8%、营业总收入 85.1%、扣非归母 13.4%。
- 更正 114 行（parsed 0、unparsed 114 全部阻断回退）；无报告期行 50；同日多版 65 组 fail-closed；ok 1,755 / no_consolidated 19。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 159,871，token×单位不一致 0、疑漏乘 0、期间不符 0；资产恒等式 1,688/1,703（15 行失败保留原值未逐条定性，为各批最高，使用时注意）。产物 `financial_pit_batch5_v3.parquet/csv`、`financial_pit_batch5_v3_cells.parquet`、`batch5_v3_*`（stats 含 SHA256）。累计 300 家；剩余约 2,815 家按 `--offset 300 --out-prefix batch6_v3` 分批续跑。

## Batch6 v3（2027-01-01，offset 300 续跑）

- 口径同前：下 60 家（零重叠），1,888 份全部抓取成功（fail=0，54 分钟）、1,889 行，公告日 2016-03-29–2023-05-30（公告日 >2022-12-31 共 71 行，含 2022 年报 60 行）。
- 字段 25 个：`INVENTORY` 1,612/1,889（85.3%）、`TOTAL_SHARES` 1,643（87.0%）、总资产 91.3%、营业总收入 87.9%、扣非归母 13.8%。
- 更正 117 行（parsed 0、unparsed 117 阻断回退）；无报告期行 50；同日多版 66 组 fail-closed；ok 1,759 / no_consolidated 13。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 162,612，三项扫描 0 异常；资产恒等式 1,708/1,709。产物 `financial_pit_batch6_v3.parquet/csv`、`financial_pit_batch6_v3_cells.parquet`、`batch6_v3_*`（stats 含 SHA256）。累计 360 家；剩余约 2,755 家按 `--offset 360 --out-prefix batch7_v3` 分批续跑。

## Batch7 v3（2027-01-01，offset 360 续跑）

- 口径同前：下 60 家（零重叠），1,874 份全部抓取成功（首跑 SIGTERM 中断+2 份下载超时，打捞/断点补抓后 fail=0）、1,875 行，公告日 2016-03-09–2023-06-17（公告日 >2022-12-31 共 70 行，含 2022 年报 60 行）。
- 字段 25 个：`INVENTORY` 1,616/1,875（86.2%）、`TOTAL_SHARES` 1,656（88.3%）、总资产 91.7%、营业总收入 86.6%、扣非归母 13.6%。
- 更正 99 行（parsed 2、unparsed 97 阻断回退）；无报告期行 58；同日多版 60 组 fail-closed；ok 1,749 / no_consolidated 27。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 159,170，三项扫描 0 异常；资产恒等式 1,700/1,708（8 行失败保留原值）。产物 `financial_pit_batch7_v3.parquet/csv`、`financial_pit_batch7_v3_cells.parquet`、`batch7_v3_*`（stats 含 SHA256）。累计 420 家；剩余约 2,695 家按 `--offset 420 --out-prefix batch8_v3` 分批续跑。

## Batch8 v3（2027-01-02，offset 420 续跑）

- 口径同前：下 60 家（零重叠），1,913 份全部抓取成功（首跑 11 份下载超时，补抓 fail=0）、1,914 行，公告日 2016-04-08–2023-06-29（公告日 >2022-12-31 共 85 行，含 2022 年报 65 行）。
- 字段 25 个：`INVENTORY` 1,580/1,914（82.5%）、`TOTAL_SHARES` 1,618（84.5%）、总资产 89.6%、营业总收入 84.3%、扣非归母 15.4%。
- 更正 136 行（parsed 3、unparsed 133 阻断回退）；无报告期行 79；同日多版 72 组 fail-closed；ok 1,738 / no_consolidated 40。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 162,566，三项扫描 0 异常；资产恒等式 1,691/1,693。产物 `financial_pit_batch8_v3.parquet/csv`、`financial_pit_batch8_v3_cells.parquet`、`batch8_v3_*`（stats 含 SHA256）。累计 480 家；剩余约 2,635 家按 `--offset 480 --out-prefix batch9_v3` 分批续跑。

## Batch9 v3（2027-01-02，offset 480 续跑）

- 口径同前：下 60 家（零重叠），1,894 份全部抓取成功（两次 SIGTERM 中断+31 份超时补抓 fail=0）、1,895 行，公告日 2016-01-26–2023-06-30（公告日 >2022-12-31 共 87 行，含 2022 年报 66 行）。
- 字段 25 个：`INVENTORY` 1,598/1,895（84.3%）、`TOTAL_SHARES` 1,632（86.1%）、总资产 89.8%、营业总收入 83.8%、扣非归母 12.9%。
- 更正 126 行（parsed 4、unparsed 122 阻断回退）；无报告期行 65；同日多版 68 组 fail-closed；ok 1,720 / no_consolidated 49。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 158,800，三项扫描 0 异常；资产恒等式 1,665/1,668。产物 `financial_pit_batch9_v3.parquet/csv`、`financial_pit_batch9_v3_cells.parquet`、`batch9_v3_*`（stats 含 SHA256）。累计 540 家；剩余约 2,575 家按 `--offset 540 --out-prefix batch10_v3` 分批续跑。

## Batch10 v3（2027-01-02，offset 540 续跑）

- 口径同前：下 60 家（零重叠），1,895 份全部抓取成功（多次 VM 重启/OOM 中断，断点补抓 fail=0；打捞工具 `salvage_cells.py` 全 gzip member 扫描+备份）、1,896 行，公告日 2016-04-15–2023-05-17（公告日 >2022-12-31 共 66 行，含 2022 年报 59 行）。
- 字段 25 个：`INVENTORY` 1,546/1,896（81.5%）、`TOTAL_SHARES` 1,610（84.9%）、总资产 86.8%、营业总收入 81.0%、扣非归母 15.7%。
- 更正 144 行（parsed 6、unparsed 138 阻断回退）；无报告期行 75；同日多版 80 组 fail-closed；ok 1,689 / no_consolidated 63。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 154,989，三项扫描 0 异常；资产恒等式 1,612/1,616。产物 `financial_pit_batch10_v3.parquet/csv`、`financial_pit_batch10_v3_cells.parquet`、`batch10_v3_*`（stats 含 SHA256）。累计 600 家；剩余约 2,515 家按 `--offset 600 --out-prefix batch11_v3` 分批续跑。

## Batch11 v3（2027-01-02，offset 600 续跑）

- 口径同前：下 60 家（零重叠），1,927 份全部抓取成功、1,927 行，公告日 2016-04-01–2023-06-17（公告日 >2022-12-31 共 69 行，含 2022 年报 65 行）。
- 字段 25 个：`INVENTORY` 1,686/1,927（87.5%）、`TOTAL_SHARES` 1,686（87.5%）、总资产 92.0%、营业总收入 85.0%、扣非归母 13.3%。
- 更正 124 行（parsed 3、unparsed 121 阻断回退）；无报告期行 56；同日多版 80 组 fail-closed；ok 1,764 / no_consolidated 39。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 162,835，三项扫描 0 异常；资产恒等式 1,743/1,744。产物 `financial_pit_batch11_v3.parquet/csv`、`financial_pit_batch11_v3_cells.parquet`、`batch11_v3_*`（stats 含 SHA256）。累计 660 家；剩余约 2,455 家按 `--offset 660 --out-prefix batch12_v3` 分批续跑。

## Batch12 v3（2027-01-02，offset 660 续跑）

- 口径同前：下 60 家（零重叠），1,870 份全部抓取成功、1,870 行，公告日 2016-02-04–2023-04-29（公告日 >2022-12-31 共 68 行，含 2022 年报 59 行）。
- 字段 25 个：`INVENTORY` 1,650/1,870（88.2%）、`TOTAL_SHARES` 1,673（89.5%）、总资产 92.5%、营业总收入 87.0%、扣非归母 14.6%。
- 更正 120 行（parsed 3、unparsed 117 阻断回退）；无报告期行 50；同日多版 60 组 fail-closed；ok 1,733 / no_consolidated 17。原始与更正分行保留公告日/url/id，不用修订值回填，无法核实留 NA。
- 校验：cells 161,830，三项扫描 0 异常；资产恒等式 1,701/1,704。产物 `financial_pit_batch12_v3.parquet/csv`、`financial_pit_batch12_v3_cells.parquet`、`batch12_v3_*`（stats 含 SHA256）。累计 720 家；剩余约 2,395 家按 `--offset 720 --out-prefix batch13_v3` 分批续跑。
