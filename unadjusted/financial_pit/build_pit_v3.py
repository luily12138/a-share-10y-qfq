"""Build PIT v3 deliverables from <prefix>_raw.jsonl + cells.

Adds PIT availability columns from trading_calendar.csv:
- available_at_close: first trading day > announcement_date; the
  announcement (date-only precision, no intraday timestamp) is usable
  only after that day's close.
- earliest_trade_open_date: next trading day after available_at_close.
- same_day_group_size: versions of same code+report_period announced
  same day (intraday order unknown -> fail closed at query time).
No lookahead fields (version_seq/superseded_by/...). Unknown = NaN.
"""
import pandas as pd, numpy as np, json, gzip, os, sys, hashlib, bisect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdf_extract_core import FIELDS

HERE = os.path.dirname(os.path.abspath(__file__))

def main(prefix):
    rows = [json.loads(l) for l in open(f"{HERE}/{prefix}_raw.jsonl")]
    df = pd.DataFrame(rows)
    df['code'] = df['code'].astype(str).str.zfill(6)
    df['announcement_id'] = df['announcement_id'].astype(str)
    df = df.drop_duplicates(['announcement_id', 'report_period'], keep='last')
    cal = pd.read_csv(f"{HERE}/../trading_calendar.csv")['date'].astype(str).tolist()
    def avail(d):
        i = bisect.bisect_right(cal, d)
        return (cal[i] if i < len(cal) else None,
                cal[i + 1] if i + 1 < len(cal) else None)
    av = df['announcement_date'].map(avail)
    df['available_at_close'] = [a[0] for a in av]
    df['earliest_trade_open_date'] = [a[1] for a in av]
    df['announcement_timestamp_precision'] = 'day'
    g = df.groupby(['code', 'report_period', 'announcement_date'], dropna=False)['announcement_id'].transform('nunique')
    df['same_day_group_size'] = g.astype(int)
    df['row_id'] = df['announcement_id'] + '|' + df['report_period'].fillna('NA')
    df = df.sort_values(['code', 'report_period', 'announcement_date', 'announcement_id'],
                        na_position='last').reset_index(drop=True)
    assert not any(c.startswith(('version_seq', 'version_count', 'superseded_by',
                                  'is_first_version', 'first_announcement_date'))
                   for c in df.columns), 'lookahead field leaked'
    df.to_parquet(f"{HERE}/financial_pit_{prefix}.parquet", index=False)
    df.to_csv(f"{HERE}/financial_pit_{prefix}.csv", index=False)

    cells = pd.DataFrame([json.loads(l) for l in gzip.open(f"{HERE}/{prefix}_cells.jsonl.gz", 'rt')])
    cells['code'] = cells['code'].astype(str).str.zfill(6)
    cells['announcement_id'] = cells['announcement_id'].astype(str)
    cells = cells.drop_duplicates(['announcement_id', 'table_id', 'field', 'column_index',
                                   'adjustment_basis', 'scope', 'printed_token'], keep='last')
    cells.to_parquet(f"{HERE}/financial_pit_{prefix}_cells.parquet", index=False)

    scan = {}
    ok = cells[cells.value_status == 'ok']
    scan['cells_total'] = int(len(cells)); scan['cells_ok'] = int(len(ok))
    flag_str = cells['flags'].fillna('').astype(str)
    scan['unit_unknown_cells'] = int(flag_str.str.contains('unit_unknown').sum())
    scan['unit_conflict_cells'] = int(flag_str.str.contains('unit_conflict').sum())
    scan['non_cny_cells'] = int(flag_str.str.contains('non_cny').sum())
    recomputed = ok.printed_value * ok.scale_to_cny
    scan['token_unit_mismatch'] = int((np.abs(recomputed - ok.value_yuan) >
        np.maximum(0.01, np.abs(ok.value_yuan) * 1e-9)).sum())
    scan['suspect_unscaled'] = int(((ok.original_unit != '元') &
        (np.abs(ok.value_yuan - ok.printed_value) < 0.01) & (ok.printed_value != 0)).sum())
    target = cells[cells.column_kind.isin(['period_end', 'cumulative', 'current'])
                   & cells.column_period.notna() & cells.report_period.notna()]
    scan['period_mismatch_target_cells'] = int((target.column_period != target.report_period).sum())
    gg = df.groupby(['code', 'report_period', 'announcement_date'], dropna=False).announcement_id.nunique()
    scan['same_day_multiversion_groups'] = int((gg > 1).sum())
    def identity(a, b, c):
        sub = df.dropna(subset=[a, b, c])
        if not len(sub): return {'n': 0, 'pass': 0, 'fail': 0}
        rel = (sub[a] - sub[b] - sub[c]).abs() / sub[a].abs().replace(0, np.nan)
        return {'n': int(len(sub)), 'pass': int((rel < 0.001).sum()), 'fail': int((rel >= 0.001).sum())}
    scan['identity_assets_liab_equity'] = identity('TOTAL_ASSETS', 'TOTAL_LIABILITIES', 'TOTAL_EQUITY')
    scan['report_period_unknown_rows'] = int(df.report_period.isna().sum())
    scan['announcement_after_2022_rows'] = int((df.announcement_date > '2022-12-31').sum())
    scan['period_2022_annual_rows'] = int((df.report_period == '2022-12-31').sum())

    stats = {'prefix': prefix, 'rows': int(len(df)), 'docs': int(df.announcement_id.nunique()),
        'companies': int(df.code.nunique()),
        'announcement_date_range': [df.announcement_date.min(), df.announcement_date.max()],
        'extract_status': df.extract_status.value_counts(dropna=False).to_dict(),
        'version_event': df.version_event.value_counts(dropna=False).to_dict(),
        'field_fill': {f: int(df[f].notna().sum()) for f in FIELDS},
        'field_fill_rate': {f: round(float(df[f].notna().mean()), 4) for f in FIELDS},
        'correction_rows': int((df.version_event == 'correction').sum()),
        'correction_parsed_rows': int((df.correction_parsed == True).sum()),
        'scan': scan}
    for name in [f'financial_pit_{prefix}.parquet', f'financial_pit_{prefix}.csv',
                 f'financial_pit_{prefix}_cells.parquet']:
        stats.setdefault('sha256', {})[name] = hashlib.sha256(
            open(f"{HERE}/{name}", 'rb').read()).hexdigest()
    with open(f"{HERE}/{prefix}_stats.json", 'w') as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1, default=str)
    print(json.dumps(stats, ensure_ascii=False, indent=1, default=str))

if __name__ == '__main__':
    main(sys.argv[1])
