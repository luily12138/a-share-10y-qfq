"""Financial PIT v3 fetch: stream cninfo PDFs, extract, discard PDFs.

Selection (per batch of companies, deterministic SZ/SH interleaved order,
pilot excluded; Batch1 = offset 0):
- periodic/revised reports + financial corrections, report_period
  2016-2022, announcement_date <= 2023-06-30 (includes 2022 annual
  reports disclosed in 2023 and corrections up to index window end;
  PIT anti-lookahead is enforced at query time via available_at_close,
  dev snapshot freezes announcement_date <= 2022-12-31 there).
- PLUS financial corrections with no parsed report_period (announced
  <= 2023-06-30): affected periods parsed from title/report_periods_all;
  if still unknown the row is kept with report_period=None and
  blocks_prior_scope='unknown_period' (never guessed, never dropped
  silently -- an unparsed correction must block fallback).
- PLUS multi-period corrections whose first period < 2016 but
  report_periods_all covers 2016-2022.
Original first-disclosure values only; corrections kept as separate
version rows with actual announcement_date/url/id. Unknown = None.
Resume-safe JSONL keyed by announcement_id.
"""
import pandas as pd, json, gzip, requests, time, random, os, sys, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdf_extract_core import extract_pdf_bytes, FIELDS, affected_periods_from_title
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": "http://www.cninfo.com.cn/new/disclosure"}
ANN_MAX = '2023-06-30'

def ordered_universe(idx):
    pilot = set(pd.read_csv(f"{HERE}/../p1/pilot_companies.csv", dtype=str).code)
    meta = idx.drop_duplicates('code').set_index('code')
    sz = sorted([c for c in idx.code.unique() if c not in pilot and meta.loc[c, 'exchange'] == 'SZ'])
    sh = sorted([c for c in idx.code.unique() if c not in pilot and meta.loc[c, 'exchange'] == 'SH'])
    ordered = []
    for i in range(max(len(sz), len(sh))):
        if i < len(sz): ordered.append(sz[i])
        if i < len(sh): ordered.append(sh[i])
    return ordered, meta

def select_docs(idx, codes):
    d = idx[idx.code.isin(codes) & (idx.announcement_date <= ANN_MAX)].copy()
    per = d[(d.doc_type.isin(['定期报告', '修订'])) & (~d.is_summary) & (~d.is_english)
            & d.report_period.between('2016-01-01', '2022-12-31')].copy()
    per['pref'] = [(0 if '全文' in str(s) else 2 if '正文' in str(s) else 1) + (10 if 'H股' in str(t) else 0)
                   for s, t in zip(per.doc_subtype, per.title)]
    per = per.sort_values(['code', 'report_period', 'announcement_date', 'is_cancelled', 'is_updated', 'pref'])
    per = per.drop_duplicates(['code', 'report_period', 'announcement_date', 'is_cancelled', 'is_updated'], keep='first')
    cor = d[(d.doc_type == '更正') & (d.financial_relevant) & (~d.is_english)].copy()
    def cor_keep(r):
        if pd.notna(r.report_period) and '2016-01-01' <= r.report_period <= '2022-12-31':
            return True
        raw = str(r.report_periods_all) if pd.notna(r.report_periods_all) else ''
        periods = [p.strip() for p in raw.replace(';', ',').split(',')]
        if any('2016-01-01' <= p <= '2022-12-31' for p in periods):
            return True
        if pd.isna(r.report_period):
            # no parsed period: keep if title mentions a year in range or
            # no year at all (unknown -> kept, blocked, never guessed);
            # drop only if title years are all outside 2016-2022
            import re
            years = [int(y) for y in re.findall(r'(20\d\d)年', str(r.title))]
            return not years or any(2016 <= y <= 2022 for y in years)
        return False
    cor = cor[cor.apply(cor_keep, axis=1)]
    out = pd.concat([per.drop(columns=['pref']), cor])
    return out.sort_values(['code', 'announcement_date', 'announcement_id'])

def version_event(r):
    t = str(r.title)
    if r.doc_type == '更正':
        return 'correction'
    if '已取消' in t or '取消' in t:
        return 'cancelled_original'
    if '更新后' in t or '修订' in t or r.doc_type == '修订':
        return 'updated'
    return 'original'

