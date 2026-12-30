# BaoStock 十年A股日线下载（本地运行）
# 安装: pip install baostock pandas pyarrow
# 运行: python download_baostock_10y.py
# 输出: data/daily_qfq.parquet （前复权，含成交额/换手率/ST标记）
import baostock as bs
import pandas as pd
import os, time

START, END = "2016-01-01", "2026-12-30"
os.makedirs("data", exist_ok=True)

lg = bs.login()
assert lg.error_code == "0", lg.error_msg

# 股票列表（取最近交易日全市场）
rs = bs.query_all_stock(day=END)
codes = []
while rs.next():
    code, status, name = rs.get_row_data()
    if status == "1" and (code.startswith("sh.6") or code.startswith("sz.0") or code.startswith("sz.3")):
        codes.append((code, name))
print(f"股票数: {len(codes)}")

frames = []
for i, (code, name) in enumerate(codes, 1):
    rs = bs.query_history_k_data_plus(
        code,
        "date,code,open,high,low,close,preclose,volume,amount,turn,pctChg,tradestatus,isST",
        start_date=START, end_date=END, frequency="d", adjustflag="2")  # 2=前复权
    rows = []
    while rs.next():
        rows.append(rs.get_row_data())
    if rows:
        df = pd.DataFrame(rows, columns=rs.fields)
        df["name"] = name
        frames.append(df)
    if i % 200 == 0:
        print(f"{i}/{len(codes)}")
        time.sleep(1)

bs.logout()
all_df = pd.concat(frames, ignore_index=True)
for c in ["open","high","low","close","preclose","volume","amount","turn","pctChg"]:
    all_df[c] = pd.to_numeric(all_df[c], errors="coerce")
all_df.to_parquet("data/daily_qfq.parquet", index=False)
print(f"完成: {len(all_df)} 行 -> data/daily_qfq.parquet")
