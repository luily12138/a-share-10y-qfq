import pandas as pd, json, re, os, numpy as np
base=os.path.expanduser("~/workspace/a-share-unadjusted")
out=f"{base}/work_next/corp_actions"
ca=pd.read_parquet(f"{base}/p0gaps/corporate_actions.parquet")
total_all=len(ca)
ca=ca[ca.symbol.str[:2].isin(['sh','sz'])].copy().reset_index(drop=True)  # HS scope; bj excluded
# announcement list
anns={}
for fn in ["ann_list_raw.jsonl","ann_list_monthly.jsonl"]:
 for line in open(f"{out}/{fn}"):
    j=json.loads(line)
    for a in j.get('announcements') or []:
        aid=str(a.get('announcementId'))
        if aid in anns: continue
        title=re.sub('<[^>]+>','',a.get('announcementTitle') or '')
        anns[aid]=dict(announcement_id=aid,code=str(a.get('secCode')).zfill(6),title=title,
            ann_date=pd.to_datetime(a.get('announcementTime'),unit='ms',utc=True).tz_convert('Asia/Shanghai').strftime('%Y-%m-%d'),
            url="http://static.cninfo.com.cn/"+(a.get('adjunctUrl') or ''))
ann=pd.DataFrame(anns.values())
print("unique announcements",len(ann))
# title filter: implementation announcements, exclude convertible-bond price adjustment, progress, correction? keep correction flagged separately
def is_impl(t):
    if '转股价格' in t or '可转债' in t or '进展公告' in t: return False
    return bool(re.search(r'(权益分派|利润分配|分红派息|派息|送股|转增).*实施',t))
ann['is_impl']=ann.title.apply(is_impl)
print("impl titles",ann.is_impl.sum())
impl=ann[ann.is_impl].copy()
# match code+announcement_date, unique only
grp=impl.groupby(['code','ann_date'])['announcement_id'].apply(list)
ca['match_ids']= [grp.get((c,d),[]) for c,d in zip(ca.code,ca.announcement_date)]
ca['match_n']=ca.match_ids.apply(len)
print(ca.match_n.value_counts().sort_index())
id2={r.announcement_id:r for r in impl.itertuples()}
def pick(row):
    if row.event_type=='rights_issue':
        return row.announcement_id,row.announcement_url,None,'rights_listing_announcement_existing'
    if row.match_n==1:
        a=id2[row.match_ids[0]]; return a.announcement_id,a.url,a.title,'cninfo_ann_list_auto_match_code+announcement_date_unique_unverified_content'
    return None,None,None,('cninfo_ann_list_auto_match_ambiguous_%d'%row.match_n if row.match_n>1 else 'cninfo_ann_list_no_match')
picked=[pick(r) for r in ca.itertuples()]
ca['announcement_id_v2']=[p[0] for p in picked]; ca['announcement_url_v2']=[p[1] for p in picked]
ca['announcement_title']=[p[2] for p in picked]; ca['announcement_match_basis']=[p[3] for p in picked]
# verified 2 from equity_announcements_check.csv
ver=pd.read_csv(f"{base}/equity_announcements_check.csv",dtype=str)
ver_keys={(r.code,r.ex_date_A):r for r in ver.itertuples()}
# rights extra fields
ri=pd.read_parquet(f"{base}/rights_issue_events.parquet")
ri_map={(r.code,r.ex_date):r for r in ri.itertuples()}
rows=[]
for r in ca.itertuples():
    vk=ver_keys.get((r.code,r.ex_date))
    rk=ri_map.get((r.code,r.ex_date)) if r.event_type=='rights_issue' else None
    bonus=r.bonus_ratio if pd.notna(r.bonus_ratio) else None
    transfer=r.transfer_ratio if pd.notna(r.transfer_ratio) else None
    if vk is not None:
        status='verified_announcement_pdf_existing_check'
        ann_id,ann_url,ann_title=vk.cninfo_announcement_id,vk.cninfo_url,vk.announcement_title
        cash_pay=vk.cash_arrival_date_A; tradable=None
        bonus_src='not_applicable_no_bonus'; transfer_src='not_applicable_no_transfer'
        tax=vk.tax_note; tax_basis_status='verified_announcement_text_existing_check'
    elif rk is not None:
        status='verified_cross_source_existing_rights_check'
        ann_id,ann_url,ann_title=r.announcement_id_v2,r.announcement_url_v2,None
        cash_pay=None; tradable=rk.listing_date
        bonus_src=None; transfer_src=None
        tax='配股:认购成本=配股价;获配股份上市日见new_share_tradable_date/listing_date;无股息红利税基'
        tax_basis_status='rule_text_not_per_event'
    else:
        status='unverified_batch_fields_only'
        ann_id,ann_url,ann_title=r.announcement_id_v2,r.announcement_url_v2,r.announcement_title
        cash_pay=r.cash_pay_date if isinstance(r.cash_pay_date,str) else None
        tradable=r.new_share_tradable_date if isinstance(r.new_share_tradable_date,str) else None
        bonus_src=None; transfer_src=None
        parts=[]
        if pd.notna(r.cash_per_share) and r.cash_per_share>0: parts.append('现金税前;个人差别化<=1月20%/1月-1年10%/>1年0%(减持补缴)')
        if bonus and bonus>0: parts.append('送股按面值计股息红利同差别化规则')
        if transfer and transfer>0: parts.append('转增若为资本公积不征个税(资金来源未逐条核实)')
        tax=';'.join(parts) if parts else None
        tax_basis_status='rule_text_not_per_event' if parts else None
    hint=[]
    if bonus and bonus>0: hint.append('bonus:未分配利润/盈余公积未拆分_unverified')
    if transfer and transfer>0: hint.append('transfer:通常资本公积_unverified')
    rows.append(dict(code=r.code,symbol=r.symbol,event_type=r.event_type,record_date=r.record_date,ex_date=r.ex_date,
        cash_pay_date=cash_pay,new_share_tradable_date=tradable,
        cash_per_share=r.cash_per_share,bonus_ratio=bonus,transfer_ratio=transfer,
        bonus_transfer_total_ratio=r.bonus_transfer_total_ratio,
        bonus_funding_source=bonus_src,transfer_funding_source=transfer_src,
        funding_source_unverified_hint=';'.join(hint) if hint else None,
        rights_ratio=r.rights_ratio,rights_price=r.rights_price,
        rights_actual_ratio=(rk.actual_ratio_issue_over_total_before if rk is not None else None),
        rights_pay_start_date=(rk.pay_start_date if rk is not None else None),
        rights_pay_end_date=(rk.pay_end_date if rk is not None else None),
        rights_listing_date=(rk.listing_date if rk is not None else None),
        rights_issue_num=(int(rk.issue_num) if rk is not None else None),
        rights_total_shares_before=(int(rk.total_shares_before) if rk is not None else None),
        tax_basis=tax,tax_basis_status=tax_basis_status,
        announcement_id=ann_id,announcement_url=ann_url,announcement_title=ann_title,
        announcement_date=r.announcement_date,announcement_match_basis=r.announcement_match_basis,
        verification_status=status,source=r.source))
