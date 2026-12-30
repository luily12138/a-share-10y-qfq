import json, os, glob, math
import pandas as pd
BASE='/home/hatch/workspace/stock-backtest'
data={}
for p in glob.glob(f'{BASE}/kline_tx/*.json'):
    d=json.load(open(p)); rows=[]
    for r in d['kline']:
        # date, open, close, high, low, volume(lots)
        rows.append((r[0],float(r[1]),float(r[2]),float(r[3]),float(r[4]),float(r[5])))
    df=pd.DataFrame(rows,columns=['date','open','close','high','low','vol_lots']).sort_values('date').reset_index(drop=True)
    df['ma5']=df['close'].rolling(5).mean(); df['ma20']=df['close'].rolling(20).mean()
    df['ret20']=df['close']/df['close'].shift(20)-1
    df['amt_approx']=df['vol_lots']*100*df['close']
    df['avg_amt20']=df['amt_approx'].rolling(20).mean()
    df['pct']=df['close']/df['close'].shift(1)-1
    df['idx']=range(len(df))
    data[d['symbol']]={'name':d['name'],'df':df,'by':{r.date:r for r in df.itertuples()}}
# trading calendar Nov-Dec 2026: dates with >=2000 stocks
from collections import Counter
cnt=Counter()
for v in data.values():
    for d in v['df']['date']:
        if '2026-11-01'<=d<='2026-12-30': cnt[d]+=1
cal=sorted([d for d,c in cnt.items() if c>=2000])
print('calendar',cal[0],cal[-1],len(cal))
# weekly first trading days
sel_dates=[]; seen=set()
for d in cal:
    y,w,_=pd.Timestamp(d).isocalendar()
    if (y,w) not in seen: seen.add((y,w)); sel_dates.append(d)
print('selection dates',sel_dates)
def candidates(date):
    out=[]
    for sym,v in data.items():
        r=v['by'].get(date)
        if r is None or r.vol_lots<=0: continue
        if r.idx+1<250: continue
        if not (r.avg_amt20>=1e8): continue
        if not (r.close>r.ma5>r.ma20): continue
        if not (r.ret20>0): continue
        if abs(r.pct)>=0.097: continue
        out.append({'symbol':sym,'name':v['name'],'close':r.close,'ma5':r.ma5,'ma20':r.ma20,'ret20':r.ret20,'avg_amt20':r.avg_amt20,'pct':r.pct})
    out.sort(key=lambda x:-x['ret20'])
    return out
cand_by={d:candidates(d) for d in sel_dates}
for d in sel_dates:
    print(d,'candidates',len(cand_by[d]),[(c['symbol'],c['name'],round(c['ret20']*100,1),round(c['close'],2)) for c in cand_by[d][:5]])
json.dump({d:c[:30] for d,c in cand_by.items()},open(f'{BASE}/candidates_top30.json','w'),ensure_ascii=False,indent=1)

cash=10000.0; holdings={}  # sym -> shares, cost info
trades=[]; equity_curve=[]
pending_sell=set(); pending_ranked=None
def fee_buy(amt): return max(5.0,amt*0.00025)+amt*0.00001
def fee_sell(amt): return max(5.0,amt*0.00025)+amt*0.0005+amt*0.00001
def row(sym,date): return data[sym]['by'].get(date)
def prev_close(sym,date):
    df=data[sym]['df']; sub=df[df['date']<date]
    return float(sub.iloc[-1]['close']) if len(sub) else None
def last_close(sym,date):
    df=data[sym]['df']; sub=df[df['date']<=date]
    return float(sub.iloc[-1]['close']) if len(sub) else 0
def equity_at(date,price='close'):
    tot=cash
    for sym,sh in holdings.items():
        r=row(sym,date)
        p=(r.open if price=='open' and r else last_close(sym,date))
        tot+=sh*p
    return tot
def do_sell(sym,date,reason):
    global cash
    r=row(sym,date)
    if r is None or r.vol_lots<=0: return False
    pc=prev_close(sym,date)
    if pc and r.open<=pc*0.902: 
        trades.append({'date':date,'symbol':sym,'name':data[sym]['name'],'side':'SELL_BLOCKED_LIMITDOWN','shares':holdings[sym],'price':r.open,'reason':reason}); return False
    sh=holdings.pop(sym); amt=sh*r.open; f=fee_sell(amt); cash+=amt-f
    trades.append({'date':date,'symbol':sym,'name':data[sym]['name'],'side':'SELL','shares':sh,'price':r.open,'amount':round(amt,2),'fee':round(f,2),'reason':reason})
    return True
