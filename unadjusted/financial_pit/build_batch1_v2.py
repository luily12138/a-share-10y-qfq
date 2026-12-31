"""Build Batch1 v2 deliverables from batch1_v2_raw.jsonl + cells:
- financial_pit_batch1_v2.parquet/csv (wide, no lookahead version fields)
- financial_pit_batch1_v2_cells.parquet (companion long table)
- batch1_v2_scan.json/csv (full-batch automatic scan)
- batch1_v2_stats.json (coverage / fill / missing)
Double gate already applied at fetch: announcement_date<=2022-12-31 and
report_period 2016-2022. No EM revised values used anywhere."""
import pandas as pd, numpy as np, json, gzip, os, sys, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdf_extract_core import FIELDS

HERE = os.path.dirname(os.path.abspath(__file__))
CORE_OLD = ['TOTAL_OPERATE_INCOME', 'OPERATE_INCOME', 'NETPROFIT', 'PARENT_NETPROFIT',
            'TOTAL_ASSETS', 'TOTAL_LIABILITIES', 'TOTAL_PARENT_EQUITY', 'TOTAL_EQUITY',
            'NETCASH_OPERATE', 'CAPEX_CASH_PAID']

def main(prefix='batch1_v2'):
    rows = [json.loads(l) for l in open(f"{HERE}/{prefix}_raw.jsonl")]
    df = pd.DataFrame(rows)
    df['code'] = df['code'].astype(str).str.zfill(6)
    df['announcement_id'] = df['announcement_id'].astype(str)
    df = df.drop_duplicates(['announcement_id', 'report_period'], keep='last')
    df = df.sort_values(['code', 'report_period', 'announcement_date',
                         'announcement_id']).reset_index(drop=True)
    assert not any(c.startswith(('version_seq', 'version_count', 'superseded_by'))
                   for c in df.columns), 'lookahead field leaked'
    df.to_parquet(f"{HERE}/financial_pit_{prefix}.parquet", index=False)
    df.to_csv(f"{HERE}/financial_pit_{prefix}.csv", index=False)

    cells = pd.DataFrame([json.loads(l) for l in
                          gzip.open(f"{HERE}/{prefix}_cells.jsonl.gz", 'rt')])
    cells['code'] = cells['code'].astype(str).str.zfill(6)
    cells['announcement_id'] = cells['announcement_id'].astype(str)
    cells = cells.drop_duplicates(
        ['announcement_id', 'table_id', 'field', 'column_index',
         'adjustment_basis', 'scope', 'printed_token'], keep='last')
    cells.to_parquet(f"{HERE}/financial_pit_{prefix}_cells.parquet", index=False)

    # ---------- full-batch automatic scan ----------
    scan = {}
    ok_cells = cells[cells.value_status == 'ok']
    scan['cells_total'] = int(len(cells))
    scan['cells_ok'] = int(len(ok_cells))
    flag_str = cells['flags'].apply(lambda v: ';'.join(v) if isinstance(v, (list, tuple)) else str(v))
    scan['unit_unknown_cells'] = int(flag_str.str.contains('unit_unknown').sum())
    scan['unit_conflict_cells'] = int(flag_str.str.contains('unit_conflict').sum())
    scan['non_cny_cells'] = int(flag_str.str.contains('non_cny').sum())
    # token x unit recompute: every ok value must equal printed*scale once
    recomputed = ok_cells.printed_value * ok_cells.scale_to_cny
    scan['token_unit_mismatch'] = int(
        (np.abs(recomputed - ok_cells.value_yuan) >
         np.maximum(0.01, np.abs(ok_cells.value_yuan) * 1e-9)).sum())
    # suspect missed scale: ok cell whose value equals printed token while
    # declared unit is not yuan
    scan['suspect_unscaled'] = int(((ok_cells.original_unit != '元') &
        (np.abs(ok_cells.value_yuan - ok_cells.printed_value) < 0.01) &
        (ok_cells.printed_value != 0)).sum())
    scan['column_unclassified_cells'] = int(cells.column_kind.isna().sum())
    scan['blank_na_cells'] = int((cells.value_status == 'blank_na').sum())
    scan['dash_na_cells'] = int((cells.value_status == 'dash_na').sum())
    # period mismatch: target-kind cell whose column_period != report_period
    target = cells[cells.column_kind.isin(
        ['period_end', 'cumulative', 'current']) & cells.column_period.notna()]
    scan['period_mismatch_target_cells'] = int(
        (target.column_period != target.report_period).sum())
    # single vs cumulative ambiguity: wide field filled from single-quarter
    # only (no cumulative cell) for Q2/Q3 income/cashflow
    amb = 0
    for (aid, period), g in cells.groupby(['announcement_id', 'report_period']):
        if period[5:7] not in ('06', '09'):
            continue
        for f in ['NETPROFIT', 'PARENT_NETPROFIT', 'NETCASH_OPERATE', 'OPERATE_INCOME']:
            kinds = set(g[g.field == f].column_kind.dropna())
            if 'single_quarter' in kinds and 'cumulative' not in kinds:
                amb += 1
    scan['single_cumulative_ambiguous_field_docs'] = int(amb)
    # same-day multi-version groups
    g = df.groupby(['code', 'report_period', 'announcement_date']).announcement_id.nunique()
    scan['same_day_multiversion_groups'] = int((g > 1).sum())
    # identities on wide rows
    def identity(a, b, c, sign=1):
        sub = df.dropna(subset=[a, b, c])
        if not len(sub):
            return {'n': 0, 'pass': 0, 'fail': 0}
        rel = (sub[a] - sign * sub[b] - sub[c]).abs() / sub[a].abs().replace(0, np.nan)
        return {'n': int(len(sub)), 'pass': int((rel < 0.001).sum()),
                'fail': int((rel >= 0.001).sum())}
    scan['identity_assets_liab_equity'] = identity(
        'TOTAL_ASSETS', 'TOTAL_LIABILITIES', 'TOTAL_EQUITY')
    # CFO = inflow + outflow (outflow printed negative in some reports,
    # positive in others; accept either sign convention, record both)
    sub = df.dropna(subset=['NETCASH_OPERATE', 'OPERATE_CASH_INFLOW', 'OPERATE_CASH_OUTFLOW'])
    if len(sub):
        tol = np.maximum(1.0, sub.OPERATE_CASH_INFLOW.abs() * 0.001)
        plus = (sub.NETCASH_OPERATE - sub.OPERATE_CASH_INFLOW - sub.OPERATE_CASH_OUTFLOW).abs() <= tol
        minus = (sub.NETCASH_OPERATE - sub.OPERATE_CASH_INFLOW + sub.OPERATE_CASH_OUTFLOW).abs() <= tol
        scan['identity_cfo_inflow_outflow'] = {
            'n': int(len(sub)), 'pass_either_sign': int((plus | minus).sum()),
            'fail': int((~(plus | minus)).sum())}
    else:
        scan['identity_cfo_inflow_outflow'] = {'n': 0, 'pass_either_sign': 0, 'fail': 0}
    # net profit = profit total - income tax (banks print tax in parens)
    sub = df.dropna(subset=['TOTAL_PROFIT', 'INCOME_TAX', 'NETPROFIT'])
    if len(sub):
        tol = np.maximum(1.0, sub.TOTAL_PROFIT.abs() * 0.001)
        minus = (sub.TOTAL_PROFIT - sub.INCOME_TAX - sub.NETPROFIT).abs() <= tol
        plus = (sub.TOTAL_PROFIT + sub.INCOME_TAX - sub.NETPROFIT).abs() <= tol
        scan['identity_netprofit'] = {'n': int(len(sub)),
            'pass_either_sign': int((minus | plus).sum()),
            'fail': int((~(minus | plus)).sum())}
    else:
        scan['identity_netprofit'] = {'n': 0, 'pass_either_sign': 0, 'fail': 0}
    # F1 field presence
    scan['f1_fill'] = {f: int(df[f].notna().sum()) for f in
                       ['SALES_CASH_RECEIVED', 'NOTES_PAYABLE', 'ACCOUNTS_PAYABLE',
                        'NOTES_ACCOUNTS_PAYABLE', 'ADVANCE_RECEIPTS',
                        'CONTRACT_LIABILITIES', 'OTHER_OPERATE_CASH_RECEIVED',
                        'OTHER_OPERATE_CASH_PAID', 'PARENT_NETPROFIT_DEDUCTED']}

    stats = {
        'rows': int(len(df)), 'docs': int(df.announcement_id.nunique()),
        'companies': int(df.code.nunique()),
        'extract_status': df.extract_status.value_counts().to_dict(),
        'version_event': df.version_event.value_counts().to_dict(),
        'field_fill': {f: int(df[f].notna().sum()) for f in FIELDS},
        'field_fill_rate': {f: round(float(df[f].notna().mean()), 4) for f in FIELDS},
        'three_nonnull_P_CFO_A': int(df[['PARENT_NETPROFIT', 'NETCASH_OPERATE',
                                         'TOTAL_ASSETS']].notna().all(axis=1).sum()),
        'correction_rows': int((df.version_event == 'correction').sum()),
        'correction_parsed_rows': int((df.correction_parsed == True).sum()),
        'scan': scan,
    }
    for name in [f'financial_pit_{prefix}.parquet', f'financial_pit_{prefix}.csv',
                 f'financial_pit_{prefix}_cells.parquet']:
        h = hashlib.sha256(open(f"{HERE}/{name}", 'rb').read()).hexdigest()
        stats.setdefault('sha256', {})[name] = h
    with open(f"{HERE}/{prefix}_stats.json", 'w') as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1, default=str)
    print(json.dumps(stats, ensure_ascii=False, indent=1, default=str))

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'batch1_v2')
