"""Batch1: stream cninfo PDFs, extract core consolidated fields, discard PDF.
Resume-safe: appends JSONL keyed by announcement_id; rerun skips done ids.
Only writes inside this directory.
"""
import pandas as pd, json, requests, time, random, os, sys, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdf_extract_core import extract_pdf_bytes, FIELDS
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "/home/hatch/workspace/a-share-unadjusted"
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": "http://www.cninfo.com.cn/new/disclosure"}

def select_docs(idx, codes=None, periods=None):
    d = idx.copy()
    if codes is not None:
        d = d[d.code.isin(codes)]
    if periods is not None:
        d = d[d.report_period.isin(periods)]
    per = d[(d.doc_type.isin(['定期报告', '修订'])) & (~d.is_summary) & (~d.is_english)].copy()
    per['pref'] = [(0 if '全文' in str(s) else 2 if '正文' in str(s) else 1) + (10 if 'H股' in str(t) else 0)
                   for s, t in zip(per.doc_subtype, per.title)]
    per = per.sort_values(['code', 'report_period', 'announcement_date', 'is_cancelled', 'is_updated', 'pref'])
    per = per.drop_duplicates(['code', 'report_period', 'announcement_date', 'is_cancelled', 'is_updated'], keep='first')
    cor = d[(d.doc_type == '更正') & (d.financial_relevant) & (~d.is_english)].copy()
    return pd.concat([per, cor]).sort_values(['code', 'announcement_date', 'announcement_id'])

def version_type(r):
    t = str(r.title)
    if r.doc_type == '更正':
        return '更正后报表' if ('更正后' in t and ('报表' in t or '财务' in t)) else '更正公告'
    if '已取消' in t or '取消' in t:
        return '原始(已取消)'
    if '更新后' in t or '修订' in t or r.doc_type == '修订':
        return '更新后/修订版'
    return '原始'

