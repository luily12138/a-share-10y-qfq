import re, subprocess, tempfile, os

# field -> (statement, [aliases in priority order])
FIELDS = {
 'TOTAL_OPERATE_INCOME': ('income', ['营业总收入']),
 'OPERATE_INCOME': ('income', ['营业收入合计','营业收入']),
 'NETPROFIT': ('income', ['净利润']),
 'PARENT_NETPROFIT': ('income', ['归属于母公司股东的净利润','归属于母公司所有者的净利润','归属于母公司普通股股东的净利润','归属于母公司的净利润','归属于本行股东的净利润','归属于本公司股东的净利润','归属于本行普通股股东的净利润','归属于上市公司股东的净利润','归属于上市公司普通股股东的净利润','归属于母公司股东净利润','归属于：本行股东','归属于:本行股东','归属于本行普通股股东','归属于：母公司股东','归属于：本公司股东','归属于母公司普通股股东']),
 'TOTAL_ASSETS': ('balance', ['资产总计','资产总额','资产合计']),
 'TOTAL_LIABILITIES': ('balance', ['负债合计','负债总计','负债总额']),
 'TOTAL_PARENT_EQUITY': ('balance', ['归属于母公司所有者权益合计','归属于母公司股东权益合计','归属于母公司所有者权益（或','归属于母公司所有者权益','归属于母公司股东的权益合计','归属于母公司股东权益','归属于本行股东权益合计','归属于本公司股东权益合计','归属于：本行股东','归属于:本行股东','归属于：母公司股东','归属于：本公司股东']),
 'TOTAL_EQUITY': ('balance', ['所有者权益合计','股东权益合计','所有者权益（或股东权益）合计','所有者权益总计','股东权益总计']),
 'NETCASH_OPERATE': ('cashflow', ['经营活动产生的现金流量净额','经营活动产生的现金流量净','经营活动现金流量净额']),
 'CAPEX_CASH_PAID': ('cashflow', ['购建固定资产、无形资产和其他长期资产支付的现金','购建固定资产、无形资产和其它长期资产支付的现金','购建固定资产、无形资产和其他长期资产所支付的现金','购建固定资产、无形资产及其他长期资产支付的现金','购建固定资产、无形资产和其他长期资产支付现金','购置固定资产、无形资产和其他长期资产支付的现金']),
}
NUM_RE = re.compile(r'\(?-?\d{1,3}(?:,\d{3})+(?:\.\d+)?\)?|\(?-?\d+\.\d{2}\)?|\(?-?\d+\)?')
STMT_TITLES = [
    ('balance', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?合并(?:及公司|及母公司|和公司|及银行|及本行|及本公司|和银行)?资产负债表(?:和资产负债表)?(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('income', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?合并(?:年初[到至](?:本)?报告期末|本报告期)?(?:及公司|及母公司|和公司|及银行|及本行|及本公司|和银行)?利润表(?:和利润表)?(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('cashflow', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?合并(?:年初[到至](?:本)?报告期末|本报告期)?(?:及公司|及母公司|和公司|及银行|及本行|及本公司|和银行)?现金流量表(?:和现金流量表)?(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
]
BARE_TITLES = [
    ('balance', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?资产负债表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('income', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?利润表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('cashflow', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?现金流量表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
]
def _is_stmt_title(s):
    return any(p.search(s) for _, p in STMT_TITLES) or any(p.search(s) for _, p in BARE_TITLES)
# lines that end a consolidated statement section
END_RE = re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?(?:母公司|公司|银行|本行|本公司)(?:资产负债表|利润表|现金流量表)|(?:合并所有者权益变动表|合并股东权益变动表|母公司所有者权益变动表|母公司股东权益变动表|财务报表附注|合并财务报表附注|报表附注)')

def clean_label(s):
    s = re.sub(r'\s+', '', s)
    s = re.sub(r'^[一二三四五六七八九十]+、', '', s)
    s = re.sub(r'^（[一二三四五六七八九十]+）', '', s)
    s = re.sub(r'^\d+[.、]', '', s)
    for p in ['其中：','其中:','加：','加:','减：','减:']:
        if s.startswith(p): s = s[len(p):]
    return s

def parse_numbers(text):
    """numbers in text after label; skip note-reference-like small decimals when bigger present"""
    toks = []
    for m in NUM_RE.finditer(text):
        raw = m.group(0)
        neg = raw.startswith('(') and raw.endswith(')')
        v = float(raw.strip('()').replace(',', ''))
        if neg: v = -v
        toks.append((raw, v))
    if not toks:
        return None
    # If first token looks like a note ref (e.g. 6.2 / 5.1 with 1 decimal, or small int)
    # and a later token is a money-like number, skip ref tokens.
    # Money-like: contains comma, or 2 decimals, or abs>=10000. EPS is exception handled by caller flag.
    return toks

def first_value(text, is_eps=False, skip_money=0):
    toks = parse_numbers(text)
    if not toks:
        return None
    if is_eps:
        for raw, v in toks:
            if '.' in raw and abs(v) < 1000:
                return v
        return None
    seen = 0
    for raw, v in toks:
        if ',' in raw or re.search(r'\.\d{2}\)?$', raw) or abs(v) >= 10000:
            if seen < skip_money:
                seen += 1
                continue
            return v
    # only small/plain numbers: could be 0 or small amount in 万元 unit; take first
    # but skip a lone note-ref-like x.y (1 decimal) if it's the only token -> ambiguous, return None
    if len(toks) == 1 and re.fullmatch(r'\(?\d+\.\d\)?', toks[0][0]):
        return None
    return toks[0][1]

def detect_unit(lines, idx):
    # search +-8 lines around statement title
    scales = {'元':1,'千元':1000,'万元':10000,'百万元':1000000,'千万元':10000000,'亿元':100000000}
    # 1) explicit 单位：X / 金额单位为X
    for j in range(max(0, idx-3), min(len(lines), idx+9)):
        s = re.sub(r'\s+', '', lines[j])
        m = re.search(r'(?:单位|金额单位)[：:]?(?:均为|为)?(?:人民币)?(百万元|千万元|万元|千元|亿元|元)', s)
        if m:
            return scales[m.group(1)], m.group(1)
    # 2) 以人民币X列示 / 以X列示
    for j in range(max(0, idx-3), min(len(lines), idx+9)):
        s = re.sub(r'\s+', '', lines[j])
        m = re.search(r'以(?:人民币)?(百万元|千万元|万元|千元|亿元)列示', s)
        if m:
            return scales[m.group(1)], m.group(1)
    # 3) column header lines: 人民币 / 百万元 (separate lines, large SH issuers)
    for j in range(idx, min(len(lines), idx+9)):
        s = re.sub(r'\s+', '', lines[j])
        m = re.fullmatch(r'(?:人民币)?(百万元|千万元|万元|千元|亿元)(?:人民币)?(?:百万元|千万元|万元|千元|亿元)?', s)
        if m:
            return scales[m.group(1)], m.group(1)
        m = re.search(r'人民币(百万元|千万元|万元|千元|亿元)', s)
        if m and len(s) <= 20:
            return scales[m.group(1)], m.group(1)
    return None, None

def detect_period(lines, idx, stmt, default_period):
    # header date within next 8 lines: 2021年12月31日 / 2021年度 / 2021年1月1日至... / 2021年1-12月
    head = ''.join(re.sub(r'\s+','',l) for l in lines[idx:idx+9])
    m = re.search(r'(20\d\d)年(12月31日|9月30日|6月30日|3月31日)', head)
    if m:
        md = {'12月31日':'12-31','9月30日':'09-30','6月30日':'06-30','3月31日':'03-31'}[m.group(2)]
        return f"{m.group(1)}-{md}"
    m = re.search(r'(20\d\d)年1[-—至]12月', head)
    if m: return f"{m.group(1)}-12-31"
    m = re.search(r'(20\d\d)年1[-—至]9月', head)
    if m: return f"{m.group(1)}-09-30"
    m = re.search(r'(20\d\d)年1[-—至]6月', head)
    if m: return f"{m.group(1)}-06-30"
    m = re.search(r'(20\d\d)年1[-—至]3月', head)
    if m: return f"{m.group(1)}-03-31"
    m = re.search(r'(20\d\d)年度', head)
    if m and stmt in ('income','cashflow'):
        return f"{m.group(1)}-12-31"
    # chapter heading before (multi-period corrected statements): nearest preceding
    # heading like 一、2021年年度更正后的财务报表 / （一）2021年1-9月更正后的财务报表
    for j in range(idx-1, max(-1, idx-2500), -1):
        s = re.sub(r'\s+','',lines[j])
        if '更正' in s and '财务报表' in s and len(s) < 80:
            m = re.search(r'(20\d\d)年(1[-—]9月|1[-—]6月|1[-—]3月|年度|半年度|第一季度|第三季度|度)', s)
            if m:
                md = {'1-9月':'09-30','1—9月':'09-30','1-6月':'06-30','1—6月':'06-30','1-3月':'03-31','1—3月':'03-31',
                      '年度':'12-31','度':'12-31','半年度':'06-30','第一季度':'03-31','第三季度':'09-30'}[m.group(2)]
                return f"{m.group(1)}-{md}"
    for j in range(idx-1, max(-1, idx-40), -1):
        s = re.sub(r'\s+','',lines[j])
        m = re.search(r'(20\d\d)年(年度|半年度|第一季度|第三季度)', s)
        if m and ('更正' in s or '财务报表' in s or len(s) < 40):
            md = {'年度':'12-31','半年度':'06-30','第一季度':'03-31','第三季度':'09-30'}[m.group(2)]
            return f"{m.group(1)}-{md}"
    return default_period

def extract_text(text, default_period=None, expected_periods=None):
    """Return dict period -> {field: value, _unit, _statements_found, _raw:{field:line}}"""
    text = re.sub(r'(\d),\s+(\d{3}\b)', r'\1,\2', text)
    text = re.sub(r'(\d),\s+(\d{3}\b)', r'\1,\2', text)
    lines = text.splitlines()
    # find statement starts
    starts = []  # (idx, stmt, is_single_quarter)
    for i, line in enumerate(lines):
        s = re.sub(r'\s+', '', line)
        if len(s) > 60:
            continue
        for stmt, pat in STMT_TITLES + BARE_TITLES:
            if pat.search(s):
                # exclude TOC lines with page numbers dots
                if '....' in line or '…' in line:
                    continue
                single = '本报告期' in s and '年初' not in s
                starts.append((i, stmt, single, s))
                break
    # For each stmt type keep cumulative/non-single; if a period has both single+cumulative, cumulative wins (handled by ordering)
    results = {}
    for pos, (idx, stmt, single, title) in enumerate(starts):
        end = len(lines)
        for j in range(idx+1, min(len(lines), idx+400)):
            sj = re.sub(r'\s+', '', lines[j])
            if len(sj) <= 60 and END_RE.search(sj):
                end = j; break
            # next consolidated statement title also ends
            if j > idx+2 and len(sj) <= 60 and _is_stmt_title(sj):
                end = j; break
        period = detect_period(lines, idx, stmt, default_period)
        if period is None:
            continue
        if expected_periods is not None and period not in expected_periods:
            # periodic doc: comparative/other-period sections are not this version's period;
            # if detection disagrees but default is expected, trust default only when title is a main statement
            continue
        scale, unit = detect_unit(lines, idx)
        rec = results.setdefault(period, {'_raw': {}, '_stmts': set(), '_units': {}})
        if unit is None and rec['_units'].get(stmt):
            unit = rec['_units'][stmt]
            scale = {'元':1,'千元':1000,'万元':10000,'百万元':1000000,'千万元':10000000,'亿元':100000000}[unit]
        # combined single-quarter + cumulative columns in one table (common SH Q3):
        # header contains both 本报告期/3个月 and 年初..报告期末/9个月 -> cumulative is 3rd money column
        _head = ''.join(re.sub(r'\s+', '', l) for l in lines[idx:idx+25])
        skip_money = 2 if (stmt in ('income', 'cashflow') and
                           (('本报告期' in _head and '年初' in _head and '报告期末' in _head) or
                            ('3个月' in _head and ('9个月' in _head or '6个月' in _head)) or
                            (('7-9月' in _head or '7—9月' in _head) and ('1-9月' in _head or '1—9月' in _head)) or
                            (('4-6月' in _head or '4—6月' in _head) and ('1-6月' in _head or '1—6月' in _head)))) else 0
        # cumulative overrides single-quarter for income/cashflow
        if single and stmt in rec['_stmts']:
            continue
        if single:
            # mark tentative; will be overwritten if cumulative appears later (we clear fields of this stmt then)
            pass
        else:
            # clear any tentative single-quarter fields for this stmt
            for f, (st, _) in FIELDS.items():
                if st == stmt and f in rec and rec.get('_single_' + stmt):
                    del rec[f]; rec['_raw'].pop(f, None)
        rec['_stmts'].add(stmt)
        if single: rec['_single_' + stmt] = True
        else: rec.pop('_single_' + stmt, None)
        if unit is not None or stmt not in rec['_units']:
            rec['_units'][stmt] = unit
        section = lines[idx:end]
        # build candidate lines incl joined-with-next for broken labels
        cand = []
        for k, line in enumerate(section):
            cand.append(line)
            if k+1 < len(section):
                cand.append(line.rstrip() + section[k+1].strip())
        cand = [re.sub(r'（使用）|\(使用\)|╱|/', '', c) for c in cand]
        for field, (st, aliases) in FIELDS.items():
            if st != stmt or field in rec:
                continue
            for alias in aliases:
                found = None
                for line in cand:
                    # label must appear; take text after alias
                    pos_a = line.find(alias)
                    if pos_a < 0:
                        # try space-insensitive: remove spaces then search (numbers keep)
                        nospace = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', line)
                        pos_a = nospace.find(alias)
                        if pos_a < 0:
                            continue
                        line2 = nospace
                    else:
                        line2 = line
                    before = clean_label(line2[:pos_a]).strip('()-—·. ')
                    # before must be only numbering/其中/加/减 (stripped by clean_label);
                    # any remaining label chars mean a different item (e.g. 流动负债合计 vs 负债合计)
                    if before:
                        continue
                    after = line2[pos_a+len(alias):]
                    # reject if after starts with more label chars making a different item
                    # e.g. 营业收入 vs 营业收入增长率; 净利润 vs 净利润率; 固定资产 vs 固定资产清理/净额 handled: allow （...） notes
                    a_strip = after.lstrip()
                    if a_strip and a_strip[0] not in '0123456789-－（(：: ' and not a_strip.startswith('（净') and not a_strip.startswith('(净亏损') and not a_strip.startswith('（亏损') and not a_strip.startswith('（元'):
                        # allow 附注/注 markers? otherwise different label
                        if not a_strip.startswith('附注') and not re.match(r'^[一二三四五六七八九十]+、', a_strip):
                            continue
                    v = first_value(after, is_eps=(field == 'BASIC_EPS'), skip_money=skip_money)
                    if v is None:
                        continue
                    if field != 'BASIC_EPS' and scale:
                        v = v * scale
                    found = (v, line.strip())
                    break
                if found is not None:
                    if found[0] is not None:
                        rec[field] = found[0]
                        rec['_raw'][field] = found[1][:300]
                    break

    # Wrapped-label fallback (mainly CAPEX long label split across lines,
    # value may sit on first or second fragment line). Re-scan sections.
    for pos, (idx, stmt, single, title) in enumerate(starts):
        end = len(lines)
        for j in range(idx+1, min(len(lines), idx+400)):
            sj = re.sub(r'\s+', '', lines[j])
            if len(sj) <= 60 and END_RE.search(sj):
                end = j; break
            if j > idx+2 and len(sj) <= 60 and _is_stmt_title(sj):
                end = j; break
        period = detect_period(lines, idx, stmt, default_period)
        if period is None or period not in results:
            continue
        if expected_periods is not None and period not in expected_periods:
            continue
        rec = results[period]
        if single and rec.get('_single_' + stmt) is not True and stmt in rec['_stmts']:
            continue
        scale, unit = detect_unit(lines, idx)
        if unit is None and rec['_units'].get(stmt):
            unit = rec['_units'][stmt]
            scale = {'元':1,'千元':1000,'万元':10000,'百万元':1000000,'千万元':10000000,'亿元':100000000}[unit]
        _head = ''.join(re.sub(r'\s+', '', l) for l in lines[idx:idx+25])
        skip_money = 2 if (stmt in ('income', 'cashflow') and
                           (('本报告期' in _head and '年初' in _head and '报告期末' in _head) or
                            ('3个月' in _head and ('9个月' in _head or '6个月' in _head)) or
                            (('7-9月' in _head or '7—9月' in _head) and ('1-9月' in _head or '1—9月' in _head)) or
                            (('4-6月' in _head or '4—6月' in _head) and ('1-6月' in _head or '1—6月' in _head)))) else 0
        section = lines[idx:end]
        for field, (st, aliases) in FIELDS.items():
            if st != stmt or field in rec:
                continue
            for alias in aliases:
                done = False
                for k, line in enumerate(section):
                    nospace = re.sub(r'\s+', '', line)
                    # fragment: line (after numbering) is a proper prefix of alias, len>=6
                    frag = re.sub(r'[\d,\.\(\)\-]+$', '', clean_label(nospace))
                    if len(frag) < 6 or not alias.startswith(frag) or frag == alias:
                        continue
                    # numbers on fragment line itself (right-hand columns)
                    v = first_value(re.sub(r'^\s*\d+[.、]', '', line), skip_money=skip_money)
                    raw = line.strip()
                    if v is None and k + 1 < len(section):
                        nxt = section[k+1]
                        nxt_ns = re.sub(r'\s+', '', nxt)
                        rest = alias[len(frag):]
                        if rest in nxt_ns:
                            v = first_value(nxt_ns[nxt_ns.find(rest)+len(rest):], skip_money=skip_money)
                            raw = (line.strip() + ' ' + nxt.strip())
                        elif re.search(r'\d', nxt):
                            v = first_value(nxt, skip_money=skip_money)
                            raw = (line.strip() + ' ' + nxt.strip())
                    if v is not None:
                        if scale:
                            v = v * scale
                        rec[field] = v
                        rec['_raw'][field] = raw[:300]
                        done = True
                        break
                if done:
                    break
        # capex presented in parentheses (banks/insurers) = cash paid, store positive
        if stmt == 'cashflow' and rec.get('CAPEX_CASH_PAID') is not None and rec['CAPEX_CASH_PAID'] < 0:
            rec['CAPEX_CASH_PAID'] = abs(rec['CAPEX_CASH_PAID'])
    for period, rec in results.items():
        rec['_stmts'] = sorted(rec['_stmts'])
    return results

def extract_pdf_bytes(pdf_bytes, default_period=None, expected_periods=None):
    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=True) as f:
        f.write(pdf_bytes); f.flush()
        out = subprocess.run(['pdftotext', '-layout', f.name, '-'],
                             capture_output=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(f"pdftotext rc={out.returncode} {out.stderr[:200]}")
    text = out.stdout.decode('utf-8', errors='replace')
    return extract_text(text, default_period, expected_periods), len(text)
