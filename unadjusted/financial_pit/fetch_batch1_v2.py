"""Batch1 v2 re-extract: stream cninfo PDFs (double gate: announcement_date
<= 2022-12-31 and report_period 2016-2022, 1661 docs), extract wide rows +
long-table cells with pdf_extract_core v2, discard PDFs. Resume-safe."""
import pandas as pd, json, gzip, requests, time, random, os, sys, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdf_extract_core import extract_pdf_bytes, FIELDS, affected_periods_from_title
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": "http://www.cninfo.com.cn/new/disclosure"}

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
            if p not in affected:
                affected.append(p)
        if not affected and pd.notna(r.report_period):
            affected = [r.report_period]
        expected = set(affected)
        default_period = affected[0] if len(affected) == 1 else None
    else:
        expected = {r.report_period}
        default_period = r.report_period
    meta = {'version_event': ve, 'is_correction': is_corr,
            'affected_periods': affected}
    wide, ntext, cells = extract_pdf_bytes(pdf, default_period=default_period,
                                           expected_periods=expected, meta=meta)
    base = {'code': str(r.code).zfill(6), 'name': r['name'], 'exchange': r.exchange,
            'board': r.board, 'announcement_date': r.announcement_date,
            'announcement_id': str(r.announcement_id), 'title': r.title, 'url': r.url,
            'doc_type': r.doc_type,
            'doc_subtype': None if pd.isna(r.doc_subtype) else r.doc_subtype,
            'version_event': ve, 'is_cancelled': bool(r.is_cancelled),
            'is_updated': bool(r.is_updated), 'pdf_bytes': len(pdf),
            'text_chars': ntext, 'value_basis': 'original_pdf_extracted_cninfo_v2'}
    rows = []
    periods = sorted(expected)
    for period in periods:
        rec = wide.get(period, {'_raw': {}, '_stmts': [], '_units': {}, '_flags': {}})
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
        else:
            row['correction_parsed'] = None
            row['extract_status'] = 'ok' if rec.get('_stmts') else 'no_consolidated_statements_found'
        rows.append(row)
    cell_rows = []
    for c in cells:
        cr = {'code': base['code'], 'announcement_id': base['announcement_id'],
              'announcement_date': base['announcement_date'],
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
              'source_file_sha256': c.get('source_file_sha256')}
        cell_rows.append(cr)
    return rows, cell_rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=12)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--out-prefix', default='batch1_v2')
    ap.add_argument('--ids', default='')
    args = ap.parse_args()
    docs = pd.read_csv(f"{HERE}/batch1_docs.csv",
                       dtype={'code': str, 'announcement_id': str})
    docs = docs[(docs.announcement_date <= '2022-12-31')
                & (docs.report_period.between('2016-01-01', '2022-12-31'))].copy()
    if args.ids:
        want = set(args.ids.split(','))
        docs = docs[docs.announcement_id.isin(want)]
    docs = docs.sample(frac=1.0, random_state=42)
    if args.limit:
        docs = docs.head(args.limit)
    out = f"{HERE}/{args.out_prefix}_raw.jsonl"
    cells_out = f"{HERE}/{args.out_prefix}_cells.jsonl.gz"
    fail = f"{HERE}/{args.out_prefix}_fail.jsonl"
    done = set()
    if os.path.exists(out):
        for line in open(out):
            try:
                done.add(str(json.loads(line)['announcement_id']))
            except Exception:
                pass
    todo = [r for _, r in docs.iterrows() if str(r.announcement_id) not in done]
    print(f"docs={len(docs)} done={len(done)} todo={len(todo)} workers={args.workers}", flush=True)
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
                                        ensure_ascii=False) + "\n")
                    ff.flush()
                    print("FAIL", aid, str(e)[:200], flush=True)
                n += 1
                if n % 50 == 0:
                    fout.flush(); fcell.flush()
                    el = time.time() - t0
                    print(f"{n}/{len(todo)} fail={nfail} elapsed={el:.0f}s "
                          f"rate={n/el:.2f}/s MB={nbytes/1e6:.0f} "
                          f"eta={(len(todo)-n)/(n/el)/60:.1f}min", flush=True)
    print(f"DONE n={n} fail={nfail} elapsed={time.time()-t0:.0f}s", flush=True)

if __name__ == '__main__':
    main()