v2=pd.DataFrame(rows).sort_values(['ex_date','code']).reset_index(drop=True)
v2.to_parquet(f"{out}/corporate_actions_v2.parquet",index=False)
v2.to_csv(f"{out}/corporate_actions_v2.csv",index=False)
# holdings verified table (only found verified)
hv=v2[v2.verification_status.str.startswith('verified_announcement')].copy()
hv.to_csv(f"{out}/holdings_hit_verified.csv",index=False)
# coverage stats
def cov(df,col,mask=None):
    d=df if mask is None else df[mask]
    return {'denom':int(len(d)),'non_null':int(d[col].notna().sum()),'pct':round(100*d[col].notna().mean(),2) if len(d) else None}
cash_mask=v2.cash_per_share>0
bt_mask=(v2.bonus_ratio.fillna(0)+v2.transfer_ratio.fillna(0))>0
rights_mask=v2.event_type=='rights_issue'
stats={'rows_hs':len(v2),'rows_all_incl_bj_excluded':total_all,'bj_excluded':int(total_all-len(v2)),
 'by_event_type':v2.event_type.value_counts().to_dict(),
 'verification_status':v2.verification_status.value_counts().to_dict(),
 'announcement_match_basis':v2.announcement_match_basis.value_counts().to_dict(),
 'coverage':{
  'cash_pay_date_all':cov(v2,'cash_pay_date'),'cash_pay_date_cash_gt0':cov(v2,'cash_pay_date',cash_mask),
  'new_share_tradable_all':cov(v2,'new_share_tradable_date'),'new_share_tradable_bonus_transfer_gt0':cov(v2,'new_share_tradable_date',bt_mask),
  'new_share_tradable_bonus_transfer_sh':cov(v2,'new_share_tradable_date',bt_mask&(v2.symbol.str[:2]=='sh')),
  'new_share_tradable_bonus_transfer_sz':cov(v2,'new_share_tradable_date',bt_mask&(v2.symbol.str[:2]=='sz')),
  'announcement_id':cov(v2,'announcement_id'),'announcement_url':cov(v2,'announcement_url'),
  'bonus_funding_source_verified':cov(v2,'bonus_funding_source'),'transfer_funding_source_verified':cov(v2,'transfer_funding_source'),
  'rights_actual_ratio':cov(v2,'rights_actual_ratio',rights_mask),'rights_pay_start':cov(v2,'rights_pay_start_date',rights_mask),
  'rights_pay_end':cov(v2,'rights_pay_end_date',rights_mask),'rights_listing':cov(v2,'rights_listing_date',rights_mask),
  'tax_basis':cov(v2,'tax_basis')},
 'missing_cash_pay_cash_gt0':v2[cash_mask&v2.cash_pay_date.isna()][['code','symbol','record_date','ex_date','cash_per_share','announcement_id']].to_dict('records'),
 'unique_announcements_fetched':int(len(ann)),'impl_title_announcements':int(ann.is_impl.sum())}
json.dump(stats,open(f"{out}/corporate_actions_v2_stats.json","w"),ensure_ascii=False,indent=1)
print(json.dumps(stats,ensure_ascii=False,indent=1))
