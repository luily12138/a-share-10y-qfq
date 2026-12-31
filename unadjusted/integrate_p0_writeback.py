"""回写: derived -> data_by_year + supplemental; 退市表回填amount/turnover; 同步仓 unadjusted + audit/证据."""
import pandas as pd, numpy as np, os, shutil, glob, json
BASE='/home/hatch/workspace/a-share-unadjusted'; REPO='/home/hatch/workspace/a-share-10y-qfq/unadjusted'
os.chdir(BASE)
der=pd.read_parquet('/tmp/integrate_p0_derived.parquet')
for y in range(2016,2027):
    df=pd.read_parquet(f'data_by_year/daily_unadjusted_{y}.parquet')
    m=df.merge(der,on=['date','symbol'],how='left',validate='one_to_one')
    assert len(m)==len(df)
    m['pre_close_official']=m.pre_close_official_new
    m['is_ex_div_event']=m.is_ex_div_event_new.astype(int)
    m['is_st']=m.is_st_any
    m['upper_limit']=m.upper_new; m['lower_limit']=m.lower_new
    cols=['date','symbol','code','open','high','low','close','volume_shares','pre_close','amount','turnover',
          'upper_limit','lower_limit','is_st','is_st_star','is_st_other','is_st_any','adjust_factor',
          'pre_close_official','is_ex_div_event','total_shares','total_mkt_cap']
    m=m[cols]
    m.to_parquet(f'data_by_year/daily_unadjusted_{y}.parquet',index=False)
    m[['date','symbol','code','pre_close_official','is_ex_div_event','is_st','is_st_star','is_st_other','is_st_any','upper_limit','lower_limit']].to_parquet(f'supplemental/preclose_st_limits_{y}.parquet',index=False)
    m[['date','symbol','code','is_st','is_st_star','is_st_other','is_st_any','upper_limit','lower_limit','total_shares','total_mkt_cap']].to_parquet(f'supplemental/shares_st_limits_{y}.parquet',index=False)
    print(y,len(m),'conf',int(((m.high>m.upper_limit+0.005)|(m.low<m.lower_limit-0.005)).sum()),flush=True)
# delisted amount/turnover backfill
dl=pd.read_parquet('delisted_daily_unadjusted.parquet')
at=pd.read_parquet('delisted_amount_turnover.parquet')
dl=dl.drop(columns=['amount','turnover'],errors='ignore').merge(at,on=['date','symbol','code'],how='left',validate='one_to_one')
assert dl.amount.notna().all() and dl.turnover.notna().all(), (dl.amount.isna().sum(),dl.turnover.isna().sum())
dl.to_parquet('delisted_daily_unadjusted.parquet',index=False)
print('delisted',dl.shape)
# sync repo
os.makedirs(f'{REPO}/audit',exist_ok=True)
sync_files=['stock_master.csv','ex_div_events.parquet','st_intervals_sh.parquet','st_events_sh_cninfo.parquet',
            'delisted_daily_unadjusted.parquet','integrate_p0.py','integrate_p0_writeback.py','integrate_p0_stats.json']
for f in sync_files: shutil.copy2(f,f'{REPO}/{f}')
for pat in ['data_by_year/*.parquet','supplemental/preclose_st_limits_*.parquet','supplemental/shares_st_limits_*.parquet']:
    for f in glob.glob(pat): shutil.copy2(f,f'{REPO}/{f}')
audit_files=['rights_issue_events.parquet','rights_issue_events.csv','rights_issue_preclose_fixes.csv',
 'rights_issue_validation.md','rights_issue_cninfo_announcements.csv',
 'equity_announcements_check.md','equity_announcements_check.csv','delisted_amount_turnover.parquet','delisted_st_status.csv',
 'financial_pit_validation.md','financial_pit_sample_extract.csv','financial_pit_announcements_002168_002197.csv',
 'audit_20261231_600734_st/report_600734_st_audit.md','audit_20261231_600734_st/shida600734_fix.csv',
 'audit_20261231_600734_st/st_type_transitions.csv','audit_20261231_600734_st/st_transitions_summary.json',
 'limit_audit/limit_audit_report.md','limit_audit/limit_conflicts.csv','limit_audit/limit_fixes.csv',
 'limit_audit/stock_master_dup_fix.csv','limit_audit/sample_verification.csv','limit_audit/limit_attribution_stats.csv']
for f in audit_files: shutil.copy2(f,f'{REPO}/audit/{os.path.basename(f)}')
print('synced repo, audit files',len(audit_files))
