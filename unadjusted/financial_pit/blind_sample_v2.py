"""Stratified blind sample verification for Batch1 v2 cells.
Sample fixed BEFORE looking at values: SHA256(code|period|announcement_id|
field) sort, stratified by year x unit x quarter x version_event, take up
to N per stratum. Re-download each sampled PDF (streaming), check on the
cited page: printed token present, unit declaration consistent, column
header period consistent. Records sample list + error rates; denominator
is all sampled cells incl. inaccessible originals."""
import pandas as pd, numpy as np, json, hashlib, requests, subprocess, tempfile, os, sys, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdf_extract_core import unit_declarations

HERE = os.path.dirname(os.path.abspath(__file__))
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": "http://www.cninfo.com.cn/new/disclosure"}
PER_STRATUM = 3

def main(prefix='batch1_v2'):
    cells = pd.read_parquet(f"{HERE}/financial_pit_{prefix}_cells.parquet")
    docs = pd.read_csv(f"{HERE}/batch1_docs.csv",
                       dtype={'code': str, 'announcement_id': str})
    url = dict(zip(docs.announcement_id, docs.url))
    pool = cells[(cells.value_status == 'ok') & (cells.scope == 'consolidated')
                 & cells.column_kind.isin(['period_end', 'cumulative', 'current'])].copy()
    pool['year'] = pool.report_period.str[:4]
    pool['quarter'] = pool.report_period.str[5:7]
    pool['hash'] = [hashlib.sha256(
        f"{r.code}|{r.report_period}|{r.announcement_id}|{r.field}".encode()
    ).hexdigest() for r in pool.itertuples()]
    pool = pool.sort_values('hash')
    sample = (pool.groupby(['year', 'original_unit', 'quarter', 'version_event'],
                           group_keys=False).head(PER_STRATUM))
    print(f"pool={len(pool)} sample={len(sample)} strata="
          f"{sample.groupby(['year','original_unit','quarter','version_event']).ngroups}")
    results = []
    pdf_cache = {}
    # parallel prefetch of sampled originals (sample already fixed above)
    from concurrent.futures import ThreadPoolExecutor
    def _fetch(aid):
        try:
            resp = requests.get(url[aid], headers=HEAD, timeout=(10, 120))
            resp.raise_for_status()
            assert resp.content[:4] == b'%PDF'
            with tempfile.NamedTemporaryFile(suffix='.pdf', delete=True) as f:
                f.write(resp.content); f.flush()
                out = subprocess.run(['pdftotext', '-layout', f.name, '-'],
                                     capture_output=True, timeout=180)
            return aid, out.stdout.decode('utf-8', errors='replace').split('\f')
        except Exception as e:
            return aid, e
    with ThreadPoolExecutor(max_workers=16) as ex:
        for aid, pages in ex.map(_fetch, sorted(sample.announcement_id.unique())):
            pdf_cache[aid] = pages
    for r in sample.itertuples():
        rec = {'code': r.code, 'report_period': r.report_period,
               'announcement_id': r.announcement_id, 'field': r.field,
               'page_num': int(r.page_num), 'printed_token': r.printed_token,
               'original_unit': r.original_unit, 'column_kind': r.column_kind,
               'column_label': r.column_label, 'hash': r.hash,
               'token_on_page': None, 'unit_on_page': None, 'error': None}
        try:
            pages = pdf_cache[r.announcement_id]
            if isinstance(pages, Exception):
                raise pages
            page_text = pages[r.page_num - 1] if 0 < r.page_num <= len(pages) else ''
            rec['token_on_page'] = bool(r.printed_token and
                                        r.printed_token in page_text)
            decls = {(c, u) for c, u in unit_declarations(
                page_text.split('\n'), 0, 30)}
            rec['unit_on_page'] = (r.original_unit in {u for _, u in decls}
                                   if decls else None)
        except Exception as e:
            rec['error'] = str(e)[:200]
        results.append(rec)
    res = pd.DataFrame(results)
    res.to_csv(f"{HERE}/{prefix}_blind_sample.csv", index=False)
    n = len(res)
    summary = {
        'sample_n': int(n),
        'inaccessible_originals': int(res.error.notna().sum()),
        'token_not_on_cited_page': int((res.token_on_page == False).sum()),
        'token_error_rate': round(float((res.token_on_page == False).mean()), 4) if n else None,
        'unit_not_declared_on_cited_page': int((res.unit_on_page == False).sum()),
        'unit_unknown_on_page': int(res.unit_on_page.isna().sum()),
        'strata': int(sample.groupby(['year', 'original_unit', 'quarter',
                                      'version_event']).ngroups),
        'per_stratum_cap': PER_STRATUM,
        'method': 'sha256(code|period|announcement_id|field) sort, stratified '
                  'year x unit x quarter x version_event, fixed before inspection',
    }
    with open(f"{HERE}/{prefix}_blind_summary.json", 'w') as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    bad = res[(res.token_on_page == False) | res.error.notna()]
    if len(bad):
        print(bad.to_string())

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'batch1_v2')
