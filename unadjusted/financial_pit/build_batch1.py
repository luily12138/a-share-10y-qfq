"""Build financial_pit_batch1 parquet/csv + EM compare + stats from batch1_raw.jsonl."""
import json, os, argparse, sys
import pandas as pd, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdf_extract_core import FIELDS

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "/home/hatch/workspace/a-share-unadjusted"
CORE = list(FIELDS)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--elapsed-sec', type=float, default=0)
    args = ap.parse_args()
    rows = [json.loads(l) for l in open(f"{HERE}/batch1_raw.jsonl")]
    df = pd.DataFrame(rows)
    df['code'] = df['code'].astype(str).str.zfill(6)
    df['announcement_id'] = df['announcement_id'].astype(str)
    df = df.drop_duplicates(['announcement_id', 'report_period'], keep='last')
    df = df.sort_values(['code', 'report_period', 'announcement_date', 'announcement_id']).reset_index(drop=True)
    # version chain per code+report_period
    g = df.groupby(['code', 'report_period'], sort=False)
    df['version_seq'] = g.cumcount() + 1
    df['version_count'] = g['announcement_id'].transform('count')
    df['is_first_version'] = df['version_seq'] == 1
    df['first_announcement_date'] = g['announcement_date'].transform('min')
    df['superseded_by_announcement_id'] = g['announcement_id'].shift(-1)
    df['superseded_by_date'] = g['announcement_date'].shift(-1)
    def qc(r):
        flags = []
        if r.extract_status != 'ok':
            flags.append('no_consolidated_statements')
        if 'null' in str(r.units):
            flags.append('unit_unknown_for_some_statement')
        if pd.notna(r.TOTAL_ASSETS) and pd.notna(r.TOTAL_LIABILITIES) and pd.notna(r.TOTAL_EQUITY) and r.TOTAL_ASSETS:
            if abs(r.TOTAL_ASSETS - r.TOTAL_LIABILITIES - r.TOTAL_EQUITY) / abs(r.TOTAL_ASSETS) >= 0.001:
                flags.append('balance_identity_fail')
        for f in CORE:
            if pd.notna(r[f]) and 0 < abs(r[f]) < 1000:
                flags.append(f'suspect_small_value:{f}')
        return ';'.join(flags)
    df['qc_flags'] = df.apply(qc, axis=1)
    cols = ['code', 'name', 'exchange', 'board', 'report_period', 'announcement_date',
            'announcement_id', 'title', 'url', 'doc_type', 'doc_subtype', 'version_type',
            'version_seq', 'version_count', 'is_first_version', 'first_announcement_date',
            'superseded_by_announcement_id', 'superseded_by_date', 'is_cancelled', 'is_updated',
            'extract_status', 'statements_found', 'units', 'field_fill_count',
            'pdf_bytes', 'text_chars', 'value_basis', 'qc_flags'] + CORE + ['raw_lines']
    docs = pd.read_csv(f"{HERE}/batch1_docs.csv", dtype={'code': str, 'announcement_id': str})
    meta = docs.drop_duplicates('announcement_id').set_index('announcement_id')
    for c in ['name', 'exchange', 'board']:
        df[c] = df['announcement_id'].map(meta[c]).fillna(df[c])
    df = df[cols]
    df.to_parquet(f"{HERE}/financial_pit_batch1.parquet", index=False)
    df.to_csv(f"{HERE}/financial_pit_batch1.csv", index=False)

    fails = []
    if os.path.exists(f"{HERE}/batch1_fail.jsonl"):
        fails = [json.loads(l) for l in open(f"{HERE}/batch1_fail.jsonl") if l.strip()]
    done_ids = set(df.announcement_id)
    stats = {}
    stats['companies'] = int(df.code.nunique())
    stats['docs_selected'] = int(len(docs))
    stats['docs_downloaded'] = int(len(done_ids))
    stats['docs_failed_attempts_then_retried'] = int(len(fails))
    stats['docs_missing'] = int(len(set(docs.announcement_id) - done_ids))
    stats['rows'] = int(len(df))
    stats['pdf_bytes_downloaded'] = int(df.drop_duplicates('announcement_id').pdf_bytes.sum())
    stats['elapsed_sec'] = args.elapsed_sec
    if args.elapsed_sec:
        stats['mb_per_sec'] = stats['pdf_bytes_downloaded'] / 1e6 / args.elapsed_sec
        stats['docs_per_sec'] = stats['docs_downloaded'] / args.elapsed_sec
    stats['extract_status'] = df.extract_status.value_counts().to_dict()
    stats['version_type'] = df.version_type.value_counts().to_dict()
    stats['doc_type'] = df.doc_type.value_counts().to_dict()
    ok = df[df.extract_status == 'ok']
    stats['ok_rate_rows'] = float(len(ok) / len(df)) if len(df) else None
    stats['field_fill_all_rows'] = {c: float(df[c].notna().mean()) for c in CORE}
    stats['field_fill_ok_rows'] = {c: float(ok[c].notna().mean()) for c in CORE} if len(ok) else {}
    stats['by_period_year'] = df.groupby(df.report_period.str[:4]).size().to_dict()
    stats['multi_version_periods'] = int((df[df.is_first_version].version_count > 1).sum())
    stats['periods_total'] = int(df[df.is_first_version].shape[0])
    # balance identity sanity: assets vs liabilities+equity (ok rows, both present)
    sub = ok.dropna(subset=['TOTAL_ASSETS', 'TOTAL_LIABILITIES', 'TOTAL_EQUITY'])
    if len(sub):
        rel = (sub.TOTAL_ASSETS - sub.TOTAL_LIABILITIES - sub.TOTAL_EQUITY).abs() / sub.TOTAL_ASSETS.abs().replace(0, np.nan)
        stats['balance_identity_n'] = int(len(sub))
        stats['balance_identity_rel_lt_0.1pct'] = float((rel < 0.001).mean())
        stats['balance_identity_rel_median'] = float(rel.median())

    # EM latest-revised compare (first version, ok only); CAPEX has no EM core field
    em_map = {}
    for name, fields in [('income', ['TOTAL_OPERATE_INCOME', 'OPERATE_INCOME', 'NETPROFIT', 'PARENT_NETPROFIT']),
                         ('balance', ['TOTAL_ASSETS', 'TOTAL_LIABILITIES', 'TOTAL_PARENT_EQUITY', 'TOTAL_EQUITY']),
                         ('cashflow', ['NETCASH_OPERATE'])]:
        em = pd.read_parquet(f"{BASE}/financial_{name}_core.parquet",
                             columns=['code', 'REPORT_DATE', 'UPDATE_DATE'] + fields)
        em['code'] = em['code'].astype(str).str.zfill(6)
        em['REPORT_DATE'] = pd.to_datetime(em['REPORT_DATE']).dt.strftime('%Y-%m-%d')
        em = em.drop_duplicates(['code', 'REPORT_DATE'], keep='last')
        for f in fields:
            em_map[f] = em.set_index(['code', 'REPORT_DATE'])[f]
            em_map[f + '__UPDATE'] = em.set_index(['code', 'REPORT_DATE'])['UPDATE_DATE']
    first = ok[ok.is_first_version].copy()
    comp_rows, summary = [], {}
    for f in CORE:
        if f not in em_map:
            summary[f] = {'note': 'no EM core field'}
            continue
        key = list(zip(first.code, first.report_period))
        emv = pd.Series(key).map(em_map[f]).values
        pit = first[f].values
        both = pd.notna(pit) & pd.notna(emv)
        diff = np.where(both, pit - emv, np.nan)
        tol = np.maximum(1.0, np.abs(emv) * 1e-6)
        same = both & (np.abs(diff) <= tol)
        summary[f] = {'n_pit': int(pd.notna(pit).sum()), 'n_both': int(both.sum()),
                      'n_same': int(same.sum()), 'n_diff': int((both & ~same).sum()),
                      'n_em_missing': int((pd.notna(pit) & pd.isna(emv)).sum())}
        for i in np.where(both & ~same)[0]:
            r = first.iloc[i]
            comp_rows.append({'code': r.code, 'name': r['name'], 'report_period': r.report_period,
                              'announcement_date': r.announcement_date, 'announcement_id': r.announcement_id,
                              'version_type': r.version_type, 'field': f, 'pit_original_value': pit[i],
                              'em_latest_revised_value': emv[i], 'diff_pit_minus_em': diff[i],
                              'rel_diff': diff[i] / abs(emv[i]) if emv[i] else np.nan, 'url': r.url})
    comp = pd.DataFrame(comp_rows)
    if len(comp):
        comp = comp.reindex(comp['diff_pit_minus_em'].abs().sort_values(ascending=False).index)
    comp.to_csv(f"{HERE}/em_compare_diffs_batch1.csv", index=False)
    stats['em_compare_first_version'] = summary
    stats['em_diff_rows'] = int(len(comp))
    with open(f"{HERE}/batch1_stats.json", 'w') as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1, default=str)
    print(json.dumps(stats, ensure_ascii=False, indent=1, default=str))
    if len(comp):
        print(comp.head(15).to_string())

if __name__ == '__main__':
    main()
