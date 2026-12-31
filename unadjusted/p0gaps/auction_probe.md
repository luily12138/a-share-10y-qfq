# 开盘集合竞价成交量 — 合法免费源探针记录

探针日：2026-12-31（交易日盘中/收盘后实测，样本 sh600000 浦发银行，当日开盘价 11.78、昨收 11.75）。

## 结论

**2016–2026 历史开盘集合竞价成交量无合法免费批量源。** 免费接口只能拿到当日（或近数日）分时中的 09:30 竞价 bar；历史日线/分钟线接口不含竞价量字段，历史分钟线深度也远不足以回溯 2016 年。未用任何估算填充。需要历史竞价量只能走付费源（交易所 Level-2 历史数据、Tushare「集合竞价成交」单独权限接口等）或自 2027 年起每日盘后采集当日分时 09:30 bar 逐日积累。

## 探针明细

| 接口 | 请求 | 返回 | 竞价量 |
|---|---|---|---|
| 东财 trends2 分时 `82.push2.eastmoney.com/api/qt/stock/trends2/get?secid=1.600000&ndays=1/5&iscr=1` | fields2=f51..f58 | 241 根/日，首根 `2026-12-31 09:30,11.78,11.78,11.78,11.78,3223,3796694.00,11.780`（量=手） | **当日有**：09:30 bar 量 3,223 手即开盘竞价成交量；ndays=5 仍只返回当日，无历史 |
| 腾讯分时 `web.ifzq.gtimg.cn/appstock/app/minute/query?code=sh600000` | 加 date 参数试历史 | `0930 11.78 3223 3796694.00`，与东财一致；date 参数被忽略，恒返回当日 | **当日有**，无历史 |
| 东财 1 分钟K `push2delay.eastmoney.com/api/qt/stock/kline/get?klt=1&beg=20200101&end=20200131` | beg/end 指定 2020/2024 | 忽略区间，恒返回当日 240 根（09:31 起）；首根 09:31 量 24,612 手 = 竞价 3,223 + 首分钟连续竞价 21,389 合并 | 无单独竞价 bar，且无历史 |
| 东财 5/15 分钟K `klt=5/15` | beg/end 多组 | 返回 0 根（本出口 push2his 域名代理失败、push2delay 分钟K除 1 分钟外为空） | 无 |
| 新浪分钟K `money.finance.sina.com.cn/.../CN_MarketData.getKLineData?scale=1` | datalen 10/1023/10000 | null | 无 |
| 新浪 5 分钟K `scale=5&datalen=1023` | — | 最近 1,023 根（约 2026-12-02 起），首根为 09:35 bar，竞价量并入首根不可分离 | 无，且深度约 1 个月 |
| 东财日K `klt=101 fields2=f51..f61` | 历史区间 | 日期/开/收/高/低/量/额/振幅/涨跌幅/涨跌额/换手率，无竞价字段 | 无 |
| 腾讯日K `web.ifzq.gtimg.cn/appstock/app/fqkline/get` | param=sh600000,day,... | 日期/开/收/高/低/量，无竞价字段 | 无 |
| 新浪日K `scale=240` | — | day/open/high/low/close/volume，无竞价字段 | 无 |
| 东财 datacenter 报表猜测 `RPT_AUCTION/RPT_STOCK_AUCTION/RPT_CALL_AUCTION` | datacenter-web.eastmoney.com/api/data/v1/get | 均返回「报表配置不存在」code 9501 | 无此报表 |
| 东财盘前分时（akshare `stock_zh_a_hist_pre_min_em` 底层 trends2 iscr） | — | 仅当日 9:15–9:25 参考价，量为 0 | 无历史 |

## 口径说明

- 当日竞价量可由东财 trends2 / 腾讯分时 09:30 bar 直接读（量单位手，额单位元）；竞价无成交时该 bar 量为 0、开盘价由连续竞价首笔产生。
- 1 分钟K首根（09:31）量含竞价量合并，不可反推分离（实测 24,612 = 3,223 + 21,389）。
- 上交所 Level-2 历史数据含开盘集合竞价文件（Auction.csv，2018-12-24 前）/快照，属付费数据产品，非免费源。