def process(r):
    last = None
    for attempt in range(3):
        try:
            resp = requests.get(r.url, headers=HEAD, timeout=(10, 60), stream=True)
            resp.raise_for_status()
            chunks, total, t_end = [], 0, time.time() + 180
            for chunk in resp.iter_content(262144):
                chunks.append(chunk); total += len(chunk)
                if time.time() > t_end:
                    raise RuntimeError('download deadline 180s')
            pdf = b''.join(chunks)
            if pdf[:4] != b'%PDF':
                raise RuntimeError(f"not pdf head={pdf[:20]!r}")
            break
        except Exception as e:
            last = e
            time.sleep([2, 5, 10][attempt] + random.random())
    else:
        raise last
    vt = version_type(r)
    if r.doc_type in ('定期报告', '修订'):
        res, ntext = extract_pdf_bytes(pdf, default_period=r.report_period, expected_periods={r.report_period})
    else:
        # correction docs may contain several periods; keep 2016-2022 only
        res, ntext = extract_pdf_bytes(pdf, default_period=None, expected_periods=None)
    rows = []
    for period in sorted(res or {}):
        if period < '2016-01-01' or period > '2022-12-31':
            continue
        rec = res[period]
        row = {'code': r.code, 'name': r['name'], 'exchange': r.exchange, 'board': r.board,
               'report_period': period, 'announcement_date': r.announcement_date,
               'announcement_id': str(r.announcement_id), 'title': r.title, 'url': r.url,
               'doc_type': r.doc_type, 'doc_subtype': None if pd.isna(r.doc_subtype) else r.doc_subtype,
               'version_type': vt, 'is_cancelled': bool(r.is_cancelled), 'is_updated': bool(r.is_updated),
               'pdf_bytes': len(pdf), 'text_chars': ntext,
               'statements_found': ';'.join(rec.get('_stmts', [])),
               'units': json.dumps(rec.get('_units', {}), ensure_ascii=False),
               'extract_status': 'ok' if rec.get('_stmts') else 'no_statement',
               'value_basis': 'original_pdf_extracted_cninfo'}
        for f in FIELDS:
            row[f] = rec.get(f)
        row['field_fill_count'] = sum(1 for f in FIELDS if rec.get(f) is not None)
        row['raw_lines'] = json.dumps(rec.get('_raw', {}), ensure_ascii=False)
        rows.append(row)
    if not rows:
        row = {'code': r.code, 'name': r['name'], 'exchange': r.exchange, 'board': r.board,
               'report_period': r.report_period, 'announcement_date': r.announcement_date,
               'announcement_id': str(r.announcement_id), 'title': r.title, 'url': r.url,
               'doc_type': r.doc_type, 'doc_subtype': None if pd.isna(r.doc_subtype) else r.doc_subtype,
               'version_type': vt, 'is_cancelled': bool(r.is_cancelled), 'is_updated': bool(r.is_updated),
               'pdf_bytes': len(pdf), 'text_chars': ntext, 'statements_found': '', 'units': '{}',
               'extract_status': 'no_consolidated_statements_found', 'field_fill_count': 0,
               'value_basis': 'original_pdf_extracted_cninfo', 'raw_lines': '{}'}
        for f in FIELDS:
            row[f] = None
        rows.append(row)
    return rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['probe', 'batch1'], default='batch1')
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--n-companies', type=int, default=60)
    ap.add_argument('--offset', type=int, default=0)
    args = ap.parse_args()
    idx = pd.read_parquet(f"{BASE}/p1/announcement_index.parquet")
    pilot = set(pd.read_csv(f"{BASE}/p1/pilot_companies.csv", dtype=str).code)
    if args.mode == 'probe':
        # stratified probe: pilot failures + random non-pilot docs across years/exchanges
        codes = sorted([c for c in idx.code.unique() if c not in pilot])[:500]
        docs = select_docs(idx, codes=codes)
        docs = docs[docs.report_period.between('2016-01-01', '2022-12-31')]
        probe = docs.sample(n=min(120, len(docs)), random_state=42)
        # add known pilot hard cases
        hard = select_docs(idx, codes=['000534', '002767', '601628', '601939', '601398'])
        hard = hard[hard.report_period.isin(['2016-12-31', '2020-12-31'])]
        docs = pd.concat([probe, hard]).drop_duplicates('announcement_id')
        out_name, fail_name = 'probe_raw.jsonl', 'probe_fail.jsonl'
    else:
        # Deterministic universe ordering: SZ and SH sorted by code, interleaved,
        # pilot excluded. Batch1 = first N; later batches use --offset to continue.
        meta = idx.drop_duplicates('code').set_index('code')
        sz = sorted([c for c in idx.code.unique() if c not in pilot and meta.loc[c, 'exchange'] == 'SZ'])
        sh = sorted([c for c in idx.code.unique() if c not in pilot and meta.loc[c, 'exchange'] == 'SH'])
        ordered = []
        for i in range(max(len(sz), len(sh))):
            if i < len(sz): ordered.append(sz[i])
            if i < len(sh): ordered.append(sh[i])
        codes = ordered[args.offset:args.offset + args.n_companies]
        docs = select_docs(idx, codes=codes)
        docs = docs[docs.report_period.between('2016-01-01', '2022-12-31')]
        docs.to_csv(f"{HERE}/batch1_docs.csv", index=False)
        pd.DataFrame({'code': codes,
                      'name': [meta.loc[c, 'name'] for c in codes],
                      'exchange': [meta.loc[c, 'exchange'] for c in codes],
                      'board': [meta.loc[c, 'board'] for c in codes]}).to_csv(
            f"{HERE}/batch1_companies.csv", index=False)
        out_name, fail_name = 'batch1_raw.jsonl', 'batch1_fail.jsonl'
    if args.limit:
        docs = docs.head(args.limit)
    print(f"mode={args.mode} docs={len(docs)} codes={docs.code.nunique()} "
          f"by_type={docs.doc_type.value_counts().to_dict()} size_MB={docs.adjunct_size_kb.sum()/1024:.0f}", flush=True)
    out, fail = f"{HERE}/{out_name}", f"{HERE}/{fail_name}"
    done = set()
    if os.path.exists(out):
        for line in open(out):
            try:
                done.add(str(json.loads(line)['announcement_id']))
            except Exception:
                pass
    docs = docs.sample(frac=1.0, random_state=42)  # deterministic shuffle: partial progress stays representative
    todo = [r for _, r in docs.iterrows() if str(r.announcement_id) not in done]
    print(f"done={len(done)} todo={len(todo)} workers={args.workers}", flush=True)
    t0, n, nfail = time.time(), 0, 0
    with open(out, 'a') as fout, open(fail, 'a') as ff:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(process, r): str(r.announcement_id) for r in todo}
            for fut in as_completed(futs):
                aid = futs[fut]
                try:
                    for row in fut.result():
                        fout.write(json.dumps(row, ensure_ascii=False) + "\n")
                except Exception as e:
                    nfail += 1
                    ff.write(json.dumps({'announcement_id': aid, 'error': str(e)[:500]}, ensure_ascii=False) + "\n")
                    ff.flush()
                    print("FAIL", aid, str(e)[:200], flush=True)
                n += 1
                if n % 100 == 0:
                    fout.flush()
                    el = time.time() - t0
                    print(f"{n}/{len(todo)} fail={nfail} elapsed={el:.0f}s rate={n/el:.2f}/s eta={(len(todo)-n)/(n/el)/60:.1f}min", flush=True)
    print(f"DONE n={n} fail={nfail} elapsed={time.time()-t0:.0f}s", flush=True)

if __name__ == '__main__':
    main()
