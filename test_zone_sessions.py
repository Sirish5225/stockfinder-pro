"""Offline D&S regression checks. No Flask startup, credentials or network."""
import ast
from collections import defaultdict
from concurrent.futures import Future
from contextlib import redirect_stdout
import io
import math
import os
import threading
import time
import unittest
from datetime import datetime as RealTime, date, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, Mock
import pandas as pd
import pytz
import zone_sessions as zs

# Import only the relevant routines, keeping the app's background threads off.
tree=ast.parse(Path(__file__).with_name('server.py').read_text(encoding='utf-8'))
names=set("""
_zone_snapshot_fresh _zone_period_marker _zone_result_fresh _zone_has_period _zone_epoch
_period_rows aggregate_candles completed_zone_intraday zone_strong_stop
_two_base_rbr_clear has_strong_exit_confirmation scan_four_institutional_zones
_zone_confirmation _zone_confirm_date _zone_response_rows zone_recent _precompute_sweep
_chart_tail _sfp_history_has_latest_daily _sfp_zone_history_verified _zone_scan_background
zone_ema20 fetch_historical_candles _begin_zone_job zone_universe zone_cache_status zone_chart""".split())
consts={'ZONE_SEGMENTS','PRECOMPUTE_TIMEFRAMES','_ZONE_LONG_TFS','ZONE_INCOMPLETE_RETRY'}
for node in tree.body:
    if isinstance(node,ast.FunctionDef) and node.name in names:
        node.decorator_list=[]
    elif not (isinstance(node,ast.Assign) and getattr(node.targets[0],'id',None) in consts):
        continue
    exec(compile(ast.Module(body=[node],type_ignores=[]),'server.py','exec'))
_ZONE_IST=pytz.timezone('Asia/Kolkata')
QUOTE_CACHE={}
CANDLE_CACHE_LOCK=threading.RLock()
ZONE_CACHE_LOCK=threading.RLock()
ZONE_JOBS_LOCK=threading.RLock()
ZONE_CACHE={}
ZONE_JOBS={}
PRECOMPUTE_THREAD=None
PRECOMPUTE_STOP=Mock()
PRECOMPUTE_STOP.is_set.return_value=False
PRECOMPUTE_STOP.wait.return_value=False
PRECOMPUTE_UNIVERSES=ZONE_SEGMENTS
_stored_zone_snapshot=lambda *a:(None,None,0)
get_active_universe_list=lambda u:(u,[dict(symbol='DEMO',isin='XYZ',sector=u)])
_start_scan=_begin_zone_job
_begin_zone_job=Mock()
MARKET_INDICES=[]
app=Mock()
CANDLE_CACHE=Mock()
_zone_store_key=lambda u,tf:u+tf
_market_cache_write=Mock()
_persist_zone_snapshot=Mock()

def _zone_window(worker,items):
    for item in items:
        f=Future()
        f.set_result(worker(item))
        yield f,item

jsonify=lambda **kw:kw
_chart_cached=lambda key,ttl,load:load()
def day(s):return zs.local(s)
class datetime(RealTime):
    @classmethod
    def now(cls,tz=None):return clock.astimezone(tz)

def row(stamp):return [stamp,100,112,99,110,500]
def _pb_candles(key,unit):return [row('2026-12-31T09:15:00+05:30'),row('2026-12-31T09:16:00+05:30')]
def _chart_days(key,tf,now):
    d=zs.first(now.date(),tf)
    out=[]
    while d<now.date():
        if zs.session(d):out.append([str(d),89,119,87,101,300])
        d+=zs.ONE
    return out