def process(r):
    last = None
    for attempt in range(3):
        try:
            resp = requests.get(r.url, headers=HEAD, timeout=(10, 60), stream=True)
            resp.raise_for_status()
            chunks, total, t_end = [], 0, time.time() + 240
            for chunk in resp.iter_content(262144):
                chunks.append(chunk); total += len(chunk)
                if time.time() > t_end:
                    raise RuntimeError('download deadline 240s')
            pdf = b''.join(chunks)
            if pdf[:4] != b'%PDF':
                raise RuntimeError(f"not pdf head={pdf[:20]!r}")
            break
        except Exception as e:
            last = e
            time.sleep([2, 5, 10][attempt] + random.random())
    else:
        raise last
    ve = version_event(r)
    is_corr = ve == 'correction'
    affected = []
    if is_corr:
        raw = str(r.report_periods_all) if pd.notna(r.report_periods_all) else ''
        affected = [p.strip() for p in raw.replace(';', ',').split(',')
                    if '2016-01-01' <= p.strip() <= '2022-12-31']
        for p in affected_periods_from_title(str(r.title)):
            if p not in affected and '2016-01-01' <= p <= '2022-12-31':
                affected.append(p)
        if not affected and pd.notna(r.report_period) and '2016-01-01' <= r.report_period <= '2022-12-31':
            affected = [r.report_period]
        expected = set(affected)
        default_period = affected[0] if len(affected) == 1 else None
    else:
        expected = {r.report_period}
        default_period = r.report_period
    meta = {'version_event': ve, 'is_correction': is_corr, 'affected_periods': affected}
    wide, ntext, cells = extract_pdf_bytes(pdf, default_period=default_period,
                                           expected_periods=expected, meta=meta)
    base = {'code': str(r.code).zfill(6), 'name': r['name'], 'exchange': r.exchange,
            'board': r.board, 'announcement_date': r.announcement_date,
            'announcement_id': str(r.announcement_id), 'title': r.title, 'url': r.url,
            'doc_type': r.doc_type,
            'doc_subtype': None if pd.isna(r.doc_subtype) else r.doc_subtype,
            'version_event': ve, 'is_cancelled': bool(r.is_cancelled),
            'is_updated': bool(r.is_updated), 'pdf_bytes': len(pdf),
            'text_chars': ntext, 'value_basis': 'original_pdf_extracted_cninfo_v3',
            'affected_periods': ';'.join(sorted(affected)) if is_corr else None}
    rows = []
    periods = sorted(expected) if expected else [None]
    for period in periods:
        rec = wide.get(period, {'_raw': {}, '_stmts': [], '_units': {}, '_flags': {}}) if period else \
            {'_raw': {}, '_stmts': [], '_units': {}, '_flags': {}}
        row = dict(base)
        row['report_period'] = period
        row['statements_found'] = ';'.join(rec.get('_stmts', []))
        row['units'] = json.dumps(rec.get('_units', {}), ensure_ascii=False)
        row['field_flags'] = json.dumps(rec.get('_flags', {}), ensure_ascii=False)
        row['raw_lines'] = json.dumps(rec.get('_raw', {}), ensure_ascii=False)
        for f in FIELDS:
            row[f] = rec.get(f)
        row['field_fill_count'] = sum(1 for f in FIELDS if rec.get(f) is not None)
        if is_corr:
            after = [c for c in cells if c['report_period'] == period
                     and c['adjustment_basis'] == 'after_correction'
                     and c['value_yuan'] is not None]
            row['correction_parsed'] = bool(after)
            row['extract_status'] = 'correction_parsed' if after else 'correction_unparsed'
            row['blocks_prior_scope'] = None if after else ('all' if period else 'unknown_period')
        else:
            row['correction_parsed'] = None
            row['blocks_prior_scope'] = None
            row['extract_status'] = 'ok' if rec.get('_stmts') else 'no_consolidated_statements_found'
        rows.append(row)
    cell_rows = []
    for c in cells:
        cell_rows.append({'code': base['code'], 'announcement_id': base['announcement_id'],
              'announcement_date': base['announcement_date'], 'url': base['url'],
              'report_period': c['report_period'], 'period_start': c['period_start'],
              'period_end': c['period_end'], 'column_period': c['column_period'],
              'scope': c['scope'], 'statement_type': c['statement_type'],
              'page_num': c['page_num'], 'table_id': c['table_id'],
              'row_label': c['row_label'], 'column_label': c['column_label'],
              'column_index': c['column_index'], 'column_kind': c['column_kind'],
              'field': c['field'], 'printed_token': c['printed_token'],
              'printed_value': c['printed_value'], 'original_unit': c['original_unit'],
              'currency': c['currency'], 'scale_to_cny': c['scale_to_cny'],
              'value_yuan': c['value_yuan'], 'value_status': c['value_status'],
              'adjustment_basis': c['adjustment_basis'],
              'version_event': c['version_event'], 'section_role': c.get('section_role'),
              'flags': ';'.join(c['flags']), 'raw_line': c['raw_line'],
              'source_file_sha256': c.get('source_file_sha256')})
    return rows, cell_rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--offset', type=int, default=0)
    ap.add_argument('--n-companies', type=int, default=60)
    ap.add_argument('--workers', type=int, default=12)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--out-prefix', required=True)
    args = ap.parse_args()
    idx = pd.read_parquet(f"{HERE}/../p1/announcement_index.parquet")
    ordered, meta = ordered_universe(idx)
    codes = ordered[args.offset:args.offset + args.n_companies]
    docs = select_docs(idx, codes)
    docs.to_csv(f"{HERE}/{args.out_prefix}_docs.csv", index=False)
    pd.DataFrame({'code': codes, 'name': [meta.loc[c, 'name'] for c in codes],
                  'exchange': [meta.loc[c, 'exchange'] for c in codes],
                  'board': [meta.loc[c, 'board'] for c in codes]}).to_csv(
        f"{HERE}/{args.out_prefix}_companies.csv", index=False)
    print(f"codes={len(codes)} docs={len(docs)} by_type={docs.doc_type.value_counts().to_dict()} "
          f"size_MB={docs.adjunct_size_kb.sum()/1024:.0f}", flush=True)
    if args.limit:
        docs = docs.head(args.limit)
    out = f"{HERE}/{args.out_prefix}_raw.jsonl"
    cells_out = f"{HERE}/{args.out_prefix}_cells.jsonl.gz"
    fail = f"{HERE}/{args.out_prefix}_fail.jsonl"
    done = set()
    if os.path.exists(out):
        for line in open(out):
            try: done.add(str(json.loads(line)['announcement_id']))
            except Exception: pass
    docs = docs.sample(frac=1.0, random_state=42)
    todo = [r for _, r in docs.iterrows() if str(r.announcement_id) not in done]
    print(f"done={len(done)} todo={len(todo)} workers={args.workers}", flush=True)
    t0, n, nfail, nbytes = time.time(), 0, 0, 0
    with open(out, 'a') as fout, gzip.open(cells_out, 'at') as fcell, open(fail, 'a') as ff:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(process, r): str(r.announcement_id) for r in todo}
            for fut in as_completed(futs):
                aid = futs[fut]
                try:
                    rows, cell_rows = fut.result()
                    for row in rows:
                        fout.write(json.dumps(row, ensure_ascii=False) + "\n")
                        nbytes += row['pdf_bytes']
                    for cr in cell_rows:
                        fcell.write(json.dumps(cr, ensure_ascii=False) + "\n")
                except Exception as e:
                    nfail += 1
                    ff.write(json.dumps({'announcement_id': aid, 'error': str(e)[:500]},
                                        ensure_ascii=False) + "\n"); ff.flush()
                    print("FAIL", aid, str(e)[:200], flush=True)
                n += 1
                if n % 50 == 0:
                    fout.flush(); fcell.flush()
                    el = time.time() - t0
                    print(f"{n}/{len(todo)} fail={nfail} elapsed={el:.0f}s rate={n/el:.2f}/s "
                          f"MB={nbytes/1e6:.0f} eta={(len(todo)-n)/(n/el)/60:.1f}min", flush=True)
    print(f"DONE n={n} fail={nfail} elapsed={time.time()-t0:.0f}s", flush=True)

if __name__ == '__main__':
    main()
