"""Financial statement PDF extractor v2 (Batch1 audit fix, 2026-12-31).

Correctness rules (MUSE_FIX P0-1..P0-4):
- Unit is bound to every printed cell. Cells are staged as printed tokens and
  converted exactly once at finalize time, so a unit confirmed on a later
  continuation page retroactively scales earlier staged cells of the same
  continuous table. Unknown/conflicting unit or non-CNY currency -> value_yuan
  is None (never treat the printed number as yuan, never guess an FX rate or
  a scale multiplier).
- Column choice is by physical column (visual x position in pdftotext
  -layout output) plus header meaning. 0 / dash / blank occupy their column
  and never shift later columns. Unclassifiable multi-column headers -> None,
  never fall back to the first column.
- Every extracted number is also emitted as a long-table cell with page,
  table, row/column labels, printed token, original unit, currency, scale,
  adjustment basis and version event, so value_yuan can be recomputed as
  printed_value * scale_to_cny exactly once.
- Correction notices are split by affected report period and before/after
  basis; comparative/opening columns are never mistaken for the report
  period. No complete statement is fabricated from a partial correction.
"""
import re, subprocess, tempfile, unicodedata, hashlib
from datetime import date, timedelta

# field -> (statement, [aliases in priority order])
FIELDS = {
 'TOTAL_OPERATE_INCOME': ('income', ['营业总收入']),
 'OPERATE_INCOME': ('income', ['营业收入合计', '营业收入']),
 'TOTAL_PROFIT': ('income', ['利润总额']),
 'INCOME_TAX': ('income', ['所得税费用']),
 'NETPROFIT': ('income', ['净利润']),
 'PARENT_NETPROFIT': ('income', ['归属于母公司股东的净利润', '归属于母公司所有者的净利润',
    '归属于母公司普通股股东的净利润', '归属于母公司的净利润', '归属于本行股东的净利润',
    '归属于本公司股东的净利润', '归属于本行普通股股东的净利润', '归属于上市公司股东的净利润',
    '归属于上市公司普通股股东的净利润', '归属于母公司股东净利润', '归属于母公司所有者的净利润',
    '归属于：本行股东', '归属于:本行股东', '归属于本行普通股股东', '归属于：母公司股东',
    '归属于：本公司股东', '归属于母公司普通股股东', '母公司股东的净利润']),
 'PARENT_NETPROFIT_DEDUCTED': ('indicator', ['扣除非经常性损益后归属于母公司股东的净利润',
    '扣除非经常性损益后归属于上市公司股东的净利润', '扣除非经常性损益后的归属于母公司股东的净利润',
    '扣除非经常性损益后归属于母公司所有者的净利润', '扣除非经常性损益后归属于普通股股东的净利润',
    '归属于上市公司股东的扣除非经常性损益的净利润', '归属于母公司股东的扣除非经常性损益的净利润', '扣除非经常性损益后的净利润',
    '扣除非经常性损益后归属于公司股东的净利润', '扣除非经常性损益后归属于公司普通股股东的净利润',
    '扣除非经常性损益后归属于普通股股东的净利润', '扣除非经常性损益后归属于本公司股东的净利润',
    '归属于母公司股东的扣除非经常性损益后的净利润', '归属于上市公司股东的扣除非经常性损益后的净利润',
    '归属于公司股东的扣除非经常性损益后的净利润']),
 'TOTAL_ASSETS': ('balance', ['资产总计', '资产总额', '资产合计', '总资产']),
 'TOTAL_LIABILITIES': ('balance', ['负债合计', '负债总计', '负债总额', '总负债']),
 'TOTAL_PARENT_EQUITY': ('balance', ['归属于母公司所有者权益合计', '归属于母公司股东权益合计',
    '归属于母公司所有者权益（或', '归属于母公司所有者权益', '归属于母公司股东的权益合计',
    '归属于母公司股东权益', '归属于本行股东权益合计', '归属于本公司股东权益合计',
    '归属于上市公司股东的净资产', '归属于母公司股东的净资产', '归属于母公司股东权益',
    '归属于：本行股东', '归属于:本行股东', '归属于：母公司股东', '归属于：本公司股东']),
 'TOTAL_EQUITY': ('balance', ['所有者权益合计', '股东权益合计', '所有者权益（或股东权益）合计',
    '所有者权益总计', '股东权益总计', '所有者权益（或股东权益）总计']),
 # INVENTORY: exact-label match only (see _alias_match): '存货跌价准备' /
 # '存货周转率' etc. are rejected because the char after the alias is not a
 # digit/dash/paren. Banks have no 存货 row -> field absent (NA), never 0.
 'INVENTORY': ('balance', ['存货']),
 # TOTAL_SHARES is the balance-sheet share-capital AMOUNT in yuan
 # (实收资本（或股本）/股本/实收资本), NOT an independently verified share
 # count: it equals the share count only when par value is 1 yuan/share.
 # Alias order matters: the long form first; '股本溢价' is rejected by
 # _alias_match (char after 股本 is 溢), and the equity-change-statement
 # header row is outside the balance section (END_RE). Parent-company
 # balance sheets are scope='parent' cells and never feed the wide view.
 'TOTAL_SHARES': ('balance', ['实收资本（或股本）', '股本', '实收资本']),
 'NOTES_PAYABLE': ('balance', ['应付票据']),
 'ACCOUNTS_PAYABLE': ('balance', ['应付账款']),
 'NOTES_ACCOUNTS_PAYABLE': ('balance', ['应付票据及应付账款', '应付票据和应付账款']),
 'ADVANCE_RECEIPTS': ('balance', ['预收款项', '预收账款']),
 'CONTRACT_LIABILITIES': ('balance', ['合同负债']),
 'NETCASH_OPERATE': ('cashflow', ['经营活动产生的现金流量净额', '经营活动产生的现金流量净',
    '经营活动现金流量净额']),
 'OPERATE_CASH_INFLOW': ('cashflow', ['经营活动现金流入小计']),
 'OPERATE_CASH_OUTFLOW': ('cashflow', ['经营活动现金流出小计']),
 'SALES_CASH_RECEIVED': ('cashflow', ['销售商品、提供劳务收到的现金', '销售商品和提供劳务收到的现金',
    '销售商品、提供劳务收到的款项']),
 'OTHER_OPERATE_CASH_RECEIVED': ('cashflow', ['收到其他与经营活动有关的现金']),
 'OTHER_OPERATE_CASH_PAID': ('cashflow', ['支付其他与经营活动有关的现金']),
 'CAPEX_CASH_PAID': ('cashflow', ['购建固定资产、无形资产和其他长期资产支付的现金',
    '购建固定资产、无形资产和其它长期资产支付的现金', '购建固定资产、无形资产和其他长期资产所支付的现金',
    '购建固定资产、无形资产及其他长期资产支付的现金', '购建固定资产、无形资产和其他长期资产支付现金',
    '购置固定资产、无形资产和其他长期资产支付的现金']),
}
# per-field caveat flags stamped on every cell of the field at finalize
FIELD_FLAGS = {
 # share-capital amount in yuan; == share count only at 1 yuan par value,
 # not an independently verified total share count
 'TOTAL_SHARES': 'share_capital_amount_yuan_not_verified_share_count',
}
# summary/indicator rows that may carry prior adjusted/unadjusted columns
INDICATOR_FIELDS = ['PARENT_NETPROFIT_DEDUCTED', 'PARENT_NETPROFIT', 'NETCASH_OPERATE',
                    'TOTAL_ASSETS', 'TOTAL_PARENT_EQUITY', 'OPERATE_INCOME', 'TOTAL_OPERATE_INCOME']

UNIT_SCALES = {'元': 1, '千元': 1000, '万元': 10000, '十万元': 100000, '百万元': 1000000,
               '千万元': 10000000, '亿元': 100000000}
CURRENCIES = {'人民币': 'CNY', '美元': 'USD', '港元': 'HKD', '港币': 'HKD', '欧元': 'EUR',
              '英镑': 'GBP', '日元': 'JPY'}
_UNIT_ALT = '百万元|千万元|十万元|万元|千元|亿元|元'
_CUR_ALT = '人民币|美元|港元|港币|欧元|英镑|日元'