class TestZones(unittest.TestCase):
    def setUp(self):
        global clock
        clock=day('2026-12-31T09:16:30')
        ZONE_CACHE.clear()
        ZONE_JOBS.clear()
        QUOTE_CACHE.clear()
        _begin_zone_job.reset_mock()
        self.holidays=patch.object(zs,'HOLIDAYS',set())
        self.holidays.start()
        self.addCleanup(self.holidays.stop)

    def test_boundaries(self):
        for tf in ('day','month','quarter','halfyear'):
            early=day('2026-12-31T15:31:59')
            close=day('2026-12-31T15:32:00')
            self.assertLess(zs.expected(early,tf),early.date())
            self.assertEqual(zs.expected(close,tf),close.date())
            self.assertFalse(_zone_snapshot_fresh(tf,early.timestamp(),close.timestamp()))
        self.assertEqual(zs.expected(clock,'week'),date(2026,12,25))
        zs.HOLIDAYS.add('2026-12-25')
        self.assertEqual(zs.expected(clock,'week'),date(2026,12,24))

    def test_chart_route_every_segment(self):
        # Run both chart requests for the same stock in every segment.
        CANDLE_CACHE.get.return_value={'ts':clock.timestamp(),'candles':[row('2026-12-30'),row('2026-12-31')]}
        for segment in ZONE_SEGMENTS:
            params=dict(symbol='DEMO',universe=segment,tf='day')
            with patch.dict(globals(),request=Mock(args=params)),patch.object(time,'time',return_value=clock.timestamp()):
                history=zone_chart()
                self.assertEqual([v['time'] for v in history['candles']],['2026-12-30'])
                params['tail']='1'
                live=zone_chart()
                self.assertTrue(live['running'])
                self.assertEqual([v['time'] for v in live['candles']],['2026-12-31'])
                params['tf']='invalid'
                self.assertEqual(zone_chart()[1],400)

    def test_status_does_not_claim_missing_history_is_fresh(self):
        entry=ZONE_CACHE['FO']={'last_updated':{'day':clock.timestamp()},'day':[], 'missing':{'day':209}}
        job=ZONE_JOBS['FO','day']=dict(total=209,completed=209,done=True,missing=209)
        with patch.dict(globals(),request=Mock(args={})),patch.object(time,'time',return_value=clock.timestamp()):
            status=lambda:zone_cache_status()['timeframes']['day']
            self.assertTrue(status()['ready'])
            self.assertFalse(status()['fresh'])
            self.assertEqual(status()['state'],'partial')
            self.assertTrue(zone_recent()['summary']['FO']['day']['unavailable'])
            job.update(done=False,completed=16,started=clock.timestamp(),data=[])
            self.assertEqual(status()['state'],'scanning')
            self.assertEqual(zone_recent()['summary']['FO']['day']['checked'],16)
            job.update(done=True,completed=209,missing=0)
            entry['missing']['day']=0
            self.assertTrue(status()['fresh'])
            self.assertEqual(status()['state'],'current')
            entry['last_updated']['day']-=72*3600
            self.assertEqual(status()['state'],'saved')
            self.assertFalse(status()['fresh'])

    def test_run_all(self):
        _precompute_sweep()
        wanted={(s,t) for s in ZONE_SEGMENTS for t in PRECOMPUTE_TIMEFRAMES}
        self.assertEqual(len(wanted),35)
        self.assertEqual({c.args[:2] for c in _begin_zone_job.call_args_list},wanted)

    def test_overview(self):
        for segment in ZONE_SEGMENTS:
            entry=ZONE_CACHE[segment]={'last_updated':{}}
            for tf in PRECOMPUTE_TIMEFRAMES:
                entry[tf]=[dict(confirmedDate='2026-12-31'),dict(confirmedDate='2026-12-31',historyStale=True),
                           dict(confirmedDate='2026-12-25'),dict(confirmedDate='2026-12-24'),dict(confirmedDate='2026-11-30')]
                entry['last_updated'][tf]=clock.timestamp()
        summary=zone_recent()['summary']
        for cells in summary.values():
            for cell in cells.values():
                self.assertEqual([cell[k] for k in ('today','week','month','latestCount')],[1,2,3,1])
        ZONE_JOBS[('FO','day')]={'done':False,'data':[],'started':clock.timestamp()}
        self.assertTrue(zone_recent()['summary']['FO']['day']['scanning'])
        self.assertEqual(zone_recent()['summary']['FO']['day']['today'],1)
        ZONE_CACHE['FO']['last_updated']['day']=0
        self.assertEqual(zone_recent()['summary']['FO']['day']['today'],0)

    def test_retry_and_segment_reuse(self):
        global clock
        clock=day('2026-12-31T17:05')
        saved=clock.timestamp()
        def execute(target,args,**kwargs):
            return Mock(start=lambda:target(*args))
        two=[dict(symbol='A',isin='1',sector='Bank'),dict(symbol='B',isin='2',sector='IT')]
        data=[['2026-12-30',110,111,99,100,500],['2026-12-31',101,118,100,117,500]]
        fetch=Mock(return_value=data)
        CANDLE_CACHE.metadata.side_effect=lambda key:dict(ts=saved if key.startswith('1_') else 0)
        with patch.object(time,'time',return_value=saved) as timer,patch.object(threading,'Thread',side_effect=execute),patch.dict(globals(),fetch_historical_candles=fetch),redirect_stdout(io.StringIO()):
            shared={}
            self.assertTrue(_start_scan('FO','day',two,shared=shared))
            job=ZONE_JOBS['FO','day']
            self.assertEqual(job['missingSymbols'],['B'])
            self.assertEqual(len(job['data']),2)
            self.assertEqual(zone_recent()['summary']['FO']['day']['today'],1)
            self.assertEqual(fetch.call_count,2)
            self.assertTrue(_start_scan('NIFTY500','day',[dict(two[0],sector='New')],shared=shared))
            self.assertEqual(fetch.call_count,2)
            self.assertEqual(ZONE_CACHE['NIFTY500']['day'][0]['sector'],'New')
            CANDLE_CACHE.metadata.side_effect=lambda key:dict(ts=saved)
            timer.return_value=saved+181
            self.assertTrue(_start_scan('FO','day',two))
            self.assertEqual(fetch.call_count,3)
            self.assertEqual(fetch.call_args.args[0],'2')
            self.assertEqual(zone_recent()['summary']['FO']['day']['today'],2)
            self.assertFalse(_start_scan('FO','day',two))
            self.assertTrue(_start_scan('FO','day',two,force=True))
            self.assertEqual(fetch.call_count,5)

    def test_weekend_and_missing_intraday(self):
        global clock
        self.assertEqual(zs.expected(day('2027-01-02T19:00'),'day'),date(2027,1,1))
        clock=day('2026-12-31T11:22')
        CANDLE_CACHE.metadata.side_effect=lambda key:dict(verified=True)
        self.assertTrue(_sfp_zone_history_verified('1','125minute',[row('2026-12-31T09:15:00')]))
        self.assertFalse(_sfp_zone_history_verified('1','125minute',[row('2026-12-30T13:25:00')]))
        self.assertFalse(_sfp_zone_history_verified('1','15minute',[]))


    def test_current_period_cannot_confirm(self):
        global clock
        pairs={'day':('2026-12-30','2026-12-31'),'week':('2026-12-21','2026-12-28'),
               'month':('2026-11-01','2026-12-01'),'quarter':('2026-07-01','2026-10-01'),
               'halfyear':('2026-01-01','2026-07-01'),
               '15minute':('2026-12-30T15:15:00','2026-12-31T09:15:00'),
               '125minute':('2026-12-30T13:25:00','2026-12-31T09:15:00')}
        for tf,(a,b) in pairs.items():
            clock=day('2026-12-31T09:16:30')
            rows=[[a,110,111,99,100,500],[b,101,118,100,117,500]]
            self.assertEqual(scan_four_institutional_zones(rows,117,'DEMO',tf),[],tf)
            clock=day('2027-01-01T15:35:00')
            found=scan_four_institutional_zones(rows[::-1],117,'DEMO',tf)
            self.assertEqual([z['pattern'] for z in found],['Drop-Rally'],tf)
            self.assertEqual(found[0]['testCount'],0)

    def test_complete_periods_only(self):
        global clock
        months=[row(f'2026-{m:02}-01') for m in range(1,13)]
        self.assertEqual(len(aggregate_candles(months,'quarter')),3)
        self.assertEqual(len(aggregate_candles(months,'halfyear')),1)
        clock=day('2026-12-31T15:32:00')
        self.assertEqual(len(aggregate_candles(months,'quarter')),4)
        self.assertEqual(len(aggregate_candles(months,'halfyear')),2)
        self.assertEqual(len(aggregate_candles(months[:-1],'halfyear')),1)
        self.assertFalse(_sfp_history_has_latest_daily([row('2026-12-30')]))
        self.assertTrue(_sfp_history_has_latest_daily([row('2026-12-31')]))

    def test_latest_base_patterns(self):
        global clock
        clock=day('2026-12-31T16:05')
        for incoming in ['Rally','Drop']:
            for outgoing in ['Rally','Drop']:
                a=[90,101,89,100] if incoming=='Rally' else [110,111,99,100]
                b=[100,102,98,100.5]
                c=[101,118,100,117] if outgoing=='Rally' else [100,101,81,82]
                bars=[[f'2026-12-{d}',*values,500] for d,values in enumerate((a,b,c),29)]
                matches=scan_four_institutional_zones(bars,140,'DEMO','day',apply_cmp_filter=False)
                self.assertIn(incoming+'-Base-'+outgoing,[z['pattern'] for z in matches])
                self.assertEqual(matches[0]['exitCandleDate'],'2026-12-31')

    def test_running_all(self):
        for tf in PRECOMPUTE_TIMEFRAMES:
            data=_chart_tail('DEMO',tf,clock)
            self.assertTrue(data['running'],tf)
            self.assertEqual(len(data['candles']),1)
            bar=data['candles'][0]
            self.assertEqual(bar['close'],110)
            if tf in ('week','month','quarter','halfyear'):
                self.assertEqual((bar['open'],bar['high'],bar['low']),(89,119,87))

    def test_intraday_buckets(self):
        start=day('2026-12-31T09:15')
        rows=[row((start+timedelta(minutes=i)).isoformat()) for i in range(375)]
        for tf,n in [('15minute',25),('125minute',3)]:
            bars,stamp=zs.minute_tail(rows[::-1]+rows,tf,day('2026-12-31T15:31'))
            self.assertEqual(len(bars),n)
            self.assertEqual(bars[0]['time'],int(start.timestamp()))
            self.assertEqual(zs.confirmation(rows[0][0],tf)[11:16],'09:30' if n==25 else '11:20')
        self.assertEqual(zs.minute_tail(rows,'day',day('2027-01-01T10:00')),([],None))
        self.assertEqual(zs.minute_tail([row('2026-12-31T15:05:00')],'day',clock),([],None))

    def test_identity_and_delays(self):
        q=dict(time='2026-12-31',open=103,high=117,low=100,close=115,asOf=clock.timestamp())
        item=dict(_instrument='XYZ',dayQuote=q)
        QUOTE_CACHE['FO']=dict(data=[item])
        self.assertEqual(_chart_tail('XYZ','day',clock)['source'],'quote')
        self.assertEqual(_chart_tail('OTHER','day',clock)['source'],'minutes')
        self.assertFalse(_chart_tail('XYZ','day',day('2026-12-31T13:00'))['running'])
        self.assertFalse(_chart_tail('XYZ','day',day('2027-01-02T10:00'))['candles'])

    def test_no_previous_close_substitution(self):
        today=dict(time='2026-12-31',open=101,high=115,low=98,close=110)
        self.assertIsNone(zs.period_tail([],today,'quarter',clock))
        self.assertIsNone(zs.period_tail([],today,'week',clock))
        self.assertEqual(zs.minute_tail([row('2026-12-30T09:15')],'day',clock),([],None))

    def test_intraday_confirmation_ist(self):
        z=dict(timeframe='125MINUTE',exitCandleDate='2026-12-31T03:45:00Z',ltp=100,proximal=99,distal=98)
        result=_zone_response_rows([z],'FO')[0]
        self.assertEqual(result['confirmedAt'],'2026-12-31T11:20:00+05:30')
        self.assertNotIn('confirmedAt',z)

if __name__=='__main__':unittest.main()