def do_buy(sym,date,equity_ref):
    global cash
    r=row(sym,date)
    if r is None or r.vol_lots<=0: return False
    pc=prev_close(sym,date)
    if pc and r.open>=pc*1.098: return False
    lots=int((0.35*equity_ref)//(100*r.open))
    while lots>=1:
        amt=lots*100*r.open; f=fee_buy(amt)
        if amt+f<=cash: break
        lots-=1
    if lots<1: return False
    amt=lots*100*r.open; f=fee_buy(amt); cash-=amt+f; holdings[sym]=holdings.get(sym,0)+lots*100
    trades.append({'date':date,'symbol':sym,'name':data[sym]['name'],'side':'BUY','shares':lots*100,'price':r.open,'amount':round(amt,2),'fee':round(f,2),'reason':'weekly_selection'})
    return True

for i,date in enumerate(cal):
    # morning executions
    if pending_sell:
        for sym in list(pending_sell):
            if sym in holdings:
                if do_sell(sym,date,'close<=MA20_risk_exit'): pending_sell.discard(sym)
            else: pending_sell.discard(sym)
    if pending_ranked is not None:
        eq=equity_at(date,'open')
        desired=[]
        for c in pending_ranked:
            sym=c['symbol']; r=row(sym,date)
            if r is None: continue
            if sym in holdings or 100*r.open<=0.35*eq:
                # limit-up open not buyable unless already held
                pc=prev_close(sym,date)
                if sym not in holdings and pc and r.open>=pc*1.098: continue
                desired.append(sym)
            if len(desired)>=2: break
        # sell non-desired
        for sym in list(holdings):
            if sym not in desired: do_sell(sym,date,'weekly_rebalance_out')
        # overweight trim for kept
        eq=equity_at(date,'open')
        for sym in list(holdings):
            r=row(sym,date)
            if r and holdings[sym]*r.open>0.40*eq:
                # sell lots to <=35%
                excess=holdings[sym]-int(0.35*eq//(100*r.open))*100
                if excess>=100 and excess<holdings[sym]:
                    amt=excess*r.open; f=fee_sell(amt); cash+=amt-f; holdings[sym]-=excess
                    trades.append({'date':date,'symbol':sym,'name':data[sym]['name'],'side':'SELL_TRIM','shares':excess,'price':r.open,'amount':round(amt,2),'fee':round(f,2),'reason':'overweight>40%'})
        eq=equity_at(date,'open')
        for sym in desired:
            if sym not in holdings: do_buy(sym,date,eq)
        pending_ranked=None
    # close: equity
    eq_close=equity_at(date,'close')
    equity_curve.append({'date':date,'equity':round(eq_close,2),'cash':round(cash,2),'holdings':{s:holdings[s] for s in holdings}})
    # risk exit signals
    for sym in list(holdings):
        r=row(sym,date)
        if r is not None and r.close<=r.ma20:
            pending_sell.add(sym)
    # selection
    if date in sel_dates:
        pending_ranked=cand_by[date]
        # if holding not in top affordable selection, handled next morning; risk sells take precedence
print(json.dumps(trades,ensure_ascii=False,indent=1))
print('final cash',round(cash,2),'holdings',holdings)
final_eq=equity_curve[-1]['equity']; print('final equity',final_eq,'pnl',round(final_eq-10000,2),'ret%',round((final_eq/10000-1)*100,2))
print('pending_sell at end',pending_sell)
pd.DataFrame(trades).to_csv(f'{BASE}/trades.csv',index=False)
pd.DataFrame(equity_curve).to_csv(f'{BASE}/equity_curve.csv',index=False)
json.dump({'trades':trades,'equity_curve':equity_curve,'final_equity':final_eq,'cash':cash,'holdings':holdings,'sel_dates':sel_dates},open(f'{BASE}/backtest_result.json','w'),ensure_ascii=False,indent=1)
