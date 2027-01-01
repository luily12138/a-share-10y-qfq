"""Regression tests for Batch1 audit fixes (MUSE_FIX P0-1..P0-4).
Run: python -m pytest test_pdf_extract_core.py  (or plain python)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdf_extract_core import extract_text, extract_cells, first_value, pit_snapshot

def row(label, tokens, ends=(42, 58, 74, 90)):
    """Build a layout line: CJK label (visual width 2/char) + right-aligned
    tokens ending at the given visual x positions."""
    line = label
    x = sum(2 if ord(c) > 127 else 1 for c in label)
    for tok, end in zip(tokens, ends):
        if tok is None:
            continue
        pad = end - x - sum(2 if ord(c) > 127 else 1 for c in tok)
        assert pad >= 1, (label, tok, end, x)
        line += ' ' * pad + tok
        x = end
    return line

def hdr(labels, ends=(42, 58, 74, 90)):
    return row('', labels, ends)

# ---- P0-2/3 synthetic four-column selection
def q3_text(tokens, unit='单位：百万元 币种：人民币'):
    return '\n'.join([
        '合并利润表', '2018年1—9月', unit,
        hdr(['本期金额', '上期金额', '年初至报告期末', '上年年初至报告期末'], ends=(42, 62, 82, 102)),
        hdr(['（7-9月）', '（7-9月）', '（1-9月）', '（1-9月）'], ends=(42, 62, 82, 102)),
        row('营业收入', tokens, ends=(42, 62, 82, 102)),
        row('净利润', ['10.00', '20.00', '30.00', '40.00'], ends=(42, 62, 82, 102)),
        row('利润总额', ['11.00', '22.00', '33.00', '44.00'], ends=(42, 62, 82, 102)),
        row('所得税费用', ['1.00', '2.00', '3.00', '4.00'], ends=(42, 62, 82, 102)),
    ])

def test_four_column_zero_first():
    w = extract_text(q3_text(['0', '1,200.00', '500.00', '1,300.00']),
                     '2018-09-30', {'2018-09-30'})
    assert w['2018-09-30']['OPERATE_INCOME'] == 500.00 * 1_000_000

def test_four_column_small_ints():
    w = extract_text(q3_text(['100', '200', '300', '400']),
                     '2018-09-30', {'2018-09-30'})
    assert w['2018-09-30']['OPERATE_INCOME'] == 300 * 1_000_000

def test_four_column_dash_blank_no_shift():
    w = extract_text(q3_text(['—', '1,200.00', '500.00', '1,300.00']),
                     '2018-09-30', {'2018-09-30'})
    assert w['2018-09-30']['OPERATE_INCOME'] == 500.00 * 1_000_000
    cells = extract_cells(q3_text(['0', None, '500.00', '1,300.00']),
                          '2018-09-30', {'2018-09-30'})
    cum = [c for c in cells if c['field'] == 'OPERATE_INCOME'
           and c['column_kind'] == 'cumulative'][0]
    assert cum['printed_value'] == 500.00
    prior_single = [c for c in cells if c['field'] == 'OPERATE_INCOME'
                    and c['column_kind'] == 'prior_single_quarter'][0]
    assert prior_single['value_status'] == 'blank_na'
    assert prior_single['value_yuan'] is None

def test_first_value_legacy_counts_zero_and_small():
    assert first_value('0 1,200.00 500.00 1,300.00', skip_money=2) == 500.00
    assert first_value('100 200 300 400', skip_money=2) == 300

def test_unknown_header_multicolumn_null_no_fallback():
    text = '\n'.join([
        '合并利润表', '单位：元',
        hdr(['甲列', '乙列', '丙列', '丁列']),
        row('营业收入', ['100', '200', '300', '400']),
        row('净利润', ['10', '20', '30', '40']),
    ])
    w = extract_text(text, '2018-12-31', {'2018-12-31'})
    assert 'OPERATE_INCOME' not in w.get('2018-12-31', {})

# ---- P0-1 unit binding
def balance_text(unit_line, values=('1,592,308', '734,649', '857,659', '718,355')):
    return '\n'.join([
        '合并资产负债表', '于2018年12月31日', unit_line,
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('资产总计', [values[0], '1,595,504'], ends=(50, 70)),
        row('负债合计', [values[1], '741,434'], ends=(50, 70)),
        row('所有者权益合计', [values[2], '854,070'], ends=(50, 70)),
        row('归属于母公司股东权益合计', [values[3], '727,244'], ends=(50, 70)),
    ])

def test_600028_million_unit_exact():
    w = extract_text(balance_text('单位：人民币百万元'), '2018-12-31', {'2018-12-31'})
    r = w['2018-12-31']
    assert r['TOTAL_ASSETS'] == 1_592_308_000_000
    assert r['TOTAL_LIABILITIES'] == 734_649_000_000
    assert r['TOTAL_EQUITY'] == 857_659_000_000
    assert r['TOTAL_PARENT_EQUITY'] == 718_355_000_000

def test_unit_confirmed_on_continuation_page_retroactive():
    # first page has no unit line; continuation page confirms 百万元.
    # Staged printed cells must be rescaled, not just unit metadata changed.
    text = '\n'.join([
        '合并资产负债表', '于2018年12月31日',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('资产总计', ['1,592,308', '1,595,504'], ends=(50, 70)),
        '\f合并资产负债表（续）', '于2018年12月31日', '单位：人民币百万元',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('负债合计', ['734,649', '741,434'], ends=(50, 70)),
        row('所有者权益合计', ['857,659', '854,070'], ends=(50, 70)),
        row('归属于母公司股东权益合计', ['718,355', '727,244'], ends=(50, 70)),
    ])
    w = extract_text(text, '2018-12-31', {'2018-12-31'})
    r = w['2018-12-31']
    assert r['TOTAL_ASSETS'] == 1_592_308_000_000
    assert r['TOTAL_LIABILITIES'] == 734_649_000_000
    assert r['TOTAL_EQUITY'] == 857_659_000_000
    assert r['TOTAL_PARENT_EQUITY'] == 718_355_000_000

def test_per_column_unit_header_split_lines():
    text = '\n'.join([
        '合并资产负债表', '于2018年12月31日',
        hdr(['附注', '2018年', '2017年'], ends=(34, 50, 70)),
        hdr(['', '12月31日', '12月31日'], ends=(34, 50, 70)),
        hdr(['', '人民币', '人民币'], ends=(34, 50, 70)),
        hdr(['', '百万元', '百万元'], ends=(34, 50, 70)),
        row('资产总计', ['1,592,308', '1,595,504'], ends=(50, 70)),
        row('负债合计', ['734,649', '741,434'], ends=(50, 70)),
    ])
    w = extract_text(text, '2018-12-31', {'2018-12-31'})
    assert w['2018-12-31']['TOTAL_ASSETS'] == 1_592_308_000_000

def test_units_yuan_qian_wan():
    for unit, scale in [('单位：元', 1), ('单位：千元', 1000), ('单位：万元', 10000)]:
        w = extract_text(balance_text(unit, ('100', '60', '40', '30')),
                         '2018-12-31', {'2018-12-31'})
        assert w['2018-12-31']['TOTAL_ASSETS'] == 100 * scale, unit

def test_unit_unknown_is_null_not_yuan():
    w = extract_text(balance_text(''), '2018-12-31', {'2018-12-31'})
    assert 'TOTAL_ASSETS' not in w.get('2018-12-31', {})
    cells = extract_cells(balance_text(''), '2018-12-31', {'2018-12-31'})
    c = [c for c in cells if c['field'] == 'TOTAL_ASSETS'
         and c['column_kind'] == 'period_end'][0]
    assert c['printed_value'] == 1592308
    assert c['value_yuan'] is None
    assert 'unit_unknown' in c['flags'] and 'amount_not_converted' in c['flags']

def test_unit_conflict_continuous_table_null():
    text = '\n'.join([
        '合并资产负债表', '于2018年12月31日', '单位：万元',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('资产总计', ['1,592,308', '1,595,504'], ends=(50, 70)),
        '\f合并资产负债表（续）', '于2018年12月31日', '单位：百万元',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('负债合计', ['734,649', '741,434'], ends=(50, 70)),
    ])
    cells = extract_cells(text, '2018-12-31', {'2018-12-31'})
    c = [c for c in cells if c['field'] == 'TOTAL_ASSETS'
         and c['column_kind'] == 'period_end'][0]
    assert c['value_yuan'] is None
    assert 'unit_conflict' in c['flags']

def test_unknown_currency_no_fx_guess():
    w = extract_text(balance_text('单位：美元百万元'), '2018-12-31', {'2018-12-31'})
    assert 'TOTAL_ASSETS' not in w.get('2018-12-31', {})
    cells = extract_cells(balance_text('单位：美元百万元'), '2018-12-31', {'2018-12-31'})
    c = [c for c in cells if c['field'] == 'TOTAL_ASSETS'
         and c['column_kind'] == 'period_end'][0]
    assert c['currency'] == 'USD' and c['scale_to_cny'] is None
    assert c['value_yuan'] is None

def test_000557_cfo_not_amplified_10000x():
    text = '\n'.join([
        '合并现金流量表', '单位：元 币种：人民币',
        hdr(['本期金额', '上期金额'], ends=(50, 75)),
        row('经营活动产生的现金流量净额', ['30,738,092.89', '12,000,000.00'], ends=(50, 75)),
        row('经营活动现金流入小计', ['100,000,000.00', '90,000,000.00'], ends=(50, 75)),
        row('经营活动现金流出小计', ['69,261,907.11', '78,000,000.00'], ends=(50, 75)),
    ])
    w = extract_text(text, '2018-12-31', {'2018-12-31'})
    assert w['2018-12-31']['NETCASH_OPERATE'] == 30738092.89

# ---- P0-4 correction split + PIT
def test_correction_split_periods_before_after():
    text = '\n'.join([
        '关于2020年第一季度报告和2020年半年度报告的补充更正公告',
        '一、《2020年第一季度报告全文》更正',
        '更正前：',
        hdr(['项目', '2020年3月31日', '2019年12月31日'], ends=(20, 50, 75)),
        row('合同负债', ['23,220,789.42', None], ends=(50, 75)),
        '更正后：',
        hdr(['项目', '2020年3月31日', '2019年12月31日'], ends=(20, 50, 75)),
        row('合同负债', ['69,253,172.52', None], ends=(50, 75)),
        '二、《2020年半年度报告全文》更正',
        '更正前：',
        hdr(['项目', '2020年6月30日', '2019年12月31日'], ends=(20, 50, 75)),
        row('合同负债', ['24,514,878.18', None], ends=(50, 75)),
        '更正后：',
        hdr(['项目', '2020年6月30日', '2019年12月31日'], ends=(20, 50, 75)),
        row('合同负债', ['71,392,368.75', None], ends=(50, 75)),
        '单位：元',
    ])
    cells = extract_cells(text, None, None,
                          {'is_correction': True,
                           'affected_periods': ['2020-03-31', '2020-06-30'],
                           'version_event': 'correction'})
    got = {(c['report_period'], c['adjustment_basis']): c['value_yuan']
           for c in cells if c['field'] == 'CONTRACT_LIABILITIES'
           and c['column_period'] == c['report_period']
           and c['value_yuan'] is not None}
    assert got[('2020-03-31', 'before_correction')] == 23220789.42
    assert got[('2020-03-31', 'after_correction')] == 69253172.52
    assert got[('2020-06-30', 'before_correction')] == 24514878.18
    assert got[('2020-06-30', 'after_correction')] == 71392368.75
    assert all(c['report_period'] != '2019-12-31' for c in cells
               if c['version_event'] == 'correction')

def test_pit_double_gate_and_unparsed_correction_blocks_fallback():
    rows = [
        {'code': '000010', 'report_period': '2020-06-30',
         'announcement_date': '2020-08-25', 'announcement_id': '1',
         'version_event': 'original', 'TOTAL_ASSETS': 100.0,
         'version_seq': 1, 'version_count': 2, 'superseded_by_date': '2020-09-29'},
        {'code': '000010', 'report_period': '2020-06-30',
         'announcement_date': '2020-09-29', 'announcement_id': '2',
         'version_event': 'correction', 'correction_parsed': False,
         'TOTAL_ASSETS': None},
        {'code': '000010', 'report_period': '2023-12-31',
         'announcement_date': '2024-03-01', 'announcement_id': '3',
         'version_event': 'original', 'TOTAL_ASSETS': 999.0},
    ]
    snap = pit_snapshot(rows, '2020-09-28')
    assert snap[('000010', '2020-06-30')]['TOTAL_ASSETS'] == 100.0
    assert 'version_seq' not in snap[('000010', '2020-06-30')]
    snap = pit_snapshot(rows, '2020-10-15')
    r = snap[('000010', '2020-06-30')]
    assert r['TOTAL_ASSETS'] is None
    assert 'pending_unparsed_correction' in r['flags']
    snap = pit_snapshot(rows, '2024-06-01')
    assert ('000010', '2023-12-31') not in snap  # outside 2016-2022 gate

# ---- INVENTORY / TOTAL_SHARES (added 2027-01-01)
def inv_shares_text(rows, unit='单位：元'):
    return '\n'.join([
        '合并资产负债表', '于2018年12月31日', unit,
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('资产总计', ['1,000,000', '900,000'], ends=(50, 70)),
    ] + rows + [
        row('负债合计', ['600,000', '550,000'], ends=(50, 70)),
        row('所有者权益合计', ['400,000', '350,000'], ends=(50, 70)),
    ])

def test_inventory_and_total_shares_basic_no_provision_or_premium():
    # 存货跌价准备 / 股本溢价 sit next to the target rows and must not be
    # taken for 存货 / 股本 (exact-label match, trailing char rejected)
    text = inv_shares_text([
        row('存货跌价准备', ['999', '888'], ends=(50, 70)),
        row('存货', ['12,345', '10,000'], ends=(50, 70)),
        row('实收资本（或股本）', ['5,000,000', '5,000,000'], ends=(50, 70)),
        row('股本溢价', ['777', '777'], ends=(50, 70)),
    ])
    w = extract_text(text, '2018-12-31', {'2018-12-31'})
    r = w['2018-12-31']
    assert r['INVENTORY'] == 12345
    assert r['TOTAL_SHARES'] == 5000000
    assert '存货' in r['_raw']['INVENTORY']
    # share-capital amount caveat flag must ride along
    assert 'share_capital_amount_yuan_not_verified_share_count' \
        in r['_flags']['TOTAL_SHARES']

def test_total_shares_alias_variants_and_unit_scale():
    for alias in ['实收资本（或股本）', '股本', '实收资本']:
        text = inv_shares_text([
            row(alias, ['321', '300'], ends=(50, 70)),
        ], unit='单位：万元')
        w = extract_text(text, '2018-12-31', {'2018-12-31'})
        # 万元列示 -> yuan amount (321万), proving it is an amount, not shares
        assert w['2018-12-31']['TOTAL_SHARES'] == 321 * 10000, alias

def test_provision_and_premium_only_rows_are_na():
    text = inv_shares_text([
        row('存货跌价准备', ['999', '888'], ends=(50, 70)),
        row('股本溢价', ['777', '777'], ends=(50, 70)),
    ])
    r = extract_text(text, '2018-12-31', {'2018-12-31'})['2018-12-31']
    assert 'INVENTORY' not in r
    assert 'TOTAL_SHARES' not in r

def test_bank_balance_no_inventory_is_na_shares_present():
    text = inv_shares_text([
        row('股本', ['19,405,918', '19,405,918'], ends=(50, 70)),
        row('资本公积', ['100,000', '100,000'], ends=(50, 70)),
    ])
    r = extract_text(text, '2018-12-31', {'2018-12-31'})['2018-12-31']
    assert 'INVENTORY' not in r  # NA, never fabricated 0
    assert r['TOTAL_SHARES'] == 19405918

def test_parent_and_equity_change_tables_not_used():
    text = inv_shares_text([
        row('存货', ['12,345', '10,000'], ends=(50, 70)),
        row('实收资本（或股本）', ['5,000,000', '5,000,000'], ends=(50, 70)),
    ]) + '\n' + '\n'.join([
        '母公司资产负债表', '于2018年12月31日', '单位：元',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('存货', ['1,111', '1,000'], ends=(50, 70)),
        row('实收资本（或股本）', ['9,999,999', '9,999,999'], ends=(50, 70)),
        row('资产总计', ['2,000,000', '1,900,000'], ends=(50, 70)),
        '合并所有者权益变动表',
        row('实收资本（或股本）', ['8,888,888', '8,888,888'], ends=(50, 70)),
    ])
    r = extract_text(text, '2018-12-31', {'2018-12-31'})['2018-12-31']
    assert r['INVENTORY'] == 12345
    assert r['TOTAL_SHARES'] == 5000000

def test_chinese_numeral_note_ref_after_label():
    # 000021-style: 存货 （七） / 股本 （三十四） note refs must not reject the row
    text = inv_shares_text([
        row('存货 （七）', ['3,545,483', '2,367,356'], ends=(50, 70)),
        row('股本 （三十四）', ['1,560,588', '1,471,259'], ends=(50, 70)),
    ])
    r = extract_text(text, '2018-12-31', {'2018-12-31'})['2018-12-31']
    assert r['INVENTORY'] == 3545483
    assert r['TOTAL_SHARES'] == 1560588

def test_bare_title_continuation_inherits_consolidated_scope():
    # bank-style bare 资产负债表 + 资产负债表(续): one consolidated table,
    # equity rows on the continuation page are not parent-company rows
    text = '\n'.join([
        '资产负债表', '2018年12月31日', '单位：百万元',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('资产总计', ['3,939,070', '3,418,592'], ends=(50, 70)),
        '\f资产负债表(续)', '2018年12月31日', '单位：百万元',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('负债合计', ['3,626,087', '3,178,550'], ends=(50, 70)),
        row('股本', ['19,406', '17,170'], ends=(50, 70)),
        row('股东权益合计', ['312,983', '240,042'], ends=(50, 70)),
    ])
    r = extract_text(text, '2018-12-31', {'2018-12-31'})['2018-12-31']
    assert r['TOTAL_SHARES'] == 19406 * 1_000_000
    assert r['TOTAL_LIABILITIES'] == 3626087 * 1_000_000
    assert 'INVENTORY' not in r

def test_bare_parent_table_and_its_continuation_stay_parent():
    text = inv_shares_text([
        row('存货', ['12,345', '10,000'], ends=(50, 70)),
        row('股本', ['5,000,000', '5,000,000'], ends=(50, 70)),
    ]) + '\n' + '\n'.join([
        '资产负债表', '2018年12月31日', '单位：元',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('资产总计', ['2,000,000', '1,900,000'], ends=(50, 70)),
        '\f资产负债表(续)', '2018年12月31日', '单位：元',
        hdr(['2018年12月31日', '2017年12月31日'], ends=(50, 70)),
        row('股本', ['9,999,999', '9,999,999'], ends=(50, 70)),
        row('负债合计', ['1,200,000', '1,100,000'], ends=(50, 70)),
    ])
    r = extract_text(text, '2018-12-31', {'2018-12-31'})['2018-12-31']
    assert r['TOTAL_SHARES'] == 5000000
    assert r['TOTAL_LIABILITIES'] == 600000

if __name__ == '__main__':
    fns = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    for fn in fns:
        fn()
        print('PASS', fn.__name__)
    print(len(fns), 'tests passed')
