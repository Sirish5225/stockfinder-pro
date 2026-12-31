"""Exchange-local boundaries and chart-only aggregation for the D&S screen."""
from datetime import date, datetime, timedelta, timezone
import calendar
import math
import os

IST = timezone(timedelta(hours=5, minutes=30))
PERIODS = {'month': 1, 'quarter': 3, 'halfyear': 6, 'year': 12}
INTRADAY = {'15minute': 15, '125minute': 125}
HOLIDAYS = frozenset(d.strip() for d in os.getenv('SFP_ZONE_HOLIDAYS', '').split(','))
ONE = timedelta(days=1)


def session(day):
    return day.weekday() < 5 and day.isoformat() not in HOLIDAYS


def previous(day):
    while not session(day):
        day -= ONE
    return day


def first(day, tf):
    if tf == 'day':
        return day
    if tf == 'week':
        return day - timedelta(days=day.weekday())
    size = PERIODS[tf]
    return day.replace(day=1, month=1 + (day.month - 1) // size * size)


def last(day, tf):
    if tf == 'day':
        return day
    if tf == 'week':
        return previous(first(day, tf) + timedelta(days=4))
    month = first(day, tf).month + PERIODS[tf] - 1
    return previous(date(day.year, month, calendar.monthrange(day.year, month)[1]))


def expected(now, tf):
    """Most recent closed period. Allow two minutes for history publication."""
    d = now.date()
    if tf == "day" and not session(d):
        return previous(d)
    end = last(d, tf)
    if d > end or (d == end and (now.hour, now.minute) >= (15, 32)):
        return end
    return previous(first(d, tf) - ONE)


def last_intraday_start(now, tf):
    unit = INTRADAY[tf]
    elapsed = min(375, now.hour*60+now.minute-555-2)
    day = now.date()
    if not session(day) or elapsed < unit:
        day = previous(day-ONE)
        elapsed = 375
    midnight = datetime(day.year,day.month,day.day,tzinfo=IST)
    return midnight+timedelta(minutes=555+(elapsed//unit-1)*unit)


def local(value):
    t = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return t.astimezone(IST) if t.tzinfo else t.replace(tzinfo=IST)


def confirmation(value, tf):
    t = local(value)
    if tf in INTRADAY:
        return (t + timedelta(minutes=INTRADAY[tf])).isoformat()
    end = last(t.date(), tf)
    return end.isoformat() + 'T15:30:00+05:30'


def prices(row):
    o,h,l,c = map(float, row[1:5])
    if not (math.isfinite(h) and 0 < l <= min(o,c) <= max(o,c) <= h):
        raise ValueError('Invalid OHLC')
    return o,h,l,c


def combine(t, values):
    return dict(time=t, open=values[0][0], high=max(v[1] for v in values),
                low=min(v[2] for v in values), close=values[-1][3])


def minute_tail(rows, tf, now):
    """Use the provider's session minutes. Never synthesize the open from LTP."""
    if not session(now.date()):
        return [], None
    unit = INTRADAY.get(tf, 375)
    start = now.replace(hour=9,minute=15,second=0,microsecond=0)
    minutes = {}
    for row in rows:
        try:
            t = local(row[0])
            offset = (t-start).total_seconds()/60
            if t <= now and 0 <= offset < 375 and offset.is_integer():
                minutes[int(offset)] = prices(row)
        except (ValueError, TypeError, IndexError, OverflowError):
            continue
    if not minutes:
        return [], None
    bars = []
    for i in range(0, 375, unit):
        group = [minutes[j] for j in range(i, i+unit) if j in minutes]
        if group:
            stamp = int((start+timedelta(minutes=i)).timestamp()) if tf in INTRADAY else now.date().isoformat()
            bars.append(combine(stamp, group))
    return bars, int((start + timedelta(minutes=max(minutes))).timestamp())


def period_tail(daily, today_bar, tf, now):
    """Fold each trading date once. Never label a lone daily bar a full quarter."""
    start = first(now.date(), tf)
    values = {}
    for row in daily:
        try:
            d = local(row[0]).date()
            if start <= d < now.date() and session(d):
                values[d] = prices(row)
        except (ValueError, TypeError, IndexError, OverflowError):
            continue
    if today_bar and today_bar['time'] == now.date().isoformat() and session(now.date()):
        values[now.date()] = prices([None, *(today_bar[k] for k in ('open','high','low','close'))])
    if not values:
        return None
    # Refuse a truncated daily series. Small gaps can be exchange holidays.
    days = sorted(values)
    if (days[0]-start).days > 5 or any((b-a).days > 5 for a,b in zip(days,days[1:])):
        return None
    if today_bar and len(days)==1 and previous(now.date()-ONE)>=start:
        return None
    return combine(start.isoformat(), [values[d] for d in days])