STMT_TITLES = [
    ('balance', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?合并(?:及公司|及母公司|和公司|及银行|及本行|及本公司|和银行)?资产负债表(?:和资产负债表)?(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('income', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?合并(?:年初[到至](?:本)?报告期末|本报告期)?(?:及公司|及母公司|和公司|及银行|及本行|及本公司|和银行)?利润表(?:和利润表)?(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('cashflow', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?合并(?:年初[到至](?:本)?报告期末|本报告期)?(?:及公司|及母公司|和公司|及银行|及本行|及本公司|和银行)?现金流量表(?:和现金流量表)?(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
]
PARENT_TITLES = [
    ('balance', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?(?:母公司|公司|银行|本行|本公司)资产负债表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('income', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?(?:母公司|公司|银行|本行|本公司)利润表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('cashflow', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?(?:（[一二三四五六七八九十]+）)?(?:20\d\d年(?:\d+月\d+日|度))?(?:母公司|公司|银行|本行|本公司)现金流量表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
]
BARE_TITLES = [
    ('balance', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?资产负债表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('income', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?利润表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
    ('cashflow', re.compile(r'^(?:\d+[.、])?(?:[一二三四五六七八九十]+、)?现金流量表(?:（续）|\(续\))?(?:单位[：:].*|编制单位[：:].*)?$')),
]
INDICATOR_TITLE = re.compile(r'主要会计数据和财务指标|主要财务数据和指标|主要财务指标|主要会计数据|主要财务数据')
END_RE = re.compile(r'(?:合并所有者权益变动表|合并股东权益变动表|母公司所有者权益变动表|母公司股东权益变动表|财务报表附注|合并财务报表附注|报表附注)')

# ---------------------------------------------------------------- utilities
def _vw(s):
    """Visual width: CJK/fullwidth chars occupy 2 layout columns."""
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in s)

def _vx(line, char_idx):
    return _vw(line[:char_idx])

def clean_label(s):
    s = re.sub(r'\s+', '', s)
    s = re.sub(r'^[一二三四五六七八九十]+、', '', s)
    s = re.sub(r'^（[一二三四五六七八九十]+）', '', s)
    s = re.sub(r'^\d+[.、]', '', s)
    for p in ['其中：', '其中:', '加：', '加:', '减：', '减:']:
        if s.startswith(p):
            s = s[len(p):]
    return s

NUM_RE = re.compile(r'\(?-?\d{1,3}(?:,\d{3})+(?:\.\d+)?\)?%?|\(?-?\d+\.\d+\)?%?|\(?-?\d+\)?%?')
DASH_RE = re.compile(r'(?<![\d\-—–])(?:—{1,2}|–{1,2}|-{1,2}|－{1,2})(?![\d\-—–])')

def parse_token_value(raw):
    neg = raw.startswith('(') and raw.rstrip('%').endswith(')')
    v = float(raw.strip('()%').replace(',', ''))
    return -v if neg else v

def row_tokens(line):
    """All numeric/dash tokens with visual x positions. 0 and dash are real
    column occupants and are never dropped."""
    toks = []
    for m in NUM_RE.finditer(line):
        raw = m.group(0)
        # a lone '-' sign is handled by DASH_RE; NUM_RE needs digits
        toks.append({'raw': raw, 'value': parse_token_value(raw),
                     'x0': _vx(line, m.start()), 'x1': _vx(line, m.end()),
                     'is_percent': raw.endswith('%'), 'is_dash': False})
    for m in DASH_RE.finditer(line):
        # skip dashes that are part of a label range like 1-9 or negative sign
        toks.append({'raw': m.group(0), 'value': None,
                     'x0': _vx(line, m.start()), 'x1': _vx(line, m.end()),
                     'is_percent': False, 'is_dash': True})
    toks.sort(key=lambda t: t['x0'])
    # drop dash tokens overlapping a number (negative sign already consumed)
    out = []
    for t in toks:
        if t['is_dash'] and any(not o['is_dash'] and o['x0'] <= t['x0'] < o['x1'] for o in toks):
            continue
        out.append(t)
    return out

def parse_numbers(text):
    toks = [(t['raw'], t['value']) for t in row_tokens(text) if not t['is_dash']]
    return toks or None

def first_value(text, is_eps=False, skip_money=0):
    """Legacy helper kept for compatibility. Counts EVERY numeric token
    (including 0 and small integers) as a column occupant; the physical
    column selector below is what extraction actually uses."""
    toks = [t for t in row_tokens(text) if not t['is_percent']]
    nums = [t for t in toks if not t['is_dash']]
    if is_eps:
        for t in nums:
            if '.' in t['raw'] and abs(t['value']) < 1000:
                return t['value']
        return None
    if skip_money >= len(toks):
        return None
    t = toks[skip_money]
    return None if t['is_dash'] else t['value']

# ---------------------------------------------------------------- unit binding
def unit_declarations(lines, lo, hi):
    """All explicit unit declarations in lines[lo:hi] as (currency, unit_word).
    Handles 单位：人民币百万元 / 单位：百万元 币种：人民币 / 以人民币千元列示 /
    per-column headers 人民币 / 百万元 repeated across columns."""
    decls = []
    for j in range(max(0, lo), min(len(lines), hi)):
        s = re.sub(r'\s+', '', lines[j])
        for m in re.finditer(r'(?:单位|金额单位)[：:]?(?:均为|为)?(' + _CUR_ALT + r')?(' + _UNIT_ALT + r')', s):
            cur = CURRENCIES.get(m.group(1)) if m.group(1) else None
            decls.append((cur, m.group(2)))
        m = re.search(r'币种[：:](' + _CUR_ALT + r')', s)
        if m and decls:
            decls = [(CURRENCIES[m.group(1)] if c is None else c, u) for c, u in decls]
        for m in re.finditer(r'以(' + _CUR_ALT + r')?(' + _UNIT_ALT + r')列示', s):
            decls.append((CURRENCIES.get(m.group(1)) if m.group(1) else None, m.group(2)))
        # per-column header: line made only of currency/unit words repeated
        if re.fullmatch(r'(?:(?:' + _CUR_ALT + r')?(?:' + _UNIT_ALT + r'))+', s) and len(s) <= 40:
            for m in re.finditer(r'(' + _CUR_ALT + r')?(' + _UNIT_ALT + r')', s):
                decls.append((CURRENCIES.get(m.group(1)) if m.group(1) else None, m.group(2)))
        # currency-only header line directly above a unit-only line (600028)
        if re.fullmatch(r'(?:' + _CUR_ALT + r')+', s) and j + 1 < len(lines):
            s2 = re.sub(r'\s+', '', lines[j + 1])
            if re.fullmatch(r'(?:' + _UNIT_ALT + r')+', s2):
                cur = CURRENCIES[re.search(_CUR_ALT, s).group(0)]
                for m in re.finditer(_UNIT_ALT, s2):
                    decls.append((cur, m.group(0)))
    # normalise: missing currency next to a known currency in same block
    known = {c for c, _ in decls if c}
    if len(known) == 1:
        decls = [(c or next(iter(known)), u) for c, u in decls]
    return decls

def detect_unit(lines, idx):
    decls = unit_declarations(lines, idx - 3, idx + 12)
    uniq = {(c, u) for c, u in decls}
    if len(uniq) == 1:
        cur, unit = next(iter(uniq))
        return (UNIT_SCALES[unit] if cur in (None, 'CNY') else None), unit
    return None, None

# ---------------------------------------------------------------- periods
def detect_period(lines, idx, stmt, default_period):
    head = ''.join(re.sub(r'\s+', '', l) for l in lines[idx:idx + 9])
    m = re.search(r'(20\d\d)年(12月31日|9月30日|6月30日|3月31日)', head)
    if m:
        md = {'12月31日': '12-31', '9月30日': '09-30', '6月30日': '06-30', '3月31日': '03-31'}[m.group(2)]
        return f"{m.group(1)}-{md}"
    for pat, md in [(r'(20\d\d)年1[-—至]12月', '12-31'), (r'(20\d\d)年1[-—至]9月', '09-30'),
                    (r'(20\d\d)年1[-—至]6月', '06-30'), (r'(20\d\d)年1[-—至]3月', '03-31')]:
        m = re.search(pat, head)
        if m:
            return f"{m.group(1)}-{md}"
    m = re.search(r'(20\d\d)年度', head)
    if m and stmt in ('income', 'cashflow'):
        return f"{m.group(1)}-12-31"
    for j in range(idx - 1, max(-1, idx - 2500), -1):
        s = re.sub(r'\s+', '', lines[j])
        if '更正' in s and '财务报表' in s and len(s) < 80:
            m = re.search(r'(20\d\d)年(1[-—]9月|1[-—]6月|1[-—]3月|年度|半年度|第一季度|第三季度|度)', s)
            if m:
                md = {'1-9月': '09-30', '1—9月': '09-30', '1-6月': '06-30', '1—6月': '06-30',
                      '1-3月': '03-31', '1—3月': '03-31', '年度': '12-31', '度': '12-31',
                      '半年度': '06-30', '第一季度': '03-31', '第三季度': '09-30'}[m.group(2)]
                return f"{m.group(1)}-{md}"
    return default_period

def period_bounds(report_period, kind):
    """(period_start, period_end) ISO dates for a column kind."""
    if not report_period:
        return None, None
    y, m, d = map(int, report_period.split('-'))
    if kind in ('period_end', 'point'):
        return report_period, report_period
    if kind == 'single_quarter':
        sm = {3: 1, 6: 4, 9: 7, 12: 10}[m]
        return f"{y}-{sm:02d}-01", report_period
    return f"{y}-01-01", report_period  # cumulative / current

# ---------------------------------------------------------------- columns
HEADER_PHRASES = [
    '年初至报告期期末金额', '年初至报告期末', '上年年初至报告期期末', '上年初至上年报告期末', '年初至报告期', '上年年初至', '上年初至', '比上年同期增减', '比上年度末增减', '期末金额', '上年同期', '本报告期',
    '本期金额', '上期金额', '本期发生额', '上期发生额', '期末余额', '期初余额', '年初余额',
    '本报告期末', '上年度末', '上年年末', '报告期末', '调整后', '调整前', '附注', '注释',
    '合并', '母公司', '本期', '上期', '期末', '期初', '金额', '增减', '变动比例', '占比', '调整数', '调整金额', '变动金额',
]
DATE_PHRASE_RE = re.compile(r'20\d\d\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|20\d\d\s*年度|20\d\d\s*年|\d{1,2}\s*月\s*\d{1,2}\s*日|\d{1,2}\s*月\s*\d{1,2}\s*日')
RANGE_PHRASE_RE = re.compile(r'[（(]?\d{1,2}\s*[-—至]\s*\d{1,2}\s*月[）)]?|[（(]?\d{1,2}\s*个月[）)]?')

def _money_like(t):
    if t['is_dash']:
        return True
    if t['is_percent']:
        return False
    return ',' in t['raw'] or '.' in t['raw'] or abs(t['value']) >= 100

def _dp_bounds(values, penalty, k_fixed=None):
    values = sorted(values)
    n = len(values)
    ps = [0.0]; ps2 = [0.0]
    for e in values:
        ps.append(ps[-1] + e); ps2.append(ps2[-1] + e * e)
    def sse(i, j):
        m = j - i
        return (ps2[j] - ps2[i]) - (ps[j] - ps[i]) ** 2 / m if m else 0.0
    INF = float('inf'); best = None
    for k in ([min(k_fixed, n)] if k_fixed else range(1, min(8, n) + 1)):
        dps = [[INF] * (n + 1) for _ in range(k + 1)]
        cuts = [[None] * (n + 1) for _ in range(k + 1)]
        dps[0][0] = 0.0
        for kk in range(1, k + 1):
            for j in range(kk, n + 1):
                for i in range(kk - 1, j):
                    if dps[kk - 1][i] == INF:
                        continue
                    v = dps[kk - 1][i] + sse(i, j)
                    if v < dps[kk][j]:
                        dps[kk][j] = v; cuts[kk][j] = i
        total = dps[k][n] + (0 if k_fixed else penalty * k)
        if best is None or total < best[0]:
            bounds = []; j = n
            for kk in range(k, 0, -1):
                i = cuts[kk][j]; bounds.append((i, j)); j = i
            best = (total, list(reversed(bounds)))
    return best[1]

def _cluster_columns(section_lines, label_end_x, k_fixed=None):
    """Physical money columns via exact 1-D DP clustering of token right
    edges. pdftotext smears right edges by a few columns, so peak/gap
    heuristics bridge or merge columns; DP with a per-cluster penalty
    recovers the column count from the smeared distribution. Only
    money-like tokens cluster (note refs / label numbers excluded)."""
    ends = []
    for line in section_lines:
        if _is_noise_line(line) or re.match(r'\s*20\d\d\s*年', line):
            continue
        for t in row_tokens(line):
            if t['x0'] < label_end_x or not _money_like(t):
                continue
            ends.append(t['x1'])
    if not ends:
        return []
    ends.sort()
    n = len(ends)
    # prefix sums for SSE
    ps = [0.0]; ps2 = [0.0]
    for e in ends:
        ps.append(ps[-1] + e); ps2.append(ps2[-1] + e * e)
    def sse(i, j):  # ends[i:j]
        m = j - i
        if m <= 0:
            return 0.0
        return (ps2[j] - ps2[i]) - (ps[j] - ps[i]) ** 2 / m
    INF = float('inf')
    best = None
    for k in ([min(k_fixed, n)] if k_fixed else range(1, min(8, n) + 1)):
        dp = [INF] * (n + 1); dp[0] = 0.0
        cut = [None] * (n + 1)
        # dp over k clusters via repeated relaxation keeping backpointers
        dps = [[INF] * (n + 1) for _ in range(k + 1)]
        cuts = [[None] * (n + 1) for _ in range(k + 1)]
        dps[0][0] = 0.0
        for kk in range(1, k + 1):
            for j in range(kk, n + 1):
                for i in range(kk - 1, j):
                    if dps[kk - 1][i] == INF:
                        continue
                    v = dps[kk - 1][i] + sse(i, j)
                    if v < dps[kk][j]:
                        dps[kk][j] = v; cuts[kk][j] = i
        total = dps[k][n] + (0 if k_fixed else min(260.0, max(70.0, 4.0 * n)) * k)
        if best is None or total < best[0]:
            bounds = []
            j = n
            for kk in range(k, 0, -1):
                i = cuts[kk][j]
                bounds.append((i, j)); j = i
            best = (total, list(reversed(bounds)))
    cols = []
    for i, j in best[1]:
        grp = ends[i:j]
        cols.append({'x1': sorted(grp)[len(grp) // 2], 'n': len(grp),
                     'x_lo': grp[0], 'x_hi': grp[-1], 'phrases': []})
    # merge singleton clusters into neighbour (stray token, not a column)
    cols = [c for c in cols if c['n'] >= 2] or cols
    for i, c in enumerate(cols):
        c['index'] = i
        c['lo'] = -10**9 if i == 0 else (cols[i - 1]['x1'] + c['x1']) / 2
        c['hi'] = 10**9 if i == len(cols) - 1 else (c['x1'] + cols[i + 1]['x1']) / 2
    return cols

def _assign_header_phrases(cols, header_lines):
    for line in header_lines:
        found = []
        for ph in HEADER_PHRASES:
            for m in re.finditer(re.escape(ph), line):
                found.append((m.start(), m.end(), ph))
        for rx in (DATE_PHRASE_RE, RANGE_PHRASE_RE):
            for m in rx.finditer(line):
                found.append((m.start(), m.end(), re.sub(r'\s+', '', m.group(0))))
        # drop phrases contained in a longer phrase at same spot
        found.sort(key=lambda f: (f[0], -(f[1] - f[0])))
        kept = []
        for f in found:
            if any(k[0] <= f[0] and f[1] <= k[1] for k in kept):
                continue
            kept.append(f)
        for s0, s1, ph in kept:
            cx = (_vx(line, s0) + _vx(line, s1)) / 2
            if not cols:
                continue
            col = min(cols, key=lambda c: abs(c['x1'] - _vx(line, s1)))
            if abs(col['x1'] - _vx(line, s1)) <= 11:
                if ph not in col['phrases']:
                    col['phrases'].append(ph)

def classify_column(col, stmt, report_period, title_text):
    """-> dict(kind, basis, scope, column_period) ; kind None if unknown."""
    ph = ''.join(col['phrases'])
    basis = 'original'
    if '调整后' in ph:
        basis = 'adjusted'
    elif '调整前' in ph:
        basis = 'unadjusted'
    scope = None
    if '母公司' in ph:
        scope = 'parent'
    elif '合并' in ph:
        scope = 'consolidated'
    if '附注' in ph or '注释' in ph:
        return {'kind': 'note_ref', 'basis': basis, 'scope': scope, 'column_period': None}
    if '调整数' in ph or '调整金额' in ph or '变动金额' in ph:
        return {'kind': 'adjustment_amount', 'basis': basis, 'scope': scope, 'column_period': None}
    if '增减' in ph or '变动比例' in ph or '占比' in ph:
        return {'kind': 'ratio', 'basis': basis, 'scope': scope, 'column_period': None}
    dates = re.findall(r'(20\d\d)年(\d{1,2})月(\d{1,2})日', ph)
    if not dates:
        ym = re.search(r'(20\d\d)年', ph)
        mdm = re.search(r'(\d{1,2})月(\d{1,2})日', ph)
        if ym and mdm:
            dates = [(ym.group(1), mdm.group(1), mdm.group(2))]
    col_period = None
    if dates:
        y, m, d = dates[0]
        col_period = f"{y}-{int(m):02d}-{int(d):02d}"
    prior = any(k in ph for k in ['上年', '上期', '上年同期', '期初', '年初余额', '上年度末', '上年年末'])
    ym = re.search(r'(20\d\d)年', ph)
    if ym and report_period:
        if int(ym.group(1)) < int(report_period[:4]):
            prior = True
        elif int(ym.group(1)) == int(report_period[:4]) and '上年' not in ph:
            prior = False
    if col_period and report_period:
        if col_period == report_period:
            kind = 'period_end' if stmt == 'balance' else 'current'
            return {'kind': kind, 'basis': basis, 'scope': scope, 'column_period': col_period}
        if col_period < report_period:
            kind = 'prior_period_end' if stmt == 'balance' else 'prior'
            if col_period.endswith('-01-01'):
                kind = 'period_begin'
            return {'kind': kind, 'basis': basis, 'scope': scope, 'column_period': col_period}
        return {'kind': None, 'basis': basis, 'scope': scope, 'column_period': col_period}
    rng = re.search(r'(\d{1,2})[-—至](\d{1,2})月', ph)
    months = re.search(r'(\d{1,2})个月', ph)
    single = False
    cumulative = False
    if rng:
        a, b = int(rng.group(1)), int(rng.group(2))
        if a == 1:
            cumulative = True
        elif b - a == 2:
            single = True
    if months:
        if int(months.group(1)) == 3:
            single = True
        elif int(months.group(1)) in (6, 9, 12):
            cumulative = True
    if '年初至' in ph or '年初到' in ph:
        cumulative = True
    if '本报告期' in ph and not cumulative and stmt in ('income', 'cashflow'):
        # Q3/Q2 combined tables label the single quarter 本报告期; a lone
        # 本报告期 column in a Q1 report is the cumulative quarter itself.
        if report_period and report_period[5:7] in ('06', '09'):
            single = True
        else:
            cumulative = True
    if stmt == 'balance' or '本报告期末' in ph or '期末余额' in ph:
        if any(k in ph for k in ['期末余额', '本报告期末', '报告期末', '期末']):
            return {'kind': 'prior_period_end' if prior else 'period_end',
                    'basis': basis, 'scope': scope, 'column_period': col_period}
        if any(k in ph for k in ['期初余额', '年初余额', '期初', '上年度末', '上年年末']):
            if '上年度末' in ph or '上年年末' in ph:
                return {'kind': 'prior_period_end', 'basis': basis, 'scope': scope, 'column_period': col_period}
            return {'kind': 'period_begin', 'basis': basis, 'scope': scope, 'column_period': col_period}
    else:
        if single:
            return {'kind': 'prior_single_quarter' if prior else 'single_quarter',
                    'basis': basis, 'scope': scope, 'column_period': col_period}
        if cumulative:
            return {'kind': 'prior_cumulative' if (prior or basis in ('adjusted', 'unadjusted')) else 'cumulative',
                    'basis': basis, 'scope': scope, 'column_period': col_period}
        if any(k in ph for k in ['本期金额', '本期发生额', '本期']):
            # title range decides cumulative vs single for bare 本期
            t_single = '本报告期' in title_text and '年初' not in title_text
            kind = 'single_quarter' if t_single else 'cumulative'
            return {'kind': kind, 'basis': basis, 'scope': scope, 'column_period': col_period}
        if any(k in ph for k in ['上期金额', '上期发生额', '上期', '上年同期']):
            t_single = '本报告期' in title_text and '年初' not in title_text
            kind = 'prior_single_quarter' if t_single else 'prior_cumulative'
            return {'kind': kind, 'basis': basis, 'scope': scope, 'column_period': col_period}
        if re.fullmatch(r'.*?(20\d\d)年', ph) or re.search(r'20\d\d年度', ph):
            y = int(re.search(r'(20\d\d)年', ph).group(1))
            kind = 'cumulative' if report_period and y == int(report_period[:4]) else 'prior_cumulative'
            return {'kind': kind, 'basis': basis, 'scope': scope, 'column_period': col_period}
    if basis in ('adjusted', 'unadjusted'):
        # summary tables: adjusted/unadjusted columns are the prior period
        return {'kind': 'prior_cumulative' if stmt != 'balance' else 'prior_period_end',
                'basis': basis, 'scope': scope, 'column_period': col_period}
    return {'kind': None, 'basis': basis, 'scope': scope, 'column_period': col_period}

TARGET_KINDS = {
    'balance': {'period_end'},
    'income': {'cumulative', 'current'},
    'cashflow': {'cumulative', 'current'},
    'indicator': {'cumulative', 'current', 'period_end'},
}

# ---------------------------------------------------------------- sections
def _find_sections(lines):
    starts = []
    for i, line in enumerate(lines):
        s = re.sub(r'\s+', '', line)
        if len(s) > 60 or '....' in line or '…' in line:
            continue
        matched = False
        for stmt, pat in STMT_TITLES:
            if pat.search(s):
                starts.append({'idx': i, 'stmt': stmt, 'scope': 'consolidated',
                               'continued': '续' in s, 'title': s,
                               'single': '本报告期' in s and '年初' not in s})
                matched = True
                break
        if matched:
            continue
        for stmt, pat in PARENT_TITLES:
            if pat.search(s):
                starts.append({'idx': i, 'stmt': stmt, 'scope': 'parent',
                               'continued': '续' in s, 'title': s, 'single': False})
                matched = True
                break
        if matched:
            continue
        for stmt, pat in BARE_TITLES:
            if pat.search(s):
                starts.append({'idx': i, 'stmt': stmt, 'scope': 'consolidated',
                               'continued': '续' in s, 'title': s, 'single': False,
                               'bare': True})
                break
    for sec in starts:
        if sec['scope'] == 'parent' or sec.get('bare'):
            ctx = ''.join(re.sub(r'\s+', '', l) for l in lines[max(0, sec['idx'] - 8):sec['idx'] + 3])
            sec['single'] = '本报告期' in ctx and '年初' not in ctx
    for pos, sec in enumerate(starts):
        end = len(lines)
        for j in range(sec['idx'] + 1, min(len(lines), sec['idx'] + 500)):
            sj = re.sub(r'\s+', '', lines[j])
            if len(sj) <= 60 and END_RE.search(sj):
                end = j
                break
            if j > sec['idx'] + 2 and any(o['idx'] == j for o in starts):
                end = j
                break
        sec['end'] = end
    return starts

def _alias_match(line, alias):
    """Return (label_end_char_idx) if line's label is exactly alias, else None."""
    nospace_map = []
    nospace = ''
    for i, c in enumerate(line):
        if c in ' \t':
            continue
        nospace += c
        nospace_map.append(i)
    pos = nospace.find(alias)
    if pos < 0:
        return None
    before = clean_label(nospace[:pos]).strip('()-—·. ')
    if before:
        return None
    after = nospace[pos + len(alias):]
    if after:
        a0 = after[0]
        if a0 not in '0123456789-－—–（(:：' and not after.startswith(('（净', '(净亏损', '（亏损', '（元', '附注')) \
                and not re.match(r'^[一二三四五六七八九十]+、', after):
            return None
        # （百万元）-style row unit and （七）/（三十四）-style note refs are
        # allowed; other parenthetical label continuations that change the
        # item (e.g. 股本（优先股）) are not
        if a0 == '（' and not re.match(r'（(?:' + _CUR_ALT + r')?(?:' + _UNIT_ALT + r')）', after) \
                and not re.match(r'[（(](?:附注|注释|注)?(?:[一二三四五六七八九十百]+|\d+)[）)]', after) \
                and not after.startswith(('（净', '（亏损', '（元')):
            return None
    end_idx = pos + len(alias)
    if end_idx < len(nospace) and nospace[end_idx] in '（(':
        seg = nospace[end_idx:end_idx + 24]
        if re.match(r'[（(](?:附注|注释|注)?(?:[一二三四五六七八九十百]+|\d+)[）)]', seg) \
                or re.match(r'[（(][^）)]*(?:号填列|净亏损|亏损总额|以)', seg):
            close = max(nospace.find('）', end_idx), nospace.find(')', end_idx))
            if close > end_idx:
                end_idx = close + 1  # skip （净亏损以"－"号填列） label dash
    end_char = nospace_map[end_idx - 1] + 1
    return end_char

def _row_unit(line):
    m = re.search(r'[（(](' + _CUR_ALT + r')?(' + _UNIT_ALT + r')[）)]', line)
    if m:
        return (CURRENCIES.get(m.group(1)) if m.group(1) else None, m.group(2))
    return None

def extract_cells(text, default_period=None, expected_periods=None, meta=None):
    """Return list of long-table cell dicts (meta fields filled by caller)."""
    meta = meta or {}
    text = re.sub(r'(\d),\s+(\d{3}\b)', r'\1,\2', text)
    lines = text.split('\n')
    # page number per line (form feed separated)
    page_of = []
    page = 1
    for line in lines:
        if line.startswith('\f'):
            page += 1
        page_of.append(page)
        page += line.count('\f') - (1 if line.startswith('\f') else 0)
    sections = _find_sections(lines)
    cells = []
    # group continuous tables: (scope, stmt, period) chains of 续 sections
    for sec in sections:
        sec['period'] = detect_period(lines, sec['idx'], sec['stmt'], default_period)
    # bare 资产负债表 after a consolidated one is the parent-company table;
    # a later repeated consolidated statement (e.g. IFRS appendix) is a
    # duplicate section: cells retained, wide view prefers the primary.
    seen_primary = set()
    bare_scope = {}
    for sec in sections:
        if sec['period'] is None:
            continue
        key0 = (sec['stmt'], sec['period'], sec.get('single', False))
        if sec.get('bare'):
            # a bare-titled continuation page inherits the scope of the
            # bare table it continues (e.g. bank 资产负债表 + 资产负债表(续)
            # is one consolidated table); only a fresh bare table after a
            # primary consolidated one is the parent-company table
            if sec['continued'] and key0 in bare_scope:
                sec['scope'] = bare_scope[key0]
            elif key0 in seen_primary:
                sec['scope'] = 'parent'
            bare_scope[key0] = sec['scope']
            if sec['scope'] == 'consolidated' and not sec['continued']:
                seen_primary.add(key0)
        elif sec['scope'] == 'consolidated' and not sec['continued']:
            if key0 in seen_primary:
                sec['duplicate_section'] = True
            else:
                seen_primary.add(key0)
    groups = {}
    for sec in sections:
        if sec['period'] is None:
            continue
        if expected_periods is not None and sec['period'] not in expected_periods \
                and sec['scope'] == 'consolidated':
            # comparative/other-period statement sections are not this
            # document's report period; keep them out of the wide table but
            # they may still be recorded if caller wants all periods.
            if not meta.get('keep_other_periods'):
                continue
        key = (sec['scope'], sec['stmt'], sec['period'])
        groups.setdefault(key, []).append(sec)
    for (scope, stmt, period), secs in groups.items():
        # unit declarations across the whole continuous group (retroactive)
        group_decls = []
        for sec in secs:
            sec['group_continued'] = any(x['continued'] for x in secs)
            decls = unit_declarations(lines, sec['idx'] - 3, min(sec['end'], sec['idx'] + 14))
            sec['decls'] = decls
            group_decls.extend(decls)
        group_uniq = {(c, u) for c, u in group_decls}
        for sec in secs:
            _extract_section(lines, page_of, sec, scope, stmt, period,
                             group_uniq, cells, meta)
    # indicator / summary section (adjusted/unadjusted prior columns, 扣非)
    cells.extend(_extract_indicator(lines, page_of, default_period, expected_periods, meta))
    # correction before/after blocks
    if meta.get('is_correction'):
        cells.extend(parse_correction_cells(text, meta.get('affected_periods'), meta))
    _finalize_cells(cells)
    return cells

def _is_noise_line(line):
    s = re.sub(r'\s+', '', line)
    return bool(re.search(r'编制单位|审计类型|法定代表人|主管会计工作负责人|会计机构负责人', s)
                or re.fullmatch(r'-?\d+-?', s)
                or re.search(r'20\d\d年(第[一二三四]季度报告|半年度报告|年度报告)$', s)
                or re.fullmatch(r'\d+/\d+', s))


def _header_columns(header_lines, stmt, period, title_text, cluster_lines):
    """Columns from header phrase anchors (centres, DP-clustered), refined
    by token right edges. [] if no classified money column anchor."""
    anchors = []  # (centre_x, phrase)
    for line in header_lines:
        ls = re.sub(r'\s+', '', line)
        if _is_stmt_title(ls) or re.fullmatch(r'(于|截至)?20\d\d年(\d{1,2}月\d{1,2}日)?', ls) or '止年度' in ls \
                or (re.match(r'20\d\d年', ls) and len(ls) <= 20 and not re.search(r'项目|本期|上期|期末|期初|调整', ls)) \
                or re.search(r'编制单位|单位[：:]|审计类型', ls):
            continue
        found = []
        for ph in HEADER_PHRASES:
            for m in re.finditer(re.escape(ph), line):
                found.append((m.start(), m.end(), ph))
        for rx in (DATE_PHRASE_RE, RANGE_PHRASE_RE):
            for m in rx.finditer(line):
                found.append((m.start(), m.end(), re.sub(r'\s+', '', m.group(0))))
        found.sort(key=lambda f: (f[0], -(f[1] - f[0])))
        kept = []
        for f in found:
            if any(k[0] <= f[0] and f[1] <= k[1] for k in kept):
                continue
            kept.append(f)
        for s0, s1, ph in kept:
            if ph in ('合并', '母公司', '金额', '本期', '上期', '期末', '期初'):
                continue
            anchors.append(((_vx(line, s0) + _vx(line, s1)) / 2, ph))
    if not anchors:
        return []
    anchors.sort()
    bounds = _dp_bounds([a[0] for a in anchors], penalty=60.0)
    # type-aware grouping: one date + one range + one kind phrase per column
    # (2022年（1-9月）2021年（1-9月） is 2 columns, DP centres say 4)
    def _atype(ph):
        if DATE_PHRASE_RE.fullmatch(ph):
            return 'date'
        if RANGE_PHRASE_RE.fullmatch(ph):
            return 'range'
        if ph in ('调整后', '调整前', '调整数', '调整金额'):
            return 'basis'
        if ph in ('附注', '注释'):
            return 'note'
        return 'kind'
    if not any(_atype(ph) == 'note' for _, ph in anchors):
        groups, cur, cur_types = [], [], set()
        for i, (cx, ph) in enumerate(anchors):
            t = _atype(ph)
            if cur and (t in cur_types or cx - anchors[cur[-1]][0] > 30):
                groups.append(cur); cur, cur_types = [], set()
            cur.append(i); cur_types.add(t)
        if cur:
            groups.append(cur)
        from collections import Counter as _Counter
        counts = _Counter()
        for line in cluster_lines:
            if _is_noise_line(line):
                continue
            n = sum(1 for t in row_tokens(line)
                    if t['x0'] >= 12 and _money_like(t))
            if n:
                counts[n] += 1
        mode_n = counts.most_common(1)[0][0] if counts else None
        if mode_n and len(groups) == mode_n and len(bounds) != mode_n:
            bounds = [(g[0], g[-1] + 1) for g in groups]
    cols = []
    for i, j in bounds:
        g = anchors[i:j]
        phrases = []
        for _, ph in g:
            if ph not in phrases:
                phrases.append(ph)
        centre = sorted(x for x, _ in g)[len(g) // 2]
        col = {'x1': centre + 7, 'n': 0, 'phrases': phrases}
        col['cls'] = classify_column(col, stmt, period, title_text)
        if col['cls']['kind'] in ('note_ref', None):
            continue
        cols.append(col)  # adjustment_amount kept as occupant column
    # anchor kind sequence (left-to-right) vs DP grouping: long header
    # phrases centre left of their column and can merge two columns.
    seq = []
    for centre, ph in anchors:
        c1 = {'x1': centre + 7, 'phrases': [ph]}
        cls1 = classify_column(c1, stmt, period, title_text)
        if cls1['kind'] in (None, 'note_ref'):
            continue
        key = (cls1['kind'], cls1['basis'])
        if seq and seq[-1][0] == key:
            continue
        if seq and seq[-1][0] == ('prior_cumulative', 'original') and \
                key == ('prior_cumulative', 'adjusted'):
            seq[-1] = (key, cls1, ph)
            continue
        seq.append((key, cls1, ph))
    dp_kinds = [(c['cls']['kind'], c['cls']['basis']) for c in cols]
    if len(seq) >= 2 and [k for k, _, _ in seq] != dp_kinds and any(
            b in ('adjusted', 'unadjusted') for _, b in [k for k, _, _ in seq]):
        tcols = _cluster_columns(cluster_lines, label_end_x=12, k_fixed=len(seq))
        if len(tcols) == len(seq):
            cols = []
            for tc, (key, cls1, ph) in zip(tcols, seq):
                tc['phrases'] = [ph]
                tc['cls'] = cls1
                cols.append(tc)
    if not cols:
        return []
    ends = []
    for line in cluster_lines:
        if _is_noise_line(line) or re.match(r'\s*20\d\d\s*年', line):
            continue
        for t in row_tokens(line):
            if t['x0'] >= 12 and _money_like(t):
                ends.append(t['x1'])
    for c in cols:
        near = [e for e in ends if abs(e - c['x1']) <= 16
                and c is min(cols, key=lambda o: abs(o['x1'] - e))]
        if len(near) >= 2:
            c['x1'] = sorted(near)[len(near) // 2]
            c['n'] = len(near)
    hdr_text = ''.join(header_lines)
    if not ('合并' in hdr_text and '母公司' in hdr_text):
        for c in cols:
            c['cls']['scope'] = None
    cols.sort(key=lambda c: c['x1'])
    for i, c in enumerate(cols):
        c['index'] = i
        c['lo'] = -10**9 if i == 0 else (cols[i - 1]['x1'] + c['x1']) / 2
        c['hi'] = 10**9 if i == len(cols) - 1 else (c['x1'] + cols[i + 1]['x1']) / 2
    return cols

def _extract_section(lines, page_of, sec, scope, stmt, period, group_uniq, cells, meta):
    idx, end = sec['idx'], sec['end']
    fields = {f: al for f, (st, al) in FIELDS.items() if st == stmt}
    sec_decls = {(c, u) for c, u in sec.get('decls', [])}
    # page segments: column x positions can shift between pages
    segments = []
    seg_lo = idx
    for k in range(idx + 1, end + 1):
        if k == end or page_of[k] != page_of[seg_lo]:
            segments.append((seg_lo, k))
            seg_lo = k
    first_cls = None
    for seg_lo, seg_hi in segments:
        data_lines = [lines[k] for k in range(seg_lo, seg_hi) if not _is_noise_line(lines[k])]
        # cluster only from data-ish lines (label + token), not header lines
        cluster_lines = [l for l in data_lines
                         if any(t['x0'] >= 14 for t in row_tokens(l))
                         and not re.search(r'项目|本期金额|上期金额|期末余额|期初余额', l)]
        header_lines = []
        for l in lines[seg_lo:min(seg_hi, seg_lo + 16)]:
            if any(t['x0'] >= 20 and (',' in t['raw'] or '.' in t['raw']
                    or (not t['is_dash'] and abs(t['value']) >= 10000))
                   for t in row_tokens(l)) and not re.search(r'项目|附注', l):
                break
            if not _is_noise_line(l):
                header_lines.append(l)
        title_text = ''.join(re.sub(r'\s+', '', l) for l in lines[idx:idx + 6])
        cols = _header_columns(header_lines, stmt, period, title_text, cluster_lines)
        if cols and first_cls and len([c for c in cols if c['cls']['kind'] not in ('adjustment_amount', 'ratio')]) != len(first_cls):
            cols = []  # stray anchor on continuation page; inherit instead
        if cols:
            money_cols = [c for c in cols if c['cls']['kind'] not in ('adjustment_amount', 'ratio')]
        elif first_cls:
            cols = _cluster_columns(cluster_lines, label_end_x=12, k_fixed=len(first_cls))
            if not cols:
                continue
            for c in cols:
                c['cls'] = {'kind': None, 'basis': 'original', 'scope': None,
                            'column_period': None}
            money_cols = cols
        else:
            cols = _cluster_columns(cluster_lines, label_end_x=12)
            if not cols:
                continue
            _assign_header_phrases(cols, header_lines)
            for c in cols:
                c['cls'] = classify_column(c, stmt, period, title_text)
            money_cols = [c for c in cols if c['cls']['kind'] not in ('note_ref', 'ratio')]
        # inherit header meaning by column order on continuation pages
        if first_cls is None:
            if any(c['cls']['kind'] for c in money_cols):
                first_cls = [(c['cls'], list(c['phrases'])) for c in money_cols]
        elif len(money_cols) == len(first_cls) and not any(
                c['cls']['kind'] in TARGET_KINDS.get(stmt, set()) for c in money_cols):
            for c, (cls, phrases) in zip(money_cols, first_cls):
                c['cls'] = dict(cls)
                if not c['phrases']:
                    c['phrases'] = list(phrases) + ['(inherited)']
            money_cols = [c for c in cols if c['cls']['kind'] not in ('note_ref', 'ratio')]
        table_id = f"{scope}:{stmt}:{period}:{sec['idx']}:p{page_of[seg_lo]}"
        for k in range(seg_lo, seg_hi):
            line = lines[k]
            if _is_noise_line(line):
                continue
            for field, aliases in fields.items():
                matched_alias = None
                label_end = None
                raw_line = line
                for alias in aliases:
                    le = _alias_match(line, alias)
                    if le is not None:
                        matched_alias, label_end = alias, le
                        break
                if matched_alias is None:
                    for alias in aliases:
                        ns = re.sub(r'\s+', '', line)
                        frag = re.split(r'\d', clean_label(ns))[0]
                        ahead = ''.join(re.sub(r'\s+', '', lines[j])
                                        for j in range(k + 1, min(k + 3, end)))
                        if len(frag) >= 6 and alias.startswith(frag) and frag != alias \
                                and _wrapped_rest_ok(alias[len(frag):], ahead,
                                                     re.sub(r'\s+', '', lines[k + 1]) if k + 1 < end else ''):
                            matched_alias = alias
                            label_end = 0  # numbers right of fragment or next line
                            raw_line = line.rstrip() + ' ' + ' '.join(
                                lines[j].strip() for j in range(k + 1, min(k + 3, end)))
                            break
                    if matched_alias is None:
                        continue
                toks = [t for t in row_tokens(line) if not t['is_percent']
                        and t['x0'] >= _vx(line, label_end) - 2]
                if (not any(_money_like(t) and not t['is_dash'] for t in toks)) and k + 1 < end:
                    nxt = lines[k + 1]
                    if not any(_alias_match(nxt, a) is not None
                               for al in fields.values() for a in al):
                        ntoks = [t for t in row_tokens(nxt) if not t['is_percent']]
                        if any(not t['is_dash'] for t in ntoks):
                            toks = ntoks
                            raw_line = line.rstrip() + ' ' + nxt.strip()
                _emit_row_cells(cells, toks, money_cols, cols, field, matched_alias,
                                raw_line, page_of[k], table_id, scope, stmt, period,
                                sec_decls, group_uniq, _row_unit(line), meta, sec)
                break

def _emit_row_cells(cells, toks, money_cols, all_cols, field, alias, raw_line,
                    page_num, table_id, scope, stmt, period, sec_decls,
                    group_uniq, row_unit, meta, sec):
    # candidate occupants: money-like, dash, or small int sitting on a
    # column right edge (note refs sit left of the first money column)
    cand = []
    for t in toks:
        if t['is_dash'] or _money_like(t) or any(
                c['x1'] - 4 <= t['x1'] <= c['x1'] + 6 for c in money_cols):
            cand.append(t)
    by_col = {}
    occupants = all_cols or money_cols
    if occupants and len(cand) == len(occupants):
        # full row: physical order binds columns even if the whole row is
        # shifted by pdftotext spacing (long labels)
        for col, t in zip(occupants, cand):
            by_col[col['index']] = (col, t)
    else:
        for t in cand:
            occupants = all_cols or money_cols
            if not occupants:
                continue
            if t['x1'] < occupants[0]['x1'] - 8 or t['x1'] > occupants[-1]['x1'] + 8:
                continue
            col = next((c for c in occupants if c['lo'] <= t['x1'] < c['hi']), occupants[-1])
            if not t['is_dash'] and ',' not in t['raw'] and '.' not in t['raw'] \
                    and abs(t['value']) < 1000 and t['x1'] < col['x1'] - 4:
                continue
            if col['index'] in by_col:
                continue
            by_col[col['index']] = (col, t)
    if not money_cols:
        return
    for col in money_cols:
        cls = col['cls']
        col_scope = cls['scope'] or scope
        t = by_col.get(col['index'], (None, None))[1]
        kind = cls['kind']
        if kind in ('period_end', 'cumulative', 'current', 'single_quarter'):
            ps, pe = period_bounds(period, 'point' if kind == 'period_end' else
                                   'single_quarter' if kind == 'single_quarter' else 'cumulative')
            col_period = period
        elif kind in ('prior_period_end', 'period_begin'):
            col_period = cls['column_period']
            ps = pe = col_period
        elif kind in ('prior_cumulative', 'prior', 'prior_single_quarter'):
            y = int(period[:4]) - 1 if period else None
            col_period = cls['column_period'] or (f"{y}{period[4:]}" if period else None)
            ps, pe = period_bounds(col_period, 'single_quarter' if 'single' in kind else 'cumulative')
        else:
            col_period, ps, pe = cls['column_period'], None, None
        cell = {
            'field': field, 'report_period': period, 'period_start': ps, 'period_end': pe,
            'column_period': col_period, 'scope': col_scope, 'statement_type': stmt,
            'page_num': page_num, 'table_id': table_id, 'row_label': alias,
            'column_label': ''.join(col['phrases']) or None,
            'column_index': col['index'], 'column_kind': kind,
            'printed_token': t['raw'] if t else None,
            'printed_value': (None if t is None or t['is_dash'] else t['value']),
            'adjustment_basis': cls['basis'],
            'version_event': meta.get('version_event', 'original'),
            'raw_line': raw_line.strip()[:300],
            '_sec_decls': sec_decls, '_group_uniq': group_uniq, '_row_unit': row_unit,
            '_continued': sec.get('continued', False),
            '_group_continued': sec.get('group_continued', False),
            'section_role': 'duplicate' if sec.get('duplicate_section') else 'primary',
            'value_status': None, 'flags': [],
        }
        if t is None:
            cell['value_status'] = 'blank_na'
        elif t['is_dash']:
            cell['value_status'] = 'dash_na'
        cells.append(cell)

def _wrapped_rest_ok(rest, ahead, first_line=''):
    if rest in ahead:
        return True
    # numbers may sit between label fragments: head on next line, tail after
    return len(rest) >= 6 and rest[:5] in first_line and rest[-4:] in ahead

def _extract_indicator(lines, page_of, default_period, expected_periods, meta):
    """主要财务数据/主要会计数据和财务指标 summary: prior adjusted/unadjusted
    columns and 扣非归母 live here. Sub-tables change headers within the
    section, so columns are re-anchored at each header block."""
    cells = []
    if not default_period:
        return cells
    for i, line in enumerate(lines):
        s = re.sub(r'\s+', '', line)
        if not INDICATOR_TITLE.search(s) or len(s) > 60 or '....' in line:
            continue
        end = min(len(lines), i + 120)
        for j in range(i + 1, end):
            sj = re.sub(r'\s+', '', lines[j])
            if len(sj) <= 60 and (_is_stmt_title(sj) or END_RE.search(sj)):
                end = j
                break
            if '非经常性损益项目和金额' in sj:
                end = j
                break
        decls = unit_declarations(lines, i - 2, end)
        uniq = _norm_decls({(c, u) for c, u in decls})
        sec = {'idx': i, 'continued': False}
        cols = None
        money_cols = []
        k = i
        while k < end:
            line = lines[k]
            ls = re.sub(r'\s+', '', line)
            is_header = bool(re.search(
                r'本报告期末|上年度末|年初至报告期末|上年初至|调整后|调整前|本期金额|上期金额|期末余额|期初余额', ls)
                or ('项目' in ls and len(re.findall(r'20\d\d年', ls)) >= 2)) \
                and not any(',' in t['raw'] for t in row_tokens(line))
            if is_header:
                hdr = []
                j = k
                while j < min(end, k + 7):
                    lj = lines[j]
                    if any(',' in t['raw'] for t in row_tokens(lj)):
                        break
                    if re.search(r'本报告期末|上年度末|年初至|上年初|调整后|调整前|本期金额|上期金额|期末余额|期初余额|增减|项目|单位|20\d\d年|1\s*[-—]\s*[69]\s*月', lj):
                        hdr.append(lj)
                    j += 1
                hcols = _header_columns(hdr, 'income', default_period, '',
                                        lines[k:min(end, k + 12)])
                if hcols and any(c['cls']['kind'] in TARGET_KINDS['indicator']
                                 or c['cls']['basis'] in ('adjusted', 'unadjusted')
                                 for c in hcols):
                    cols = hcols
                    money_cols = [c for c in cols if c['cls']['kind'] not in ('adjustment_amount', 'ratio')]
                k = j
                continue
            if '一季度' in ls and '四季度' in ls:
                money_cols = []  # quarterly breakdown sub-table, not annual
            if money_cols:
                for field in INDICATOR_FIELDS:
                    matched = None
                    label_end = None
                    for alias in FIELDS[field][1]:
                        le = _alias_match(line, alias)
                        if le is not None:
                            matched, label_end = alias, le
                            break
                    if matched is None:
                        for alias in FIELDS[field][1]:
                            ns = re.sub(r'\s+', '', line)
                            frag = re.split(r'\d', clean_label(ns))[0]
                            joined = ''.join(re.sub(r'\s+', '', lines[j])
                                             for j in range(k + 1, min(end, k + 4)))
                            if len(frag) >= 5 and alias.startswith(frag) and frag != alias \
                                    and _wrapped_rest_ok(alias[len(frag):], joined,
                                                         re.sub(r'\s+', '', lines[k + 1]) if k + 1 < end else ''):
                                matched, label_end = alias, 0
                                break
                    if matched is None:
                        continue
                    toks = [t for t in row_tokens(line) if not t['is_percent']
                            and t['x0'] >= _vx(line, label_end) - 2]
                    raw = line
                    if not any(_money_like(t) for t in toks) and k + 1 < end:
                        ntoks = [t for t in row_tokens(lines[k + 1])
                                 if not t['is_percent']]
                        if any(_money_like(t) for t in ntoks):
                            toks = ntoks
                            raw = line.rstrip() + ' ' + lines[k + 1].strip()
                    _emit_row_cells(cells, toks, money_cols, cols, field, matched,
                                    raw, page_of[k], f"indicator:{default_period}:{i}",
                                    'consolidated', 'indicator', default_period,
                                    uniq, uniq, _row_unit(line), meta, sec)
                    break
            k += 1
        if cells:
            break  # first indicator section with data (skip TOC hits)
    return cells

def _is_stmt_title(s):
    return any(p.search(s) for _, p in STMT_TITLES + PARENT_TITLES + BARE_TITLES)

# ---------------------------------------------------------------- finalize
def _norm_decls(decls):
    decls = set(decls or set())
    units = {u for _, u in decls}
    curs = {c for c, _ in decls if c}
    if len(units) == 1 and len(curs) <= 1 and decls:
        return {(next(iter(curs)) if curs else None, next(iter(units)))}
    return decls

def _finalize_cells(cells):
    for cell in cells:
        flags = cell['flags']
        caveat = FIELD_FLAGS.get(cell['field'])
        if caveat and caveat not in flags:
            flags.append(caveat)
        decls = set()
        if cell.get('_row_unit'):
            decls = {cell['_row_unit']}
        elif cell.get('_sec_decls'):
            decls = _norm_decls(cell['_sec_decls'])
        elif cell.get('_group_uniq'):
            decls = _norm_decls(cell['_group_uniq'])
            if decls:
                flags.append('unit_inherited_continuous_table')
        # group conflict: continuous table declares >1 distinct unit
        group_uniq = _norm_decls(cell.get('_group_uniq'))
        if len(group_uniq) > 1 and not cell.get('_row_unit'):
            # section's own declaration wins only if it is not a continuation
            if cell.get('_continued') or cell.get('_group_continued') or not cell.get('_sec_decls'):
                flags.append('unit_conflict')
                decls = set()
            elif len(cell['_sec_decls']) > 1:
                flags.append('unit_conflict')
                decls = set()
        if len(decls) > 1:
            # same unit word, currency known in one: merge
            units = {u for _, u in decls}
            curs = {c for c, _ in decls if c}
            if len(units) == 1 and len(curs) <= 1:
                decls = {(next(iter(curs)) if curs else None, next(iter(units)))}
            else:
                flags.append('unit_conflict')
                decls = set()
        if decls:
            cur, unit = next(iter(decls))
            cell['original_unit'] = unit
            cell['currency'] = cur or 'CNY'
            if cur is None:
                flags.append('currency_implied_cny')
            if cell['currency'] != 'CNY':
                cell['scale_to_cny'] = None
                flags.append('non_cny_currency_no_fx_guess')
            else:
                cell['scale_to_cny'] = UNIT_SCALES[unit]
        else:
            cell['original_unit'] = None
            cell['currency'] = None
            cell['scale_to_cny'] = None
            if 'unit_conflict' not in flags:
                flags.append('unit_unknown')
            flags.append('amount_not_converted')
        if cell['printed_value'] is None:
            cell['value_yuan'] = None
            if cell['value_status'] is None:
                cell['value_status'] = 'blank_na'
        elif cell['scale_to_cny'] is None:
            cell['value_yuan'] = None
            cell['value_status'] = 'unit_unknown_or_conflict'
        else:
            # exactly one multiplication from the staged printed value
            cell['value_yuan'] = cell['printed_value'] * cell['scale_to_cny']
            cell['value_status'] = 'ok'
            flags.append('scaled_once_from_printed')
        cell.pop('_sec_decls', None)
        cell.pop('_group_uniq', None)
        cell.pop('_row_unit', None)
        cell.pop('_continued', None)
        cell.pop('_group_continued', None)

# ---------------------------------------------------------------- wide view
def cells_to_wide(cells, expected_periods=None):
    """period -> {field: value_yuan, _raw, _units, _stmts, _flags, _cells}"""
    results = {}
    # dedupe identical cells (same table/field/column/token)
    seen = set()
    uniq_cells = []
    for c in cells:
        key = (c['table_id'], c['field'], c['column_index'], c['printed_token'],
               c['adjustment_basis'], c['scope'])
        if key in seen:
            continue
        seen.add(key)
        uniq_cells.append(c)
    periods = sorted({c['report_period'] for c in uniq_cells if c['report_period']})
    for period in periods:
        if expected_periods is not None and period not in expected_periods:
            continue
        rec = {'_raw': {}, '_stmts': set(), '_units': {}, '_flags': {}, '_cells': []}
        pcells = [c for c in uniq_cells if c['report_period'] == period]
        rec['_cells'] = pcells
        for c in pcells:
            if c['statement_type'] in ('balance', 'income', 'cashflow') and c['scope'] == 'consolidated':
                rec['_stmts'].add(c['statement_type'])
                if c['original_unit']:
                    rec['_units'][c['statement_type']] = c['original_unit']
        for field, (stmt, _) in FIELDS.items():
            cands = [c for c in pcells if c['field'] == field and c['scope'] == 'consolidated'
                     and c['adjustment_basis'] in ('original', 'after_correction')]
            # statement section beats indicator summary
            stmt_cands = [c for c in cands if c['statement_type'] == stmt]
            pool = stmt_cands or cands
            prim = [c for c in pool if c.get('section_role') != 'duplicate']
            if prim:
                pool = prim
            targets = [c for c in pool if c['column_kind'] in TARGET_KINDS.get(stmt, set())
                       or (stmt == 'indicator' and c['column_kind'] in TARGET_KINDS['indicator'])]
            flags = []
            value = None
            if targets:
                vals = {c['value_yuan'] for c in targets if c['value_yuan'] is not None}
                ok = [c for c in targets if c['value_yuan'] is not None]
                if len(vals) > 1:
                    flags.append('duplicate_conflicting_values')
                elif ok:
                    value = ok[0]['value_yuan']
                    rec['_raw'][field] = ok[0]['raw_line']
                    flags.extend(ok[0]['flags'])
                else:
                    flags.append(targets[0]['value_status'] or 'no_value')
                    flags.extend(targets[0]['flags'])
                    rec['_raw'][field] = targets[0]['raw_line']
            else:
                money = [c for c in pool if c['column_kind'] not in ('note_ref', 'ratio')]
                sole = [c for c in money if c['printed_value'] is not None]
                # sole physical money column with unlabelled header: accept
                # with flag; multiple unclassified columns: NULL, no fallback
                col_idxs = {c['column_index'] for c in money}
                if len(col_idxs) == 1 and sole and all(c['column_kind'] is None for c in money):
                    value = sole[0]['value_yuan']
                    flags.append('sole_column_unlabelled_header')
                    flags.extend(sole[0]['flags'])
                    rec['_raw'][field] = sole[0]['raw_line']
                elif money:
                    flags.append('column_header_unclassified_no_fallback')
            if field == 'CAPEX_CASH_PAID' and value is not None and value < 0:
                value = abs(value)
                flags.append('capex_sign_normalized_positive_outflow')
            if value is not None:
                rec[field] = value
            if flags:
                rec['_flags'][field] = sorted(set(flags))
        rec['_stmts'] = sorted(rec['_stmts'])
        results[period] = rec
    return results

def extract_text(text, default_period=None, expected_periods=None, meta=None):
    cells = extract_cells(text, default_period, expected_periods, meta)
    return cells_to_wide(cells, expected_periods)

def extract_pdf_bytes(pdf_bytes, default_period=None, expected_periods=None, meta=None):
    sha = hashlib.sha256(pdf_bytes).hexdigest()
    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=True) as f:
        f.write(pdf_bytes)
        f.flush()
        out = subprocess.run(['pdftotext', '-layout', f.name, '-'],
                             capture_output=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(f"pdftotext rc={out.returncode} {out.stderr[:200]}")
    text = out.stdout.decode('utf-8', errors='replace')
    cells = extract_cells(text, default_period, expected_periods, meta)
    for c in cells:
        c['source_file_sha256'] = sha
    return cells_to_wide(cells, expected_periods), len(text), cells

# ---------------------------------------------------------------- corrections
def affected_periods_from_title(title):
    periods = []
    for m in re.finditer(r'(20\d\d)年(第一季度|第三季度|半年度|年度|一季度|三季度)', title or ''):
        md = {'第一季度': '03-31', '一季度': '03-31', '第三季度': '09-30', '三季度': '09-30',
              '半年度': '06-30', '年度': '12-31'}[m.group(2)]
        p = f"{m.group(1)}-{md}"
        if p not in periods:
            periods.append(p)
    return periods

def parse_correction_cells(text, affected_periods=None, meta=None):
    """Split 更正前/更正后 blocks by affected period chapter. Comparative
    columns keep their own column_period and are not the report period."""
    meta = meta or {}
    lines = text.split('\n')
    page_of = []
    page = 1
    for line in lines:
        if line.startswith('\f'):
            page += 1
        page_of.append(page)
        page += line.count('\f') - (1 if line.startswith('\f') else 0)
    cells = []
    chapter_period = affected_periods[0] if affected_periods and len(affected_periods) == 1 else None
    basis = None
    block_start = None
    block_period = None
    blocks = []  # (basis, period, start, end)
    for i, line in enumerate(lines):
        s = re.sub(r'\s+', '', line)
        m = re.search(r'《(20\d\d)年(第一季度|第三季度|半年度|年度)报告[^》]*》更正', s)
        if m:
            md = {'第一季度': '03-31', '第三季度': '09-30', '半年度': '06-30', '年度': '12-31'}[m.group(2)]
            chapter_period = f"{m.group(1)}-{md}"
        if re.fullmatch(r'更正前[：:]?', s) or s.startswith('更正前：'):
            if block_start is not None:
                blocks.append((basis, block_period, block_start, i))
            basis, block_start, block_period = 'before_correction', i, chapter_period
        elif re.fullmatch(r'更正后[：:]?', s) or s.startswith('更正后：'):
            if block_start is not None:
                blocks.append((basis, block_period, block_start, i))
            basis, block_start, block_period = 'after_correction', i, chapter_period
    if block_start is not None:
        blocks.append((basis, block_period, block_start, len(lines)))
    for basis, period, lo, hi in blocks:
        if period is None:
            continue
        decls = unit_declarations(lines, lo, min(hi, lo + 12))
        uniq = {(c, u) for c, u in decls}
        if not uniq:
            doc_uniq = _norm_decls({(c, u) for c, u in unit_declarations(lines, 0, len(lines))})
            if len(doc_uniq) == 1:
                uniq = doc_uniq
        sec = {'idx': lo, 'continued': False}
        cols = None
        money_cols = []
        for k in range(lo, hi):
            line = lines[k]
            ls = re.sub(r'\s+', '', line)
            if re.search(r'项目', ls) and re.search(
                    r'20\d\d年\d{1,2}月\d{1,2}日|期末余额|期初余额|本期金额|上期金额|调整数', ls):
                hdr = [line] + ([lines[k + 1]] if k + 1 < hi else [])
                hcols = _header_columns(hdr, 'balance', period, '',
                                        lines[k:min(hi, k + 20)])
                if hcols:
                    cols = hcols
                    money_cols = [c for c in cols if c['cls']['kind'] not in ('adjustment_amount', 'ratio')]
                    for c in money_cols:
                        if c['cls']['basis'] == 'original':
                            c['cls']['basis'] = basis
                    continue
            if not money_cols:
                continue
            for field, (stmt, aliases) in FIELDS.items():
                for alias in aliases:
                    le = _alias_match(line, alias)
                    if le is None:
                        continue
                    toks = [t for t in row_tokens(line) if not t['is_percent']
                            and t['x0'] >= _vx(line, le) - 2]
                    before = len(cells)
                    _emit_row_cells(cells, toks, money_cols, cols, field, alias,
                                    line, page_of[k], f"correction:{period}:{lo}",
                                    'consolidated', stmt, period, uniq, uniq,
                                    _row_unit(line), {**meta, 'version_event': 'correction'}, sec)
                    for c in cells[before:]:
                        c['adjustment_basis'] = basis
                        if c['column_period'] and c['column_period'] != period:
                            c['flags'].append('comparative_column_not_report_period')
                    break
                else:
                    continue
                break
    return cells

# ---------------------------------------------------------------- PIT snapshot
def known_from(announcement_date, trading_days=None, same_day_multi=False):
    """First date the announcement is usable: with no intraday timestamp,
    the close of the first full trading day after announcement. Without a
    calendar, fall back to announcement_date+1 calendar day and flag via
    caller. Same-day multi-version groups are unorderable intraday and use
    the same rule (never pick by version order)."""
    d = date.fromisoformat(announcement_date)
    if trading_days:
        for td in trading_days:
            t = date.fromisoformat(td) if isinstance(td, str) else td
            if t > d:
                return t.isoformat()
        return None
    return (d + timedelta(days=1)).isoformat()

def pit_snapshot(rows, as_of, trading_days=None):
    """rows: wide dicts with code/report_period/announcement_date/
    announcement_id/version_event/fields. Returns {(code,period): row}
    using only announcements known by as_of (double gate: announcement and
    report period <= as_of, report period within 2016-2022 for this batch).
    An unparsed correction blocks falling back to the last numeric version:
    fields become None with flag pending_unparsed_correction. Lookahead
    fields (version_seq/count/superseded_by) are never emitted."""
    by_key = {}
    for r in rows:
        if r['announcement_date'] > as_of or r['report_period'] > as_of:
            continue
        if not ('2016-01-01' <= r['report_period'] <= '2022-12-31'):
            continue
        by_key.setdefault((r['code'], r['report_period']), []).append(r)
    out = {}
    for key, rs in by_key.items():
        # same-day multi-version: unorderable, all become known together
        rs = sorted(rs, key=lambda r: (r['announcement_date'], r['announcement_id']))
        usable = []
        for r in rs:
            same_day = sum(1 for x in rs if x['announcement_date'] == r['announcement_date']) > 1
            kf = known_from(r['announcement_date'], trading_days, same_day)
            if kf and kf <= as_of:
                usable.append((kf, r))
        if not usable:
            continue
        latest_date = max(r['announcement_date'] for _, r in usable)
        latest = [r for _, r in usable if r['announcement_date'] == latest_date]
        if len(latest) > 1:
            # unorderable same-day versions: NaN is missing, not a value.
            # An unparsed correction in the group blocks everything
            # (fail closed) unless pairing evidence is supplied upstream.
            merged = dict(latest[0])
            def _present(v):
                return v is not None and not (isinstance(v, float) and v != v)
            if any(r.get('version_event') == 'correction'
                   and not r.get('correction_parsed') for r in latest):
                for f in FIELDS:
                    merged[f] = None
                merged['flags'] = 'same_day_unparsed_correction_blocks_all'
            else:
                for f in FIELDS:
                    vals = {r.get(f) for r in latest if _present(r.get(f))}
                    merged[f] = vals.pop() if len(vals) == 1 else None
                merged['flags'] = 'same_day_multiversion_unorderable'
            out[key] = _strip_lookahead(merged)
            continue
        r = latest[0]
        if r.get('version_event') == 'correction' and not r.get('correction_parsed'):
            blocked = dict(r)
            for f in FIELDS:
                blocked[f] = None
            blocked['flags'] = 'pending_unparsed_correction_no_fallback'
            out[key] = _strip_lookahead(blocked)
        else:
            out[key] = _strip_lookahead(dict(r))
    return out

def _strip_lookahead(row):
    for k in list(row):
        if k.startswith(('version_seq', 'version_count', 'superseded_by', 'is_first_version',
                         'first_announcement_date')):
            row.pop(k, None)
    return row
