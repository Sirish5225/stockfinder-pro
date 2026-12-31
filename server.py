import os
import sqlite3
import re
import secrets
import json
import hmac
import hashlib
import calendar
import zone_sessions as zs
from flask import abort
from pathlib import Path
import time
from datetime import datetime, date, timedelta, timezone
import pytz
import csv
import io
import gzip
import urllib.request
import urllib.parse
import random
import math
import threading
import concurrent.futures
from collections import defaultdict
import numpy as np
import pandas as pd
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from flask import Flask, jsonify, request, send_from_directory, render_template_string, redirect, url_for, session, g
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import create_engine, text, event
from sqlalchemy.exc import OperationalError, InterfaceError
from sqlalchemy.pool import NullPool
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
CORS(app)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "9f31b85adc90a103684b3c46ac83610a28f9a7b0a99d92bf2c0872e84e8591fe")
if not app.secret_key:
    raise RuntimeError("Set FLASK_SECRET_KEY in your environment before starting StockFinder Pro")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SECURE"] = bool(os.getenv('RENDER'))
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=31)

# Absolute Path Fix for SQLite Database to prevent 'no such table' errors
basedir = os.path.abspath(os.path.dirname(__file__))
db_path = os.getenv('DATABASE_PATH', os.path.join(basedir, 'users.db'))
database_url = os.getenv('DATABASE_URL', '').strip()
if database_url.startswith('postgres://'):
    database_url = 'postgresql+psycopg://' + database_url[len('postgres://'):]
elif database_url.startswith('postgresql://'):
    database_url = 'postgresql+psycopg://' + database_url[len('postgresql://'):]
if os.getenv('RENDER') and not database_url and not os.getenv('DATABASE_PATH'):
    raise RuntimeError('Configure a persistent DATABASE_URL on Render; ephemeral SQLite loses user accounts and subscriptions')
app.config['SQLALCHEMY_DATABASE_URI'] = database_url or ('sqlite:///' + db_path)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
if database_url:
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True, 'pool_recycle': 300, 'connect_args': {'connect_timeout': 10}}

db = SQLAlchemy(app)

# Diagnostic estimates only: application payloads, not actual network/TLS billing.
_EGRESS_LOCK = threading.Lock()
_EGRESS_COUNTS = defaultdict(lambda: [0, 0])
_EGRESS_LAST = time.monotonic()
_EGRESS_ENABLED = os.getenv('SFP_EGRESS_LOG', '1') == '1'

def _egress_note(category, size):
    global _EGRESS_LAST
    if not _EGRESS_ENABLED: return
    with _EGRESS_LOCK:
        totals = _EGRESS_COUNTS[category]
        totals[0] += 1
        totals[1] += max(0, int(size))
        now = time.monotonic()
        if now - _EGRESS_LAST >= 300:
            elapsed = round(now-_EGRESS_LAST)
            snapshot = {k: {'calls':v[0], 'estimated_bytes':v[1]} for k,v in _EGRESS_COUNTS.items()}
            _EGRESS_COUNTS.clear(); _EGRESS_LAST = now
            app.logger.warning('SFP_EGRESS window_seconds=%s %s', elapsed, json.dumps(snapshot, separators=(',',':')))

def _egress_sql_value(value):
    if isinstance(value, str): return len(value.encode('utf-8'))
    if isinstance(value, (bytes, bytearray, memoryview)): return len(value)
    if isinstance(value, dict): return sum(_egress_sql_value(v) for v in value.values())
    if isinstance(value, (list, tuple)): return sum(_egress_sql_value(v) for v in value)
    return 16

def _egress_sql(conn, cursor, statement, parameters, context, executemany):
    if not _EGRESS_ENABLED: return
    try:
        category = 'db:history' if 'historical_candle_store' in statement.lower() else ('db:zones' if 'zone_result_store' in statement.lower() else 'db:other')
        _egress_note(category, len(statement.encode('utf-8')) + _egress_sql_value(parameters))
    except Exception: pass  # diagnostics must not interrupt business queries

if database_url and _EGRESS_ENABLED:
    with app.app_context():
        event.listen(db.engine, 'before_cursor_execute', _egress_sql)

class _EgressHTTPAdapter(HTTPAdapter):
    def send(self, request, **kwargs):
        if _EGRESS_ENABLED:
            try:
                url = urllib.parse.urlsplit(request.url)
                # Fixed labels only; Telegram URLs can contain bot credentials.
                host = url.hostname or ''
                category = 'http:upstox' if host.endswith('upstox.com') else ('http:telegram' if host == 'api.telegram.org' else 'http:other')
                body = request.body
                size = len(request.path_url.encode('utf-8')) + sum(len(str(k))+len(str(v))+4 for k,v in request.headers.items())
                if isinstance(body, (bytes, str)): size += _egress_sql_value(body)
                _egress_note(category, size)
            except Exception: pass
        return super().send(request, **kwargs)

@app.errorhandler(OperationalError)
@app.errorhandler(InterfaceError)
def database_temporarily_unavailable(error):
    db.session.rollback()
    app.logger.warning('Account database unavailable: %s', type(error).__name__)
    if request.path.startswith('/api/'):
        return jsonify(status='error', message='Account database temporarily unavailable. Please retry.'), 503
    return 'Account database temporarily unavailable. Please retry shortly.', 503

app.logger.warning(
    "ACTIVE DATABASE TYPE: %s",
    app.config["SQLALCHEMY_DATABASE_URI"].split(":", 1)[0]
)
if not database_url and os.getenv('RENDER'):
    app.logger.warning('SQLite on Render ephemeral storage can lose accounts on restart. Configure persistent DATABASE_URL (PostgreSQL).')

# User Database Model with Robust Constraints
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    watchlist = db.Column(db.Text, default="")
    reset_otp = db.Column(db.String(6), nullable=True)
    otp_expiry = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class SignupProfile(db.Model):
    __tablename__ = 'signup_profile'
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    mobile = db.Column(db.String(13), nullable=False, default='')
    terms_version = db.Column(db.String(32), nullable=False)
    accepted_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class PendingCheckout(db.Model):
    __tablename__ = 'pending_checkout'
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    plan = db.Column(db.String(20), nullable=False)


def remember_checkout(user, plan):
    if plan in PLAN_DETAILS:
        db.session.merge(PendingCheckout(user_id=user.id, plan=plan))
        db.session.commit()


def resume_account(user, chosen_plan=None):
    if is_admin(user):
        return redirect(url_for('admin_console'))
    if active_subscription(user):
        return redirect(url_for('terminal_app'))
    if access_setting('payments'):
        pending = db.session.get(PendingCheckout, user.id)
        old = Payment.query.filter_by(user_id=user.id, status='created').order_by(Payment.id.desc()).first()
        plan = chosen_plan or (pending.plan if pending else None) or (old.plan if old and not Subscription.query.filter_by(user_id=user.id).first() else None)
        if plan in PLAN_DETAILS:
            remember_checkout(user, plan)
            return redirect(url_for('checkout', plan=plan))
    return redirect(url_for('subscription_details'))


class SignupEmailOTP(db.Model):
    __tablename__ = 'signup_email_otp'
    email = db.Column(db.String(120), primary_key=True)
    digest = db.Column(db.String(64), nullable=False)
    browser_token = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    sent_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)

class PendingSignup(db.Model):
    __tablename__ = 'pending_signup'
    email = db.Column(db.String(120), primary_key=True)
    browser_token = db.Column(db.String(64), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    mobile = db.Column(db.String(13), nullable=False, default='')
    plan = db.Column(db.String(20), nullable=False, default='')
    accepted_at = db.Column(db.DateTime, nullable=False)

class SignupOTPRate(db.Model):
    __tablename__ = 'signup_otp_rate'
    key = db.Column(db.String(64), primary_key=True)
    started_at = db.Column(db.DateTime, nullable=False)
    count = db.Column(db.Integer, nullable=False, default=0)

class DeviceLogin(db.Model):
    __tablename__ = 'device_login'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked = db.Column(db.Boolean, nullable=False, default=False)


class LoginActivity(db.Model):
    __tablename__ = 'login_activity'
    session_id = db.Column(db.Integer, db.ForeignKey('device_login.id'), primary_key=True)
    login_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    last_seen = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    ended_at = db.Column(db.DateTime)
    end_reason = db.Column(db.String(32))
    device = db.Column(db.String(300), nullable=False, default='')


class LoginIP(db.Model):
    __tablename__ = 'login_ip'
    session_id = db.Column(db.Integer, db.ForeignKey('device_login.id'), primary_key=True)
    address = db.Column(db.String(45), nullable=False)


def client_ip():
    import ipaddress
    # Render's proxy appends the connecting address to X-Forwarded-For.
    value = request.remote_addr or ''
    if os.getenv('RENDER'):
        forwarded = request.headers.get('X-Forwarded-For', '')
        value = forwarded.split(',')[-1].strip() if forwarded else ''
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return ''


def establish_device_login(user):
    # Every browser/device gets its own independent, revocable login token.
    session.clear()
    session.permanent = True
    token = secrets.token_urlsafe(32)
    record = DeviceLogin(user_id=user.id,
                         token_hash=hashlib.sha256(token.encode()).hexdigest(),
                         expires_at=datetime.utcnow() + timedelta(days=30))
    db.session.add(record)
    db.session.flush()
    db.session.add(LoginActivity(session_id=record.id, device=request.headers.get('User-Agent','')[:300]))
    address = client_ip()
    if address: db.session.add(LoginIP(session_id=record.id, address=address))
    db.session.commit()
    session['user'] = user.email
    session['device_token'] = token


def revoke_device_login():
    token = session.get('device_token')
    if token:
        record = DeviceLogin.query.filter_by(token_hash=hashlib.sha256(token.encode()).hexdigest()).first()
        if record:
            record.revoked = True
            activity = db.session.get(LoginActivity, record.id)
            if activity and not activity.ended_at:
                activity.ended_at = datetime.utcnow()
                activity.end_reason = 'Logout'
            db.session.commit()
    session.clear()

class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    order_id = db.Column(db.String(100), unique=True, nullable=False)
    payment_id = db.Column(db.String(100), unique=True, nullable=True)
    plan = db.Column(db.String(20), nullable=False)
    amount_paise = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), default='created', nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class HistoricalCandleStore(db.Model):
    __tablename__ = 'historical_candle_store'
    cache_key = db.Column(db.String(180), primary_key=True)
    candles_json = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

class ZoneResultStore(db.Model):
    __tablename__ = 'zone_result_store'
    cache_key = db.Column(db.String(100), primary_key=True)
    zones_json = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

class Subscription(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    plan = db.Column(db.String(20), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)

class UserPreference(db.Model):
    __tablename__ = 'user_preference'
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    universe = db.Column(db.String(20), nullable=False, default='FO')
    timeframe = db.Column(db.String(20), nullable=False, default='day')
    zone_filter = db.Column(db.String(20), nullable=False, default='all')
    expiry_reminders = db.Column(db.Boolean, nullable=False, default=True)

PLAN_DETAILS = {'monthly': (99900, 1), 'quarterly': (149900, 3),
                'halfyearly': (299900, 6), 'yearly': (499900, 12)}
RAZORPAY_KEY_ID = os.getenv('RAZORPAY_KEY_ID', "").strip()
RAZORPAY_KEY_SECRET = os.getenv('RAZORPAY_KEY_SECRET', "").strip()

def current_user():
    key = (session.get('user'), session.get('device_token'))
    if getattr(g, '_sfp_user_key', None) == key:
        return g._sfp_user
    user = _current_user_uncached()
    g._sfp_user_key, g._sfp_user = key, user
    return user


def _current_user_uncached():
    email = session.get('user')
    token = session.get('device_token')
    if not email or not token:
        return None
    user = User.query.filter_by(email=email).first()
    if not user:
        return None
    record = DeviceLogin.query.filter_by(
        user_id=user.id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
        revoked=False).first()
    if not record or record.expires_at <= datetime.utcnow():
        return None
    if not email_allowed(user.email): return None
    activity = db.session.get(LoginActivity, record.id)
    if activity and (datetime.utcnow()-activity.last_seen).total_seconds() >= 60:
        activity.last_seen = datetime.utcnow()
        db.session.commit()
    return user

def is_admin(user):
    """Admin access requires a validated device login and configured account."""
    if user is None:
        return False
    admin_email = os.getenv('STOCKFINDER_ADMIN_EMAIL', 'rjithendra7@gmail.com').strip().lower()
    return bool(admin_email and user.email.strip().lower() == admin_email)


class InviteEmail(db.Model):
    email = db.Column(db.String(120), primary_key=True)
    allowed = db.Column(db.Boolean, nullable=False, default=True)

class AccessSetting(db.Model):
    key = db.Column(db.String(32), primary_key=True)
    enabled = db.Column(db.Boolean, nullable=False, default=False)

INITIAL_INVITES = frozenset({'p.durgasankar999@gmail.com','rjithendra7@gmail.com'})
PRIVATE_MESSAGE = 'StockFinder Pro is currently available to invited users only.'

def access_setting(key):
    row = db.session.get(AccessSetting,key)
    return bool(row and row.enabled)

def email_allowed(email):
    email = email.strip().lower()
    if email and email == os.getenv('STOCKFINDER_ADMIN_EMAIL','rjithendra7@gmail.com').strip().lower(): return True
    row = db.session.get(InviteEmail,email)
    if row is not None: return row.allowed
    return email in INITIAL_INVITES or access_setting('public')

def beta_access(user):
    return bool(user and email_allowed(user.email) and (not access_setting('public') or (db.session.get(InviteEmail, user.email) is not None and db.session.get(InviteEmail, user.email).allowed) or user.email in INITIAL_INVITES))

def active_subscription(user):
    if not user or not email_allowed(user.email):
        return False
    if beta_access(user) and not access_setting('payments') and not Subscription.query.filter_by(user_id=user.id).first():
        return True
    # Personal administrator has lifetime access, without creating a fake paid subscription.
    if is_admin(user):
        return True

    # Opt-in development bypass: only for requests originating from and addressed
    # to the local machine. Never enable LOCAL_DEV_SUBSCRIPTION on a hosted service.
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if (os.getenv("LOCAL_DEV_SUBSCRIPTION", "0") == "1"
            and request.remote_addr in {"127.0.0.1", "::1"}
            and request.host.split(":")[0].strip("[]").lower() in local_hosts):
        return True

    sub = Subscription.query.filter_by(user_id=user.id).first()
    return bool(sub and sub.expires_at > datetime.utcnow())

def add_months(start, months):
    year = start.year + (start.month - 1 + months) // 12
    month = (start.month - 1 + months) % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return start.replace(year=year, month=month, day=day)


# WhatsApp alerts: official Cloud API, explicit opt-in, persistent deduplication.
class WhatsAppPreference(db.Model):
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    phone = db.Column(db.String(20), nullable=False)
    enabled = db.Column(db.Boolean, default=False, nullable=False)
    kinds = db.Column(db.Text, default='[]', nullable=False)
    symbols = db.Column(db.Text, default='', nullable=False)
    sectors = db.Column(db.Text, default='', nullable=False)
    consent_at = db.Column(db.DateTime)

class WhatsAppDelivery(db.Model):
    key = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    day = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(20), nullable=False)

WA_KINDS = ['OPEN=LOW','OPEN=HIGH','Long Buildup','Short Buildup','Short Covering','Long Unwinding','Pullback 5M','Pullback 15M']
WA_LOCK = threading.Lock()

def wa_configured():
    return all(os.getenv(k) for k in ('WA_TOKEN','WA_PHONE_ID','WA_TEMPLATE','WA_GRAPH_VERSION'))

def wa_send(phone, kind, symbol, detail):
    if phone.startswith("T"):
        link=db.session.get(TelegramLink,int(phone[1:]))
        return bool(link and link.chat_id and tg_ready() and tg_api("sendMessage",{"chat_id":link.chat_id,"text":f"🔔 STOCKFINDER PRO\n{kind}\nStock: {symbol}\n"+detail.replace(" | ","\n")+"\nFor informational purposes only."}))
    if not wa_configured(): return False
    try:
        r = requests.post('https://graph.facebook.com/'+os.environ['WA_GRAPH_VERSION']+'/'+os.environ['WA_PHONE_ID']+'/messages', headers={'Authorization':'Bearer '+os.environ['WA_TOKEN']}, json={'messaging_product':'whatsapp','to':phone,'type':'template','template':{'name':os.environ['WA_TEMPLATE'],'language':{'code':os.getenv('WA_LANGUAGE','en_US')},'components':[{'type':'body','parameters':[{'type':'text','text':str(v)} for v in (kind,symbol,detail)]}]}}, timeout=12)
        return r.ok and bool(r.json().get('messages'))
    except Exception:
        return False

@app.route('/api/whatsapp-alerts', methods=['GET','POST'])
def wa_settings():
    u=current_user()
    if not u: return jsonify(message='Login required'),401
    pref=db.session.get(WhatsAppPreference,u.id)
    if request.method=='POST':
        if request.headers.get('X-SFP-Alert')!='1' or not request.is_json: return jsonify(message='Invalid request'),400
        d=request.get_json(silent=True) or {}
        if not isinstance(d,dict): return jsonify(message='Invalid settings'),400
        phone=re.sub(r'[ +()-]','',str(d.get('phone','')))
        kinds=d.get('kinds',[])
        enabled=d.get('enabled') is True
        if not re.fullmatch(r'[1-9][0-9]{9,14}',phone) or not isinstance(kinds,list) or any(k not in WA_KINDS for k in kinds): return jsonify(message='Enter valid international number and alert types'),400
        if enabled and (d.get('consent') is not True or not kinds): return jsonify(message='Consent and alert selection required'),400
        if not pref: pref=WhatsAppPreference(user_id=u.id,phone=phone); db.session.add(pref)
        pref.phone=phone; pref.enabled=enabled; pref.kinds=json.dumps(kinds); pref.symbols=str(d.get('symbols',''))[:1000].upper(); pref.sectors=str(d.get('sectors',''))[:1000].upper(); pref.consent_at=datetime.utcnow() if enabled else None
        db.session.commit()
    return jsonify(phone=pref.phone if pref else '',enabled=pref.enabled if pref else False,kinds=json.loads(pref.kinds) if pref else [],symbols=pref.symbols if pref else '',sectors=pref.sectors if pref else '',configured=wa_configured(),worker=os.getenv('WA_WORKER')=='1')

def wa_eligible(u):
    sub=Subscription.query.filter_by(user_id=u.id).first()
    return email_allowed(u.email) and ((beta_access(u) and not access_setting('payments') and not sub) or is_admin(u) or bool(sub and sub.expires_at>datetime.utcnow()))

def wa_deliver(pref, kind, symbol, detail, event):
    day=datetime.now(pytz.timezone('Asia/Kolkata')).date().isoformat()
    key=hashlib.sha256(f'{pref.user_id}:{day}:{kind}:{symbol}:{event}'.encode()).hexdigest()
    with WA_LOCK:
        previous=db.session.get(WhatsAppDelivery,key)
        if previous and previous.status!='failed': return False
        if WhatsAppDelivery.query.filter_by(user_id=pref.user_id,day=day).filter(WhatsAppDelivery.status!='failed').count()>=20: return False
        if previous:
            previous.status='pending'
        else:
            db.session.add(WhatsAppDelivery(key=key,user_id=pref.user_id,day=day,status='pending'))
        db.session.merge(AlertHistoryDetail(key=key,symbol=symbol,kind=kind,detail=detail,channel='Telegram' if str(pref.phone).startswith('T') else 'WhatsApp',timestamp=datetime.now(pytz.timezone('Asia/Kolkata')).isoformat()))
        try: db.session.commit()
        except Exception: db.session.rollback(); return False
        ok=wa_send(pref.phone,kind,symbol,detail)
        db.session.get(WhatsAppDelivery,key).status='accepted' if ok else 'failed'
        db.session.commit()
        return ok

@app.route('/api/whatsapp-alerts/test',methods=['POST'])
def wa_test():
    if request.headers.get('X-SFP-Alert')!='1' or not request.is_json: return jsonify(message='Invalid request'),400
    u=current_user(); pref=db.session.get(WhatsAppPreference,u.id) if u else None
    if not pref or not pref.enabled or not wa_eligible(u): return jsonify(message='Save enabled settings and consent first'),400
    if not wa_configured(): return jsonify(message='Meta API not configured'),503
    ok=wa_deliver(pref,'Test alert','StockFinder Pro','Connection test','test')
    return jsonify(message='Accepted by Meta (delivery not verified)' if ok else 'Not sent: API failure, daily limit or test already attempted today'),200 if ok else 409

def wa_dispatch(rows, kind=None):
    with app.app_context():
        for pref in WhatsAppPreference.query.filter_by(enabled=True).all():
            u=db.session.get(User,pref.user_id)
            if not u or not wa_eligible(u): continue
            kinds=json.loads(pref.kinds); symbols={x.strip() for x in pref.symbols.split(',') if x.strip()}; sectors={x.strip() for x in pref.sectors.split(',') if x.strip()}
            for row in rows:
                sym=row.get('symbol',''); sec=row.get('sector','')
                if not sym or (symbols and sym.upper() not in symbols) or (sectors and sec.upper() not in sectors): continue
                if kind and row.get('state')!='TRIGGERED': continue
                tags=[kind] if kind else [row.get('candleTag'),row.get('buildup') if row.get('oiVerified') else None]
                for tag in tags:
                    if tag in kinds:
                        wa_deliver(pref,tag,sym,f"{sec}; {row.get('direction','')} {row.get('time','')}".strip(),row.get('time','daily') if kind else 'daily')

def wa_loop():
    last_pb={}
    while True:
        try:
            now=datetime.now(pytz.timezone('Asia/Kolkata'))
            if wa_configured() and now.weekday()<5 and (9,20)<= (now.hour,now.minute)<(15,30):
                with app.app_context():
                    prefs=[p for p in WhatsAppPreference.query.filter_by(enabled=True).all() if (u:=db.session.get(User,p.user_id)) and wa_eligible(u)]
                    kinds={k for p in prefs for k in json.loads(p.kinds)}
                if kinds.intersection(WA_KINDS[:6]):
                    rows=fetch_live_upstox_quotes('FO')
                    if isinstance(rows,list): wa_dispatch(rows)
                for tf in ():
                    kind=f'Pullback {tf}M'; key=str(tf)
                    if kind not in kinds: continue
                    with PULLBACK_LOCK:
                        job=PULLBACK_JOBS.get(key)
                        if job and job['done'] and job['updated']!=last_pb.get(key):
                            rows=list(job['data']); last_pb[key]=job['updated']
                        else: rows=[]
                        if not job or (job['done'] and time.time()-job['updated']>tf*60):
                            PULLBACK_JOBS[key]={'data':[],'completed':0,'total':0,'stage':'Starting scan','done':False,'updated':time.time(),'message':None,'diagnostics':{}}
                            threading.Thread(target=_pb_worker,args=(tf,),daemon=True).start()
                    if rows: wa_dispatch(rows,kind)
        except Exception as exc: app.logger.warning('WhatsApp worker: %s',type(exc).__name__)
        time.sleep(60)

class JournalTrade(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    payload = db.Column(db.Text, nullable=False)

@app.route('/journal')
def journal_page():
    if not current_user(): return redirect(url_for('login_page'))
    if not active_subscription(current_user()): return redirect(url_for('subscription_details'))
    return send_from_directory(basedir, 'journal.html')

@app.route('/api/journal', methods=['GET','POST','PUT','DELETE'])
def journal_api():
    u = current_user()
    if not u: return jsonify(message='Login required'),401
    if request.method == 'GET':
        return jsonify([dict(json.loads(r.payload), id=r.id) for r in JournalTrade.query.filter_by(user_id=u.id).order_by(JournalTrade.id.desc()).all()])
    if request.headers.get('X-SFP-Journal') != '1' or not request.is_json: return jsonify(message='Invalid request'),400
    d=request.get_json(silent=True)
    if not isinstance(d,dict): return jsonify(message='Invalid data'),400
    try:
        row = JournalTrade.query.filter_by(user_id=u.id,id=int(d['id'])).first() if request.method != 'POST' else None
        if request.method != 'POST' and not row: return jsonify(message='Trade not found'),404
        if request.method == 'DELETE':
            db.session.delete(row); db.session.commit(); return jsonify(ok=True)
        p={k:str(d.get(k,''))[:1000] for k in ('symbol','segment','exchange','direction','style','expiry','option','entry_time','exit_time','strategy','broker','notes','exit_reason')}
        if not p['symbol'].strip() or p['segment'] not in ('Equity','Futures','Stock Options','Index Options') or p['direction'] not in ('Buy','Sell'): raise ValueError('Invalid instrument or direction')
        for k in ('entry','stop','target','quantity','lots','lot_size','strike','brokerage','stt','exchange_fee','gst','sebi','stamp','dp','other'):
            p[k]=float(d.get(k) or 0)
            if not math.isfinite(p[k]) or p[k]<0 or p[k]>1e12: raise ValueError('Invalid number')
        if p['segment']!='Equity':
            date.fromisoformat(p['expiry'])
            if any(p[k]<1 or not p[k].is_integer() for k in ('lots','lot_size')): raise ValueError('Enter whole lots and lot size')
            p['quantity']=p['lots']*p['lot_size']
        if 'Options' in p['segment'] and (p['strike']<=0 or p['option'] not in ('CE','PE')): raise ValueError('Enter strike and option type')
        if p['quantity']<1 or not p['quantity'].is_integer() or p['entry']<=0: raise ValueError('Enter valid entry and quantity')
        sign=1 if p['direction']=='Buy' else -1
        if sign*(p['entry']-p['stop'])<=0 or sign*(p['target']-p['entry'])<=0: raise ValueError('Invalid stop-loss or target')
        start=datetime.fromisoformat(p['entry_time'])
        p['exit']=None if d.get('exit') in (None,'') else float(d['exit'])
        if p['exit'] is not None:
            if not math.isfinite(p['exit']) or not 0<=p['exit']<=1e12 or datetime.fromisoformat(p['exit_time'])<start: raise ValueError('Invalid exit')
        p['charges']=round(sum(p[k] for k in ('brokerage','stt','exchange_fee','gst','sebi','stamp','dp','other')),2)
        p['gross']=None if p['exit'] is None else round(sign*(p['exit']-p['entry'])*p['quantity'],2)
        p['net']=None if p['gross'] is None else round(p['gross']-p['charges'],2)
        if row is None: row=JournalTrade(user_id=u.id,payload=''); db.session.add(row)
        row.payload=json.dumps(p,allow_nan=False); db.session.commit(); return jsonify(ok=True,id=row.id)
    except (ValueError,TypeError,KeyError,OverflowError) as e:
        db.session.rollback(); return jsonify(message=str(e)),400
    except Exception:
        db.session.rollback()
        app.logger.exception('Trading journal write failed')
        return jsonify(message='Unable to save trade to database. Check server logs.'),500


# Explicit Application Context with Guaranteed Table Creation
with app.app_context():
    try:
        db.create_all()
        print("✅ Database tables created and verified successfully at:", db_path)
    except Exception as e:
        print(f"⚠️ Database initialization error: {e}")

# Persistent HTTP Session Pool to prevent Windows Socket crashes
HTTP_SESSION = requests.Session()
adapter = _EgressHTTPAdapter(
    pool_connections=50,
    pool_maxsize=50,
    max_retries=Retry(total=3, backoff_factor=0.2, status_forcelist=[502, 503, 504])
)
HTTP_SESSION.mount("https://", adapter)
HTTP_SESSION.mount("http://", adapter)

UPSTOX_ACCESS_TOKEN = os.getenv("UPSTOX_ACCESS_TOKEN", "eyJ0eXAiOiJKV1QiLCJrZXlfaWQiOiJza192MS4wIiwiYWxnIjoiSFMyNTYifQ.eyJzdWIiOiJDTDgwMDQiLCJqdGkiOiI2YTZlZGU0YTdkMDdkYzI0NTcxY2IwNjgiLCJpc011bHRpQ2xpZW50IjpmYWxzZSwiaXNQbHVzUGxhbiI6ZmFsc2UsImlzRXh0ZW5kZWQiOnRydWUsImlhdCI6MTc4NTY1MDc2MiwiaXNzIjoidWRhcGktZ2F0ZXdheS1zZXJ2aWNlIiwiZXhwIjoxODE3MjQ0MDAwfQ.QevX5BwRdiDzZNmuSc0CGqDZcN5VP1qK6GXbvziEAik").strip()

QUOTE_CACHE = {
    "FO": {"data": [], "last_updated": 0},
    "NIFTY500": {"data": [], "last_updated": 0},
    "MIDCAP": {"data": [], "last_updated": 0},
    "SMALLCAP": {"data": [], "last_updated": 0},
    "TOTALMARKET": {"data": [], "last_updated": 0}
}
ZONE_CACHE = {
    "FO": {"last_updated": {}},
    "NIFTY500": {"last_updated": {}},
    "MIDCAP": {"last_updated": {}},
    "SMALLCAP": {"last_updated": {}},
    "TOTALMARKET": {"last_updated": {}}
}
from collections import OrderedDict
import zlib

class _CandleStore:
    """Access under CANDLE_CACHE_LOCK. Only packed history stays resident."""
    def __init__(self, limit):
        self.limit = limit
        self.entries = OrderedDict()
        self.used = 0

    def __iter__(self):
        return iter(self.entries)

    def pop(self, key, default=None):
        entry = self.entries.pop(key, None)
        if entry is None:
            return default
        self.used -= entry[2]
        return entry[0]

    def put(self, key, value):
        meta = dict(value)
        packed = zlib.compress(json.dumps(meta.pop('candles'), separators=(',', ':')).encode(), 1)
        size = len(packed) + len(key.encode()) + 640
        with CANDLE_CACHE_LOCK:
            self.pop(key)
            while self.entries and (self.used + size > self.limit or len(self.entries) >= 4096):
                self.pop(next(iter(self.entries)))
            if size <= self.limit:
                self.entries[key] = (meta, packed, size)
                self.used += size

    def metadata(self, key):
        with CANDLE_CACHE_LOCK:
            entry = self.entries.get(key)
            return dict(entry[0]) if entry else {}

    def get(self, key, default=None):
        entry = self.entries.get(key)
        if entry is None:
            return default
        self.entries.move_to_end(key)
        return dict(entry[0], candles=json.loads(zlib.decompress(entry[1])))

CANDLE_CACHE = _CandleStore(max(1, int(os.getenv('SFP_CANDLE_CACHE_MB','24'))) * 1024**2)
CANDLE_CACHE_LOCK = threading.RLock()
ZONE_CACHE_LOCK = threading.RLock()

MIDCAP_UNIVERSE_CACHE = []
SMALLCAP_UNIVERSE_CACHE = []
TOTAL_MARKET_UNIVERSE_CACHE = []
SMART_ORB_SIGNALS = []

MARKET_INDICES = [
    {"symbol": "NIFTY 50", "isin": "NSE_INDEX|Nifty 50"},
    {"symbol": "NIFTY BANK", "isin": "NSE_INDEX|Nifty Bank"},
    {"symbol": "SENSEX", "isin": "BSE_INDEX|SENSEX"},
    {"symbol": "NIFTY FIN SERVICE", "isin": "NSE_INDEX|Nifty Fin Service"},
    {"symbol": "NIFTY IT", "isin": "NSE_INDEX|Nifty IT"}
]

TARGET_FO_SYMBOLS = {
    "AUBANK": "Nifty Bank", "AXISBANK": "Nifty Bank", "BANDHANBNK": "Nifty Bank", "BANKBARODA": "Nifty Bank",
    "BANKINDIA": "Nifty Bank", "MAHABANK": "Nifty Bank", "CANBK": "Nifty Bank", "FEDERALBNK": "Nifty Bank",
    "HDFCBANK": "Nifty Bank", "ICICIBANK": "Nifty Bank", "IDFCFIRSTB": "Nifty Bank", "INDIANB": "Nifty Bank",
    "INDUSINDBK": "Nifty Bank", "KOTAKBANK": "Nifty Bank", "PNB": "Nifty Bank", "RBLBANK": "Nifty Bank",
    "SBIN": "Nifty Bank", "UNIONBANK": "Nifty Bank", "YESBANK": "Nifty Bank",
    "COFORGE": "Nifty IT", "HCLTECH": "Nifty IT", "INFY": "Nifty IT", "KPITTECH": "Nifty IT",
    "LTM": "Nifty IT", "CAMS": "Nifty IT", "MPHASIS": "Nifty IT", "OFSS": "Nifty IT","PERSISTENT": "Nifty IT", "TCS": "Nifty IT",
    "TECHM": "Nifty IT", "WIPRO": "Nifty IT",
    "ASHOKLEY": "Nifty Auto", "BAJAJ AUTO": "Nifty Auto", "BALKRISIND": "Nifty Auto", "BOSCHLTD": "Nifty Auto",
    "EICHERMOT": "Nifty Auto", "FORCEMOT": "Nifty Auto", "HEROMOTOCO": "Nifty Auto", "HYUNDAI": "Nifty Auto",
    "M&M": "Nifty Auto", "MARUTI": "Nifty Auto", "MOTHERSON": "Nifty Auto", "SONACOMS": "Nifty Auto",
    "TATAMOTORS": "Nifty Auto", "TMPV": "Nifty Auto", "TMCV": "Nifty Auto", "TMPVL": "Nifty Auto", "TIINDIA": "Nifty Auto", "TVSMOTOR": "Nifty Auto",
    "UNOMINDA": "Nifty Auto",
    "ALKEM": "Nifty Pharma", "PPLPHARMA": "Nifty Pharma", "APOLLOHOSP": "Nifty Pharma", "AUROPHARMA": "Nifty Pharma", "BIOCON": "Nifty Pharma",
    "CIPLA": "Nifty Pharma", "DIVISLAB": "Nifty Pharma", "DRREDDY": "Nifty Pharma", "FORTIS": "Nifty Pharma",
    "GLENMARK": "Nifty Pharma", "LAURUSLABS": "Nifty Pharma", "LUPIN": "Nifty Pharma", "MANKIND": "Nifty Pharma",
    "MAXHEALTH": "Nifty Pharma", "SUNPHARMA": "Nifty Pharma", "TORNTPHARM": "Nifty Pharma", "ZYDUSLIFE": "Nifty Pharma",
    "HINDALCO": "Nifty Metal", "HINDZINC": "Nifty Metal", "JINDALSTEL": "Nifty Metal",
    "JSWSTEEL": "Nifty Metal", "NATIONALUM": "Nifty Metal", "NMDC": "Nifty Metal", "SAIL": "Nifty Metal",
    "TATASTEEL": "Nifty Metal", "VEDL": "Nifty Metal", "APLAPOLLO": "Nifty Metal",
    "COALINDIA": "Nifty Energy", "ADANIENSOL": "Nifty Energy", "ADANIGREEN": "Nifty Energy", "ADANIPOWER": "Nifty Energy", "BPCL": "Nifty Energy",
    "BHEL": "Nifty Energy", "CGPOWER": "Nifty Energy", "GAIL": "Nifty Energy", "GET&D": "Nifty Energy",
    "HINDPETRO": "Nifty Energy", "IEX": "Nifty Energy", "IOC": "Nifty Energy", "IREDA": "Nifty Energy",
    "JSWENERGY": "Nifty Energy", "NHPC": "Nifty Energy", "NTPC": "Nifty Energy", "ONGC": "Nifty Energy",
    "OIL": "Nifty Energy", "POWERGRID": "Nifty Energy", "PREMIERENE": "Nifty Energy", "RELIANCE": "Nifty Energy",
    "SUZLON": "Nifty Energy", "TATAPOWER": "Nifty Energy", "WAAREEENER": "Nifty Energy", "INOXWIND": "Nifty Energy",
    "PETRONET": "Nifty Energy", "POWERINDIA": "Nifty Energy",
    "360ONE": "Fin Service", "ABCAPITAL": "Fin Service", "ANGELONE": "Fin Service", "BAJFINANCE": "Fin Service",
    "BAJAJFINSV": "Fin Service", "BAJAJHLDNG": "Fin Service", "BSE": "Fin Service", 
    "CDSL": "Fin Service", "CHOLAFIN": "Fin Service", "HDFCAMC": "Fin Service", "HDFCLIFE": "Fin Service",
    "ICICIGI": "Fin Service", "ICICIPRULI": "Fin Service", "IRFC": "Fin Service", "JIOFIN": "Fin Service",
    "KFINTECH": "Fin Service", "LICI": "Fin Service", "LTF": "Fin Service", "LICHSGFIN": "Fin Service",
    "MANAPPURAM": "Fin Service", "MFSL": "Fin Service", "MOTILALOFS": "Fin Service", "MCX": "Fin Service",
    "MUTHOOTFIN": "Fin Service", "NAM-INDIA": "Fin Service", "PAYTM": "Fin Service", "POLICYBZR": "Fin Service",
    "PNBHOUSING": "Fin Service", "PFC": "Fin Service", "RECLTD": "Fin Service", "SBICARD": "Fin Service",
    "SBILIFE": "Fin Service", "SHRIRAMFIN": "Fin Service","BRITANNIA": "Nifty FMCG", "COLPAL": "Nifty FMCG", "DABUR": "Nifty FMCG", "DMART": "Nifty FMCG",
    "GODFRYPHLP": "Nifty FMCG", "GODREJCP": "Nifty FMCG", "HINDUNILVR": "Nifty FMCG", "ITC": "Nifty FMCG",
    "JUBLFOOD": "Nifty FMCG", "MARICO": "Nifty FMCG", "NESTLEIND": "Nifty FMCG", "NYKAA": "Nifty FMCG",
    "PATANJALI": "Nifty FMCG", "RADICO": "Nifty FMCG", "SWIGGY": "Nifty FMCG", "TATACONSUM": "Nifty FMCG",
    "TRENT": "Nifty FMCG", "UNITDSPR": "Nifty FMCG", "VBL": "Nifty FMCG", "VISHAL": "Nifty FMCG",
    "KALYANKJIL": "Nifty FMCG", "TITAN": "Nifty FMCG", 
    "ADANIPORTS": "Realty & Infra", "DLF": "Realty & Infra", "GMRINFRA": "Realty & Infra", "GODREJPROP": "Realty & Infra",
    "LODHA": "Realty & Infra", "NBCC": "Realty & Infra", "OBEROIRLTY": "Realty & Infra", "PHOENIXLTD": "Realty & Infra",
    "PRESTIGE": "Realty & Infra", "RVNL": "Realty & Infra",
    "AMBUJACEM": "Cement & Chem", "GRASIM": "Cement & Chem", "SHREECEM": "Cement & Chem", "ULTRACEMCO": "Cement & Chem",
    "PIIND": "Cement & Chem", "SRF": "Cement & Chem", "UPL": "Cement & Chem",
    "ABB": "Cap Goods & Def", "ADANIENT": "Cap Goods & Def", "AMBER": "Cap Goods & Def", "ASTRAL": "Cap Goods & Def",
    "BDL": "Cap Goods & Def", "BEL": "Cap Goods & Def", "BHARATFORG": "Cap Goods & Def", "BLUESTARCO": "Cap Goods & Def",
    "COCHINSHIP": "Cap Goods & Def", "CROMPTON": "Cap Goods & Def", "CUMMINSIND": "Cap Goods & Def",
    "DIXON": "Cap Goods & Def", "HAL": "Cap Goods & Def", "HAVELLS": "Cap Goods & Def", "HITACHI": "Cap Goods & Def",
    "KAYNES": "Cap Goods & Def", "KEI": "Cap Goods & Def", "LT": "Cap Goods & Def", "MAZDOCK": "Cap Goods & Def",
    "PGEL": "Cap Goods & Def", "PIDILITIND": "Cap Goods & Def", "POLYCAB": "Cap Goods & Def", "SIEMENS": "Cap Goods & Def",
    "SOLARINDS": "Cap Goods & Def", "SUPREMEIND": "Cap Goods & Def", "VOLTAS": "Cap Goods & Def",
    "ATHER": "Telecom & Logistics", "BHARTIARTL": "Telecom & Logistics", "CONCOR": "Telecom & Logistics",
    "DELHIVERY": "Telecom & Logistics", "ETERNAL": "Telecom & Logistics", "IDEA": "Telecom & Logistics",
    "INDIGO": "Telecom & Logistics", "INDUSTOWER": "Telecom & Logistics", "NAUKRI": "Telecom & Logistics",
    "PAGEIND": "Telecom & Logistics", "SAGILITY": "Telecom & Logistics", "INDHOTEL": "Telecom & Logistics"
}

ALL_NSE_EQ_MAP = {}
FO_SECTOR_HINTS = TARGET_FO_SYMBOLS.copy()

FO_SECTOR_HINTS.update({
    'ACUTAAS':'Cement & Chem','ANANDRATHI':'Fin Service','APARINDS':'Cap Goods & Def',
    'ASIANPAINT':'Cement & Chem','ATHERENERG':'Nifty Auto','ATHER':'Nifty Auto','BAJAJ-AUTO':'Nifty Auto',
    'COROMANDEL':'Cement & Chem','CUB':'Nifty Bank','DATAPATTNS':'Cap Goods & Def',
    'ENRIN':'Nifty Energy','GMRAIRPORT':'Realty & Infra','GVT&D':'Nifty Energy',
    'ICICILIFE':'Fin Service','KARURVYSYA':'Nifty Bank','NAVINFLUOR':'Cement & Chem',
    'SYRMA':'Cap Goods & Def','TATAELXSI':'Nifty IT','UJJIVANSFB':'Nifty Bank','VMM':'Nifty FMCG',
    'FORCEMOTORS':'Nifty Auto','ICICIPRULI':'Fin Service','INDHOTEL':'Nifty FMCG',
    'PAGEIND':'Nifty FMCG','SAGILITY':'Nifty IT','NAUKRI':'Nifty IT','ETERNAL':'Nifty FMCG',
})
FO_INDUSTRY_GROUPS = {
    'information technology':'Nifty IT','healthcare':'Nifty Pharma','capital goods':'Cap Goods & Def',
    'chemicals':'Cement & Chem','automobile and auto components':'Nifty Auto',
    'financial services':'Fin Service','consumer services':'Nifty FMCG','consumer durables':'Cap Goods & Def',
    'services':'Telecom & Logistics','fast moving consumer goods':'Nifty FMCG','metals & mining':'Nifty Metal',
    'oil gas & consumable fuels':'Nifty Energy','power':'Nifty Energy','realty':'Realty & Infra',
    'construction':'Realty & Infra','construction materials':'Cement & Chem','telecommunication':'Telecom & Logistics',
    'textiles':'Nifty FMCG','media entertainment & publication':'Telecom & Logistics','diversified':'Cap Goods & Def',
}
FO_SECTOR_GROUPS = frozenset(FO_SECTOR_HINTS.values())

def normalize_fo_sector(symbol, industry=None):
    symbol = str(symbol).strip().upper()
    if symbol in FO_SECTOR_HINTS: return FO_SECTOR_HINTS[symbol]
    key = str(industry or '').strip().casefold()
    for group in FO_SECTOR_GROUPS:
        if key == group.casefold(): return group
    if key in FO_INDUSTRY_GROUPS: return FO_INDUSTRY_GROUPS[key]
    return 'Unclassified'

FO_SYNC_LOCK = threading.RLock()
FO_SYNC_STATUS = {"source": "legacy fallback", "last_success": None, "error": None}
FO_SYNC_INTERVAL = 900
FO_SYNC_DAY = None
FO_SYNC_RETRY = 0
FO_SNAPSHOT = os.path.join(basedir, 'fo_universe_snapshot.json')


_SZ_INDEX_NAMES = {}
def load_all_upstox_instruments(force=False):
    """Load NSE cash symbols without assuming Upstox labels equities as EQ.

    The master may call ordinary shares EQUITY or use a series field instead.
    Reject recognizable debt/fund instruments, but never silently discard the
    entire cash market because an optional classification differs.
    """
    global ALL_NSE_EQ_MAP
    if ALL_NSE_EQ_MAP and not force:
        return ALL_NSE_EQ_MAP
    url = "https://assets.upstox.com/market-quote/instruments/exchange/complete.csv.gz"
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=20) as response:
            with gzip.open(response, 'rt', encoding='utf-8-sig', newline='') as f:
                reader = csv.DictReader(f)
                fields = {str(k).strip().lower(): k for k in (reader.fieldnames or []) if k}
                if not {'instrument_key', 'tradingsymbol'}.issubset(fields):
                    raise ValueError('Instrument master missing instrument_key/tradingsymbol columns')
                accepted = {}
                rejected = 0
                for row in reader:
                    def field(name):
                        return str(row.get(fields[name]) or '').strip() if name in fields else ''
                    key = field('instrument_key')
                    if key.startswith('NSE_INDEX|'):
                        _SZ_INDEX_NAMES[' '.join(key.split('|',1)[1].casefold().replace('&',' and ').split())]=key
                    symbol = field('tradingsymbol').upper()
                    name = field('name') or symbol
                    kind = field('instrument_type').upper()
                    segment = field('segment').upper()
                    series = field('series').upper()
                    if not key.startswith('NSE_EQ|') or not symbol:
                        continue
                    if segment and segment not in ('NSE_EQ', 'NSE_CASH', 'NSE'):
                        continue
                    # Exclude debt and non-share instruments using affirmative
                    # evidence, not an unverified EQ-only classification.
                    if kind in {'BOND', 'DEBT', 'DEB', 'NCD', 'ETF', 'MF', 'FUND', 'REIT', 'INVIT', 'PREF', 'WARRANT', 'RIGHTS'}:
                        rejected += 1; continue
                    if series in {'N0', 'N1', 'N2', 'N3', 'N4', 'N5', 'N6', 'N7', 'N8', 'N9', 'GS', 'GB', 'SG', 'MF'}:
                        rejected += 1; continue
                    if re.match(r'^\d{3,}[A-Z]{1,5}\d{1,}$', symbol):
                        rejected += 1; continue
                    if re.search(r'\b(?:DEBENTURE|DEBENTURES|NON.CONVERTIBLE|BOND|BONDS|TREASURY BILL|GOVERNMENT SECURITY|PREFERENCE SHARE|EXCHANGE TRADED FUND)\b', name, re.I):
                        rejected += 1; continue
                    accepted.setdefault(symbol, {'inst_key': key, 'name': name})
                if not accepted:
                    raise ValueError('No NSE cash-market symbols found in instrument master')
                ALL_NSE_EQ_MAP = accepted
                app.logger.info('Loaded %s NSE cash-market symbols (excluded %s identifiable non-equities)', len(accepted), rejected)
    except Exception as exc:
        app.logger.warning('NSE instrument load failed: %s', exc)
        if force: raise
    return ALL_NSE_EQ_MAP

def _download_fo_universe():
    # NSE's published derivatives lot-size file includes index rows; only
    # symbols with an NSE cash instrument are eligible for this stock scanner.
    headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'text/csv',
               'Referer': 'https://www.nseindia.com/'}
    response = HTTP_SESSION.get('https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv', headers=headers, timeout=15)
    response.raise_for_status()
    reader = csv.DictReader(io.StringIO(response.text.lstrip('\ufeff')))
    fields = {str(k).strip().upper(): k for k in (reader.fieldnames or []) if k}
    if 'SYMBOL' not in fields:
        raise ValueError('NSE F&O CSV missing SYMBOL column')
    symbols = {str(row.get(fields['SYMBOL']) or '').strip().upper() for row in reader}
    symbols.discard('')
    # Refresh the cash master without losing the previous map on failure.
    global ALL_NSE_EQ_MAP
    old_map = ALL_NSE_EQ_MAP
    try:
        inst_map = load_all_upstox_instruments(force=True)
        if not inst_map:
            raise ValueError('Upstox cash master unavailable')
    except Exception:
        ALL_NSE_EQ_MAP = old_map
        raise
    matched = symbols.intersection(inst_map)
    if len(matched) < 150 or len(matched) < 0.90 * len(symbols):
        raise ValueError('Incomplete NSE/Upstox mapping')
    sector_data = get_nifty_500_data()
    return [{'symbol': sym, 'name': inst_map[sym]['name'],
             'sector': normalize_fo_sector(sym, sector_data.get(sym)),
             'isin': inst_map[sym]['inst_key'], 'is_fo': True} for sym in sorted(matched)]


def _load_fo_snapshot():
    try:
        with open(FO_SNAPSHOT, encoding='utf-8') as f:
            payload = json.load(f)
        rows = payload['rows']
        for row in rows:
            row['sector'] = normalize_fo_sector(row['symbol'], row.get('sector'))
        if len(rows) >= 150 and all(r['isin'].startswith('NSE_EQ|') for r in rows):
            FO_SYNC_STATUS.update(source='saved NSE snapshot', last_success=payload.get('last_success'))
            return rows
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return []


def refresh_fo_universe():
    global FO_SYNC_DAY, FO_SYNC_RETRY
    now = datetime.now(pytz.timezone('Asia/Kolkata'))
    day = (now - timedelta(hours=8)).date().isoformat()
    with FO_SYNC_LOCK:
        if time.time() < FO_SYNC_RETRY:
            return
        FO_SYNC_RETRY = time.time() + 300
        try:
            rows = _download_fo_universe()
            previous = set(TARGET_FO_SYMBOLS)
            current = {r['symbol'] for r in rows}
            changed = rows != GLOBAL_MARKET_UNIVERSE
            TARGET_FO_SYMBOLS.clear()
            TARGET_FO_SYMBOLS.update({r['symbol']: r['sector'] for r in rows})
            GLOBAL_MARKET_UNIVERSE[:] = rows
            CORE_MARKET_UNIVERSE[:] = rows
            FO_SYNC_DAY = day
            FO_SYNC_RETRY = time.time() + FO_SYNC_INTERVAL
            FO_SYNC_STATUS.update(source='NSE lot-size CSV + Upstox cash master', last_success=now.isoformat(), error=None, interval_seconds=FO_SYNC_INTERVAL)
            if changed:
                FO_SYNC_STATUS.update(added=sorted(current-previous), removed=sorted(previous-current), last_change=now.isoformat())
            else:
                return
            for cache in (NIFTY500_UNIVERSE_CACHE, MIDCAP_UNIVERSE_CACHE, SMALLCAP_UNIVERSE_CACHE, TOTAL_MARKET_UNIVERSE_CACHE):
                cache.clear()
            for entry in QUOTE_CACHE.values():
                entry.update(data=[], last_updated=0)
            if 'FUTURES_MAP_CACHE' in globals():
                with FUTURES_OI_LOCK:
                    FUTURES_MAP_CACHE.update(until=0, contracts={})
                    FUTURES_OI_CACHE.update(until=0, values={})
            if changed:
                if 'PULLBACK_JOBS' in globals():
                    with PULLBACK_LOCK:
                        for job in PULLBACK_JOBS.values():
                            if job.get('done'): job['updated'] = 0
                if 'ZONE_JOBS' in globals():
                    with ZONE_JOBS_LOCK:
                        for job in ZONE_JOBS.values():
                            if job.get('done'): job['started'] = job['finished'] = 0
                with ZONE_CACHE_LOCK:
                    for entry in ZONE_CACHE.values():
                        entry.clear(); entry['last_updated'] = {}
            app.logger.warning('FO sync: %s stocks; added=%s removed=%s', len(rows), sorted(current-previous), sorted(previous-current))
            try:
                import tempfile
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=basedir, delete=False) as f:
                    json.dump({'rows': rows, 'last_success': now.isoformat()}, f)
                    temp_path = f.name
                os.replace(temp_path, FO_SNAPSHOT)
            except OSError as exc:
                app.logger.warning('FO snapshot write failed: %s', type(exc).__name__)
        except Exception as exc:
            FO_SYNC_STATUS['error'] = str(exc)[:200]
            app.logger.warning('FO sync failed; retaining previous universe: %s', exc)


def load_dynamic_universe():
    saved = _load_fo_snapshot()
    if saved:
        TARGET_FO_SYMBOLS.clear()
        TARGET_FO_SYMBOLS.update({r['symbol']: r['sector'] for r in saved})
        return saved
    inst_map = load_all_upstox_instruments()
    return [{'symbol': sym, 'name': inst_map[sym]['name'], 'sector': normalize_fo_sector(sym, sector),
             'isin': inst_map[sym]['inst_key'], 'is_fo': True}
            for sym, sector in TARGET_FO_SYMBOLS.items() if sym in inst_map]


GLOBAL_MARKET_UNIVERSE = load_dynamic_universe()
CORE_MARKET_UNIVERSE = GLOBAL_MARKET_UNIVERSE.copy()
NIFTY500_UNIVERSE_CACHE = []

def get_nifty_500_data():
    urls = ['https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv', 'https://archives.nseindia.com/content/indices/ind_nifty500list.csv']
    headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'text/csv', 'Referer': 'https://www.nseindia.com/'}
    for url in urls:
        try:
            res = HTTP_SESSION.get(url, headers=headers, timeout=8)
            if res.status_code == 200 and "Symbol" in res.text:
                lines = res.text.strip().splitlines()
                reader = csv.reader(lines)
                next(reader, None)
                return {row[2].strip(): row[1].strip() for row in reader if len(row) > 2}
        except Exception:
            pass
    return {}

def load_nifty500_universe():
    global NIFTY500_UNIVERSE_CACHE
    if NIFTY500_UNIVERSE_CACHE: return NIFTY500_UNIVERSE_CACHE
    inst_map = load_all_upstox_instruments()
    nifty_data = get_nifty_500_data()
    universe, seen = [], set()
    if nifty_data:
        for symbol, nse_sector in nifty_data.items():
            if symbol in inst_map and symbol not in seen:
                seen.add(symbol)
                universe.append({"symbol": symbol, "name": inst_map[symbol]["name"], "sector": TARGET_FO_SYMBOLS.get(symbol) or nse_sector or "NIFTY 500", "isin": inst_map[symbol]["inst_key"], "is_fo": symbol in TARGET_FO_SYMBOLS})
    if not universe:
        for symbol, inst in inst_map.items():
            if symbol not in seen:
                seen.add(symbol)
                universe.append({"symbol": symbol, "name": inst["name"], "sector": TARGET_FO_SYMBOLS.get(symbol, "General"), "isin": inst["inst_key"], "is_fo": symbol in TARGET_FO_SYMBOLS})
    NIFTY500_UNIVERSE_CACHE = universe[:500]
    return NIFTY500_UNIVERSE_CACHE


def get_active_universe_list(univ_type=None):
    u = (univ_type or request.args.get("universe", "FO")).upper()
    if u == "NIFTY500": return ("NIFTY500", load_nifty500_universe())
    return ("FO", GLOBAL_MARKET_UNIVERSE)

def get_index_csv_data(url):
    headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'text/csv', 'Referer': 'https://www.nseindia.com/'}
    try:
        res = HTTP_SESSION.get(url, headers=headers, timeout=8)
        if res.status_code == 200 and "Symbol" in res.text:
            lines = res.text.strip().splitlines()
            reader = csv.reader(lines)
            next(reader, None)
            return {row[2].strip(): row[1].strip() for row in reader if len(row) > 2}
    except Exception:
        pass
    return {}

_INDEX_FILES = {'NIFTY500': ('ind_nifty500list.csv',500),
                'TOTALMARKET': ('ind_niftytotalmarket_list.csv',750),
                'MIDCAP': ('ind_niftymidcap150list.csv',150),
                'SMALLCAP': ('ind_niftysmallcap250list.csv',250)}
_INDEX_LOCKS = {name: threading.Lock() for name in _INDEX_FILES}
_INDEX_STATE = {}

def _index_members(name):
    # NSE supplies the equity ISIN directly. No full exchange download on a click.
    filename, expected = _INDEX_FILES[name]
    with _INDEX_LOCKS[name]:
        now = time.time()
        until, members, digest = _INDEX_STATE.get(name,(0,[],None))
        if now >= until:
            saved, stamp = _market_cache_read('index_members',name)
            age = now-_zone_epoch(stamp) if stamp else float('inf')
            members = saved if isinstance(saved,list) and 0 <= age < 86400 else []
            until = now + (86400-age if members else 30)
            if not members:
                for base in ('https://nsearchives.nseindia.com/content/indices/',
                             'https://www.niftyindices.com/IndexConstituent/'):
                    try:
                        resp = HTTP_SESSION.get(base+filename,headers={'User-Agent':'Mozilla/5.0','Accept':'text/csv'},timeout=(3,5))
                        resp.raise_for_status()
                        rows = {}
                        for row in csv.DictReader(resp.content.decode('utf-8-sig').splitlines()):
                            row = {k.strip():v for k,v in row.items() if k}
                            if not row.get('Symbol'): continue
                            sym = row['Symbol'].strip().upper()
                            isin = row['ISIN Code'].strip().upper()
                            if not re.fullmatch(r'[A-Z0-9&.~-]+',sym) or not re.fullmatch(r'IN[A-Z0-9]{10}',isin):
                                continue
                            rows[sym] = dict(symbol=sym, name=row['Company Name'].strip(),
                                             sector=row['Industry'].strip() or name,isin='NSE_EQ|'+isin)
                        # Allow temporary extra constituents during corporate actions.
                        if not expected <= len(rows) <= expected+20:
                            raise ValueError('Unexpected constituent count')
                        members = list(rows.values())
                        _market_cache_write('index_members',name,members)
                        until = now+86400
                        break
                    except Exception as exc:
                        app.logger.warning('Index download %s: %s',name,type(exc).__name__)
            if not members:
                # NSE download failed (common from cloud servers): use the CSV shipped in the repo.
                try:
                    with open(os.path.join(basedir,'index_lists',filename),encoding='utf-8-sig') as f:
                        for row in csv.DictReader(f):
                            row = {k.strip():(v or '').strip() for k,v in row.items() if k}
                            sym = row.get('Symbol','').upper(); isin = row.get('ISIN Code','').upper()
                            if not sym or not re.fullmatch(r'IN[A-Z0-9]{10}',isin): continue
                            members.append(dict(symbol=sym, name=row.get('Company Name') or sym,
                                                sector=row.get('Industry') or name, isin='NSE_EQ|'+isin))
                    until = now+3600
                    app.logger.warning('Index %s: using bundled CSV (%s stocks)',name,len(members))
                except (OSError, ValueError) as exc:
                    app.logger.warning('Index %s: bundled CSV unavailable: %s',name,type(exc).__name__)
            new_digest = hashlib.sha256(','.join(sorted(x['symbol']+x['isin'] for x in members)).encode()).hexdigest()[:16]
            if digest != new_digest:
                with ZONE_CACHE_LOCK:
                    ZONE_CACHE[name] = {'last_updated':{}}
                with ZONE_JOBS_LOCK:
                    for key in list(ZONE_JOBS):
                        if key[0]==name and ZONE_JOBS[key].get('done'):
                            del ZONE_JOBS[key]
                QUOTE_CACHE[name].update(data=[],last_updated=0)
            _INDEX_STATE[name] = (until,members,new_digest)
        return [dict(x,sector=TARGET_FO_SYMBOLS.get(x['symbol']) or x['sector'],
                     is_fo=x['symbol'] in TARGET_FO_SYMBOLS) for x in members]

def load_nifty500_universe():
    return _index_members('NIFTY500')

def load_midcap_universe():
    return _index_members('MIDCAP')

def load_smallcap_universe():
    return _index_members('SMALLCAP')

_INDEX_WARM_LOCK = threading.Lock()
_INDEX_WARM_AFTER = 0

def _warm_index_lists():
    # Prepare membership only. Never start history scans or extra quote requests.
    global _INDEX_WARM_AFTER
    with _INDEX_WARM_LOCK:
        if time.time() < _INDEX_WARM_AFTER: return
        _INDEX_WARM_AFTER = time.time()+3600
    def warm():
        for name in _INDEX_FILES:
            try: _index_members(name)
            except Exception: app.logger.exception('Index preparation failed: %s',name)
    threading.Thread(target=warm,daemon=True,name='index-lists').start()

def load_total_market_universe():
    return _index_members('TOTALMARKET')

def get_active_universe_list(univ_type=None):
    u = (univ_type or request.args.get("universe", "FO")).upper()
    if u == "NIFTY500": return ("NIFTY500", load_nifty500_universe())
    elif u == "MIDCAP": return ("MIDCAP", load_midcap_universe())
    elif u == "SMALLCAP": return ("SMALLCAP", load_smallcap_universe())
    elif u == "TOTALMARKET": return ("TOTALMARKET", load_total_market_universe())
    return ("FO", GLOBAL_MARKET_UNIVERSE)

def _fo_sync_loop():
    while True:
        refresh_fo_universe()
        time.sleep(60)


@app.route('/api/fo-universe-status')
def fo_universe_status():
    if not is_admin(current_user()): return jsonify(count=len(GLOBAL_MARKET_UNIVERSE))
    return jsonify(count=len(GLOBAL_MARKET_UNIVERSE), next_check=datetime.fromtimestamp(FO_SYNC_RETRY, pytz.timezone('Asia/Kolkata')).isoformat(), **FO_SYNC_STATUS)


@app.route('/admin/fo-sync', methods=['GET', 'POST'])
def admin_fo_sync():
    if not is_admin(current_user()): abort(403)
    if request.method == 'POST':
        if request.form.get('csrf') != session.get('fo_sync_csrf') or not session.get('fo_sync_csrf'): abort(403)
        def run_sync():
            global FO_SYNC_RETRY
            with FO_SYNC_LOCK:
                FO_SYNC_RETRY = 0
                refresh_fo_universe()
        threading.Thread(target=run_sync, daemon=True).start()
        return redirect(url_for('admin_fo_sync'))
    token = session.setdefault('fo_sync_csrf', secrets.token_urlsafe(32))
    return render_template_string("""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>F&O Sync</title></head><body style="background:#080c12;color:#eee;font:16px system-ui;padding:24px"><a style="color:#efb74f" href="/admin">Back to admin</a><h1>F&O Universe Sync</h1><p>Stocks: {{count}} | Automatic interval: 15 minutes</p><pre style="white-space:pre-wrap">{{status}}</pre><form method="post"><input type="hidden" name="csrf" value="{{token}}"><button>Sync Now</button></form><p>Refresh this page after the sync completes.</p></body></html>""", count=len(GLOBAL_MARKET_UNIVERSE), status=json.dumps(FO_SYNC_STATUS, indent=2), token=token)


refresh_fo_universe()
threading.Thread(target=_fo_sync_loop, daemon=True, name='fo-universe-sync').start()


def detect_open_setup(open_p, high_p, low_p):
    if open_p <= 0 or low_p <= 0 or high_p <= 0: return None
    tolerance = min(0.03, open_p * 0.00005)
    if abs(open_p - low_p) <= tolerance: 
        return "OPEN=LOW"
    elif abs(open_p - high_p) <= tolerance: 
        return "OPEN=HIGH"
    return None

def calculate_oi_buildup(price_pct, oi_pct, is_fo, candle_tag):
    """Classify only when genuine previous and current OI exist."""
    if not is_fo or oi_pct is None or abs(oi_pct) < 0.01 or (price_pct is None or abs(price_pct) < 0.01):
        return "Unavailable" if oi_pct is None else "Neutral"
    if price_pct > 0 and oi_pct > 0: return "Long Buildup"
    if price_pct < 0 and oi_pct > 0: return "Short Buildup"
    if price_pct > 0 and oi_pct < 0: return "Short Covering"
    if price_pct < 0 and oi_pct < 0: return "Long Unwinding"
    return "Neutral"

def compute_aggressive_momentum(price_pct, vol_spike, candle_tag):
    score = (abs(price_pct) * 15.0) + (vol_spike * 10.0)
    if candle_tag in ["OPEN=LOW", "OPEN=HIGH"]: score += 35.0
    return round(score, 1)

def generate_sparkline_data(ltp, price_pct):
    base = ltp / (1 + (price_pct / 100)) if price_pct != -100 else ltp * 0.95
    points = [round(base, 2)]
    for _ in range(14):
        change_step = random.uniform(-0.003, 0.003) * base
        base += change_step
        points.append(round(base, 2))
    points[-1] = ltp
    return points

def estimate_delivery_percentage(volume, avg_volume, price_pct):
    if avg_volume <= 0: return 50.0
    vol_ratio = volume / avg_volume
    if vol_ratio > 2.0 and abs(price_pct) < 2.0: base_delivery = 75.0
    elif vol_ratio > 1.5: base_delivery = 65.0
    else: base_delivery = 45.0
    return round(base_delivery, 1)

# Actual near-month NSE futures OI; never derive OI from equity quotes.
FUTURES_MAP_CACHE = {"until": 0, "contracts": {}}
FUTURES_OI_CACHE = {"until": 0, "values": {}}
FUTURES_OI_LOCK = threading.RLock()
FUTURES_OI_DIAGNOSTICS = {"status":"not_checked","mapped":0,"quotes":0,"oi_count":0,"sample_keys":[],"http_status":None}

# Previous completed trading-session futures OI, from exchange-reported daily candles.
# Cache per contract and session date; never infer OI from price or volume.
FUTURES_PREV_OI_CACHE = {}
FUTURES_PREV_OI_LOCK = threading.RLock()
FUTURES_HISTORY_SLOTS = threading.BoundedSemaphore(3)

def _previous_futures_oi(contract):
    key = contract["key"]
    today = datetime.now(pytz.timezone("Asia/Kolkata")).date()
    cache_key = (key, today.isoformat())
    with FUTURES_PREV_OI_LOCK:
        hit = FUTURES_PREV_OI_CACHE.get(cache_key)
        if hit and hit[0] > time.time(): return hit[1]
    # Upstox v3 daily candles: [timestamp, open, high, low, close, volume, oi].
    # Exclude today's unfinished candle, and never use another contract's OI.
    start = today - timedelta(days=12)
    url = ('https://api.upstox.com/v3/historical-candle/'
           + urllib.parse.quote(key, safe='') + '/days/1/'
           + today.isoformat() + '/' + start.isoformat())
    value = None
    try:
        with FUTURES_HISTORY_SLOTS:
            res = HTTP_SESSION.get(url, headers={
                'Accept': 'application/json',
                'Authorization': 'Bearer ' + UPSTOX_ACCESS_TOKEN}, timeout=(5, 12))
        if res.status_code == 200:
            candles = (res.json().get('data') or {}).get('candles') or []
            parsed = []
            for candle in candles:
                if not isinstance(candle, (list,tuple)) or len(candle) < 7: continue
                try:
                    stamp = datetime.fromisoformat(str(candle[0]).replace('Z','+00:00'))
                    day = stamp.astimezone(pytz.timezone('Asia/Kolkata')).date() if stamp.tzinfo else stamp.date()
                    oi = float(candle[6]); close = float(candle[4])
                    if day < today and oi > 0 and close > 0: parsed.append((day,oi,close))
                except (ValueError, TypeError, OverflowError): continue
            if parsed:
                d, oi, close = max(parsed, key=lambda x:x[0])
                value = {"oi": oi, "close": close, "date": d.isoformat()}
        else:
            app.logger.info('Futures daily OI history HTTP %s', res.status_code)
    except (requests.RequestException, ValueError, TypeError) as exc:
        app.logger.info('Futures previous OI unavailable: %s', type(exc).__name__)
    # Retry unavailable history after 20 minutes; successful data cached 6 hours.
    with FUTURES_PREV_OI_LOCK:
        FUTURES_PREV_OI_CACHE[cache_key] = (time.time() + (21600 if value else 1200), value)
    return value

def _previous_oi_batch(contracts):
    result = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(_previous_futures_oi, c): symbol for symbol,c in contracts.items()}
        for task in concurrent.futures.as_completed(futures):
            try: result[futures[task]] = task.result()
            except Exception: result[futures[task]] = None
    return result


def _futures_expiry(value):
    if value is None or str(value).strip() == "": return None
    try:
        n = float(value)
        if n > 1e12: n /= 1000
        if n > 1e9: return datetime.fromtimestamp(n, tz=timezone.utc).date()
    except (ValueError, TypeError, OverflowError, OSError): pass
    try: return datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")).date()
    except ValueError: return None

def _active_futures_contracts():
    with FUTURES_OI_LOCK:
        if time.time() < FUTURES_MAP_CACHE["until"]: return FUTURES_MAP_CACHE["contracts"]
    today = datetime.now(pytz.timezone("Asia/Kolkata")).date()
    valid = set(TARGET_FO_SYMBOLS)
    contracts = {}
    try:
        url = "https://assets.upstox.com/market-quote/instruments/exchange/complete.csv.gz"
        req = urllib.request.Request(url, headers={"User-Agent": "StockFinderPro/1.0"})
        with urllib.request.urlopen(req, timeout=25) as response:
            with gzip.GzipFile(fileobj=response) as archive:
                reader = csv.DictReader(io.TextIOWrapper(archive, encoding="utf-8-sig"))
                for row in reader:
                    kind = str(row.get("instrument_type") or "").upper()
                    key = str(row.get("instrument_key") or "")
                    if kind not in ("FUT", "FUTSTK", "FUTIDX") or not key.startswith("NSE_FO|"): continue
                    expiry = _futures_expiry(row.get("expiry"))
                    if not expiry or expiry < today: continue
                    name = str(row.get("underlying_symbol") or row.get("name") or "").strip().upper()
                    symbol = name if name in valid else None
                    if not symbol:
                        ts = str(row.get("tradingsymbol") or "").upper()
                        matches = [v for v in valid if ts.startswith(v) and len(ts)>len(v) and ts[len(v)].isdigit()]
                        if matches: symbol = max(matches, key=len)
                    if not symbol: continue
                    old = contracts.get(symbol)
                    if old is None or expiry < old["expiry"]:
                        contracts[symbol] = {"key": key, "expiry": expiry, "tradingsymbol": str(row.get("tradingsymbol") or "")}
    except Exception as exc:
        app.logger.warning("Futures instrument mapping unavailable: %s", type(exc).__name__)
    with FUTURES_OI_LOCK:
        FUTURES_MAP_CACHE.update(until=time.time() + (21600 if contracts else 300), contracts=contracts)
    return contracts

def _actual_futures_oi_impl():
    with FUTURES_OI_LOCK:
        if time.time() < FUTURES_OI_CACHE["until"]: return FUTURES_OI_CACHE["values"]
    contracts = _active_futures_contracts()
    FUTURES_OI_DIAGNOSTICS.update(status="no_contracts" if not contracts else "fetching", mapped=len(contracts), quotes=0, oi_count=0, sample_keys=[], http_status=None)
    if not contracts: return {}
    headers = {"Accept":"application/json", "Authorization":f"Bearer {UPSTOX_ACCESS_TOKEN}"}
    result = {}
    items = list(contracts.items())
    for start in range(0, len(items), 100):
        chunk = items[start:start+100]
        try:
            response = HTTP_SESSION.get("https://api.upstox.com/v2/market-quote/quotes", headers=headers,
                params={"instrument_key": ",".join(c["key"] for _,c in chunk)}, timeout=12)
            FUTURES_OI_DIAGNOSTICS["http_status"] = response.status_code
            if response.status_code != 200:
                FUTURES_OI_DIAGNOSTICS["status"] = "quote_http_error"
                app.logger.warning("Futures OI quote HTTP %s", response.status_code)
                continue
            data = response.json().get("data") or {}
            FUTURES_OI_DIAGNOSTICS["quotes"] += len(data)
            if not FUTURES_OI_DIAGNOSTICS["sample_keys"]:
                FUTURES_OI_DIAGNOSTICS["sample_keys"] = list(data.keys())[:3]
            for symbol, contract in chunk:
                key = contract["key"]
                q = data.get(key) or data.get(key.replace("|", ":")) or data.get("NSE_FO:"+contract["tradingsymbol"]) or {}
                if not q:
                    q = next((v for v in data.values() if isinstance(v,dict) and str(v.get("instrument_token") or v.get("instrument_key") or "") in (key,key.replace("|", ":"))), {})
                raw_oi = q.get("oi") or q.get("open_interest")
                try: oi = float(raw_oi)
                except (TypeError,ValueError): continue
                if oi <= 0: continue
                raw_previous = q.get("prev_oi") or q.get("previous_oi") or q.get("previous_open_interest")
                try: prev = float(raw_previous)
                except (TypeError,ValueError): prev = 0
                try: futures_ltp = float(q.get("last_price") or 0)
                except (ValueError,TypeError): futures_ltp = 0
                try: futures_prev_close = float(q.get("prev_close") or q.get("prev_close_price") or 0)
                except (ValueError,TypeError): futures_prev_close = 0
                if futures_prev_close <= 0:
                    try:
                        net = float(q.get("net_change") or 0)
                        if futures_ltp - net > 0: futures_prev_close = futures_ltp - net
                    except (ValueError,TypeError): pass
                result[symbol] = {"oi":oi, "prevOi":prev if prev>0 else None,
                    "futuresLtp": futures_ltp if futures_ltp>0 else None,
                    "futuresPrevClose": futures_prev_close if futures_prev_close>0 else None,
                    "oiPct":round((oi-prev)/prev*100,2) if prev>0 else None,
                    "oiContract":contract["tradingsymbol"], "oiExpiry":contract["expiry"].isoformat(),
                    "oiSource":"NSE futures quote"}
        except (requests.RequestException,ValueError) as exc:
            app.logger.warning("Futures OI quote failed: %s",type(exc).__name__)
    # The quote and the previous daily candle MUST refer to the same futures contract.
    # Preserve futures LTP and the quote's futures previous close where supplied.
    # Quote endpoints often omit previous OI. Fill from the last completed
    # daily candle of the SAME futures contract; preserve quoted previous OI if supplied.
    missing = {sym: contracts[sym] for sym,info in result.items()
               if (info.get("prevOi") is None or not info.get("futuresPrevClose")) and sym in contracts}
    if missing:
        previous = _previous_oi_batch(missing)
        for sym, history in previous.items():
            if not history or sym not in result: continue
            if result[sym].get("prevOi") is None:
                prev = history["oi"]
                result[sym]["prevOi"] = prev
                result[sym]["oiPct"] = round((result[sym]["oi"]-prev)/prev*100, 2)
                result[sym]["prevOiSource"] = "Previous completed futures daily candle"
            if not result[sym].get("futuresPrevClose"):
                result[sym]["futuresPrevClose"] = history["close"]
            result[sym]["previousSessionDate"] = history["date"]
    for info in result.values():
        ltp, previous = info.get("futuresLtp"), info.get("futuresPrevClose")
        info["futuresPricePct"] = round((ltp-previous)/previous*100, 3) if ltp and previous and previous>0 else None
        info["buildup"] = calculate_oi_buildup(info["futuresPricePct"],info.get("oiPct"),True,None) if info["futuresPricePct"] is not None else "Unavailable"
    FUTURES_OI_DIAGNOSTICS["classified_count"] = sum(v.get("buildup") not in ("Unavailable", "Neutral") for v in result.values())
    FUTURES_OI_DIAGNOSTICS["futures_price_count"] = sum(v.get("futuresPricePct") is not None for v in result.values())
    FUTURES_OI_DIAGNOSTICS["prev_oi_count"] = sum(v.get("prevOi") is not None for v in result.values())
    FUTURES_OI_DIAGNOSTICS["oi_count"] = len(result)
    if FUTURES_OI_DIAGNOSTICS["status"] != "quote_http_error":
        FUTURES_OI_DIAGNOSTICS["status"] = "ok" if result else ("quote_keys_or_oi_missing" if FUTURES_OI_DIAGNOSTICS["quotes"] else "empty_quote_response")
    with FUTURES_OI_LOCK:
        if result:
            FUTURES_OI_CACHE.update(until=time.time()+45, values=result)
        else:
            FUTURES_OI_CACHE["until"] = time.time()+90
    return result

# Single-flight OI refresh: never block the equity quote path.
_OI_REFRESH_LOCK = threading.Lock()
_OI_RETRY_AT = 0.0
_QUOTE_FETCH_LOCKS = defaultdict(threading.Lock)
# One bounded pool for all lists and private watchlists in this process.
_QUOTE_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4,thread_name_prefix='quotes')

def _actual_futures_oi():
    with _OI_REFRESH_LOCK:
        return _actual_futures_oi_impl()

def _oi_snapshot():
    global _OI_RETRY_AT
    with FUTURES_OI_LOCK:
        values = FUTURES_OI_CACHE['values']
        due = time.time() >= FUTURES_OI_CACHE['until']
        if due and time.time() >= _OI_RETRY_AT and _OI_REFRESH_LOCK.acquire(blocking=False):
            _OI_RETRY_AT = time.time() + 30
            def refresh():
                try:
                    _actual_futures_oi_impl()
                except Exception as exc:
                    app.logger.warning('Background OI refresh failed: %s', type(exc).__name__)
                finally:
                    _OI_REFRESH_LOCK.release()
            threading.Thread(target=refresh, daemon=True).start()
        return values

def fetch_live_upstox_quotes(univ_type="FO"):
    name=str(univ_type).upper()
    with _QUOTE_FETCH_LOCKS[name if name in _INDEX_FILES else 'FO']:
        rows = _fetch_equity_quotes(univ_type)
    return _attach_quote_oi(rows)

def _attach_quote_oi(rows):
    if isinstance(rows, list):
        values = _oi_snapshot()
        fields = ('oi','prevOi','oiContract','oiExpiry','prevOiSource','oiSource','oiPct',
                  'futuresLtp','futuresPrevClose','futuresPricePct','previousSessionDate')
        enriched = []
        for row in rows:
            info = values.get(row['symbol'], {})
            enriched.append(dict(row, **{k:info.get(k) for k in fields},
                oiVerified=info.get('oiPct') is not None and info.get('futuresPricePct') is not None,
                buildup=info.get('buildup','Unavailable')))
            enriched[-1].pop('_instrument',None)
        return enriched
    return rows

def _zone_today_quote(q, now=None):
    """Return only same-session OHLC. Never use the previous close as today's close."""
    try:
        ist = pytz.timezone('Asia/Kolkata')
        now = now or datetime.now(ist)
        if now.weekday() >= 5 or (now.hour, now.minute) < (9,15):
            return None
        value = q.get('last_trade_time') or q.get('timestamp')
        if not value: return None
        if str(value).replace('.', '', 1).isdigit():
            stamp = float(value)
            dt = datetime.fromtimestamp(stamp/1000 if stamp > 1e11 else stamp, ist)
        else:
            dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
            dt = ist.localize(dt) if dt.tzinfo is None else dt.astimezone(ist)
        if dt.date()!=now.date() or not (555<=dt.hour*60+dt.minute<=930) or dt>now+timedelta(seconds=30):
            return None
        ohlc = q.get('ohlc') or {}
        o,h,l,c = map(float,(ohlc.get('open'),ohlc.get('high'),ohlc.get('low'),q.get('last_price')))
        if not all(math.isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=o<=h:
            return None
        return dict(time=dt.date().isoformat(),open=o,high=max(h,c),low=min(l,c),close=c,asOf=int(dt.timestamp()))
    except (TypeError,ValueError,OverflowError,OSError,AttributeError):
        return None


def _fetch_equity_quotes(univ_type="FO", *, instruments=None):
    global QUOTE_CACHE
    if not UPSTOX_ACCESS_TOKEN or UPSTOX_ACCESS_TOKEN == "YOUR_NEW_TOKEN_HERE":
        return {"error": "Market data temporarily unavailable."}
    if instruments is not None:
        # A private selection may reuse public quotes, but never replace a universe cache.
        target_universe = instruments
        cache_entry = {}
    else:
        univ_key, target_universe = get_active_universe_list(univ_type)
        if not target_universe and univ_key in _INDEX_FILES:
            return {"error":"Index list unavailable. Retry in 30 seconds."}
        cache_entry = QUOTE_CACHE.setdefault(univ_key, {"data": [], "last_updated": 0})
        if time.time() - cache_entry["last_updated"] < 5 and cache_entry["data"]:
            return cache_entry["data"]
    
    futures_oi = {}
    results, chunk_size = [], 100
    expected = len(target_universe)
    # Reuse only the same instrument within the existing five-second quote TTL.
    # Preserve the oldest acquisition time so switching cannot extend freshness.
    started = time.time()
    oldest = started
    shared = {}
    for other in list(QUOTE_CACHE.values()):
        stamp = other.get('last_updated',0)
        if 0 <= started-stamp < 5:
            for row in other.get('data',[]):
                if row.get('_instrument'):
                    shared[(row['symbol'],row['_instrument'])] = (stamp,row)
    pending = []
    for item in target_universe:
        hit = shared.get((item['symbol'],item['isin']))
        if not hit:
            pending.append(item)
            continue
        stamp,row = hit
        oldest = min(oldest,stamp)
        results.append(dict(row,sector=item['sector'],name=item['name'],is_fo=item.get('is_fo',True)))
    target_universe = pending
    headers = {"Accept": "application/json", "Authorization": f"Bearer {UPSTOX_ACCESS_TOKEN}"}

    def fetch_chunk(chunk):
        chunk_results = []
        keys_param = ",".join([item["isin"] for item in chunk])
        url = "https://api.upstox.com/v2/market-quote/quotes"
        try:
            res = HTTP_SESSION.get(url, headers=headers, params={"instrument_key": keys_param}, timeout=8)
            if res.status_code == 401: return {"error": "Market data temporarily unavailable."}
            elif res.status_code != 200:
                app.logger.warning("Upstox quote request failed: HTTP %s", res.status_code)
                return []
            quotes_data = res.json().get("data", {})
            for item in chunk:
                sym, isin_raw = item["symbol"], item["isin"]
                q = quotes_data.get(isin_raw) or quotes_data.get(isin_raw.replace("|", ":")) or quotes_data.get(f"NSE_EQ:{sym}") or quotes_data.get(sym)
                if not q: continue
                ltp = float(q.get("last_price") or 0.0)
                # Invalid/non-trading quotes must never become -100% market movers.
                if not math.isfinite(ltp) or ltp <= 0:
                    continue
                ohlc = q.get("ohlc", {})
                open_p, low_p, high_p, volume = float(ohlc.get("open") or 0.0), float(ohlc.get("low") or 0.0), float(ohlc.get("high") or 0.0), int(q.get("volume", 0))
                average_volume = int(q.get("average_volume") or q.get("avg_volume") or (volume * 0.6) or 100000)
                net_change, prev_close = float(q.get("net_change") or 0.0), float(q.get("prev_close") or q.get("prev_close_price") or 0.0)
                if prev_close <= 0 and math.isfinite(net_change) and (ltp - net_change) > 0:
                    prev_close = ltp - net_change
                if not math.isfinite(prev_close) or prev_close <= 0:
                    continue
                price_pct = round(((ltp - prev_close) / prev_close) * 100, 2)
                if not math.isfinite(price_pct):
                    continue
                candle_tag = detect_open_setup(open_p, high_p, low_p)
                oi_info = futures_oi.get(sym) or {}
                oi_pct = oi_info.get("oiPct")
                vol_spike = volume / average_volume if average_volume > 0 else 1.0
                
                delivery_pct = estimate_delivery_percentage(volume, average_volume, price_pct)
                is_heavy_delivery = delivery_pct >= 60.0

                tv_url = f"https://www.tradingview.com/chart/?symbol=NSE:{sym}"
                groww_url = f"https://groww.in/stocks/{sym.lower()}"
                sparkline_points = generate_sparkline_data(ltp, price_pct)

                chunk_results.append({
                    "_instrument": isin_raw, "dayQuote": _zone_today_quote(q), "symbol": sym, "name": item["name"], "sector": item.get("sector", "NIFTY 500"),
                    "ltp": ltp, "pricePct": price_pct, "openPrice": open_p, "volume": volume, "volMultiplier": round(vol_spike, 2),
                    "oi": oi_info.get("oi"), "prevOi": oi_info.get("prevOi"),
                    "oiContract": oi_info.get("oiContract"), "oiExpiry": oi_info.get("oiExpiry"), "prevOiSource": oi_info.get("prevOiSource"),
                    "oiSource": oi_info.get("oiSource"), "oiPct": oi_pct,
                    "futuresLtp": oi_info.get("futuresLtp"), "futuresPrevClose": oi_info.get("futuresPrevClose"),
                    "futuresPricePct": oi_info.get("futuresPricePct"), "previousSessionDate": oi_info.get("previousSessionDate"),
                    "oiVerified": oi_pct is not None and oi_info.get("futuresPricePct") is not None,
                    "buildup": oi_info.get("buildup", "Unavailable"),
                    "momentumScore": compute_aggressive_momentum(price_pct, vol_spike, candle_tag),
                    "candleTag": candle_tag, "is_fo": item.get("is_fo", True),
                    "deliveryPct": delivery_pct, "isHeavyDelivery": is_heavy_delivery,
                    "tvUrl": tv_url, "growwUrl": groww_url, "sparkline": sparkline_points
                })
        except Exception as exc:
            app.logger.warning('Equity quote chunk failed: %s', type(exc).__name__)
        return chunk_results

    chunks = [target_universe[i:i + chunk_size] for i in range(0, len(target_universe), chunk_size)]
    futures = [_QUOTE_POOL.submit(fetch_chunk, c) for c in chunks]
    for f in concurrent.futures.as_completed(futures):
        res = f.result()
        if isinstance(res, dict) and "error" in res:
            for other in futures: other.cancel()
            return res
        if isinstance(res, list): results.extend(res)

    if results:
        results.sort(key=lambda x: x["momentumScore"], reverse=True)
        cache_entry.update(data=results,last_updated=oldest,expected=expected)
        return results
    return {"error": "No market data retrieved."}

# ================= BACKGROUND THREADS FOR SMART ORB =================
def evaluate_smart_orb_strategy():
    global SMART_ORB_SIGNALS
    while True:
        now = datetime.now(pytz.timezone("Asia/Kolkata"))
        if now.weekday() < 5 and now.hour == 9 and now.minute == 20:
            try:
                stocks = fetch_live_upstox_quotes("FO")
                if isinstance(stocks, list) and len(stocks) > 0:
                    advances = sum(1 for s in stocks if s.get('pricePct', 0) > 0)
                    declines = sum(1 for s in stocks if s.get('pricePct', 0) < 0)
                    market_is_bullish = advances >= declines
                    scored_stocks = []
                    for stock in stocks:
                        score, bias = 0, "NEUTRAL"
                        price_pct, buildup, candle_tag, vol_multiplier = stock.get('pricePct', 0), stock.get('buildup', ''), stock.get('candleTag', ''), stock.get('volMultiplier', 1.0)
                        if market_is_bullish:
                            if candle_tag == 'OPEN=LOW': score += 40
                            if buildup in ['Long Buildup', 'Short Covering']: score += 30
                            if vol_multiplier >= 1.1: score += 20
                            if price_pct > 0: score += 10
                            if score >= 10: bias = "BULLISH_ORB"
                        else:
                            if candle_tag == 'OPEN=HIGH': score += 40
                            if buildup in ['Short Buildup', 'Long Unwinding']: score += 30
                            if vol_multiplier >= 1.1: score += 20
                            if price_pct < 0: score += 10
                            if score >= 10: bias = "BEARISH_ORB"
                        if bias != "NEUTRAL":
                            scored_stocks.append({
                                "symbol": stock["symbol"], "bias": bias, "score": score,
                                "ltp": stock["ltp"], "sector": stock["sector"],
                                "reason": f"Score: {score} | Tag: {candle_tag or 'N/A'} | Buildup: {buildup or 'N/A'} | Vol: {vol_multiplier}x"
                            })
                    scored_stocks.sort(key=lambda x: x['score'], reverse=True)
                    SMART_ORB_SIGNALS = scored_stocks[:2]
            except Exception as e:
                print("Error in Smart ORB background task:", e)
            time.sleep(70)
        time.sleep(10)

def start_smart_orb_background_thread():
    t = threading.Thread(target=evaluate_smart_orb_strategy, daemon=True)
    t.start()

# ================= HIGHER TIMEFRAME AGGREGATION & ZONE SCANNER =================
def _period_rows(rows,tf):
    # Equivalent timestamps (including timezone variants) represent one candle.
    grouped={}
    for row in rows:
        try:
            d=date.fromisoformat(str(row[0])[:10])
            key=(d.year,d.month) if tf=='month' else (d-timedelta(days=d.weekday()) if tf=='week' else d)
            o,h,l,c=map(float,row[1:5])
            if not (len(row)>=6 and 0<l<=min(o,c)<=max(o,c)<=h and math.isfinite(h)): continue
            grouped[key]=row
        except (TypeError,ValueError,IndexError): continue
    return [grouped[k] for k in sorted(grouped)]


def _fill_closed_periods(daily,existing,tf,end):
    # Recover absent weekly/monthly candles only for bounded, populated periods.
    # Never construct a period from its leading/trailing fragment.
    groups={}
    for row in daily:
        d=_annual_stamp_date(row)
        key=d.replace(day=1) if tf=='month' else d-timedelta(days=d.weekday())
        groups.setdefault(key,[]).append(row)
    calculated=[]
    for key,group in sorted(groups.items()):
        finish=_annual_period_end([key.isoformat()],tf)
        if finish>end or _annual_stamp_date(daily[0])>=key or _annual_stamp_date(daily[-1])<=finish: continue
        dates=[_annual_stamp_date(r) for r in group]
        if (dates[0]-key).days>4 or (finish-dates[-1]).days>4: continue
        if len(group)<(15 if tf=='month' else 3) or any((b-a).days>5 for a,b in zip(dates,dates[1:])): continue
        calculated.append([key.isoformat(),float(group[0][1]),max(float(r[2]) for r in group),min(float(r[3]) for r in group),float(group[-1][4]),sum(float(r[5] or 0) for r in group)])
    return _period_rows(calculated+list(existing),tf)


def aggregate_candles(candles, timeframe):
    """Build completed calendar quarter/half-year/year candles from Upstox monthly OHLC."""
    if not candles:
        return []
    period_months = {'quarter': 3, 'halfyear': 6, 'year': 12}.get(timeframe)
    if not period_months:
        return candles
    buckets = {}
    for c in _period_rows(candles,'month'):
        try:
            stamp = pd.to_datetime(c[0], errors='coerce')
            if pd.isna(stamp):
                continue
            month = int(stamp.month)
            start_month = ((month - 1) // period_months) * period_months + 1
            key = (int(stamp.year), start_month)
            buckets.setdefault(key, []).append((stamp, c))
        except (ValueError, TypeError, IndexError):
            continue
    closed_through = zs.expected(datetime.now(_ZONE_IST),timeframe)
    rows = []
    for (year, start_month), entries in sorted(buckets.items()):
        entries.sort(key=lambda pair: pair[0].date())
        distinct_months = {int(stamp.month) for stamp, _ in entries}
        if len(distinct_months) != period_months or distinct_months != set(range(start_month, start_month + period_months)):
            continue
        # Do not build a higher-timeframe candle from the still-forming month.
        if zs.last(date(year,start_month,1),timeframe) > closed_through:
            continue
        cs = [c for _, c in entries]
        rows.append([cs[0][0], float(cs[0][1]), max(float(c[2]) for c in cs),
                     min(float(c[3]) for c in cs), float(cs[-1][4]),
                     sum(float(c[5]) for c in cs)])
    return rows

def has_strong_exit_confirmation(candles, legout_idx, bias):
    """One immediate same-direction exit candle with >=70% body and breakout close."""
    if legout_idx + 1 >= len(candles):
        return False
    legout, candle = candles[legout_idx], candles[legout_idx + 1]
    o, h, l, c = map(float, (candle[1], candle[2], candle[3], candle[4]))
    if h <= l or round(100 * abs(c - o) / (h - l)) < 70:
        return False
    return (c > o and c > float(legout[2])) if bias == 'DEMAND' else (c < o and c < float(legout[3]))


def zone_strong_stop(o,h,l,c,bias,distal,body_min=0.70):
    return h>l and abs(c-o)/(h-l)>=body_min and ((bias=='DEMAND' and c<o and c<distal) or (bias=='SUPPLY' and c>o and c>distal))


def _two_base_rbr_clear(incoming_high, base_high, base_low, departure_close):
    """Measure continuation beyond resistance, excluding movement inside the base."""
    clearance = departure_close - max(incoming_high, base_high)
    return clearance + 1e-10 >= (base_high - base_low) * 0.5


def scan_four_institutional_zones(candles, current_ltp, symbol, tf, max_dist_pct=None, *, apply_cmp_filter=True, historical=False):
    """Detect compact 1-2 base zones with one or two confirmed departure candles."""
    zones = []
    if not candles or len(candles) < 2 or current_ltp <= 0:
        return zones
    # Reject malformed rows before indexing or calculating metrics.
    valid_rows = []
    candle_stamps = {}
    for row in candles:
        try:
            if not isinstance(row, (list, tuple)) or len(row) < 5:
                continue
            stamp_key = str(row[0])
            stamp = candle_stamps.get(stamp_key)
            if stamp is None:
                try:
                    # Upstox candle stamps are ISO-8601 strings.
                    stamp = datetime.fromisoformat(row[0]) if isinstance(row[0], str) else pd.to_datetime(row[0], errors='coerce')
                except (ValueError, TypeError):
                    stamp = pd.to_datetime(row[0], errors='coerce')
                if pd.isna(stamp): continue
                candle_stamps[stamp_key] = stamp
            if not all(math.isfinite(float(v)) for v in row[1:5]):
                continue
            valid_rows.append(row)
        except (TypeError, ValueError, OverflowError):
            continue
    candles = valid_rows
    if len(candles) < 2:
        return zones
    # Chart tails are independent. Even when history includes the open period,
    # it cannot create, test or invalidate a confirmed scanner zone.
    if tf in _ZONE_LONG_TFS:
        closed_through = zs.expected(datetime.now(_ZONE_IST),tf)
        candles = [c for c in candles if candle_stamps[str(c[0])].date() <= closed_through]
        if len(candles)<2: return zones

    if tf in ('15minute', '125minute'):
        candles = completed_zone_intraday(candles, int(tf[:-6]))
    # Scan the full available history, preserving all independent price levels.
    # Upstox may return newest-first; all structure/retest logic needs oldest-first.
    def bar_key(c):
        stamp = candle_stamps[str(c[0])]
        if stamp.tzinfo is not None:
            stamp = stamp.astimezone(pytz.timezone('Asia/Kolkata')).replace(tzinfo=None)
        if tf == 'week': return stamp.date()-timedelta(days=stamp.weekday())
        if tf == 'month': return (stamp.year,stamp.month)
        if tf == 'day': return stamp.date()
        return stamp
    bars = {bar_key(c): c for c in candles}
    candles = [bars[k] for k in sorted(bars)]

    def metrics(c):
        o, h, l, close = map(float, (c[1], c[2], c[3], c[4]))
        span = h - l
        if span <= 0 or not (l <= min(o, close) <= max(o, close) <= h):
            return None
        return {'o': o, 'h': h, 'l': l, 'c': close,
                'body': abs(close-o), 'ratio': abs(close-o)/span}

    m = [metrics(c) for c in candles]

    def compact(j, leg_body):
        v = m[j]
        # A compact base is a small-bodied candle; 40% of the incoming
        # impulse accommodates small bases without accepting broad candles.
        return bool(v and v['ratio'] <= 0.40+1e-10 and v['body'] <= 0.40*leg_body+1e-10)

    # Iterate each leg-in once, count the FULL contiguous base sequence.
    for legin_idx in range(len(candles)-2):
        legin = m[legin_idx]
        if not legin or round(100 * legin['ratio']) < 70:
            continue
        first_base = legin_idx+1
        if not compact(first_base, legin['body']):
            continue
        legout_idx = first_base
        while legout_idx < len(candles) and compact(legout_idx, legin['body']):
            legout_idx += 1
        num_bases = legout_idx-first_base
        if num_bases not in (1, 2) or legout_idx >= len(candles):
            continue
        first_exit_idx = legout_idx
        legout = m[legout_idx]
        if not legout or not legout['body']:
            continue
        base = m[first_base:first_exit_idx]
        base_high = max(c['h'] for c in base)
        base_low = min(c['l'] for c in base)
        up = legout['c'] > legout['o']
        proximal_edge = (max(max(c['o'], c['c']) for c in base) if up
                         else min(min(c['o'], c['c']) for c in base))
        # A second directional impulse can complete a valid departure even
        # when the first candle alone is smaller than the incoming impulse.
        exit_count = 1
        next_idx = first_exit_idx + 1
        if (legout['ratio'] < .70 or legout['body'] <= legin['body']) and next_idx < len(m) and m[next_idx]:
            second = m[next_idx]
            same_direction = (second['c'] > second['o']) if up else (second['c'] < second['o'])
            first_break = legout['c'] > base_high if up else legout['c'] < base_low
            second_break = second['c'] > legout['h'] if up else second['c'] < legout['l']
            no_retest = second['l'] > proximal_edge if up else second['h'] < proximal_edge
            # No intervening base, opposite candle, or retest is absorbed into the exit.
            merged_body = abs(second['c'] - legout['o'])
            merged_span = max(legout['h'], second['h']) - min(legout['l'], second['l'])
            if (same_direction and first_break and second_break and no_retest
                    and legout['ratio'] >= 0.60-1e-10 and round(100*second['ratio']) >= 70
                    and merged_span > 0 and merged_body/merged_span >= 0.70-1e-10
                    and merged_body > legin['body']):
                legout = dict(o=legout['o'], c=second['c'], h=max(legout['h'],second['h']),
                              l=min(legout['l'],second['l']), body=merged_body,
                              ratio=merged_body/merged_span)
                legout_idx = next_idx
                exit_count = 2
        if round(100 * legout['ratio']) < 70 or legout['body'] <= legin['body']:
            continue
        if base_high-base_low > max(legin['body'], legout['body'])+1e-10:
            continue

        legin_rally = legin['c'] > legin['o']
        legout_rally = legout['c'] > legout['o']
        if legout_rally:
            bias = 'DEMAND'
            if legin_rally and num_bases == 2 and not _two_base_rbr_clear(
                    legin['h'], base_high, base_low, legout['c']):
                continue
            pattern = 'Rally-Base-Rally' if legin_rally else 'Drop-Base-Rally'
            proximal = max(max(c['o'], c['c']) for c in base)
            distal = base_low
            # A leg-out must CLOSE outside the full base range.
            if legout['c'] <= base_high or legout['c'] <= legout['o']:
                continue
        else:
            bias = 'SUPPLY'
            pattern = 'Rally-Base-Drop' if legin_rally else 'Drop-Base-Drop'
            proximal = min(min(c['o'], c['c']) for c in base)
            distal = base_high
            if legout['c'] >= base_low or legout['c'] >= legout['o']:
                continue

        risk = abs(proximal-distal)
        if risk <= 0:
            continue
        distance_pct = round(max(min(proximal,distal)-current_ltp, current_ltp-max(proximal,distal), 0)/current_ltp*100, 2)
        # CMP proximity belongs in the UI; never erase historical zones here.
        # The optional max_dist_pct parameter is retained for API compatibility.

        # Count separate retest EVENTS, not every candle that touches the zone.
        test_count, violated, inside_previous = 0, False, False
        for later in ([] if historical else m[legout_idx+1:]):
            if later is None:
                continue
            if bias == 'DEMAND':
                touched = later['l'] <= proximal and later['h'] >= distal
                violated = zone_strong_stop(later['o'],later['h'],later['l'],later['c'],'DEMAND',distal)
            else:
                touched = later['h'] >= proximal and later['l'] <= distal
                violated = zone_strong_stop(later['o'],later['h'],later['l'],later['c'],'SUPPLY',distal)
            if violated:
                break
            if touched and not inside_previous:
                test_count += 1
                if test_count >= 2:
                    break  # Second independent touch: permanently exclude this zone
            inside_previous = touched
            # Keep counting retests; tested zones remain eligible.
        if violated or test_count > 1:
            continue
        # Retested zones remain visible; status records the number of retest events.
        in_zone = min(proximal, distal) <= current_ltp <= max(proximal, distal)
        status = ('🎯 In Zone · ' if in_zone else '') + ('Untested (Fresh)' if test_count == 0 else f'Tested ({test_count}x)')
        zones.append({
            'pattern': pattern, 'bias': bias, 'proximal': round(proximal, 2),
            'distal': round(distal, 2), 'entry': round(proximal, 2),
            'stopLoss': round(distal, 2), 'risk': round(risk, 2),
            'riskPct': round(risk/current_ltp*100, 2),
            'target1R2': round(proximal+2*risk if bias == 'DEMAND' else proximal-2*risk, 2),
            'target1R3': round(proximal+3*risk if bias == 'DEMAND' else proximal-3*risk, 2),
            'status': status, 'testCount': test_count, 'distancePct': distance_pct,
            'multiplier': round(legout['body']/max(legin['body'], 0.01), 2),
            'strongZone': True,  # Both impulses passed >=70% and leg-out > leg-in
            'followupConfirmed': exit_count == 2, 'exitCandles': exit_count,
            'tvUrl': f'https://www.tradingview.com/chart/?symbol=NSE:{symbol}',
            'brokerUrl': f'https://groww.in/stocks/{symbol.lower()}',
            'timeframe': tf.upper(), 'baseCandles': num_bases,
            'zoneCandleDate': str(candles[first_base][0]),
            'incomingCandleDate': str(candles[legin_idx][0]),
            'exitCandleDate': str(candles[legout_idx][0]),
            'zoneBoundarySource': 'BASE_CANDLES'
        })
    # Impulse-origin detection: historical bases often precede a very strong
    # departure without a strong preceding leg-in. Do not impose the strict
    # 70% leg-in body rule on these BASED structures. Keep 1-2 bases only.
    # This is a separate conservative candidate path, not a hardcoded stock fix.
    primary_origins = {(z['bias'], z['zoneCandleDate'], z['proximal'], z['distal']) for z in zones}
    for exit_idx in range(2, len(m)):
        out = m[exit_idx]
        if not out or round(100 * out['ratio']) < 70:
            continue
        direction = 'DEMAND' if out['c'] > out['o'] else 'SUPPLY'
        for count in (1, 2):
            start = exit_idx - count
            incoming_idx = start - 1
            if incoming_idx < 0:
                continue
            base = m[start:exit_idx]
            incoming = m[incoming_idx]
            # Reject a hidden third contiguous doji/base candle.
            if incoming is not None and incoming_idx > 0 and m[incoming_idx - 1] and compact(incoming_idx - 1, incoming['body']) and compact(incoming_idx, incoming['body']):
                continue
            if not incoming or round(100 * incoming['ratio']) < 70 or out['body'] <= incoming['body'] or any(v is None for v in base):
                continue
            # All base candles must be compact relative to the departing body.
            if not all(compact(j,incoming['body']) for j in range(start,exit_idx)):
                continue
            base_high = max(v['h'] for v in base)
            base_low = min(v['l'] for v in base)
            width = base_high - base_low
            if width <= 0 or width > 0.70 * out['body']:
                continue
            if direction == 'DEMAND':
                if out['c'] <= base_high or out['body'] < 1.30 * width:
                    continue
                proximal = max(max(v['o'], v['c']) for v in base)
                distal = base_low
                if count == 2 and incoming['c'] > incoming['o'] and not _two_base_rbr_clear(
                        incoming['h'], base_high, base_low, out['c']):
                    continue
                pattern = 'Rally-Base-Rally' if incoming['c'] >= incoming['o'] else 'Drop-Base-Rally'
            else:
                if out['c'] >= base_low or out['body'] < 1.30 * width:
                    continue
                proximal = min(min(v['o'], v['c']) for v in base)
                distal = base_high
                pattern = 'Rally-Base-Drop' if incoming['c'] >= incoming['o'] else 'Drop-Base-Drop'
            if (direction, str(candles[start][0]), round(proximal,2), round(distal,2)) in primary_origins:
                continue
            risk = abs(proximal - distal)
            if risk <= 0:
                continue
            # Count all subsequent retests; a CLOSE beyond distal invalidates.
            test_count, violated, inside_previous = 0, False, False
            for later in ([] if historical else m[exit_idx+1:]):
                if later is None:
                    continue
                if direction == 'DEMAND':
                    touched = later['l'] <= proximal and later['h'] >= distal
                    violated = zone_strong_stop(later['o'],later['h'],later['l'],later['c'],'DEMAND',distal)
                else:
                    touched = later['h'] >= proximal and later['l'] <= distal
                    violated = zone_strong_stop(later['o'],later['h'],later['l'],later['c'],'SUPPLY',distal)
                if violated:
                    break
                if touched and not inside_previous:
                    test_count += 1
                    if test_count >= 2:
                        break  # Second independent touch: permanently exclude this zone
                inside_previous = touched
            if violated or test_count > 1:
                continue
            # Retain distinct formations; deduplication below uses candle identity and band.
            # Retested zones remain visible; status records the number of retest events.
            in_zone = min(proximal, distal) <= current_ltp <= max(proximal, distal)
            status = ('🎯 In Zone · ' if in_zone else '') + ('Untested (Fresh)' if test_count == 0 else f'Tested ({test_count}x)')
            zones.append({
                'pattern': pattern, 'bias': direction, 'proximal': round(proximal, 2),
                'distal': round(distal, 2), 'entry': round(proximal, 2),
                'stopLoss': round(distal, 2), 'risk': round(risk, 2),
                'riskPct': round(risk/current_ltp*100, 2),
                'target1R2': round(proximal+2*risk if direction == 'DEMAND' else proximal-2*risk, 2),
                'target1R3': round(proximal+3*risk if direction == 'DEMAND' else proximal-3*risk, 2),
                'status': status, 'testCount': test_count,
                'distancePct': round(abs(current_ltp-proximal)/current_ltp*100, 2),
                'multiplier': round(out['body']/max(incoming['body'], 0.01), 2),
                'strongZone': True,
                'followupConfirmed': False, 'exitCandles': 1,
                'tvUrl': f'https://www.tradingview.com/chart/?symbol=NSE:{symbol}',
                'brokerUrl': f'https://groww.in/stocks/{symbol.lower()}',
                'timeframe': tf.upper(), 'baseCandles': count,
                'zoneCandleDate': str(candles[start][0]),
                'incomingCandleDate': str(candles[incoming_idx][0]),
                'exitCandleDate': str(candles[exit_idx][0]),
                'zoneBoundarySource': 'COMPACT_IMPULSE_ORIGIN'
            })
            break

    # Base-free reversal patterns: DR / RD (two adjacent completed candles).
    # Both impulse bodies >=70% of range; leg-out body strictly larger than leg-in.
    # These are separate from RBR/DBR/RBD/DBD; they have ZERO base candles.
    for incoming_idx in range(len(m) - 1):
        outgoing_idx = incoming_idx + 1
        incoming, outgoing = m[incoming_idx], m[outgoing_idx]
        if not incoming or not outgoing:
            continue
        if not (round(100 * incoming['ratio']) >= 70 and
                round(100 * outgoing['ratio']) >= 70 and
                outgoing['body'] > incoming['body']):
            continue
        if incoming['c'] < incoming['o'] and outgoing['c'] > outgoing['o']:
            bias, pattern = 'DEMAND', 'Drop-Rally'
            proximal = min(outgoing['o'], outgoing['c'])
            distal = outgoing['l']  # Second (Rally) candle lower wick
            # Exit must break above the incoming candle, not just turn green.
            if outgoing['c'] <= incoming['o'] or proximal <= distal:
                continue
        elif incoming['c'] > incoming['o'] and outgoing['c'] < outgoing['o']:
            bias, pattern = 'SUPPLY', 'Rally-Drop'
            proximal = max(outgoing['o'], outgoing['c'])
            distal = outgoing['h']  # Second (Drop) candle upper wick
            if outgoing['c'] >= incoming['o'] or proximal >= distal:
                continue
        else:
            continue

        risk = abs(proximal - distal)
        if risk <= 0:
            continue
        distance_pct = round(max(min(proximal,distal)-current_ltp, current_ltp-max(proximal,distal), 0)/current_ltp*100, 2)
        # CMP proximity belongs in the UI; never erase historical zones here.
        # The optional max_dist_pct parameter is retained for API compatibility.
        test_count, violated, inside_previous = 0, False, False
        for later in ([] if historical else m[outgoing_idx + 1:]):
            if later is None:
                continue
            if bias == 'DEMAND':
                touched = later['l'] <= proximal and later['h'] >= distal
                violated = zone_strong_stop(later['o'],later['h'],later['l'],later['c'],'DEMAND',distal)
            else:
                touched = later['h'] >= proximal and later['l'] <= distal
                violated = zone_strong_stop(later['o'],later['h'],later['l'],later['c'],'SUPPLY',distal)
            if violated:
                break
            if touched and not inside_previous:
                test_count += 1
                if test_count >= 2:
                    break  # Second independent touch: permanently exclude this zone
            inside_previous = touched
            # Keep counting retests; tested zones remain eligible.
        if violated or test_count > 1:
            continue
        # Retested zones remain visible; status records the number of retest events.
        in_zone = min(proximal, distal) <= current_ltp <= max(proximal, distal)
        status = ('🎯 In Zone · ' if in_zone else '') + ('Untested (Fresh)' if test_count == 0 else f'Tested ({test_count}x)')
        zones.append({
            'pattern': pattern, 'bias': bias, 'proximal': round(proximal, 2),
            'distal': round(distal, 2), 'entry': round(proximal, 2),
            'stopLoss': round(distal, 2), 'risk': round(risk, 2),
            'riskPct': round(risk/current_ltp*100, 2),
            'target1R2': round(proximal+2*risk if bias == 'DEMAND' else proximal-2*risk, 2),
            'target1R3': round(proximal+3*risk if bias == 'DEMAND' else proximal-3*risk, 2),
            'status': status, 'testCount': test_count, 'distancePct': distance_pct,
            'multiplier': round(outgoing['body']/max(incoming['body'], 0.01), 2),
            'strongZone': True,
            'followupConfirmed': has_strong_exit_confirmation(candles, outgoing_idx, bias),
            'tvUrl': f'https://www.tradingview.com/chart/?symbol=NSE:{symbol}',
            'brokerUrl': f'https://groww.in/stocks/{symbol.lower()}',
            'timeframe': tf.upper(), 'baseCandles': 0,
            # DR/RD have no base candle. Zone boundaries come from candle 2.
            'zoneCandleDate': str(candles[outgoing_idx][0]),
            'zoneCandleOpen': outgoing['o'],
            'zoneCandleHigh': outgoing['h'],
            'zoneCandleLow': outgoing['l'],
            'zoneCandleClose': outgoing['c'],
            'incomingCandleDate': str(candles[incoming_idx][0]),
            'exitCandleDate': str(candles[outgoing_idx][0]),
            'exitCandleOpen': outgoing['o'],
            'exitCandleHigh': outgoing['h'],
            'exitCandleLow': outgoing['l'],
            'exitCandleClose': outgoing['c'],
            'zoneBoundarySource': 'SECOND_CANDLE_ONLY'
        })
    # Same-direction base-free impulses are not approved demand/supply patterns.
    # Diagnostic trace of price structures for one symbol/timeframe. This never changes
    # eligibility, and is deliberately not persisted or exposed to anonymous users.
    if os.getenv('SFP_ZONE_DEBUG_SYMBOL', '').upper() == symbol.upper():
        from collections import Counter
        counts = Counter(z['pattern'] for z in zones)
        print(f'[ZONE DEBUG] {symbol}/{tf} candles={len(candles)} retained={len(zones)} patterns={dict(counts)}')
    # Preserve level-over-level zones: deduplicate only identical formations.
    unique = {}
    for zone in zones:
        identity = (zone['pattern'], zone['bias'], zone.get('incomingCandleDate'),
                    zone.get('exitCandleDate'), zone['proximal'], zone['distal'])
        unique.setdefault(identity, zone)
    # Only identical price bands for the same departure are duplicates.
    # Nearby but distinct levels must survive.
    kept = {}
    for z in unique.values():
        key = (z['bias'], z.get('exitCandleDate'), z['proximal'], z['distal'])
        kept.setdefault(key, z)
    # Classify strength only after the original scan and deduplication.
    exit_positions = {str(row[0]): i for i, row in enumerate(candles)} if kept else {}
    for z in kept.values():
        if z.get('baseCandles') in (1, 2):
            parts = z['pattern'].split('-')
            # RBRR / RBBRR and DBDD / DBBDD only. A merged exit already
            # contains two candles and must not consume another one.
            if (parts[0] == parts[-1] and not z.get('followupConfirmed')
                    and z.get('exitCandles') == 1):
                first = exit_positions[z['exitCandleDate']]
                second = m[first + 1] if first + 1 < len(m) else None
                if second and has_strong_exit_confirmation(candles, first, z['bias']):
                    base_rows = m[first - z['baseCandles']:first]
                    clear = (second['l'] > max(max(b['o'], b['c']) for b in base_rows)
                             if z['bias'] == 'DEMAND' else
                             second['h'] < min(min(b['o'], b['c']) for b in base_rows))
                    if clear:
                        z.update(followupConfirmed=True, exitCandles=2,
                                 exitCandleDate=str(candles[first + 1][0]))
            z['pattern'] = '-'.join([parts[0]] + ['Base'] * z['baseCandles'] + [parts[-1]])
            if z.get('followupConfirmed'):
                z['continuationPattern'] = z['pattern'] + '-' + parts[-1]
                z['pattern'] = z['continuationPattern']
    return list(kept.values())

# Four-year persistent candle store. PostgreSQL survives Render deploys/restarts;
# local SQLite is only durable when stored on a persistent disk.
HISTORY_FETCH_LOCKS = {}
HISTORY_FETCH_LOCKS_GUARD = threading.Lock()
HISTORY_CACHE_SECONDS = int(os.getenv("SFP_HISTORY_CACHE_SECONDS", str(4 * 3600)))
HISTORY_YEARS = 4

# Zone scans use completed candles. A fresh completed period, not a ten-minute
# timer, determines whether daily/higher-timeframe candidates need rebuilding.
_ZONE_IST = pytz.timezone('Asia/Kolkata')
_ZONE_LONG_TFS = frozenset(('day','week','month','quarter','halfyear','year'))
def _zone_period_marker(tf, stamp):
    now = datetime.fromtimestamp(float(stamp), _ZONE_IST)
    if tf not in _ZONE_LONG_TFS: return None
    end = zs.expected(now,tf)
    early = end == now.date() and (now.hour,now.minute)<(16,0)
    return end.isoformat()+(':early' if early else ':settled')


def _zone_snapshot_fresh(tf, stamp, now=None):
    now = time.time() if now is None else now
    if not stamp or stamp > now+60:
        return False
    if tf in _ZONE_LONG_TFS:
        return now-stamp < 48*3600 and _zone_period_marker(tf, stamp) == _zone_period_marker(tf, now)
    if tf in ('5minute','15minute','125minute'):
        minutes=int(tf[:-6])
        def slot(t):
            d=datetime.fromtimestamp(t,_ZONE_IST)
            day=d.date(); elapsed=d.hour*60+d.minute-555-2
            if not zs.session(day) or elapsed<0:
                day=zs.previous(day-timedelta(days=1))
                elapsed=375
            return (day,max(0,min(375,elapsed))//minutes)
        return slot(stamp)==slot(now) and now-stamp<72*3600
    return now-stamp < 600

def _zone_epoch(updated):
    if updated is None: return 0
    return (updated.replace(tzinfo=timezone.utc) if updated.tzinfo is None else updated).timestamp()

# Rebuildable market data is isolated from the account PostgreSQL database.
# Render's default filesystem is ephemeral; mount a persistent disk if cache
# survival across deploys is required. No user/account data is stored here.
MARKET_CACHE_PATH = os.getenv('SFP_MARKET_CACHE_PATH', os.path.join(basedir, 'market_cache.sqlite3'))
MARKET_CACHE_LOCK = threading.RLock()
MARKET_CACHE_READY = False

def _market_cache_connect():
    global MARKET_CACHE_READY
    conn = sqlite3.connect(MARKET_CACHE_PATH, timeout=15)
    try:
        if not MARKET_CACHE_READY:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('CREATE TABLE IF NOT EXISTS market_cache (kind TEXT NOT NULL, cache_key TEXT NOT NULL, payload TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(kind, cache_key))')
            conn.commit()
            MARKET_CACHE_READY = True
        return conn
    except Exception:
        conn.close()
        raise

def _market_cache_read(kind, key, prefix=False):
    try:
        with MARKET_CACHE_LOCK:
            conn = _market_cache_connect()
            try:
                if prefix:
                    row = conn.execute('SELECT payload, updated_at FROM market_cache WHERE kind=? AND substr(cache_key,1,?)=? ORDER BY cache_key DESC LIMIT 1', (kind,len(key),key)).fetchone()
                else:
                    row = conn.execute('SELECT payload, updated_at FROM market_cache WHERE kind=? AND cache_key=?', (kind,key)).fetchone()
            finally: conn.close()
        if row: return json.loads(row[0]), datetime.fromisoformat(row[1])
    except Exception as exc:
        app.logger.warning('Local market cache read: %s', type(exc).__name__)
    return None, None

def _market_cache_write(kind, key, data, updated_at=None):
    try:
        with MARKET_CACHE_LOCK:
            conn = _market_cache_connect()
            try:
                conn.execute('INSERT INTO market_cache(kind,cache_key,payload,updated_at) VALUES(?,?,?,?) ON CONFLICT(kind,cache_key) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at', (kind,key,json.dumps(data,separators=(',',':')),(updated_at or datetime.utcnow()).isoformat()))
                if kind == 'oi':
                    conn.execute('DELETE FROM market_cache WHERE kind=? AND updated_at<?', ('oi',(datetime.utcnow()-timedelta(days=7)).isoformat()))
                conn.commit()
            finally: conn.close()
        return True
    except Exception as exc:
        app.logger.warning('Local market cache write: %s', type(exc).__name__)
        return False

# Durable history is restricted to the small F&O universe and three raw
# intervals. Never persist intraday candles or option replay data here.
HISTORY_DURABLE_MAX = 128 * 1024
HISTORY_DURABLE_RAW_MAX = 2 * 1024 * 1024

def _history_durable_interval(key):
    if not database_url or os.getenv('SFP_DURABLE_CANDLES','1') != '1': return None
    for tf in ('day','week','month'):
        suffix = '_'+tf+'_4y_v1'
        if key.endswith(suffix):
            instrument = key[:-len(suffix)]
            if any(x.get('isin') == instrument for x in GLOBAL_MARKET_UNIVERSE) or any(x.get('isin') == instrument for x in MARKET_INDICES[:3]):
                return tf
    return None

def _read_stored_candles(key):
    rows, stamp = _market_cache_read('candles', key)
    if rows: return rows, stamp
    if not _history_durable_interval(key): return rows, stamp
    try:
        with app.app_context():
            with db.engine.connect() as conn:
                row=conn.execute(text('SELECT candles_json,updated_at FROM historical_candle_store WHERE cache_key=:key AND length(candles_json)<=:lim'),{'key':'gz1:'+key,'lim':HISTORY_DURABLE_MAX}).first()
        if not row or not row[0].startswith('gz1:'): return rows,stamp
        with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(row[0][4:],validate=True))) as f:
            raw=f.read(HISTORY_DURABLE_RAW_MAX+1)
        if len(raw)>HISTORY_DURABLE_RAW_MAX: return rows,stamp
        candles=json.loads(raw)
        if not isinstance(candles,list) or not candles or not all(isinstance(c,list) and len(c)>=6 for c in candles): return rows,stamp
        updated=row[1] if isinstance(row[1],datetime) else datetime.fromisoformat(row[1])
        _market_cache_write('candles',key,candles,updated_at=updated)
        return candles,updated
    except Exception as exc:
        app.logger.warning('Durable history read: %s',type(exc).__name__)
    return rows,stamp

def _save_stored_candles(key, candles, updated_at=None):
    updated=updated_at or datetime.utcnow()
    local_ok=_market_cache_write('candles',key,candles,updated_at=updated)
    tf=_history_durable_interval(key)
    if not tf or not candles: return local_ok
    try:
        raw=json.dumps(candles,separators=(',',':')).encode('utf-8')
        if len(raw)>HISTORY_DURABLE_RAW_MAX: return local_ok
        packed='gz1:'+base64.b64encode(gzip.compress(raw,compresslevel=3)).decode('ascii')
        if len(packed)>HISTORY_DURABLE_MAX: return local_ok
        with app.app_context():
            with db.engine.begin() as conn:
                # Read timestamp only; never download a full payload to update it.
                remote_key='gz1:'+key
                previous=conn.execute(text('SELECT updated_at FROM historical_candle_store WHERE cache_key=:key'),{'key':remote_key}).scalar()
                if previous is not None:
                    previous=previous if isinstance(previous,datetime) else datetime.fromisoformat(previous)
                    old_epoch,new_epoch=_zone_epoch(previous),_zone_epoch(updated)
                    if old_epoch>=new_epoch or _zone_period_marker(tf,old_epoch)==_zone_period_marker(tf,new_epoch): return local_ok
                conn.execute(text('INSERT INTO historical_candle_store(cache_key,candles_json,updated_at) VALUES(:key,:payload,:updated) ON CONFLICT(cache_key) DO UPDATE SET candles_json=excluded.candles_json,updated_at=excluded.updated_at WHERE historical_candle_store.updated_at<excluded.updated_at'),{'key':remote_key,'payload':packed,'updated':updated})
    except Exception as exc:
        app.logger.warning('Durable history write: %s',type(exc).__name__)
    return local_ok

HISTORY_API_SLOTS = threading.BoundedSemaphore(int(os.getenv('SFP_HISTORY_API_CONCURRENCY', '2')))

def completed_zone_intraday(candles, minutes):
    now = datetime.now(pytz.timezone('Asia/Kolkata'))
    result = []
    for c in candles:
        try:
            t = pd.Timestamp(c[0])
            t = t.tz_localize('Asia/Kolkata') if t.tzinfo is None else t.tz_convert('Asia/Kolkata')
            offset = t.hour * 60 + t.minute - 555
            if 0 <= offset <= 375-minutes and offset % minutes == 0 and t + timedelta(minutes=minutes) <= now:
                result.append(c)
        except (ValueError, TypeError, IndexError):
            continue
    return result


def fetch_zone_intraday(instrument_key, interval):
    # Five-minute source gives exact 125-minute NSE session buckets.
    unit = 15 if interval == '15minute' else 5
    key = f'{instrument_key}:zone-intraday:{unit}'
    with HISTORY_FETCH_LOCKS_GUARD:
        lock = HISTORY_FETCH_LOCKS.setdefault(key, threading.Lock())
    with lock:
        with CANDLE_CACHE_LOCK:
            entry = CANDLE_CACHE.get(key)
            raw = entry['candles'] if entry and time.time()-entry['ts'] < entry.get('ttl',300) and _zone_snapshot_fresh(f'{unit}minute',entry['ts']) else None
        if raw is None:
            today = datetime.now(_ZONE_IST).date()
            base = 'https://api.upstox.com/v3/historical-candle/'
            instrument = urllib.parse.quote(instrument_key, safe='')
            headers = {'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN}
            def get_rows(url):
                try:
                    with HISTORY_API_SLOTS:
                        response = HTTP_SESSION.get(url, headers=headers, timeout=(5,13))
                    if response.ok:
                        rows = response.json().get('data',{}).get('candles',[])
                        if isinstance(rows,list): return rows
                    app.logger.warning('Intraday zone history HTTP %s', response.status_code)
                except (requests.RequestException, ValueError, TypeError):
                    app.logger.warning('Intraday zone history unavailable')
                return None
            history_key = key+':closed:'+today.isoformat()
            with CANDLE_CACHE_LOCK:
                previous = CANDLE_CACHE.get(history_key)
            history = previous['candles'] if previous else None
            if history is None:
                history = get_rows(f'{base}{instrument}/minutes/{unit}/{today-timedelta(days=1)}/{today-timedelta(days=28)}')
                if history is not None:
                    with CANDLE_CACHE_LOCK:
                        # Keep only this session's immutable historical window.
                        for old_key in list(CANDLE_CACHE):
                            if old_key.startswith(key+':closed:') and old_key!=history_key:
                                CANDLE_CACHE.pop(old_key,None)
                        CANDLE_CACHE.put(history_key, {'candles':history,'ts':time.time()})
            live = get_rows(f'{base}intraday/{instrument}/minutes/{unit}')
            if not live:
                # Same-session historical fallback, as before; never re-download 28 days just for today.
                fallback = get_rows(f'{base}{instrument}/minutes/{unit}/{today}/{today}')
                if fallback is not None: live = fallback
            if history is None or live is None:
                # Preserve last successful snapshot on upstream failure; retry soon.
                old = entry['candles'] if entry else []
                rows = list(old) + (history or []) + (live or [])
                ttl = 30
            else:
                rows = history + live
                ttl = 300
            raw = completed_zone_intraday(rows, unit)
            raw = list({str(c[0]):c for c in raw}.values())
            now_ist=datetime.now(_ZONE_IST)
            elapsed=now_ist.hour*60+now_ist.minute-555
            if zs.session(now_ist.date()) and elapsed>=0:
                # Allow ~2 minutes for the provider to publish a newly closed bar.
                expected=min(375,max(0,elapsed-2))//unit*unit-unit
                if expected>=0:
                    start=now_ist.replace(hour=9,minute=15,second=0,microsecond=0)+timedelta(minutes=expected)
                    def at_expected(c):
                        try:
                            ts=pd.Timestamp(c[0]); ts=ts.tz_localize('Asia/Kolkata') if ts.tzinfo is None else ts.tz_convert('Asia/Kolkata')
                            return ts>=start
                        except Exception: return False
                    if not any(at_expected(c) for c in raw): ttl=30
            with CANDLE_CACHE_LOCK:
                CANDLE_CACHE.put(key, {'candles':raw,'ts':time.time(),'ttl':ttl,'verified':ttl==300})
    if unit == 15: return sorted(raw,key=lambda c:str(c[0]))
    buckets = {}
    for c in raw:
        t = pd.Timestamp(c[0]); t = t.tz_localize('Asia/Kolkata') if t.tzinfo is None else t.tz_convert('Asia/Kolkata')
        offset = t.hour*60+t.minute-555
        start = t.normalize()+timedelta(minutes=555+(offset//125)*125)
        buckets.setdefault(start,{})[offset%125] = c
    result = []
    for start, group in sorted(buckets.items()):
        if set(group) != set(range(0,125,5)): continue
        cs = [group[i] for i in range(0,125,5)]
        result.append([start.isoformat(),float(cs[0][1]),max(float(c[2]) for c in cs),min(float(c[3]) for c in cs),float(cs[-1][4]),sum(float(c[5]) for c in cs)])
    return completed_zone_intraday(result,125)


def _sfp_history_has_latest_daily(rows, now=None):
    now = now or datetime.now(_ZONE_IST)
    return _zone_has_period(rows, 'day', now)


def _zone_has_period(rows, tf, now=None):
    expected = zs.expected(now or datetime.now(_ZONE_IST),tf)
    start = zs.first(expected,tf).isoformat()
    end = expected.isoformat()
    for r in reversed(rows or []):
        try:
            if len(r)>=6 and start <= str(r[0])[:10] <= end:
                zs.prices(r)
                return True
        except (ValueError,TypeError,IndexError,OverflowError):
            continue
    return False


# One bounded V3 request covers the scanner's four-year day/week/month window.
# A feed failure never turns an old daily row into a verified close.
_ZONE_FEED_LOCK=threading.Lock()
_ZONE_FEED_UNTIL=0.0
_ZONE_FEED_STATUS=''
_ZONE_FEED_NEXT=0.0

def _zone_v3_rows(path):
    global _ZONE_FEED_UNTIL,_ZONE_FEED_STATUS,_ZONE_FEED_NEXT
    with _ZONE_FEED_LOCK:
        now=time.monotonic()
        if now<_ZONE_FEED_UNTIL: return None,_ZONE_FEED_STATUS
        due=max(now,_ZONE_FEED_NEXT)
        _ZONE_FEED_NEXT=due+0.18
    if due>now: time.sleep(due-now)
    headers={'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN}
    try:
        with HISTORY_API_SLOTS:
            if time.monotonic()<_ZONE_FEED_UNTIL: return None,_ZONE_FEED_STATUS
            response=HTTP_SESSION.get('https://api.upstox.com/v3/historical-candle/'+path,
                                      headers=headers,timeout=(3,7))
        if response.status_code==200:
            rows=(response.json().get('data') or {}).get('candles')
            if isinstance(rows,list): return rows,''
            return None,'Invalid history response'
        code=response.status_code
        reason={401:'Upstox 401 · check access token',403:'Upstox 403 · history access denied',
                429:'Upstox 429 · history rate limit'}.get(code,'History HTTP '+str(code))
        if code in (401,429):
            try: delay=int(response.headers.get('Retry-After',60))
            except (ValueError,TypeError): delay=60
            with _ZONE_FEED_LOCK:
                _ZONE_FEED_UNTIL=time.monotonic()+max(30,delay)
                _ZONE_FEED_STATUS=reason
        app.logger.warning('D&S history: %s',reason)
        return None,reason
    except (requests.RequestException,ValueError,TypeError,AttributeError) as exc:
        app.logger.warning('D&S history request failed: %s',type(exc).__name__)
        return None,'History request failed · '+type(exc).__name__


def _zone_long_download(instrument,tf,begin,end,now):
    encoded=urllib.parse.quote(instrument,safe='')
    unit={'day':'days','week':'weeks','month':'months'}[tf]
    rows,error=_zone_v3_rows(f'{encoded}/{unit}/1/{end}/{begin}')
    if rows is None: return [],error
    rows=_period_rows(rows,tf)
    if _zone_has_period(rows,tf,now): return rows,''
    if tf=='day' and zs.session(end) and zs.expected(now,'day')==end:
        # The history endpoint may lag the session endpoint after the close.
        # Never synthesize a close from a quote or from a partial minute series.
        latest,error=_zone_v3_rows(f'intraday/{encoded}/days/1')
        final=[r for r in _period_rows(latest or [],'day') if str(r[0])[:10]==end.isoformat()]
        if final and rows: return _period_rows(rows+final,'day'),''
        if error: return rows,error
    return rows,'Awaiting '+zs.expected(now,tf).isoformat()+' close'


def fetch_historical_candles(instrument_key, interval):
    if interval in ('15minute','125minute'):
        return fetch_zone_intraday(instrument_key, interval)
    """Shared monthly cache for higher timeframes; incremental refresh after first download."""
    api_interval = 'month' if interval in ('quarter', 'halfyear', 'year') else interval
    raw_key = f'{instrument_key}_{api_interval}_4y_v1'
    derived_key = f'{instrument_key}_{interval}_4y_v1'
    def memory_get(key):
        with CANDLE_CACHE_LOCK:
            entry = CANDLE_CACHE.get(key)
            now = time.time()
            if entry and now < entry.get('retry_after',0): return entry['candles']
            return entry['candles'] if entry and (api_interval!='day' or _sfp_history_has_latest_daily(entry['candles'])) and (_zone_snapshot_fresh(api_interval,entry['ts'],now) if api_interval in _ZONE_LONG_TFS else now-entry['ts'] < HISTORY_CACHE_SECONDS) else None
    cached = memory_get(derived_key)
    if cached is not None:
        return cached
    with HISTORY_FETCH_LOCKS_GUARD:
        lock = HISTORY_FETCH_LOCKS.setdefault(raw_key, threading.Lock())
    with lock:
        raw = memory_get(raw_key)
        refresh_failed = False
        feed_issue=''
        if raw is None:
            stored, updated_at = _read_stored_candles(raw_key)
            fresh = bool(stored) and updated_at is not None and (_zone_snapshot_fresh(api_interval,_zone_epoch(updated_at)) if api_interval in _ZONE_LONG_TFS else time.time()-_zone_epoch(updated_at) < HISTORY_CACHE_SECONDS)
            if fresh and api_interval=='day' and not _sfp_history_has_latest_daily(stored): fresh=False
            if fresh:
                raw = stored
            else:
                history_started=time.time()
                today = datetime.fromtimestamp(history_started,_ZONE_IST).date()
                oldest = today - timedelta(days=1461)
                checked_at=datetime.fromtimestamp(history_started,_ZONE_IST)
                if api_interval in ('day','week','month'):
                    begin=oldest
                    if stored:
                        try:
                            last_date=max(date.fromisoformat(str(c[0])[:10]) for c in stored if len(c)>=6)
                            begin=max(oldest,min(today,last_date)-timedelta(days=45))
                        except (ValueError,TypeError,IndexError):
                            pass
                    downloaded,feed_issue=_zone_long_download(instrument_key,api_interval,begin,today,checked_at)
                    errors=int(not downloaded and bool(feed_issue))
                else:
                    windows = []
                    if stored:
                        try:
                            last_date = max(date.fromisoformat(str(c[0])[:10]) for c in stored if isinstance(c, (list, tuple)) and len(c)>=6)
                            begin = max(oldest, last_date-timedelta(days=45))
                        except (ValueError, TypeError):
                            begin = max(oldest, today-timedelta(days=65))
                        if api_interval == 'day':
                            end_date=today
                            while end_date>=begin:
                                window_start=max(begin,end_date-timedelta(days=364))
                                windows.append((window_start,end_date))
                                end_date=window_start-timedelta(days=1)
                        else:
                            windows = [(begin,today)]
                    elif api_interval in ('week', 'month'):
                        # Upstox V2 weekly/monthly supports a ten-year request window.
                        windows = [(oldest, today)]
                    else:
                        end_date = today
                        while end_date >= oldest:
                            begin = max(oldest,end_date-timedelta(days=364))
                            windows.append((begin,end_date))
                            end_date = begin-timedelta(days=1)
                    headers = {'Accept':'application/json','Authorization':f'Bearer {UPSTOX_ACCESS_TOKEN}'}
                    downloaded=[]
                    errors=0
                    for begin,end_date in windows:
                        url = (f'https://api.upstox.com/v2/historical-candle/'
                               f'{urllib.parse.quote(instrument_key,safe="")}/{api_interval}/'
                               f'{end_date:%Y-%m-%d}/{begin:%Y-%m-%d}')
                        chunk=None
                        for attempt in range(3):
                            try:
                                with HISTORY_API_SLOTS:
                                    response=HTTP_SESSION.get(url,headers=headers,timeout=(5,12))
                                if response.status_code==200:
                                    chunk=(response.json().get('data') or {}).get('candles')
                                    break
                                print(f'Historical {api_interval} HTTP {response.status_code} for {instrument_key}')
                                if response.status_code not in (429,500,502,503,504):
                                    break
                            except requests.RequestException as exc:
                                if attempt==2: print('Historical request:',type(exc).__name__)
                            if attempt<2: time.sleep(0.8*(2**attempt)+random.uniform(0,0.4))
                        if chunk is None: errors+=1
                        else: downloaded.extend(chunk)
                if errors==0:
                    # Prefer the refreshed candle if v2 and v3 use different
                    # timestamp spellings for the same session or period.
                    combined=(stored or [])+downloaded
                    if api_interval in ('day','week','month'):
                        combined=_period_rows(combined,api_interval)
                    by_stamp={str(c[0]):c for c in combined if isinstance(c, (list, tuple)) and len(c)>=6}
                    raw=[by_stamp[k] for k in sorted(by_stamp) if k[:10]>=oldest.isoformat()]
                    if api_interval in ('day','week','month'):
                        # A pre-close row saved earlier is not proof of a new final bar.
                        checked_at=datetime.fromtimestamp(history_started,_ZONE_IST)
                        if not _zone_has_period(downloaded,api_interval,checked_at):
                            refresh_failed=True
                            if not updated_at or not _zone_snapshot_fresh(api_interval,_zone_epoch(updated_at),history_started):
                                cutoff=zs.first(zs.expected(checked_at,api_interval),api_interval).isoformat()
                                raw=[c for c in raw if str(c[0])[:10]<cutoff]
                    if raw and not refresh_failed: _save_stored_candles(raw_key,raw,updated_at=datetime.fromtimestamp(history_started,timezone.utc).replace(tzinfo=None))
                else:
                    refresh_failed = True
                    raw=stored if stored is not None else []
                    # Keep the stored series for a visibly marked saved result.
                    # No broker payloads or credentials are returned to the UI.
            valid = bool(raw) and not refresh_failed
            CANDLE_CACHE.put(raw_key, {'candles':raw,
                'ts':(_zone_epoch(updated_at) if fresh else history_started) if valid else 0,
                'retry_after':0 if valid else time.time()+60,'feed_issue':feed_issue})
        if interval==api_interval: return raw
        derived=aggregate_candles(raw,interval)
        with CANDLE_CACHE_LOCK:
            raw_entry=CANDLE_CACHE.metadata(raw_key)
            CANDLE_CACHE.put(derived_key, {'candles':derived,'ts':raw_entry.get('ts',0),'retry_after':raw_entry.get('retry_after',0),'feed_issue':raw_entry.get('feed_issue','')})
        return derived

# ================= DOMAIN-FREE GMAIL SMTP OTP DELIVERY =================
from email.utils import formataddr

def send_otp_email(to_email, otp_code, purpose="reset"):
    key = os.getenv('RESEND_API_KEY', '').strip()
    sender = os.getenv('RESEND_FROM_EMAIL', 'support@stockfinderpro.in').strip()
    # Normalize legacy malformed sender configuration without changing the stored value.
    if '<' not in sender: sender = sender.rstrip('>').strip()
    if not key or not sender:
        app.logger.error('OTP email not configured: set RESEND_API_KEY and RESEND_FROM_EMAIL')
        return False
    try:
        response = requests.post('https://api.resend.com/emails',
            headers={'Authorization': 'Bearer ' + key},
            json={'from': sender, 'to': [to_email], 'subject': ('Verify your email - StockFinderPro' if purpose == 'signup' else 'Password Reset OTP - StockFinder Pro'),
                  'text': (f'Your StockFinderPro signup verification code is {otp_code}. Valid for 5 minutes. Do not share this code.' if purpose == 'signup' else f'Your StockFinder Pro password reset code is {otp_code}. Valid for 10 minutes. If you did not request this, ignore this email.')}, timeout=15)
        if response.ok and response.json().get('id'):
            app.logger.info('OTP accepted by Resend (%s)', purpose)
            return True
        app.logger.error('Resend OTP request failed: HTTP %s (%s)', response.status_code, {401:'check API key',403:'check verified sending domain and permissions',422:'check sender/recipient format',429:'rate limited'}.get(response.status_code,'provider error'))
    except (requests.RequestException, ValueError) as exc:
        app.logger.error('Resend OTP request failed: %s', type(exc).__name__)
    return False

# ================= HTML TEMPLATES WITH STANDARD FORM POST =================
LANDING_PAGE_HTML = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="StockFinder Pro — intraday equity screening and demand & supply zone discovery for swing traders."><title>StockFinder Pro | Intraday & Swing Trading Screener</title><link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet"><style>\n:root{--bg:#070b10;--surface:#101923;--surface2:#151f2b;--line:#263341;--white:#f6f8fb;--muted:#a2b1c0;--gold:#ffab22;--green:#31d998;--red:#ff6479}*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--bg);color:var(--white);font-family:\'Plus Jakarta Sans\',sans-serif}a{text-decoration:none;color:inherit}.wrap{max-width:1200px;width:calc(100% - 42px);margin:auto}header{position:sticky;top:0;z-index:20;background:#080e15ed;backdrop-filter:blur(18px);border-bottom:1px solid #263341}.top{min-height:76px;display:flex;align-items:center;justify-content:space-between;gap:20px}.brand{font-size:22px;font-weight:800;letter-spacing:-1px;white-space:nowrap}.brand em{color:var(--gold);font-style:normal}.brand .mark{color:var(--gold);margin-right:9px}nav{display:flex;align-items:center;gap:24px;font-size:13px;font-weight:700}nav a:hover{color:var(--gold)}.btn{display:inline-flex;justify-content:center;align-items:center;min-height:46px;padding:13px 21px;border-radius:10px;border:1px solid #41505e;font-weight:800;font-size:13px;background:#17232e;transition:transform .2s,border-color .2s}.btn:hover{transform:translateY(-2px);border-color:var(--gold)}.btn.gold{background:linear-gradient(135deg,#ffc04e,#ff9810);border-color:#ffae29;color:#10131a}.hero{background:radial-gradient(ellipse at 70% 0%,#59330d44,transparent 45%),#070b10;padding:44px 0 60px}.eyebrow,.kicker{color:var(--gold);font-size:11px;font-weight:800;letter-spacing:2px;text-transform:uppercase}.hero h1{font-size:clamp(36px,4.9vw,66px);line-height:1.12;letter-spacing:-2px;margin:14px 0 18px;max-width:850px}.hero h1 span{color:var(--gold)}.lead{font-size:16px;line-height:1.8;color:var(--muted);max-width:770px;margin:0 0 24px}.actions{display:flex;flex-wrap:wrap;gap:12px}.hero-image{position:relative;margin-top:30px;border-radius:20px;overflow:hidden;border:1px solid #5d4628;box-shadow:0 26px 90px #0009}.hero-image img{display:block;width:100%;height:auto}.image-caption{position:absolute;bottom:0;left:0;right:0;background:linear-gradient(transparent,#03080de8);padding:30px 18px 12px;text-align:right;color:#b3c0cb;font-size:11px}.pill-row{display:flex;flex-wrap:wrap;gap:9px;margin-top:22px}.pill{font-size:12px;font-weight:700;border:1px solid #364453;border-radius:30px;background:#101a24;padding:9px 13px;color:#cbd5df}section{padding:75px 0;border-top:1px solid #1e2a36}h2{font-size:clamp(29px,3.7vw,44px);letter-spacing:-1.3px;margin:12px 0}.desc{max-width:760px;color:var(--muted);line-height:1.85;font-size:14px}.split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px;margin-top:30px}.feature-panel{border:1px solid #334150;border-radius:18px;background:linear-gradient(145deg,#162331,#0d151e);padding:30px}.feature-panel.green{border-top:3px solid var(--green)}.feature-panel.goldline{border-top:3px solid var(--gold)}.feature-panel h3{font-size:25px;letter-spacing:-.7px;margin:14px 0}.feature-panel p{font-size:14px;line-height:1.8;color:var(--muted)}.feature-panel ul{padding-left:20px;color:#d5dce4;line-height:2.2;font-size:13px}.feature-panel .symbol{font-size:30px}.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:15px;margin-top:28px}.card,.plan,.faq-item{background:#111c27;border:1px solid #2a3948;border-radius:15px;padding:24px}.card strong{font-size:16px}.card .ico{font-size:27px;color:var(--gold);display:block;margin-bottom:14px}.card p,.faq-item p{font-size:13px;color:var(--muted);line-height:1.8}.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-top:26px}.step{border-left:3px solid var(--gold);padding:20px;background:#111c27;border-radius:0 12px 12px 0}.step b{color:var(--gold)}.step p{font-size:13px;color:var(--muted);line-height:1.8}.plans{display:grid;grid-template-columns:repeat(4,1fr);gap:15px;margin-top:30px}.plan{display:flex;flex-direction:column;gap:13px}.plan.popular{border:2px solid var(--gold);background:linear-gradient(160deg,#302315,#111c27 55%)}.plan h3{margin:0;font-size:16px}.amount{font-size:31px;font-weight:800}.plan small{color:var(--muted)}.plan ul{padding-left:18px;font-size:12px;color:#d2dbe5;line-height:2.1}.plan .btn{margin-top:auto}.tag{color:var(--gold);font-size:11px;font-weight:800}.faq{display:grid;grid-template-columns:repeat(2,1fr);gap:14px;margin-top:28px}.faq-item h3{font-size:14px;margin:0 0 10px}.contact{display:grid;grid-template-columns:1fr 1fr;gap:25px;align-items:center}.contact-panel{border:1px solid #364653;border-radius:16px;background:#13212c;padding:25px}.contact-panel p{color:var(--muted);line-height:1.8}.contact-panel a{color:var(--gold);font-weight:800}.disclaimer{font-size:12px;line-height:1.8;color:var(--muted)}footer{padding:28px 0;border-top:1px solid var(--line);color:var(--muted);font-size:12px}.foot{display:flex;justify-content:space-between;flex-wrap:wrap;gap:18px}.footlinks{display:flex;gap:15px;flex-wrap:wrap}@media(max-width:1000px){.plans{grid-template-columns:repeat(2,1fr)}}@media(max-width:700px){.wrap{width:calc(100% - 28px)}.top{min-height:70px;flex-wrap:wrap;padding:12px 0}.brand{font-size:18px}nav{gap:10px;flex-wrap:wrap}nav .hide-mobile{display:none}.hero{padding:36px 0 48px}.hero h1{letter-spacing:-1px}.hero-image{margin-top:23px}.split,.cards,.steps,.plans,.faq,.contact{grid-template-columns:1fr}section{padding:53px 0}.feature-panel{padding:22px}}\n</style></head><body><header><div class="wrap top"><a class="brand" href="/"><span class="mark">⌕</span>stockfinder<em>pro</em></a><nav><a class="hide-mobile" href="#features">Features</a><a href="#pricing">Plans</a><a class="hide-mobile" href="#faq">FAQs</a><a href="/login">Login</a><a class="btn gold" href="/signup">Get Started</a></nav></div></header><main><div class="hero"><div class="wrap"><div class="eyebrow">Professional Indian equity screening platform</div><h1>Discover intraday setups.<br><span>Map swing trading zones.</span></h1><p class="lead">From fast-moving intraday opportunities to higher-timeframe demand and supply zones, StockFinder Pro brings your stock screening workflow into one powerful, organized terminal. Scan, shortlist and verify setups with clarity.</p><div class="actions"><a class="btn gold" href="#pricing">Explore Subscription Plans →</a><a class="btn" href="/login">Already a member? Login</a></div><div class="pill-row"><span class="pill">⚡ Intraday price action</span><span class="pill">▤ Demand &amp; Supply Zones</span><span class="pill">◉ Fresh &amp; Tested Zones</span><span class="pill">↗ EMA 9/20 Screening</span><span class="pill">▦ Multiple Timeframes</span></div><div class="hero-image"><img src="/landing-hero.png" alt="Illustrative StockFinder Pro trading platform showing intraday charts and swing demand and supply zones"><div class="image-caption">Concept illustration · Not a live platform screenshot or trading signal</div></div></div></div><section id="features"><div class="wrap"><div class="kicker">Built around your trading style</div><h2>Intraday speed. Swing trading structure.</h2><p class="desc">Two complementary workflows in one terminal. Discover potential candidates quickly, then validate them using your own chart and risk analysis.</p><div class="split"><article class="feature-panel goldline"><div class="symbol">⚡</div><div class="kicker">For active day traders</div><h3>Intraday Stock Screener</h3><p>Identify stocks worth watching during the trading session using price-action and trend filters.</p><ul><li>Open = High and Open = Low screening</li><li>9/20 EMA trend and crossover analysis</li><li>Breakout, pullback and momentum candidates</li><li>F&amp;O and supported equity universes</li><li>Sector strength and market movers</li></ul></article><article class="feature-panel green"><div class="symbol">▤</div><div class="kicker">For structured swing traders</div><h3>Demand &amp; Supply Zone Screener</h3><p>Shortlist potential higher-timeframe zones and review price reaction around meaningful areas.</p><ul><li>RBR, DBR, RBD and DBD structures</li><li>Fresh and previously tested zone filters</li><li>Daily, weekly, monthly, quarterly and half-yearly views</li><li>Zone boundaries and indicative risk levels</li><li>Structured zones with up to two base candles</li></ul></article></div></div></section><section><div class="wrap"><div class="kicker">Why StockFinder Pro</div><h2>Less searching. More focused chart review.</h2><div class="cards"><article class="card"><span class="ico">⌕</span><strong>Smart Stock Discovery</strong><p>Bring relevant stocks into a single shortlist instead of manually opening dozens of charts.</p></article><article class="card"><span class="ico">▱</span><strong>Zone Status Filters</strong><p>Separate fresh zone candidates from zones that have already been tested.</p></article><article class="card"><span class="ico">◷</span><strong>Multiple Timeframes</strong><p>Compare intraday conditions with higher-timeframe swing trading structures.</p></article><article class="card"><span class="ico">↗</span><strong>Trend &amp; Momentum</strong><p>Combine EMA analysis and price action for an organized intraday workflow.</p></article><article class="card"><span class="ico">▦</span><strong>Sector Overview</strong><p>Monitor strength and weakness across supported market sectors and stock universes.</p></article><article class="card"><span class="ico">◈</span><strong>Professional Terminal</strong><p>Clean, responsive layouts designed for desktop and mobile market review.</p></article></div></div></section><section><div class="wrap"><div class="kicker">Getting started</div><h2>Three steps to a focused workflow.</h2><div class="steps"><div class="step"><b>01 · Create your account</b><p>Sign up once, select a plan and complete secure payment verification.</p></div><div class="step"><b>02 · Choose your screener</b><p>Explore intraday setups or swing demand and supply zones with your preferred filters.</p></div><div class="step"><b>03 · Validate before trading</b><p>Review chart structure, liquidity, stop-loss and risk independently before placing a trade.</p></div></div></div></section><section id="pricing"><div class="wrap"><div class="kicker">Membership</div><h2>Choose your StockFinder Pro access.</h2><p class="desc">All plans provide access to supported intraday and demand &amp; supply screening features for the selected period. Payments are processed through Razorpay.</p><div class="plans"><article class="plan"><h3>Monthly</h3><div class="amount">₹999</div><small>1 month</small><ul><li>Intraday screener</li><li>Demand &amp; supply zones</li><li>EMA &amp; sector tools</li></ul><a class="btn" href="/checkout?plan=monthly">Choose Monthly</a></article><article class="plan"><h3>Quarterly</h3><div class="amount">₹1,499</div><small>3 months</small><ul><li>Intraday screener</li><li>Demand &amp; supply zones</li><li>EMA &amp; sector tools</li></ul><a class="btn" href="/checkout?plan=quarterly">Choose Quarterly</a></article><article class="plan"><h3>Half-Yearly</h3><div class="amount">₹2,999</div><small>6 months</small><ul><li>Intraday screener</li><li>Demand &amp; supply zones</li><li>EMA &amp; sector tools</li></ul><a class="btn" href="/checkout?plan=halfyearly">Choose Half-Yearly</a></article><article class="plan popular"><div class="tag">BEST VALUE · SAVE 58%</div><h3>Yearly</h3><div class="amount">₹4,999</div><small>12 months</small><ul><li>Intraday screener</li><li>Demand &amp; supply zones</li><li>EMA &amp; sector tools</li></ul><a class="btn gold" href="/checkout?plan=yearly">Choose Yearly</a></article></div><p class="disclaimer">Access is activated only after verified payment. Existing members with an active subscription can log in without paying again. Displayed prices match the current application configuration.</p></div></section><section id="faq"><div class="wrap"><div class="kicker">FAQs</div><h2>Know before you subscribe.</h2><div class="faq"><article class="faq-item"><h3>Is this an automated trading or brokerage service?</h3><p>No. StockFinder Pro is an analytical screening tool, not a broker or automated order execution platform.</p></article><article class="faq-item"><h3>Are the setups guaranteed to be profitable?</h3><p>No. Results may be delayed or incomplete and do not guarantee outcomes. Always independently verify signals and manage risk.</p></article><article class="faq-item"><h3>Do I need to pay each time I log in?</h3><p>No. A verified active membership remains valid until its expiry date. Payment is needed when a subscription is not active.</p></article><article class="faq-item"><h3>Can I use the screener on PC and mobile?</h3><p>The interface supports both. Sign in separately on each device using your registered account.</p></article></div></div></section><section id="contact"><div class="wrap contact"><div><div class="kicker">Support</div><h2>Need help getting started?</h2><p class="desc">For login, payment or membership questions, contact support with your registered email and a brief description. Never share passwords or OTPs.</p></div><div class="contact-panel"><h3>StockFinder Pro Support</h3>{% if support_email %}<p>Email our support team:</p><a href="mailto:{{ support_email }}?subject=StockFinder%20Pro%20Support">{{ support_email }}</a>{% else %}<p>Support email will appear here once the platform owner configures <code>SUPPORT_EMAIL</code>.</p>{% endif %}</div></div></section></main><footer><div class="wrap foot"><span>© <span id="year"></span> StockFinder Pro. All rights reserved.</span><div class="footlinks"><a href="#features">Features</a><a href="#pricing">Plans</a><a href="#faq">FAQs</a><a href="/login">Login</a></div><div class="disclaimer">For analytical and educational use only. Not investment advice. Trading involves risk.</div></div></footer><script>document.getElementById(\'year\').textContent=new Date().getFullYear()</script></body></html>'

LOGIN_PAGE_HTML = '<!DOCTYPE html>\n<html lang="en">\n<head>\n  <meta charset="UTF-8" />\n  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n  <title>Login - Stock Finder Pro</title>\n  <link rel="preconnect" href="https://fonts.googleapis.com">\n  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">\n  <style>\n    :root {\n      --bg: #0a0a0c; --card: rgba(24, 24, 28, 0.85); --border: rgba(255, 255, 255, 0.08);\n      --text: #e0e0e0; --muted: #8b8b93; --primary: #f39c12; --strong-text: #ffffff; --red: #e74c3c;\n    }\n    * { box-sizing: border-box; margin: 0; padding: 0; font-family: \'Plus Jakarta Sans\', sans-serif; }\n    body { background-color: var(--bg); color: var(--text); height: 100vh; display: flex; justify-content: center; align-items: center; }\n    .login-card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 2.5rem; width: 100%; max-width: 400px; box-shadow: 0 20px 50px rgba(0,0,0,0.8); backdrop-filter: blur(16px); }\n    .brand { font-weight: 800; font-size: 1.25rem; color: var(--primary); margin-bottom: 1.5rem; text-align: center; }\n    .form-group { margin-bottom: 1.2rem; }\n    label { display: block; font-size: 0.75rem; font-weight: 700; color: var(--muted); margin-bottom: 0.4rem; text-transform: uppercase; }\n    input { width: 100%; background: rgba(0, 0, 0, 0.4); border: 1px solid var(--border); padding: 0.8rem 1rem; border-radius: 10px; color: var(--strong-text); font-size: 0.9rem; outline: none; }\n    input:focus { border-color: var(--primary); box-shadow: 0 0 10px rgba(243, 156, 18, 0.2); }\n    .btn-login { width: 100%; background: var(--primary); color: #000; padding: 0.9rem; border-radius: 10px; font-weight: 700; border: none; cursor: pointer; font-size: 0.95rem; margin-top: 1rem; transition: background 0.2s; }\n    .btn-login:hover { background: #e67e22; }\n    .forgot-link { display: block; text-align: right; margin-top: 0.5rem; font-size: 0.75rem; color: var(--primary); text-decoration: none; }\n    .forgot-link:hover { text-decoration: underline; }\n    .back-link { display: block; text-align: center; margin-top: 1rem; font-size: 0.78rem; color: var(--muted); text-decoration: none; }\n    .back-link:hover { color: var(--strong-text); }\n    .error-msg { background: rgba(231, 76, 60, 0.15); border: 1px solid var(--red); color: var(--red); padding: 0.6rem; border-radius: 8px; font-size: 0.75rem; margin-bottom: 1rem; text-align: center; }\n  \n/* Unified StockFinder Pro visual system */\n:root{--bg:#070d12!important;--card:#101b23!important;--border:#30414c!important;--text:#c3d0d8!important;--muted:#93a5b1!important;--primary:#f6aa2a!important;--strong-text:#eef4f7!important;--red:#ff5a65!important}\nbody{min-height:100dvh!important;height:auto!important;background:radial-gradient(ellipse at 75% 0%,rgba(32,207,131,.12),transparent 45%),#070d12!important;padding:80px 16px 30px!important;color:#c3d0d8!important}\n.login-card,.signup-card,.reset-card,.otp-card,.forgot-card{background:linear-gradient(145deg,#14232c,#0c151c)!important;border:1px solid #30414c!important;border-radius:18px!important;box-shadow:0 24px 65px #0006!important;padding:clamp(22px,5vw,42px)!important;max-width:440px!important}\n.brand{color:#eef4f7!important;letter-spacing:-.5px}.brand:before{content:\'●\';color:#20cf83;margin-right:8px;font-size:13px}input{background:#0a141b!important;border:1px solid #344754!important;color:#eef4f7!important;min-height:46px!important}input:focus{border-color:#f6aa2a!important;box-shadow:0 0 0 3px #f6aa2a18!important}.btn-login,.btn-signup,button[type=submit]{background:#f6aa2a!important;color:#101820!important;border-radius:10px!important;min-height:46px!important}.btn-login:hover,.btn-signup:hover,button[type=submit]:hover{background:#ffbf53!important}.back-link,.forgot-link{color:#f6aa2a!important}@media(max-width:500px){body{padding:55px 14px 25px!important}.login-card,.signup-card{width:100%!important}}\n</style>\n<style id="split-login">html body.sfp-auth:has(.sfp-login-showcase){display:grid!important;grid-template-columns:minmax(0,560px) minmax(0,440px)!important;justify-content:center!important;gap:clamp(24px,6vw,90px)!important;align-items:center!important;padding:40px 28px!important;background:#080b11!important}html body.sfp-auth:has(.sfp-login-showcase) #sfp-net{display:none!important}.sfp-login-showcase{width:100%;min-width:0;padding:24px 0;color:#f1f5f9}.sfp-login-showcase h1{font-size:clamp(32px,4vw,55px);line-height:1.12;letter-spacing:-2px;margin:26px 0 14px}.sfp-login-showcase h1 span{color:#f39c12}.sfp-login-showcase p{color:#94a3b8;line-height:1.7}.sfp-demo{margin-top:28px;background:#101722;border:1px solid #49351e;border-radius:16px;padding:20px;min-height:270px;box-shadow:0 24px 60px #0005}.sfp-demo-head{display:flex;justify-content:space-between;align-items:center;font-size:13px;margin-bottom:18px}.sfp-demo-head small{color:#94a3b8;font-size:10px}.sfp-demo-content{min-height:174px;animation:sfp-reveal .45s ease}.sfp-demo-row{display:flex;justify-content:space-between;gap:12px;padding:12px 0;border-bottom:1px solid #26303d;font-size:13px}.sfp-demo-row b{color:#e9b45f}.sfp-demo-tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}.sfp-demo-tile{padding:20px 5px;text-align:center;border-radius:6px;font-size:12px;color:white}.sfp-demo-tile b{display:block;margin-top:6px}.sfp-demo-controls{display:flex;gap:8px;justify-content:center;margin-top:16px;align-items:center}.sfp-demo-controls button{width:12px;height:12px;border:0;border-radius:50%;background:#46505e;cursor:pointer;padding:0}.sfp-demo-controls button[aria-pressed=true]{background:#f39c12}.sfp-demo-controls .sfp-pause{width:auto;height:auto;border-radius:5px;padding:5px 9px;color:#dce3ed;background:#26303d;font-size:11px}.sfp-pass-wrap{position:relative}.sfp-pass-wrap input{padding-right:65px!important}.sfp-pass-wrap button{position:absolute;right:10px;top:12px;background:none;border:0;color:#f39c12;cursor:pointer;font-size:12px}@keyframes sfp-reveal{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}@media(max-width:780px){html body.sfp-auth:has(.sfp-login-showcase){grid-template-columns:minmax(0,440px)!important;gap:12px!important;padding:24px 14px!important}.sfp-login-showcase{order:2;padding:12px 0}.sfp-login-showcase h1{font-size:30px}.sfp-login-showcase>a{display:none!important}}@media(prefers-reduced-motion:reduce){.sfp-demo-content{animation:none}}</style><style id="sfp-bull-bear-background">\nhtml body.sfp-auth:has(.sfp-login-showcase){background:linear-gradient(90deg,rgba(5,8,13,.38),rgba(5,8,13,.58) 35%,rgba(5,8,13,.58) 65%,rgba(5,8,13,.38)),url("data:image/webp;base64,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") center center / cover no-repeat fixed!important;min-height:100dvh!important}\n.sfp-login-showcase h1,.sfp-login-showcase p{text-shadow:0 2px 12px #000}.sfp-demo{background:rgba(10,15,23,.88)!important;backdrop-filter:blur(8px)}\nhtml body.sfp-auth:has(.sfp-login-showcase) .login-card{background:rgba(12,17,26,.88)!important;backdrop-filter:blur(12px);border-color:rgba(243,156,18,.42)!important}\n@media(max-width:780px){html body.sfp-auth:has(.sfp-login-showcase){background-attachment:scroll!important;background-position:center top!important;background-size:auto 100dvh!important;background-color:#080b11!important}}\n</style></head>\n<body><aside class="sfp-login-showcase"><a href="/" class="sfp-auth-logo">stockfinder<span>pro</span></a><h1>See beyond the charts.<br><span>Discover more.</span></h1><p>One workspace. Multiple market perspectives.</p><div class="sfp-demo"><div class="sfp-demo-head"><strong id="sfp-demo-title">Market Overview</strong><small>ILLUSTRATIVE DATA</small></div><div id="sfp-demo-content" class="sfp-demo-content"></div><div class="sfp-demo-controls" id="sfp-demo-controls"></div></div><p style="font-size:12px;margin-top:18px">Market intelligence · Screening · Trading analytics</p></aside>\n  <div class="login-card">\n    <div style="text-align:center;margin-bottom:16px"><a href="/" class="sfp-auth-logo">stockfinder<span>pro</span></a></div>\n    <div class="brand">Welcome Back</div>\n    <p style="text-align:center;color:#9fb0bd;font-size:12px;line-height:1.7;margin:-12px 0 24px">Sign in to your market intelligence workspace.</p>\n    {% if error %}\n      <div class="error-msg">{{ error }}</div>\n    {% endif %}\n    {% if resume %}<p style="color:#ffc365;font-size:13px">Your email is already registered. Sign in to continue your subscription or access your account.</p>{% endif %}\n    <form action="/login" method="POST">\n      <div class="form-group">\n        <label>Email Address</label>\n        <input type="email" name="email" placeholder="trader@example.com" value="{{ email|default(\'\') }}" required />\n      </div>\n      <div class="form-group">\n        <label>Password</label>\n        <div class="sfp-pass-wrap"><input type="password" name="password" placeholder="••••••••" autocomplete="current-password" required /><button type="button" id="sfp-show-password">Show</button></div>\n        <a href="/forgot-password" class="forgot-link">Forgot Password?</a>\n      </div>\n      <button type="submit" class="btn-login">Sign in to StockFinderPro →</button>\n    </form>\n    <a href="{{ url_for(\'signup\', plan=session.get(\'selected_plan\')) if session.get(\'selected_plan\') else url_for(\'signup\') }}" class="back-link">New to StockFinder Pro? Create an account</a>\n    <div style="display:flex;justify-content:center;gap:17px;flex-wrap:wrap;margin-top:22px;font-size:12px"><a href="/#features" style="color:#9fb0bd">Features</a><a href="/plans" style="color:#9fb0bd">Plans</a><a href="/#contact" style="color:#9fb0bd">Contact Support</a><a href="/" style="color:#9fb0bd">Home</a></div>\n  </div>\n<script>(()=>{const title=document.getElementById(\'sfp-demo-title\'),content=document.getElementById(\'sfp-demo-content\'),controls=document.getElementById(\'sfp-demo-controls\');const rows=a=>a.map(x=>\'<div class="sfp-demo-row"><span>\'+x[0]+\'</span><b>\'+x[1]+\'</b></div>\').join(\'\');const tiles=a=>\'<div class="sfp-demo-tiles">\'+a.map((x,i)=>\'<div class="sfp-demo-tile" style="background:\'+ (i%3===2?\'#71323e\':\'#205d49\')+\'">\'+x[0]+\'<b>\'+x[1]+\'</b></div>\').join(\'\')+\'</div>\';const slides=[[\'Market Overview\',rows([[\'NIFTY 50\',\'24,850.20\'],[\'BANK NIFTY\',\'53,240.50\'],[\'SENSEX\',\'81,420.10\'],[\'Market breadth\',\'128 / 90\']])],[\'Sector Heatmap\',tiles([[\'BANK\',\'+1.24%\'],[\'IT\',\'+0.86%\'],[\'AUTO\',\'−0.42%\'],[\'METAL\',\'+0.72%\'],[\'FMCG\',\'+0.35%\'],[\'PHARMA\',\'−0.28%\']])],[\'Intraday Scanner\',rows([[\'BEL\',\'VWAP Retest\'],[\'SBIN\',\'Open = Low\'],[\'INFY\',\'EMA Crossover\'],[\'TATASTEEL\',\'Pullback 15M\']])],[\'Open Interest\',rows([[\'Long Buildup\',\'48\'],[\'Short Buildup\',\'32\'],[\'Short Covering\',\'25\'],[\'Long Unwinding\',\'19\']])],[\'Demand & Supply Zones\',rows([[\'Daily\',\'Fresh demand\'],[\'Weekly\',\'Tested supply\'],[\'Monthly\',\'Fresh supply\'],[\'15 Minute\',\'Zone proximity\']])],[\'Trading Journal\',tiles([[\'Mon\',\'+₹450\'],[\'Tue\',\'+₹320\'],[\'Wed\',\'−₹200\'],[\'Thu\',\'+₹180\'],[\'Fri\',\'+₹260\'],[\'Sat\',\'—\']])]];let index=0,paused=matchMedia(\'(prefers-reduced-motion: reduce)\').matches;const dots=slides.map((x,i)=>{const b=document.createElement(\'button\');b.type=\'button\';b.setAttribute(\'aria-label\',x[0]);b.onclick=()=>{index=i;draw()};controls.append(b);return b});const pause=document.createElement(\'button\');pause.type=\'button\';pause.className=\'sfp-pause\';controls.append(pause);function draw(){title.textContent=slides[index][0];content.innerHTML=slides[index][1];dots.forEach((b,i)=>b.setAttribute(\'aria-pressed\',String(i===index)));pause.textContent=paused?\'Play\':\'Pause\'}pause.onclick=()=>{paused=!paused;draw()};draw();setInterval(()=>{if(!paused&&!document.hidden){index=(index+1)%slides.length;draw()}},5000);const pw=document.querySelector(\'input[name=password]\'),toggle=document.getElementById(\'sfp-show-password\');toggle.onclick=()=>{pw.type=pw.type===\'password\'?\'text\':\'password\';toggle.textContent=pw.type===\'password\'?\'Show\':\'Hide\'};})();</script></body>\n</html>\n'

SIGNUP_PAGE_HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Create account | StockFinderPro</title><style>
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at top,#18251e 0, #080e14 55%);color:#eaf0f4;font:15px system-ui,sans-serif;min-height:100dvh;display:grid;place-items:center;padding:24px 12px}main{width:min(100%,480px);background:#0c141c;border:1px solid #26343e;border-radius:20px;padding:24px;box-shadow:0 20px 60px #0005}nav{display:flex;background:#131d26;border:1px solid #28333c;border-radius:12px;padding:4px}nav a{flex:1;text-align:center;padding:11px;color:#aab6c2;text-decoration:none;font-weight:700;border-radius:9px}nav a.active{background:#202d37;color:#fff}h1{font-size:27px;letter-spacing:-.8px;margin:22px 0 6px}p{color:#aab6c2;line-height:1.5;margin:0 0 18px}label{display:block;color:#c0cad3;font-size:13px;font-weight:600;margin:14px 0 7px}input:not([type=checkbox]){width:100%;border:1px solid #35434d;background:#141e27;color:#fff;border-radius:11px;min-height:48px;padding:12px 14px;font:inherit;outline:none}input:focus{border-color:#8be34e;box-shadow:0 0 0 3px #85df4920}.pw{position:relative}.pw input{padding-right:65px!important}.show{position:absolute;right:8px;top:10px;background:transparent;border:0;color:#a9df80;padding:6px;cursor:pointer}.meter{height:5px;background:#28333e;border-radius:6px;overflow:hidden;margin:12px 0 6px}.meter div{height:100%;width:0;background:#ed7979;transition:width .2s}.rules{display:grid;grid-template-columns:1fr 1fr;gap:5px;font-size:11px;color:#aab6c2;margin:8px 0 12px}.rules span.ok{color:#a2e976}.primary{width:100%;min-height:50px;margin-top:18px;background:linear-gradient(#9ae951,#70ca32);border:1px solid #a6ed72;color:#101a0b;border-radius:12px;font:700 16px system-ui;cursor:pointer}.primary:disabled{opacity:.5;cursor:not-allowed}a{color:#a4e86e}.agreement{display:flex;align-items:flex-start;gap:9px;font-size:12px;line-height:1.6;font-weight:400}.agreement input{accent-color:#8be34e;margin-top:4px;flex:none}.error{border:1px solid #d15d68;background:#49212a;color:#ffd1d5;border-radius:9px;padding:12px;font-size:13px}.fine{font-size:12px;margin:8px 0;color:#9eacb7}.foot{text-align:center;margin:18px 0 0;font-size:12px}.secondary{background:none;border:0;color:#a4e86e;padding:10px 0;cursor:pointer;font:inherit}@media(max-width:440px){main{padding:17px}.rules{font-size:10px}h1{font-size:24px}}

/* Obsidian Gold authentication theme */
body{background:radial-gradient(ellipse at 75% 0%,#163127 0%,transparent 45%),radial-gradient(ellipse at 10% 80%,#30210e55,transparent 50%),#070d12;padding:24px 12px;}
main{background:linear-gradient(145deg,#14232c,#0c151c);border-color:#30414c;box-shadow:0 24px 65px #0008,0 0 32px #f6aa2a0b;transition:border-color .2s,box-shadow .2s;}
main:hover{border-color:#f6aa2a55;box-shadow:0 24px 65px #0008,0 0 32px #f6aa2a14;}
nav a,input:not([type=checkbox]),.primary,.show,.secondary,.agreement a{transition:background .2s,border-color .2s,box-shadow .2s,color .2s,transform .2s;}
nav a:hover{background:#f6aa2a19;color:#ffca70;}nav a.active{background:#f6aa2a20;color:#ffc365;box-shadow:inset 0 0 0 1px #f6aa2a55;}
input:not([type=checkbox]){background:#0a141b;border-color:#344754;}input:not([type=checkbox]):hover{border-color:#f6aa2a88;}input:not([type=checkbox]):focus{border-color:#f6aa2a;box-shadow:0 0 0 3px #f6aa2a18;}
.primary{background:linear-gradient(180deg,#ffc45c,#f6aa2a);border-color:#ffd086;color:#101820;box-shadow:0 5px 20px #f6aa2a20;}.primary:hover:not(:disabled){background:linear-gradient(180deg,#ffd58b,#ffb83e);box-shadow:0 8px 26px #f6aa2a45;transform:translateY(-1px);}.primary:active:not(:disabled){transform:translateY(0);}
a,.show,.secondary{color:#f6aa2a;}.agreement a:hover,.show:hover,.secondary:hover{color:#ffe0a2;text-shadow:0 0 12px #f6aa2a66;}.agreement input{accent-color:#f6aa2a;}.rules span.ok{color:#40dc98;}
.brand-signup{display:block;text-align:center;margin:0 0 18px;font-weight:800;letter-spacing:.7px;color:#eef4f7;text-decoration:none;font-size:14px;}.brand-signup span{color:#f6aa2a;}.brand-signup:hover{color:#ffc365;}
:focus-visible{outline:2px solid #ffc365;outline-offset:3px;}@media(prefers-reduced-motion:reduce){*{transition:none!important;transform:none!important;}}
</style></head><body><main><a class="brand-signup" href="/">stockfinder<span>pro</span></a><nav><a href="{{ url_for('login_page', plan=plan) if plan else url_for('login_page') }}">Sign in</a><a href="{{ url_for('signup', plan=plan) if plan else url_for('signup') }}" class="active" aria-current="page">Create account</a></nav><h1>{{ 'Verify your email' if otp_stage else 'Create your account' }}</h1><p>{{ 'Enter the 6-digit code sent to your email.' if otp_stage else "We'll send a code to your email to confirm it." }}</p>{% if error %}<div class="error" role="alert">{{ error }}</div>{% endif %}
<form action="/signup" method="post"><input type="hidden" name="csrf" value="{{ csrf|default('') }}"><input type="hidden" name="plan" value="{{ plan|default('') }}">
{% if not otp_stage %}<label for="full_name">Full name</label><input id="full_name" name="full_name" autocomplete="name" maxlength="100" required placeholder="Enter your full name" value="{{ full_name|default('') }}">
<label for="email">Email</label><input id="email" name="email" type="email" autocomplete="email" maxlength="120" required placeholder="you@example.com" value="{{ email|default('') }}" {{ 'readonly' if otp_stage else '' }}>
<label for="mobile">Mobile number <small>(optional)</small></label><input id="mobile" name="mobile" type="tel" autocomplete="tel" maxlength="16" placeholder="+91 98765 43210" value="{{ mobile|default('') }}"><div class="fine">Mobile number is not verified; OTP is sent by email only.</div>
{% else %}<input type="hidden" name="email" value="{{ email }}"><div class="fine">Code sent to {{ email }}</div><label for="otp">Email verification code</label><input id="otp" name="otp" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required placeholder="6-digit code"><div class="fine">Valid for 5 minutes. Resend after 60 seconds.</div><button class="secondary" type="submit" name="action" value="send_otp" formnovalidate>Resend code</button> · <a href="{{ url_for('signup', plan=plan) if plan else url_for('signup') }}">Change email</a>{% endif %}
{% if not otp_stage %}<label for="password">Password</label><div class="pw"><input id="password" name="password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required placeholder="Create a strong password"><button class="show" type="button" id="show">Show</button></div><div class="fine" id="status" aria-live="polite">Use at least 8 characters.</div>
<label for="confirm">Confirm password</label><input id="confirm" name="confirm_password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required placeholder="Re-enter password"><div class="fine" id="match" aria-live="polite"></div>
<label class="agreement"><input type="checkbox" name="accept_terms" value="yes" required><span>I agree to the <a href="/terms" target="_blank" rel="noopener">Terms &amp; Conditions</a>, <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a> and <a href="/refund-policy" target="_blank" rel="noopener">Refund Policy</a>.</span></label>{% endif %}<button class="primary" type="submit" name="action" value="{{ 'verify' if otp_stage else 'send_otp' }}">{{ 'Verify & Create Account' if otp_stage else 'Continue' }}</button></form><p class="foot">Secure email verification · StockFinderPro</p></main>
<script>(function(){const p=document.getElementById('password'),c=document.getElementById('confirm'),e=document.getElementById('email'),status=document.getElementById('status'),m=document.getElementById('match');if(!p||!c)return;function update(){const v=p.value,f=v.toLowerCase(),local=e?e.value.split('@')[0].toLowerCase():'';const n=Array.from(v).length;const ok=n>=8&&n<=128&&new Set(f).size>=6&&!['password','qwerty','123456','stockfinder','letmein','admin123','welcome123'].some(x=>f.includes(x))&&!(local.length>=3&&f.includes(local));status.textContent=!v?'Use at least 8 characters.':ok?'✓ Secure password':'Weak password — choose a longer, less predictable password.';status.style.color=!v?'#93a5b1':ok?'#40dc98':'#f38d95';c.setCustomValidity(c.value===v?'':'Passwords do not match.');m.textContent=c.value?(c.value===v?'✓ Passwords match':'Passwords do not match'):'';m.style.color=c.value===v?'#a2e976':'#f38d95';}for(const x of [p,c,e])x.addEventListener('input',update);document.getElementById('show').addEventListener('click',function(){p.type=c.type=p.type==='password'?'text':'password';this.textContent=p.type==='password'?'Show':'Hide';});update();})();</script></body></html>"""

FORGOT_PASSWORD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Forgot Password - Stock Finder Pro</title>
  <style>
    :root { --bg: #0a0a0c; --card: rgba(24, 24, 28, 0.85); --border: rgba(255, 255, 255, 0.08); --text: #e0e0e0; --muted: #8b8b93; --primary: #f39c12; --strong-text: #ffffff; --red: #e74c3c; }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Plus Jakarta Sans', sans-serif; }
    body { background-color: var(--bg); color: var(--text); height: 100vh; display: flex; justify-content: center; align-items: center; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 2.5rem; width: 100%; max-width: 400px; box-shadow: 0 20px 50px rgba(0,0,0,0.8); }
    .brand { font-weight: 800; font-size: 1.25rem; color: var(--primary); margin-bottom: 1.5rem; text-align: center; }
    .form-group { margin-bottom: 1.2rem; }
    label { display: block; font-size: 0.75rem; font-weight: 700; color: var(--muted); margin-bottom: 0.4rem; text-transform: uppercase; }
    input { width: 100%; background: rgba(0, 0, 0, 0.4); border: 1px solid var(--border); padding: 0.8rem 1rem; border-radius: 10px; color: var(--strong-text); font-size: 0.9rem; outline: none; }
    input:focus { border-color: var(--primary); }
    .btn { width: 100%; background: var(--primary); color: #000; padding: 0.9rem; border-radius: 10px; font-weight: 700; border: none; cursor: pointer; font-size: 0.95rem; margin-top: 1rem; }
    .error-msg { background: rgba(231, 76, 60, 0.15); border: 1px solid var(--red); color: var(--red); padding: 0.6rem; border-radius: 8px; font-size: 0.75rem; margin-bottom: 1rem; text-align: center; }
    .back-link { display: block; text-align: center; margin-top: 1rem; font-size: 0.78rem; color: var(--muted); text-decoration: none; }
  
/* Unified StockFinder Pro visual system */
:root{--bg:#070d12!important;--card:#101b23!important;--border:#30414c!important;--text:#c3d0d8!important;--muted:#93a5b1!important;--primary:#f6aa2a!important;--strong-text:#eef4f7!important;--red:#ff5a65!important}
body{min-height:100dvh!important;height:auto!important;background:radial-gradient(ellipse at 75% 0%,rgba(32,207,131,.12),transparent 45%),#070d12!important;padding:80px 16px 30px!important;color:#c3d0d8!important}
.login-card,.signup-card,.reset-card,.otp-card,.forgot-card{background:linear-gradient(145deg,#14232c,#0c151c)!important;border:1px solid #30414c!important;border-radius:18px!important;box-shadow:0 24px 65px #0006!important;padding:clamp(22px,5vw,42px)!important;max-width:440px!important}
.brand{color:#eef4f7!important;letter-spacing:-.5px}.brand:before{content:'●';color:#20cf83;margin-right:8px;font-size:13px}input{background:#0a141b!important;border:1px solid #344754!important;color:#eef4f7!important;min-height:46px!important}input:focus{border-color:#f6aa2a!important;box-shadow:0 0 0 3px #f6aa2a18!important}.btn-login,.btn-signup,button[type=submit]{background:#f6aa2a!important;color:#101820!important;border-radius:10px!important;min-height:46px!important}.btn-login:hover,.btn-signup:hover,button[type=submit]:hover{background:#ffbf53!important}.back-link,.forgot-link{color:#f6aa2a!important}@media(max-width:500px){body{padding:55px 14px 25px!important}.login-card,.signup-card{width:100%!important}}
</style>
</head>
<body>
  <div class="card">
    <a class="auth-mark" href="/">stockfinder<span>pro</span></a><div class="brand">Forgot password?</div><p class="auth-intro">Enter your registered email to receive a secure verification code.</p>
    {% if error %}<div class="error-msg">{{ error }}</div>{% endif %}
    <form action="/forgot-password" method="POST">
      <div class="form-group">
        <label>Registered Email</label>
        <input type="email" name="email" placeholder="trader@example.com" required />
      </div>
      <button type="submit" class="btn">Send verification code</button>
    </form>
    <a href="/login" class="back-link">Back to Login</a>
  </div>
</body>
</html>
"""

VERIFY_OTP_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Verify OTP - Stock Finder Pro</title>
  <style>
    :root { --bg: #0a0a0c; --card: rgba(24, 24, 28, 0.85); --border: rgba(255, 255, 255, 0.08); --text: #e0e0e0; --muted: #8b8b93; --primary: #f39c12; --strong-text: #ffffff; --red: #e74c3c; }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Plus Jakarta Sans', sans-serif; }
    body { background-color: var(--bg); color: var(--text); height: 100vh; display: flex; justify-content: center; align-items: center; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 2.5rem; width: 100%; max-width: 400px; box-shadow: 0 20px 50px rgba(0,0,0,0.8); }
    .brand { font-weight: 800; font-size: 1.25rem; color: var(--primary); margin-bottom: 1.5rem; text-align: center; }
    .form-group { margin-bottom: 1.2rem; }
    label { display: block; font-size: 0.75rem; font-weight: 700; color: var(--muted); margin-bottom: 0.4rem; text-transform: uppercase; }
    input { width: 100%; background: rgba(0, 0, 0, 0.4); border: 1px solid var(--border); padding: 0.8rem 1rem; border-radius: 10px; color: var(--strong-text); font-size: 1.1rem; text-align: center; letter-spacing: 4px; outline: none; }
    input:focus { border-color: var(--primary); }
    .btn { width: 100%; background: var(--primary); color: #000; padding: 0.9rem; border-radius: 10px; font-weight: 700; border: none; cursor: pointer; font-size: 0.95rem; margin-top: 1rem; }
    .error-msg { background: rgba(231, 76, 60, 0.15); border: 1px solid var(--red); color: var(--red); padding: 0.6rem; border-radius: 8px; font-size: 0.75rem; margin-bottom: 1rem; text-align: center; }
  
/* Unified StockFinder Pro visual system */
:root{--bg:#070d12!important;--card:#101b23!important;--border:#30414c!important;--text:#c3d0d8!important;--muted:#93a5b1!important;--primary:#f6aa2a!important;--strong-text:#eef4f7!important;--red:#ff5a65!important}
body{min-height:100dvh!important;height:auto!important;background:radial-gradient(ellipse at 75% 0%,rgba(32,207,131,.12),transparent 45%),#070d12!important;padding:80px 16px 30px!important;color:#c3d0d8!important}
.login-card,.signup-card,.reset-card,.otp-card,.forgot-card{background:linear-gradient(145deg,#14232c,#0c151c)!important;border:1px solid #30414c!important;border-radius:18px!important;box-shadow:0 24px 65px #0006!important;padding:clamp(22px,5vw,42px)!important;max-width:440px!important}
.brand{color:#eef4f7!important;letter-spacing:-.5px}.brand:before{content:'●';color:#20cf83;margin-right:8px;font-size:13px}input{background:#0a141b!important;border:1px solid #344754!important;color:#eef4f7!important;min-height:46px!important}input:focus{border-color:#f6aa2a!important;box-shadow:0 0 0 3px #f6aa2a18!important}.btn-login,.btn-signup,button[type=submit]{background:#f6aa2a!important;color:#101820!important;border-radius:10px!important;min-height:46px!important}.btn-login:hover,.btn-signup:hover,button[type=submit]:hover{background:#ffbf53!important}.back-link,.forgot-link{color:#f6aa2a!important}@media(max-width:500px){body{padding:55px 14px 25px!important}.login-card,.signup-card{width:100%!important}}
</style>
</head>
<body>
  <div class="card">
    <a class="auth-mark" href="/">stockfinder<span>pro</span></a><div class="brand">Verify your email</div><p class="auth-intro">Enter the six-digit verification code sent to your registered email.</p>
    {% if error %}<div class="error-msg">{{ error }}</div>{% endif %}
    <form action="/verify-otp" method="POST">
      <div class="form-group">
        <label>Verification Code</label>
        <input type="text" name="otp" maxlength="6" placeholder="123456" required />
      </div>
      <button type="submit" class="btn">Verify code</button>
    </form>
  </div>
</body>
</html>
"""

RESET_PASSWORD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>New Password - Stock Finder Pro</title>
  <style>
    :root { --bg: #0a0a0c; --card: rgba(24, 24, 28, 0.85); --border: rgba(255, 255, 255, 0.08); --text: #e0e0e0; --muted: #8b8b93; --primary: #f39c12; --strong-text: #ffffff; --red: #e74c3c; }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Plus Jakarta Sans', sans-serif; }
    body { background-color: var(--bg); color: var(--text); min-height: 100vh; height:auto; padding:24px 12px; display: flex; justify-content: center; align-items: center; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 2.5rem; width: 100%; max-width: 400px; box-shadow: 0 20px 50px rgba(0,0,0,0.8); }
    .brand { font-weight: 800; font-size: 1.25rem; color: var(--primary); margin-bottom: 1.5rem; text-align: center; }
    .form-group { margin-bottom: 1.2rem; }
    label { display: block; font-size: 0.75rem; font-weight: 700; color: var(--muted); margin-bottom: 0.4rem; text-transform: uppercase; }
    input { width: 100%; background: rgba(0, 0, 0, 0.4); border: 1px solid var(--border); padding: 0.8rem 1rem; border-radius: 10px; color: var(--strong-text); font-size: 0.9rem; outline: none; }
    input:focus { border-color: var(--primary); }
    .btn { width: 100%; background: var(--primary); color: #000; padding: 0.9rem; border-radius: 10px; font-weight: 700; border: none; cursor: pointer; font-size: 0.95rem; margin-top: 1rem; }
  
/* Unified StockFinder Pro visual system */
:root{--bg:#070d12!important;--card:#101b23!important;--border:#30414c!important;--text:#c3d0d8!important;--muted:#93a5b1!important;--primary:#f6aa2a!important;--strong-text:#eef4f7!important;--red:#ff5a65!important}
body{min-height:100dvh!important;height:auto!important;background:radial-gradient(ellipse at 75% 0%,rgba(32,207,131,.12),transparent 45%),#070d12!important;padding:80px 16px 30px!important;color:#c3d0d8!important}
.login-card,.signup-card,.reset-card,.otp-card,.forgot-card{background:linear-gradient(145deg,#14232c,#0c151c)!important;border:1px solid #30414c!important;border-radius:18px!important;box-shadow:0 24px 65px #0006!important;padding:clamp(22px,5vw,42px)!important;max-width:440px!important}
.brand{color:#eef4f7!important;letter-spacing:-.5px}.brand:before{content:'●';color:#20cf83;margin-right:8px;font-size:13px}input{background:#0a141b!important;border:1px solid #344754!important;color:#eef4f7!important;min-height:46px!important}input:focus{border-color:#f6aa2a!important;box-shadow:0 0 0 3px #f6aa2a18!important}.btn-login,.btn-signup,button[type=submit]{background:#f6aa2a!important;color:#101820!important;border-radius:10px!important;min-height:46px!important}.btn-login:hover,.btn-signup:hover,button[type=submit]:hover{background:#ffbf53!important}.back-link,.forgot-link{color:#f6aa2a!important}@media(max-width:500px){body{padding:55px 14px 25px!important}.login-card,.signup-card{width:100%!important}}
</style>
</head>
<body>
  <div class="card">
    <a class="auth-mark" href="/">stockfinder<span>pro</span></a><div class="brand">Create a new password</div><p class="auth-intro">Choose a secure password to regain access to your account.</p>
    {% if error %}<p role="alert" style="color:#ff9b91;margin-bottom:12px">{{ error }}</p>{% endif %}
    <form action="/reset-password" method="POST">
      <div class="form-group">
        <label>Enter New Password</label>
        <input type="password" name="password" data-sfp-new-password autocomplete="new-password" minlength="8" maxlength="128" placeholder="Create strong password" required />
<div class="sfp-pw-guide" style="font-size:12px;line-height:1.8;color:#aebbc9;margin:8px 0 14px">
<div id="sfp-pw-status" aria-live="polite">Use at least 8 characters.</div>
<label style="display:flex;align-items:center;gap:8px;margin-top:8px"><input id="sfp-pw-show" type="checkbox" style="width:auto!important;min-height:0!important;height:auto"> Show passwords</label>
</div>
<label>Confirm password</label><input type="password" name="confirm_password" autocomplete="new-password" minlength="8" maxlength="128" required />
      </div>
      <button type="submit" class="btn">Update password</button>
    </form>
  </div>
<script>(function(){
const p=document.querySelector('[data-sfp-new-password]'), c=document.querySelector('[name="confirm_password"]');
if(!p||!c)return; const f=p.form, e=null, status=document.getElementById('sfp-pw-status');
function update(){const v=p.value,f=v.toLowerCase(),local=e?e.value.split('@')[0].toLowerCase():'';const n=Array.from(v).length;const ok=n>=8&&n<=128&&new Set(f).size>=6&&!['password','qwerty','123456','stockfinder','letmein','admin123','welcome123'].some(x=>f.includes(x))&&!(local.length>=3&&f.includes(local));status.textContent=!v?'Use at least 8 characters.':ok?'✓ Secure password':'Weak password — choose a longer, less predictable password.';status.style.color=!v?'#93a5b1':ok?'#40dc98':'#f38d95';c.setCustomValidity(c.value===v?'':'Passwords do not match.');}
p.addEventListener('input',update);c.addEventListener('input',update);f.addEventListener('submit',update);document.getElementById('sfp-pw-show').addEventListener('change',e=>{p.type=c.type=e.target.checked?'text':'password';});update();})();</script>
</body>
</html>
"""

# Landing page is a separate, editable HTML template; existing auth/payment logic is unchanged.
with open(os.path.join(basedir, 'landing.html'), encoding='utf-8') as landing_file:
    LANDING_PAGE_HTML = landing_file.read()

# Public SEO endpoints; private terminal and API authorization are unchanged.
SEO_HOME = "https://stockfinderpro.in/"
SEO_TITLE = "StockFinderPro | Intraday Stock Screener & Demand Supply Zones"
SEO_DESCRIPTION = "Explore StockFinderPro, an Indian stock market screener for intraday setups, demand and supply zones, momentum stability, VWAP pullbacks, sector heatmaps and open interest analysis."


def seo_landing_template(html):
    # Update only the head of the existing landing template, keeping all body markup.
    def update_head(match):
        head = match.group(1)
        head = re.sub(r'<title\b[^>]*>.*?</title\s*>', '', head, flags=re.I | re.S)
        def strip_managed(tag_match):
            tag = tag_match.group(0)
            attrs = dict((key.lower(), value1 or value2 or value3) for key, value1, value2, value3 in re.findall(r"([\w:-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", tag))
            if tag.lower().startswith('<meta'):
                if attrs.get('name','').lower() in ('description','robots','googlebot','twitter:card','twitter:title','twitter:description') or attrs.get('property','').lower() in ('og:title','og:description','og:url','og:type','og:site_name'):
                    return ''
            elif set(attrs.get('rel','').lower().split()) & {'canonical','icon','apple-touch-icon','apple-touch-icon-precomposed'}:
                return ''
            return tag
        head = re.sub(r'<(?:meta|link)\b[^>]*>', strip_managed, head, flags=re.I)
        # Avoid duplicating existing WebSite JSON-LD (leave other schema intact).
        def strip_website(m):
            try:
                data = json.loads(m.group(1))
                if isinstance(data, dict) and data.get('@type') == 'WebSite':
                    return ''
            except (TypeError, ValueError):
                pass
            return m.group(0)
        head = re.sub(r'<script\b[^>]*type=[\"\']application/ld\+json[\"\'][^>]*>(.*?)</script\s*>', strip_website, head, flags=re.I | re.S)
        schema = json.dumps({'@context':'https://schema.org','@type':'WebSite','name':'StockFinderPro','alternateName':'Stock Finder Pro','url':SEO_HOME}, ensure_ascii=False)
        tags = f"""
<title>{SEO_TITLE.replace('&', '&amp;')}</title>
<meta name="description" content="{SEO_DESCRIPTION}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{SEO_HOME}">
<link rel="icon" type="image/png" sizes="96x96" href="/favicon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="StockFinderPro">
<meta property="og:title" content="{SEO_TITLE.replace('&', '&amp;')}">
<meta property="og:description" content="{SEO_DESCRIPTION}">
<meta property="og:url" content="{SEO_HOME}">
<meta name="twitter:card" content="summary">
<meta name="twitter:title" content="{SEO_TITLE.replace('&', '&amp;')}">
<meta name="twitter:description" content="{SEO_DESCRIPTION}">
<script type="application/ld+json">{schema}</script>
"""
        return '<head>' + head + tags + '</head>'
    return re.sub(r'<head\b[^>]*>(.*?)</head\s*>', update_head, html, count=1, flags=re.I | re.S)


@app.route('/sitemap.xml')
def seo_sitemap():
    from flask import Response
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n  <url><loc>' + SEO_HOME + '</loc></url>\n</urlset>\n'
    return Response(xml, mimetype='application/xml')


@app.route('/robots.txt')
def seo_robots():
    from flask import Response
    rules = ['User-agent: *', 'Allow: /', 'Disallow: /api/', 'Disallow: /admin', 'Disallow: /account', 'Disallow: /settings', 'Disallow: /terminal', 'Disallow: /journal', 'Disallow: /checkout', 'Disallow: /login', 'Disallow: /signup', 'Disallow: /forgot-password', 'Disallow: /verify-otp', 'Disallow: /reset-password', 'Disallow: /logout', 'Sitemap: ' + SEO_HOME + 'sitemap.xml']
    return Response('\n'.join(rules) + '\n', mimetype='text/plain')


@app.route('/favicon.png')
def seo_favicon():
    return send_from_directory(basedir, 'favicon.png', mimetype='image/png')


@app.after_request
def seo_private_noindex(response):
    path = request.path
    if path in ('/login','/signup','/forgot-password','/verify-otp','/reset-password','/logout','/terminal','/journal','/checkout','/account','/settings','/admin') or path.startswith(('/api/','/admin/','/account/','/settings/')):
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    return response


# ================= FLASK ROUTING & AUTHENTICATION =================
@app.route("/landing-hero.png")
def landing_hero_asset():
    return send_from_directory(basedir, "landing-hero.png")

def unified_landing_policies(html):
    # Keep a single canonical policy navigation in the landing footer.
    labels = {'terms': 'Terms &amp; Conditions', 'privacy': 'Privacy Policy', 'refund-policy': 'Refund Policy'}
    links = '<nav class="sfp-policy-links" aria-label="Policies">' + ''.join('<a href="/'+path+'">'+label+'</a>' for path,label in labels.items()) + '</nav>'
    style = '<style>.sfp-policy-links{display:flex;flex-wrap:wrap;justify-content:center;gap:12px 22px;padding:18px 16px;border-top:1px solid #f39c122e;background:#0d121b}.sfp-policy-links a{color:#c4d5da;text-decoration:none;font-weight:600;transition:color .2s,text-shadow .2s}.sfp-policy-links a:hover,.sfp-policy-links a:focus-visible{color:#ffb53f;text-shadow:0 0 14px #f6aa2a55}.sfp-policy-links a:focus-visible{outline:2px solid #ffb53f;outline-offset:4px}</style>'
    # Normalize existing policy anchors (including legacy fragment links) to the shared routes.
    def canonical(m):
        tag=m.group(0)
        label=re.sub(r'<[^>]+>', '', tag).strip().lower().replace('&amp;', '&')
        if label in ('terms', 'terms & conditions', 'terms and conditions', 'terms of service', 'terms of use'): path='terms'
        elif label in ('privacy', 'privacy policy'): path='privacy'
        elif label in ('refund', 'refunds', 'refund policy', 'refund & cancellation policy', 'refund and cancellation policy', 'cancellation & refund policy'): path='refund-policy'
        else: return tag
        return re.sub(r"href\s*=\s*([\"']).*?\1", 'href="/'+path+'"', tag, count=1, flags=re.I)
    html=re.sub(r'<a\b[^>]*>.*?</a\s*>',canonical,html,flags=re.I|re.S)
    # Add links only when the footer does not already contain all three.
    footer=re.search(r'<footer\b[^>]*>.*?</footer\s*>',html,re.I|re.S)
    if not footer or not all(re.search(r'href=[\"\']/'+p+r'[\"\']',footer.group(0)) for p in labels):
        html=re.sub(r'</body\s*>',lambda m: style+links+m.group(0),html,count=1,flags=re.I)
    return html


@app.route("/")
def landing_page():
    user = current_user()
    if user and not active_subscription(user):
        return resume_account(user)
    return render_template_string(unified_landing_policies(seo_landing_template(LANDING_PAGE_HTML)), support_email=os.getenv("SUPPORT_EMAIL", "").strip())

@app.route("/plans")
def plans_page():
    session.pop("selected_plan", None)
    return redirect(url_for("landing_page", _anchor="plans"))

def password_policy_error(password, email, confirm):
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        return "Password must contain 8–128 characters."
    if password != confirm:
        return "Passwords do not match."
    folded = password.casefold()
    local = (email or '').split('@')[0].casefold()
    if (local and len(local) >= 3 and local in folded) or (email and email.casefold() in folded):
        return "Do not include your email or email username in your password."
    if any(word in folded for word in ('password', 'qwerty', '123456', 'stockfinder', 'letmein', 'admin123', 'welcome123')) or len(set(folded)) < 6:
        return "Choose a less predictable password."
    return None


def signup_otp_digest(email, token, otp):
    return hmac.new(app.secret_key.encode() if isinstance(app.secret_key, str) else app.secret_key,
                    ('signup:' + email + ':' + token + ':' + otp).encode(), hashlib.sha256).hexdigest()


def signup_rate_take(key, now, maximum):
    key = hashlib.sha256(key.encode()).hexdigest()
    row = db.session.get(SignupOTPRate, key)
    if not row:
        row = SignupOTPRate(key=key, started_at=now, count=0)
        db.session.add(row)
    if now - row.started_at >= timedelta(hours=1):
        row.started_at, row.count = now, 0
    if row.count >= maximum:
        return False
    row.count += 1
    return True


POLICY_CONTENT = {
    'terms': ('Terms & Conditions', [('Service', 'StockFinderPro provides stock-screening and market-information tools for educational and analytical purposes. It does not provide personalized investment advice or guaranteed returns.'), ('Account security', 'Use accurate registration information, protect your password and do not share OTPs. You are responsible for authorized use of your account.'), ('Subscriptions', 'Review the price, duration and applicable charges before payment. Access is subject to the selected subscription and platform availability. See the Refund Policy for payment disputes.'), ('Market risk', 'Market data may be delayed, incomplete or incorrect. Trading involves risk; independently verify information before making decisions.'), ('Rights and support', 'Nothing in these terms excludes rights that cannot lawfully be excluded. Contact support for account or payment concerns.')]),
    'privacy': ('Privacy Policy', [('Information collected', 'Account registration collects name, email, optional mobile number, password hash and email-verification records. Login, subscription and payment-reference records may also be stored.'), ('Purpose', 'Information is used to verify accounts, provide access, maintain security, administer subscriptions and respond to support requests.'), ('Service providers', 'Email verification and payment processing use external service providers. Payment credentials are handled by the payment provider.'), ('Your choices', 'The mobile number is optional and is not verified by SMS. Contact support to request access, correction or deletion of personal information, subject to applicable retention requirements.')]),
    'refund-policy': ('Refund & Cancellation Policy', [('Request review', 'If you experience duplicate charges, a successful payment without subscription activation, or another payment or service issue, you may request a refund review.'), ('How to request', 'Contact support using your registered email. Include the payment ID, date, amount and reason. Never send your password, OTP or card details.'), ('Review and decision', 'Support will verify the payment and assess the request. Refund eligibility depends on the circumstances and applicable consumer rights. A submitted request is not automatic approval.'), ('Refund processing', 'Approved refunds will be initiated through the original payment provider and returned to the original payment method where supported. Actual credit timing depends on the provider and bank.'), ('Cancellation', 'Contact support for cancellation or renewal concerns. Any applicable refund or remaining access will be confirmed during review.')])
}

@app.route('/terms')
@app.route('/privacy')
@app.route('/refund-policy')
def public_policy():
    title, sections = POLICY_CONTENT[request.path.strip('/')]
    support = os.getenv('SUPPORT_EMAIL','').strip()
    return render_template_string("""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ title }} | StockFinderPro</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;700&display=swap" rel="stylesheet">
  <style>
    :root{
      --bg:#091416;
      --panel:rgba(12,29,34,.94);
      --panel-strong:rgba(16,38,42,.98);
      --text:#ced9e5;
      --muted:#8ca0b4;
      --strong:#f5f9fc;
      --primary:#f3aa2b;
      --accent:#35d7a0;
      --border:rgba(243,170,43,.18);
      --border-soft:rgba(53,215,160,.18);
      --shadow:0 24px 60px rgba(0,0,0,.55);
      --hover:rgba(243,170,43,.08);
    }
    *{box-sizing:border-box}
    body{
      margin:0;
      min-height:100vh;
      font-family:'Plus Jakarta Sans',system-ui,sans-serif;
      color:var(--text);
      background:
        radial-gradient(circle at top right, rgba(243,170,43,.10), transparent 28%),
        radial-gradient(circle at bottom left, rgba(53,215,160,.07), transparent 24%),
        linear-gradient(110deg,#091416 0%,#0c2721 100%);
      position:relative;
      overflow-x:hidden;
    }
    body::before{
      content:"";
      position:fixed;
      inset:0;
      pointer-events:none;
      background-image:
        linear-gradient(to right, rgba(243,170,43,.03) 1px, transparent 1px),
        linear-gradient(to bottom, rgba(243,170,43,.03) 1px, transparent 1px);
      background-size:48px 48px;
      mask-image:linear-gradient(to bottom, rgba(0,0,0,.6), transparent 90%);
    }
    .shell{max-width:1240px;margin:0 auto;padding:28px 24px 60px;position:relative;z-index:1}
    .topbar{
      display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;
      background:var(--panel);border:1px solid var(--border);border-radius:18px;padding:14px 16px;
      backdrop-filter:blur(16px);box-shadow:var(--shadow);margin-bottom:18px;
    }
    .brand{display:flex;align-items:center;gap:10px;color:var(--strong);font-weight:800;letter-spacing:.2px;text-decoration:none}
    .dot{width:10px;height:10px;border-radius:50%;background:var(--accent);box-shadow:0 0 14px var(--accent)}
    .brand .brand-pro{color:var(--primary)}
    nav{display:flex;flex-wrap:wrap;gap:10px}
    .nav-link{
      text-decoration:none;color:var(--muted);font-size:.92rem;font-weight:700;padding:10px 14px;border-radius:12px;
      border:1px solid transparent;transition:all .22s ease;background:transparent;
    }
    .nav-link:hover{color:var(--strong);background:var(--hover);border-color:var(--border);transform:translateY(-1px)}
    .nav-link.active{color:#111820;background:linear-gradient(180deg,#ffc45c 0%, #f6aa2a 100%);box-shadow:0 10px 24px rgba(246,170,42,.25)}
    .hero{
      background:linear-gradient(180deg,rgba(16,36,41,.96),rgba(9,23,27,.96));
      border:1px solid var(--border);border-radius:24px;padding:28px 24px;box-shadow:var(--shadow);backdrop-filter:blur(18px);
      margin-bottom:18px;overflow:hidden;position:relative;
    }
    .hero::after{content:"";position:absolute;inset:auto -80px -80px auto;width:220px;height:220px;border-radius:50%;background:radial-gradient(circle, rgba(243,170,43,.14), transparent 68%);pointer-events:none}
    .eyebrow{display:inline-flex;align-items:center;gap:8px;padding:8px 12px;border-radius:999px;background:rgba(53,215,160,.08);border:1px solid var(--border-soft);color:var(--accent);font-size:.78rem;font-weight:800;text-transform:uppercase;letter-spacing:.6px}
    h1{margin:16px 0 10px;color:var(--strong);font-size:clamp(2rem,4vw,2.8rem);line-height:1.1}
    .sub{margin:0;color:var(--muted);font-size:1rem;max-width:720px}
    .meta{margin-top:14px;display:flex;flex-wrap:wrap;gap:10px;color:var(--muted);font-size:.86rem}
    .meta-chip{display:inline-flex;align-items:center;gap:8px;padding:8px 12px;border-radius:999px;background:rgba(255,255,255,.03);border:1px solid rgba(255,255,255,.07)}
    .content{display:grid;gap:14px}
    .card{
      background:var(--panel);border:1px solid rgba(255,255,255,.06);border-radius:18px;padding:20px 18px;
      box-shadow:var(--shadow);backdrop-filter:blur(16px);transition:transform .22s ease,border-color .22s ease,box-shadow .22s ease,background .22s ease;
    }
    .card:hover{transform:translateY(-3px);border-color:var(--border);box-shadow:0 28px 60px rgba(0,0,0,.62),0 0 0 1px rgba(243,170,43,.06) inset;background:var(--panel-strong)}
    .card h2{margin:0 0 10px;color:var(--strong);font-size:1.08rem}
    .card p{margin:0;color:var(--text);line-height:1.82}
    .support{
      margin-top:6px;background:linear-gradient(180deg,rgba(53,215,160,.07),rgba(53,215,160,.03));border:1px solid var(--border-soft)
    }
    .support a{display:inline-flex;align-items:center;gap:10px;text-decoration:none;color:var(--accent);font-weight:800;padding:12px 14px;border-radius:12px;background:rgba(0,0,0,.18);border:1px solid rgba(53,215,160,.14);transition:all .22s ease}
    .support a:hover{transform:translateY(-1px);background:rgba(53,215,160,.09);box-shadow:0 12px 26px rgba(53,215,160,.14)}
    .footer-note{margin-top:16px;text-align:center;color:var(--muted);font-size:.84rem}
    @media (max-width:640px){
      .shell{padding:16px 12px 34px}
      .topbar,.hero,.card{border-radius:16px}
      .hero{padding:22px 18px}
      nav{width:100%}
      .nav-link{flex:1;text-align:center;padding:10px 12px;font-size:.85rem}
      h1{font-size:1.8rem}
      .card{padding:16px}
    }
    :focus-visible{outline:2px solid #ffc45c;outline-offset:3px}
    @media(prefers-reduced-motion:reduce){*{transition:none!important;transform:none!important}}
  </style>
</head>
<body>
  <div class="shell">
    <div class="topbar">
      <a class="brand" href="/"><span>stockfinder<span class="brand-pro">pro</span></span></a>
      <nav>
        <a class="nav-link" href="/">Home</a>
        <a class="nav-link" href="/signup">Create account</a>
        <a class="nav-link {{ 'active' if request.path == '/terms' else '' }}" href="/terms">Terms &amp; Conditions</a>
        <a class="nav-link {{ 'active' if request.path == '/privacy' else '' }}" href="/privacy">Privacy Policy</a>
        <a class="nav-link {{ 'active' if request.path == '/refund-policy' else '' }}" href="/refund-policy">Refund Policy</a>
      </nav>
    </div>

    <section class="hero">
      
      <h1>{{ title }}</h1>
      
      <div class="meta">
        
        <span class="meta-chip">Version 2026-12-06-v1</span>
        
      </div>
    </section>

    <section class="content">
      {% for heading, body in sections %}
      <article class="card">
        <h2>{{ heading }}</h2>
        <p>{{ body }}</p>
      </article>
      {% endfor %}

      <article class="card support">
        <h2>Contact support</h2>
        {% if support %}
          <p style="margin-bottom:14px">For account, payment or policy-related concerns, contact support using your registered email address.</p>
          <a href="mailto:{{ support }}?subject=StockFinderPro%20Support%20Request">{{ support }}</a>
        {% else %}
          <p>stockfinderpro2026@gmail.com</p>
        {% endif %}
      </article>
    </section>
  </div>
</body>
</html>
""", title=title, sections=sections, support=support)

@app.route("/signup", methods=["GET", "POST"])
def signup():
    user = current_user()
    if user: return resume_account(user)
    chosen_plan = request.values.get('plan', '')
    if chosen_plan not in PLAN_DETAILS: chosen_plan = ''
    if chosen_plan: session['selected_plan'] = chosen_plan
    else: session.pop('selected_plan', None)
    if 'signup_csrf' not in session: session['signup_csrf'] = secrets.token_urlsafe(32)
    def page(error=None, email='', stage=False, status=200):
        return render_template_string(SIGNUP_PAGE_HTML, error=error, plan=chosen_plan,
                                      email=email, otp_stage=stage, csrf=session['signup_csrf'],
                                      full_name=request.form.get('full_name','')[:100], mobile=request.form.get('mobile','')[:16]), status
    if request.method == 'GET':
        return page()
    if not hmac.compare_digest(session['signup_csrf'], request.form.get('csrf','')):
        return page('Session expired. Please try again.', status=400)
    email = request.form.get('email','').strip().lower()
    if len(email)>120 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        return page('Enter a valid email address.', status=400)
    if not email_allowed(email): return page(PRIVATE_MESSAGE, status=403)
    if User.query.filter_by(email=email).first():
        return redirect(url_for('login_page', email=email, resume='1', plan=chosen_plan), code=303)
    now = datetime.utcnow()
    token = session.get('signup_browser')
    row = db.session.get(SignupEmailOTP, email)
    PendingSignup.query.filter(PendingSignup.accepted_at < now-timedelta(hours=24)).delete(synchronize_session=False)
    db.session.commit()
    pending = db.session.get(PendingSignup, email)
    bound = bool(row and pending and token and row.browser_token == token and pending.browser_token == token)
    action = request.form.get('action')
    if action == 'send_otp':
        resending = bound and not request.form.get('password')
        if resending:
            full_name, mobile, chosen_plan = pending.full_name, pending.mobile, pending.plan
            password_hash, accepted_at = pending.password_hash, pending.accepted_at
        else:
            full_name = ' '.join(request.form.get('full_name','').split())
            mobile = re.sub(r'[ ()-]', '', request.form.get('mobile',''))
            if mobile and re.fullmatch(r'[6-9][0-9]{9}',mobile): mobile = '+91'+mobile
            if not 2 <= len(full_name) <= 100 or any(ord(c)<32 for c in full_name):
                return page('Enter a valid full name.', email, False, 400)
            if mobile and not re.fullmatch(r'\+91[6-9][0-9]{9}',mobile):
                return page('Enter a valid Indian mobile number or leave it blank.', email, False, 400)
            if request.form.get('accept_terms') != 'yes':
                return page('Please accept the terms, privacy and refund policies.', email, False, 400)
            password = request.form.get('password','')
            policy_error = password_policy_error(password, email, request.form.get('confirm_password',''))
            if policy_error: return page(policy_error, email, False, 400)
            password_hash = None
            accepted_at = now
        if row and now - row.sent_at < timedelta(seconds=60):
            return page('Please wait 60 seconds before requesting another code.', email, resending, 429)
        if not signup_rate_take('email:'+email, now, 5) or not signup_rate_take('ip:'+(client_ip() or 'unknown'), now, 20):
            db.session.rollback()
            return page('Too many requests. Please try again later.', email, resending, 429)
        if password_hash is None:
            password_hash = generate_password_hash(password, method='pbkdf2:sha256')
        token = secrets.token_hex(32)
        session['signup_browser'] = token
        otp = str(secrets.randbelow(900000)+100000)
        if not row:
            row = SignupEmailOTP(email=email)
            db.session.add(row)
        row.digest = signup_otp_digest(email, token, otp)
        row.browser_token, row.expires_at, row.sent_at, row.attempts = token, now+timedelta(minutes=5), now, 0
        db.session.merge(PendingSignup(email=email, browser_token=token, password_hash=password_hash,
                         full_name=full_name, mobile=mobile, plan=chosen_plan, accepted_at=accepted_at))
        try: db.session.commit()
        except Exception:
            db.session.rollback()
            return page('Unable to start verification. Try again.', email, False, 503)
        if not send_otp_email(email, otp, purpose='signup'):
            row.expires_at = now
            db.session.commit()
            return page('Unable to send OTP. Please try again later.', email, True, 503)
        return page(None, email, True)
    if action != 'verify' or not bound:
        return page('Request an email OTP first.', email, False, 400)
    if row.expires_at <= now or row.attempts >= 5:
        return page('OTP expired or attempt limit reached. Request a new OTP.', email, True, 400)
    full_name, mobile, chosen_plan = pending.full_name, pending.mobile, pending.plan
    password_hash, accepted_at = pending.password_hash, pending.accepted_at
    otp = request.form.get('otp','').strip()
    if not re.fullmatch(r'[0-9]{6}',otp) or not hmac.compare_digest(row.digest, signup_otp_digest(email,token,otp)):
        row.attempts += 1
        db.session.commit()
        return page('Incorrect OTP. Request a new code after 5 incorrect attempts.', email, True, 400)
    try:
        # Consume the exact challenge atomically with account creation.
        consumed = SignupEmailOTP.query.filter_by(email=email, digest=row.digest, browser_token=token).filter(SignupEmailOTP.attempts<5, SignupEmailOTP.expires_at>now).delete(synchronize_session=False)
        if consumed != 1:
            db.session.rollback()
            return page('OTP already used. Request a new code.', email, True, 400)
        new_user = User(email=email, password=password_hash, watchlist='')
        db.session.delete(pending)
        db.session.add(new_user)
        db.session.flush()
        db.session.add(SignupProfile(user_id=new_user.id, full_name=full_name, mobile=mobile, terms_version='2026-12-06-v1', accepted_at=accepted_at))
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception('Signup database error')
        return page('Unable to create account. Please try again.', email, True, 503)

    establish_device_login(new_user)
    return resume_account(new_user, chosen_plan)

@app.route("/login", methods=["GET", "POST"])
def login_page():
    user = current_user()
    if user: return resume_account(user, request.args.get("plan"))
    if request.method == "GET":
        plan = request.args.get("plan", "")
        if plan in PLAN_DETAILS:
            session["selected_plan"] = plan
        else:
            session.pop("selected_plan", None)
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password")
        
        print(f"🔐 Login Attempt - Email: {email}") # డిబగ్ లాగ్
        
        if not email or not password:
            return render_template_string(LOGIN_PAGE_HTML, error="Email and password are required!")
            
        user = User.query.filter_by(email=email).first()
        if user:
            password_match = check_password_hash(user.password, password)
            print(f"🔍 User found in DB. Password Match: {password_match}")
            if password_match:
                chosen_plan = session.get('selected_plan')
                establish_device_login(user)
                return resume_account(user, chosen_plan)
            
        if not user and access_setting("payments") and not session.get("selected_plan"):
            return redirect(url_for("plans_page"))
        return render_template_string(LOGIN_PAGE_HTML, error="Invalid email or password!")
    return render_template_string(LOGIN_PAGE_HTML, resume=request.args.get("resume")=="1", email=request.args.get("email", ""))

@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email).first()
        
        if user:
            otp = str(secrets.randbelow(900000) + 100000)
            user.reset_otp = otp
            user.otp_expiry = datetime.utcnow() + timedelta(minutes=10)
            db.session.commit()
            
            session.pop('otp_verified', None)
            session.pop('reset_email', None)
            email_sent = send_otp_email(email, otp)
            if not email_sent:
                user.reset_otp = None
                user.otp_expiry = None
                db.session.commit()
                return render_template_string(FORGOT_PASSWORD_HTML, error="Unable to send OTP. Please try again later or contact support.")
            
            session['reset_email'] = email
            return redirect(url_for('verify_otp'))
        else:
            return render_template_string(FORGOT_PASSWORD_HTML, error="Email address not found!")
            
    return render_template_string(FORGOT_PASSWORD_HTML)

@app.route("/verify-otp", methods=["GET", "POST"])
def verify_otp():
    if 'reset_email' not in session:
        return redirect(url_for('forgot_password'))
        
    if request.method == "POST":
        entered_otp = request.form.get("otp", "").strip()
        email = session['reset_email']
        user = User.query.filter_by(email=email).first()
        
        expiry = user.otp_expiry if user else None
        if expiry and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
            
        if user and user.reset_otp and hmac.compare_digest(user.reset_otp, entered_otp) and expiry and expiry > datetime.now(timezone.utc):
            user.reset_otp = None
            user.otp_expiry = None
            db.session.commit()
            session['otp_verified'] = True
            return redirect(url_for('reset_password'))
        else:
            return render_template_string(VERIFY_OTP_HTML, error="Invalid or expired OTP code.")
            
    return render_template_string(VERIFY_OTP_HTML)

@app.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    if not session.get('otp_verified') or 'reset_email' not in session:
        return redirect(url_for('forgot_password'))
        
    if request.method == "POST":
        new_password = request.form.get("password", "")
        email = session['reset_email']
        policy_error = password_policy_error(new_password, email, request.form.get("confirm_password", ""))
        if policy_error:
            return render_template_string(RESET_PASSWORD_HTML, error=policy_error), 400
        user = User.query.filter_by(email=email).first()
        
        if user:
            user.password = generate_password_hash(new_password, method='pbkdf2:sha256')
            user.reset_otp = None
            user.otp_expiry = None
            db.session.commit()
            
            session.pop('reset_email', None)
            session.pop('otp_verified', None)
            return redirect(url_for('login_page'))
            
    return render_template_string(RESET_PASSWORD_HTML)

# Account & Settings pages use existing User, Subscription and Payment tables.
ACCOUNT_CSS = '<style>\n:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 80% 0,#173b32,#081018 48%);color:#edf5fa;font:14px \'Plus Jakarta Sans\',Arial,sans-serif}a{color:inherit;text-decoration:none}.wrap{max-width:1080px;margin:auto;padding:25px 20px 70px}.top{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:34px}.logo{font-weight:800;font-size:20px}.logo b{color:#32d596}.links{display:flex;gap:14px;align-items:center;flex-wrap:wrap}.links a{color:#bbcad3}.links a:hover{color:#ffb342}h1{font-size:34px;margin:0 0 8px}h2{font-size:18px;margin:0 0 18px}p{color:#a9bac6;line-height:1.7}.muted{color:#a9bac6}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin:22px 0}.card{background:#10212b;border:1px solid #2c4652;border-radius:16px;padding:23px;margin-bottom:16px}.label{color:#9db0bc;font-size:12px}.value{font-size:25px;font-weight:800;margin:10px 0}.tag{display:inline-block;padding:6px 10px;border-radius:20px;background:#174438;color:#53e0aa;font-weight:700;font-size:12px}.tag.off{background:#493025;color:#ffc18e}.btn{display:inline-block;background:#f6aa2a;color:#111b21;border:0;border-radius:9px;padding:12px 17px;font-weight:800;cursor:pointer}.btn.secondary{background:#1a323f;color:#eaf2f5;border:1px solid #41606d}.actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:18px}table{width:100%;border-collapse:collapse;text-align:left}td,th{padding:13px 8px;border-bottom:1px solid #2c4652}th{color:#9db0bc;font-size:12px}.table-wrap{overflow-x:auto}input{display:block;width:100%;padding:12px;background:#0b1820;color:white;border:1px solid #42606e;border-radius:9px;margin:7px 0 17px;max-width:450px}.msg{padding:13px;border-radius:9px;background:#153b30;color:#83f1c3;margin:15px 0}.msg.err{background:#46252b;color:#ffb3bd}.plan-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.plan{background:#0c1921;border:1px solid #2c4652;border-radius:12px;padding:16px}.plan strong{display:block;margin-bottom:9px}.plan .price{font-size:22px;font-weight:800;color:#ffbf60}.plan .btn{margin-top:12px;font-size:12px;text-align:center;width:100%}@media(max-width:760px){.grid{grid-template-columns:1fr}.plan-grid{grid-template-columns:repeat(2,1fr)}h1{font-size:28px}}@media(max-width:430px){.plan-grid{grid-template-columns:1fr}}</style><link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600;700&display=swap" rel="stylesheet"><style>\n:root{--bg:#080d16;--panel:#101a29;--sidebar-bg:#0a101b;--border:rgba(232,183,91,.16);--primary:#f6aa2a;--text:#c3d0d8;--muted:#93a5b1;--strong-text:#eef4f7;--input-bg:#0b1420;--th-bg:#172235;--hover-bg:rgba(232,183,91,.055);color-scheme:dark}\n:root[data-theme=light]{--bg:#f4f7fb;--panel:#fff;--sidebar-bg:#fff;--border:#dbe3ec;--primary:#92590b;--text:#374151;--muted:#64748b;--strong-text:#142235;--input-bg:#fff;--th-bg:#edf2f7;--hover-bg:#f1f5f9;color-scheme:light}\n:root[data-theme=ocean]{--bg:#071c2b;--panel:#0c2b41;--sidebar-bg:#071b2b;--border:#245571;--primary:#40caff;--text:#b5d5e8;--muted:#a2bfd1;--strong-text:#effaff;--input-bg:#0a2a43;--th-bg:#0c2c45;--hover-bg:#123c5b}\n:root[data-theme=amoled]{--bg:#000;--panel:#080808;--sidebar-bg:#000;--border:#2d2d2d;--primary:#ffb342;--text:#c4c4c4;--muted:#a5a5a5;--strong-text:#f5f5f5;--input-bg:#0b0b0b;--th-bg:#080808;--hover-bg:#171717}\nbody{background:radial-gradient(ellipse 70% 45% at 80% -10%,rgba(181,121,31,.105),transparent),var(--bg)!important;color:var(--text);font:14px \'Plus Jakarta Sans\',sans-serif;min-height:100vh}body:before{content:\'\';position:fixed;inset:0;pointer-events:none;background-image:linear-gradient(to right,var(--border) 1px,transparent 1px),linear-gradient(to bottom,var(--border) 1px,transparent 1px);background-size:48px 48px;opacity:.12;z-index:-1}html[data-theme] body{background:var(--bg)!important}h1,h2,h3,.value,.logo{color:var(--strong-text)}p,.muted,.label,.admin-side small{color:var(--muted)}a{color:var(--primary)}.admin-side{background:var(--sidebar-bg);border-color:var(--border)}.admin-side nav a{color:var(--muted);font-weight:600;min-height:43px;transition:all .2s}.admin-side nav a:hover,.admin-side nav a.active{background:var(--hover-bg);color:var(--primary);border-color:var(--primary);box-shadow:inset 3px 0 var(--primary)}.admin-side nav a:hover{transform:translateX(3px)}.card,section,.plan{background:var(--panel);border:1px solid var(--border);border-radius:13px;box-shadow:none;color:var(--text)}.card:hover,.plan:hover{border-color:var(--primary)}.grid .card{position:relative;overflow:hidden}.grid .card:before{content:\'\';position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--primary);opacity:.55}.label,th{font-size:11px;text-transform:uppercase;color:var(--muted)}th{background:var(--th-bg)}td,th{border-color:var(--border);font-family:\'JetBrains Mono\',monospace}tr:hover td{background:var(--hover-bg)}input,select,textarea{background:var(--input-bg);color:var(--strong-text);border:1px solid var(--border);border-radius:8px;padding:10px;font:inherit}input:focus,select:focus{outline:1px solid var(--primary)}.btn,button{background:var(--primary);color:var(--bg);border:1px solid var(--primary);font-family:inherit}.btn.secondary{background:var(--input-bg);color:var(--primary);border-color:var(--border)}.links a,.plan strong{color:var(--strong-text)}.plan .price,.logo b{color:var(--primary)}.logo{font:850 19px Inter,\'Segoe UI\',Arial,sans-serif;text-shadow:none;letter-spacing:-.7px}.logo em{color:var(--primary);font-style:normal}.logo .mark{color:var(--primary);margin-right:6px;font-size:23px}.logo .sub{display:block;font-size:8px;letter-spacing:.8px;color:var(--muted);margin-top:5px}.account-layout aside a[aria-current=page]{background:var(--hover-bg)!important;color:var(--primary);box-shadow:inset 3px 0 var(--primary)}.theme-choice{border-color:var(--border)!important}.theme-choice[aria-pressed=true]{outline-color:var(--primary)!important}body:has(.admin-side) .grid{grid-template-columns:repeat(5,minmax(0,1fr))}body:has(.admin-side) .top,body:has(.admin-side) .actions{display:none}body:has(.admin-side) .wrap{padding:20px clamp(14px,2.2vw,34px) 36px} @media(max-width:1200px){body:has(.admin-side) .grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:700px){.account-layout{grid-template-columns:1fr!important}.wrap{padding:14px!important}}@media(prefers-reduced-motion:reduce){*{transition:none!important}}\n</style><script>(function(){try{const t=localStorage.getItem(\'theme\');if([\'light\',\'ocean\',\'amoled\'].includes(t))document.documentElement.setAttribute(\'data-theme\',t);else document.documentElement.removeAttribute(\'data-theme\')}catch(e){}})();</script>'

ACCOUNT_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>My Account | StockFinder Pro</title>{{ css|safe }}</head><body><main class="wrap"><header class="top"><a class="logo" href="/terminal"><span class="mark">⌕</span>stockfinder<em>pro</em><span class="sub">TRADING SCREENER &amp; ZONE ANALYSIS</span></a><nav class="links"><a href="/terminal">Screener</a><a href="/account">My Account</a><a href="/settings">Settings</a><a href="/logout">Logout</a></nav></header><h1>My Account</h1><p>Manage your StockFinder Pro membership, billing history and account access.</p><div class="grid"><section class="card"><div class="label">Membership status</div><div class="value">{{ 'Active' if is_active else 'Expired / Inactive' }}</div><span class="tag {{ '' if is_active else 'off' }}">{{ 'Access enabled' if is_active else 'Renew to access screener' }}</span></section><section class="card"><div class="label">Current plan</div><div class="value">{{ plan_name }}</div><div class="muted">{{ plan_price }}</div></section><section class="card"><div class="label">Time remaining</div><div class="value">{{ days_left }} days</div><div class="muted">Expires: {{ expiry }}</div></section></div><section class="card"><h2>Profile & Membership</h2><div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(210px,1fr))">{% for label,href,subtitle in navigation %}<a class="plan" href="{{ href }}" style="display:block"><strong>{{ label }} →</strong><span class="muted">{{ subtitle }}</span></a>{% endfor %}</div></section><section class="card"><h2>Account details</h2><p><b>Registered email:</b> {{ email }}</p><p><b>Member since:</b> {{ joined }}</p><div class="actions"><a class="btn secondary" href="/settings">Account Settings</a><a class="btn secondary" href="/terminal">Open Screener</a></div></section><section class="card"><h2>Subscription plans</h2><p>Renew or extend your membership. A verified payment extends the current expiry date when your plan is still active.</p><div class="plan-grid">{% for key, item in plans.items() %}<div class="plan"><strong>{{ item.name }}</strong><div class="price">₹{{ item.price }}</div><div class="muted">{{ item.duration }}</div><a class="btn" href="/checkout?plan={{ key }}&renew=1">{{ 'Extend plan' if is_active else 'Choose plan' }}</a></div>{% endfor %}</div></section><section class="card"><h2>Payment history</h2><div class="table-wrap"><table><thead><tr><th>Date</th><th>Plan</th><th>Amount</th><th>Status</th><th>Payment ID</th></tr></thead><tbody>{% for p in payments %}<tr><td>{{ p.created_at.strftime('%d %b %Y') if p.created_at else '—' }}</td><td>{{ p.plan|title }}</td><td>₹{{ '%.2f'|format(p.amount_paise/100) }}</td><td>{{ p.status|title }}</td><td>{{ p.payment_id or '—' }}</td></tr>{% else %}<tr><td colspan="5">No payment records yet.</td></tr>{% endfor %}</tbody></table></div></section><p>Need help? {% if support_email %}<a href="mailto:{{ support_email }}">{{ support_email }}</a>{% else %}Contact platform support.{% endif %} Never share your password or OTP.</p></main></body></html>"""

SETTINGS_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Settings | StockFinder Pro</title>{{ css|safe }}</head><body><main class="wrap"><header class="top"><a class="logo" href="/terminal"><span class="mark">⌕</span>stockfinder<em>pro</em><span class="sub">TRADING SCREENER &amp; ZONE ANALYSIS</span></a><nav class="links"><a href="/terminal">Screener</a><a href="/account">My Account</a><a href="/settings">Settings</a><a href="/logout">Logout</a></nav></header><h1>Account Settings</h1><p>Update your password and review account preferences.</p>{% if message %}<div class="msg {{ 'err' if error else '' }}">{{ message }}</div>{% endif %}<section class="card"><h2>Settings Options</h2><div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(210px,1fr))">{% for label,href,subtitle in navigation %}<a class="plan" href="{{ href }}" style="display:block"><strong>{{ label }} →</strong><span class="muted">{{ subtitle }}</span></a>{% endfor %}</div></section><section class="card"><h2>Security · Change password</h2><form method="post" action="/settings"><input type="hidden" name="csrf_token" value="{{ csrf_token }}"><label>Current password<input type="password" name="current_password" autocomplete="current-password" required></label><label>New password<input type="password" name="new_password" data-sfp-new-password autocomplete="new-password" minlength="8" maxlength="128" required></label><div class="sfp-pw-guide" style="font-size:12px;line-height:1.8;color:#aebbc9;margin:8px 0 14px">
<div id="sfp-pw-status" aria-live="polite">Use at least 8 characters.</div>
<label style="display:flex;align-items:center;gap:8px;margin-top:8px"><input id="sfp-pw-show" type="checkbox" style="width:auto!important;min-height:0!important;height:auto"> Show passwords</label>
</div><label>Confirm new password<input type="password" name="confirm_password" autocomplete="new-password" minlength="8" maxlength="128" required></label><button class="btn" type="submit">Update Password</button></form></section></main><script>(function(){
const p=document.querySelector('[data-sfp-new-password]'), c=document.querySelector('[name="confirm_password"]');
if(!p||!c)return; const f=p.form, e=null, status=document.getElementById('sfp-pw-status');
function update(){const v=p.value,f=v.toLowerCase(),local=e?e.value.split('@')[0].toLowerCase():'';const n=Array.from(v).length;const ok=n>=8&&n<=128&&new Set(f).size>=6&&!['password','qwerty','123456','stockfinder','letmein','admin123','welcome123'].some(x=>f.includes(x))&&!(local.length>=3&&f.includes(local));status.textContent=!v?'Use at least 8 characters.':ok?'✓ Secure password':'Weak password — choose a longer, less predictable password.';status.style.color=!v?'#93a5b1':ok?'#40dc98':'#f38d95';c.setCustomValidity(c.value===v?'':'Passwords do not match.');}
p.addEventListener('input',update);c.addEventListener('input',update);f.addEventListener('submit',update);document.getElementById('sfp-pw-show').addEventListener('change',e=>{p.type=c.type=e.target.checked?'text':'password';});update();})();</script></body></html>"""

# All account navigation is server-side and restricted to the authenticated user.
PROFILE_NAV = [
    ('My Profile','/account/profile','Registered email and account details'),
    ('My Subscription','/account/subscription','Plan and expiry'),
    ('Billing History','/account/billing','Payment records'),
]
SETTINGS_NAV = [
    ('Appearance','/settings/appearance','Dark, Light, Ocean and AMOLED'),
    ('Screener Settings','/settings/screener','Default filters and timeframe'),
    ('Security','/settings/security','Change your password'),
    ('Notifications','/settings/notifications','Reminder preferences'),
]
ACCOUNT_NAV = PROFILE_NAV + SETTINGS_NAV
ACCOUNT_DETAIL_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{{ title }} | StockFinder Pro</title>{{ css|safe }}</head><body><main class="wrap"><header class="top"><a class="logo" href="/terminal"><span class="mark">⌕</span>stockfinder<em>pro</em><span class="sub">TRADING SCREENER &amp; ZONE ANALYSIS</span></a><nav class="links"><a href="/terminal">Screener</a><a href="/account">Account</a><a href="/settings">Settings</a><a href="/logout">Logout</a></nav></header><h1>{{ title }}</h1><p>{{ description }}</p><div style="display:grid;grid-template-columns:minmax(190px,240px) minmax(0,1fr);gap:20px;align-items:start" class="account-layout"><aside class="card" style="padding:12px">{% for label,href,subtitle in navigation %}<a href="{{ href }}" {% if href==current_path %}aria-current="page"{% endif %} style="display:block;padding:13px;border-radius:9px;margin-bottom:4px;background:transparent"><b>{{ label }}</b><div class="muted" style="font-size:11px;margin-top:4px">{{ subtitle }}</div></a>{% endfor %}</aside><section class="card" style="min-width:0">{% if message %}<div class="msg {{ 'err' if error else '' }}">{{ message }}</div>{% endif %}{{ content|safe }}</section></div><p class="muted">Your account data is private. Never share your password or OTP.</p></main><style>@media(max-width:700px){.account-layout{grid-template-columns:1fr!important}}</style></body></html>"""

def _detail_page(title, description, content, **kwargs):
    return render_template_string(ACCOUNT_DETAIL_HTML, title=title, description=description,
        css=ACCOUNT_CSS, navigation=(SETTINGS_NAV if request.path.startswith("/settings") else PROFILE_NAV), current_path=request.path,
        content=render_template_string(content, **kwargs), message=kwargs.get('message',''),
        error=kwargs.get('error',False))

@app.route('/account/profile')
def profile_details():
    user = current_user()
    if not user: return redirect(url_for('login_page'))
    sub = Subscription.query.filter_by(user_id=user.id).first()
    return _detail_page('My Profile','Your registered StockFinder Pro account.',
        '<h2>Profile details</h2><p><b>Registered email:</b> {{ email }}</p><p><b>Member since:</b> {{ joined }}</p><p><b>Account ID:</b> {{ account_id }}</p><p><b>Subscription:</b> {{ plan }}</p>',
        email=user.email, joined=user.created_at.strftime('%d %b %Y') if user.created_at else '—',
        account_id=user.id, plan=sub.plan.title() if sub else 'Not subscribed')

@app.route('/account/subscription')
def subscription_details():
    user = current_user()
    if not user: return redirect(url_for('login_page'))
    sub = Subscription.query.filter_by(user_id=user.id).first()
    now = datetime.utcnow()
    days = max(0,__import__('math').ceil((sub.expires_at-now).total_seconds()/86400)) if sub else 0
    return _detail_page('My Subscription','Plan validity and renewal options.',
        '<h2>Membership</h2><p><b>Email:</b> {{ email }}</p>{% if status == \'Expired\' %}<p role="alert" style="color:#f59e0b">Your subscription has expired. Please renew your plan to reopen the screener.</p>{% elif status == \'Not subscribed\' %}<p>Choose a subscription to access the screener.</p>{% endif %}<div class="membership-grid"><div><small>Current plan</small><b>{{ plan }}</b></div><div><small>Status</small><b>{{ status }}</b></div><div><small>Days remaining</small><b>{{ days }}</b></div><div><small>Expiry (IST)</small><b>{{ expiry }}</b></div></div><h2>{{ "Choose your plan" if status == "Not subscribed" else "Renew or extend" }}</h2><div class="plan-grid">{% for key,plan in plans.items() %}<div class="plan"><strong>{{ "Half-Yearly" if key == "halfyearly" else key|title }}</strong><div class="price">₹{{ plan }}</div><p>{{ {"monthly":"1 month","quarterly":"3 months","halfyearly":"6 months","yearly":"12 months"}[key] }} access</p><a class="btn" href="/checkout?plan={{ key }}&renew=1">Choose plan</a></div>{% endfor %}</div>',
        email=user.email, plan=sub.plan.title() if sub else 'None', status=('Active' if sub.expires_at>now else 'Expired') if sub else 'Not subscribed',
        days=days, expiry=sub.expires_at.replace(tzinfo=timezone.utc).astimezone(pytz.timezone('Asia/Kolkata')).strftime('%d %b %Y %H:%M') if sub else '—',
        plans={'monthly':'999','quarterly':'1,499','halfyearly':'2,999','yearly':'4,999'})

@app.route('/account/billing')
def billing_details():
    user = current_user()
    if not user: return redirect(url_for('login_page'))
    payments = Payment.query.filter_by(user_id=user.id).order_by(Payment.created_at.desc()).limit(100).all()
    return _detail_page('Billing History','Your recorded payment attempts and transactions.',
        '<div class="table-wrap"><table><thead><tr><th>Date (UTC)</th><th>Plan</th><th>Amount</th><th>Status</th><th>Payment ID</th></tr></thead><tbody>{% for p in payments %}<tr><td>{{ p.created_at.strftime("%d %b %Y") if p.created_at else "—" }}</td><td>{{ p.plan|title }}</td><td>₹{{ "%.2f"|format(p.amount_paise/100) }}</td><td>{{ p.status|title }}</td><td>{{ p.payment_id or "—" }}</td></tr>{% else %}<tr><td colspan="5">No transactions recorded yet.</td></tr>{% endfor %}</tbody></table></div><p>Invoices are not available in this version. Contact support with your payment ID for billing assistance.</p>',payments=payments)


@app.route('/settings/appearance')
def appearance_settings():
    if 'user' not in session:
        return redirect(url_for('login_page'))
    return _detail_page('Appearance', 'Choose the StockFinder Pro terminal theme.',
        '''<h2>Terminal theme</h2><p>Select a theme. It applies immediately to account and administrator pages and is saved for this browser.</p>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px">
        <button type="button" class="theme-choice" data-value="dark" style="background:#101b23;color:#fff">🌙 Dark</button>
        <button type="button" class="theme-choice" data-value="light" style="background:#f4f7fb;color:#152537">☀️ Light</button>
        <button type="button" class="theme-choice" data-value="ocean" style="background:#0c2b41;color:#40caff">🌊 Ocean Blue</button>
        <button type="button" class="theme-choice" data-value="amoled" style="background:#000;color:#fff">◼ AMOLED</button></div>
        <p id="theme-current" class="muted" aria-live="polite"></p><a class="btn" href="/terminal">Return to terminal</a>
        <style>.theme-choice{padding:22px 12px;border-radius:12px;border:2px solid #526879;cursor:pointer;font-size:16px}.theme-choice[aria-pressed="true"]{outline:3px solid #f6aa2a;outline-offset:2px}</style>
        <script>(function(){const buttons=document.querySelectorAll('.theme-choice');const current=document.getElementById('theme-current');function render(){let t=localStorage.getItem('theme')||'dark';buttons.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.value===t)));current.textContent='Selected theme: '+t;}buttons.forEach(b=>b.addEventListener('click',()=>{localStorage.setItem('theme',b.dataset.value);if(b.dataset.value==='dark')document.documentElement.removeAttribute('data-theme');else document.documentElement.setAttribute('data-theme',b.dataset.value);render();}));render();})();</script>''')

@app.route('/settings/screener', methods=['GET','POST'])
def screener_preferences():
    user=current_user()
    if not user: return redirect(url_for('login_page'))
    pref=db.session.get(UserPreference,user.id)
    if pref is None:
        pref=UserPreference(user_id=user.id)
        db.session.add(pref)
        db.session.commit()
    if 'settings_csrf' not in session: session['settings_csrf']=secrets.token_urlsafe(32)
    message,error='',False
    if request.method=='POST':
        if not secrets.compare_digest(request.form.get('csrf_token',''),session['settings_csrf']):
            message,error='Invalid session token. Reload and retry.',True
        elif request.form.get('universe') not in ('FO','NIFTY500') or request.form.get('timeframe') not in ('day','week','month','quarter','halfyear') or request.form.get('zone_filter') not in ('all','fresh','tested'):
            message,error='Invalid preference selection.',True
        else:
            pref.universe=request.form['universe'];pref.timeframe=request.form['timeframe'];pref.zone_filter=request.form['zone_filter']
            db.session.commit();message='Screener preferences saved.'
    return _detail_page('Screener Settings','Set your preferred screener defaults.',
        '<form method="post"><input type="hidden" name="csrf_token" value="{{ csrf }}"><label>Stock universe<select name="universe"><option value="FO" {{ "selected" if pref.universe=="FO" else "" }}>F&O</option><option value="NIFTY500" {{ "selected" if pref.universe=="NIFTY500" else "" }}>NIFTY 500</option></select></label><label>Default timeframe<select name="timeframe">{% for tf in ["day","week","month","quarter","halfyear"] %}<option value="{{ tf }}" {{ "selected" if pref.timeframe==tf else "" }}>{{ tf|title }}</option>{% endfor %}</select></label><label>Zone preference<select name="zone_filter">{% for f in ["all","fresh","tested"] %}<option value="{{ f }}" {{ "selected" if pref.zone_filter==f else "" }}>{{ f|title }}</option>{% endfor %}</select></label><p class="muted">These preferences are saved to your account. Apply them when choosing filters in the terminal; they do not alter scanner calculations.</p><button class="btn" type="submit">Save preferences</button></form><style>select{display:block;width:100%;max-width:450px;background:#0b1820;color:white;border:1px solid #42606e;border-radius:9px;padding:12px;margin:7px 0 17px}</style>',pref=pref,csrf=session['settings_csrf'],message=message,error=error)

@app.route('/settings/security', methods=['GET','POST'])
def security_details():
    return settings_page()

@app.route('/settings/notifications', methods=['GET','POST'])
def notification_details():
    user=current_user()
    if not user: return redirect(url_for('login_page'))
    pref=db.session.get(UserPreference,user.id)
    if pref is None:
        pref=UserPreference(user_id=user.id);db.session.add(pref);db.session.commit()
    if 'settings_csrf' not in session: session['settings_csrf']=secrets.token_urlsafe(32)
    message,error='',False
    if request.method=='POST':
        if not secrets.compare_digest(request.form.get('csrf_token',''),session['settings_csrf']): message,error='Invalid session token.',True
        else:
            pref.expiry_reminders=request.form.get('expiry_reminders')=='on';db.session.commit();message='Notification preference saved.'
    return _detail_page('Notifications','Manage communication preferences.',
        '<form method="post"><input type="hidden" name="csrf_token" value="{{ csrf }}"><label style="display:flex;gap:12px;align-items:center"><input style="width:auto;margin:0" type="checkbox" name="expiry_reminders" {{ "checked" if enabled else "" }}>Subscription expiry reminders</label><p>Reminder delivery requires an email scheduler, which is not configured in this version. This option only stores your preference.</p><button class="btn" type="submit">Save preference</button></form>',csrf=session['settings_csrf'],enabled=pref.expiry_reminders,message=message,error=error)

@app.route('/support')
def support_details():
    user=current_user()
    if not user: return redirect(url_for('login_page'))
    return _detail_page('Help & Support','Get assistance with your account, payment or screener.',
        '<h2>Contact support</h2>{% if email %}<p>Email: <a href="mailto:{{ email }}?subject=StockFinder%20Pro%20Support">{{ email }}</a></p>{% else %}<p>Support email has not been configured by the platform owner.</p>{% endif %}<h2>Before contacting us</h2><p>Include your registered email, issue description and any relevant payment ID. Do not share passwords, OTPs or card details.</p><div class="actions"><a class="btn secondary" href="/account/billing">Check billing</a><a class="btn secondary" href="/account/subscription">Check subscription</a></div>',email=os.getenv('SUPPORT_EMAIL','').strip())

@app.route('/account')
def account_page():
    user = current_user()
    if not user: return redirect(url_for('login_page'))
    sub = Subscription.query.filter_by(user_id=user.id).first()
    active = bool(sub and sub.expires_at > datetime.utcnow())
    remaining = max(0, (sub.expires_at - datetime.utcnow()).total_seconds()) if sub else 0
    days_left = int(__import__('math').ceil(remaining / 86400))
    plan_info = {'monthly':('Monthly','999'), 'quarterly':('Quarterly','1,499'), 'halfyearly':('Half-Yearly','2,999'), 'yearly':('Yearly','4,999')}
    plan_name, price = plan_info.get(sub.plan, (sub.plan.title(), '—')) if sub else ('No plan', '—')
    plans = {k: {'name':v[0], 'price':v[1], 'duration':str(PLAN_DETAILS[k][1])+' month(s)'} for k,v in plan_info.items()}
    payments = Payment.query.filter_by(user_id=user.id).order_by(Payment.created_at.desc()).limit(50).all()
    return render_template_string(ACCOUNT_HTML, css=ACCOUNT_CSS, is_active=active, plan_name=plan_name,
        plan_price=('₹'+price if sub else 'No active membership'), days_left=days_left,
        expiry=sub.expires_at.strftime('%d %b %Y, %I:%M %p UTC') if sub else 'Not subscribed',
        email=user.email, joined=user.created_at.strftime('%d %b %Y') if user.created_at else '—',
        plans=plans, payments=payments, navigation=PROFILE_NAV, support_email=os.getenv('SUPPORT_EMAIL','').strip())

@app.route('/settings', methods=['GET','POST'])
def settings_page():
    user = current_user()
    if not user: return redirect(url_for('login_page'))
    if 'settings_csrf' not in session: session['settings_csrf'] = secrets.token_urlsafe(32)
    message, error = '', False
    if request.method == 'POST':
        current = request.form.get('current_password','')
        new = request.form.get('new_password','')
        confirm = request.form.get('confirm_password','')
        if not secrets.compare_digest(request.form.get('csrf_token',''),session['settings_csrf']):
            message, error = 'Invalid form session. Reload and retry.', True
        elif not check_password_hash(user.password, current):
            message, error = 'Current password is incorrect.', True
        elif (policy_error := password_policy_error(new, user.email, confirm)):
            message, error = policy_error, True
        elif new == current:
            message, error = 'Choose a different password.', True
        else:
            user.password = generate_password_hash(new, method='pbkdf2:sha256')
            db.session.commit()
            session['settings_csrf'] = secrets.token_urlsafe(32)
            message = 'Password updated successfully.'
    return render_template_string(SETTINGS_HTML,css=ACCOUNT_CSS,message=message,error=error,csrf_token=session['settings_csrf'],navigation=SETTINGS_NAV)


# StockFinder Pro company logos: same-origin proxy with disk cache.
# Downloaded automatically on first request; no manual PNG uploads.
SFP_LOGO_DOMAINS = {'RELIANCE': 'ril.com', 'ONGC': 'ongcindia.com', 'OIL': 'oil-india.com', 'BPCL': 'bharatpetroleum.in', 'IOC': 'iocl.com', 'HINDPETRO': 'hindustanpetroleum.com', 'HPCL': 'hindustanpetroleum.com', 'POWERGRID': 'powergrid.in', 'NTPC': 'ntpc.co.in', 'TATAPOWER': 'tatapower.com', 'ADANIPOWER': 'adanipower.com', 'ADANIGREEN': 'adanigreenenergy.com', 'ADANIENSOL': 'adanienergysolutions.com', 'ADANIENT': 'adanienterprises.com', 'COALINDIA': 'coalindia.in', 'GAIL': 'gailonline.com', 'IREDA': 'ireda.in', 'SUZLON': 'suzlon.com', 'JSWENERGY': 'jswenergy.in', 'NHPC': 'nhpcindia.com', 'SJVN': 'sjvn.nic.in', 'NLCINDIA': 'nlcindia.in', 'CESC': 'cesc.co.in', 'TORNTPOWER': 'torrentpower.com', 'CGPOWER': 'cgglobal.com', 'BHEL': 'bhel.com', 'IEX': 'iexindia.com', 'POWERINDIA': 'hitachienergy.com', 'WAAREEENER': 'waaree.com', 'INOXWIND': 'inoxwind.com', 'PREMIERENE': 'premierenergies.com', 'PETRONET': 'petronetlng.in', 'GUJGASLTD': 'gujaratgas.com', 'MGL': 'mahanagargas.com', 'IGL': 'iglonline.net', 'AEGISLOG': 'aegisindia.com', 'CASTROLIND': 'castrol.com', 'HDFCBANK': 'hdfcbank.com', 'ICICIBANK': 'icicibank.com', 'SBIN': 'sbi.co.in', 'AXISBANK': 'axisbank.com', 'KOTAKBANK': 'kotak.com', 'INDUSINDBK': 'indusind.com', 'BANKBARODA': 'bankofbaroda.in', 'PNB': 'pnbindia.in', 'CANBK': 'canarabank.com', 'INFY': 'infosys.com', 'TCS': 'tcs.com', 'WIPRO': 'wipro.com', 'HCLTECH': 'hcltech.com', 'TECHM': 'techmahindra.com', 'LTIM': 'ltimindtree.com', 'PERSISTENT': 'persistent.com', 'TATAMOTORS': 'tatamotors.com', 'MARUTI': 'marutisuzuki.com', 'M_M': 'mahindra.com', 'EICHERMOT': 'eicher.in', 'BAJAJ_AUTO': 'bajajauto.com', 'HEROMOTOCO': 'heromotocorp.com', 'BHARTIARTL': 'airtel.in', 'ITC': 'itcportal.com', 'HINDUNILVR': 'hul.co.in', 'TITAN': 'titancompany.in', 'ASIANPAINT': 'asianpaints.com', 'ULTRACEMCO': 'ultratechcement.com', 'SUNPHARMA': 'sunpharma.com', 'DRREDDY': 'drreddys.com', 'CIPLA': 'cipla.com', 'APOLLOHOSP': 'apollohospitals.com', 'DIVISLAB': 'divislabs.com', 'TATASTEEL': 'tatasteel.com', 'JSWSTEEL': 'jsw.in', 'HINDALCO': 'hindalco.com', 'BAJFINANCE': 'bajajfinserv.in', 'BAJAJFINSV': 'bajajfinserv.in', 'HDFCLIFE': 'hdfclife.com', 'SBILIFE': 'sbilife.co.in', 'DMART': 'dmartindia.com', 'TRENT': 'trentlimited.com', 'ZOMATO': 'eternal.com', 'ETERNAL': 'eternal.com', 'INDIGO': 'goindigo.in', 'GODREJPROP': 'godrejproperties.com', 'DLF': 'dlf.in', 'LODHA': 'lodhagroup.com', 'LT': 'larsentoubro.com', 'BEL': 'bel-india.in', 'HAL': 'hal-india.co.in', 'GRASIM': 'grasim.com', 'PIDILITIND': 'pidilite.com', 'BRITANNIA': 'britannia.co.in', 'NESTLEIND': 'nestle.in', 'DABUR': 'dabur.com', 'TATACONSUM': 'tataconsumer.com', 'MAXHEALTH': 'maxhealthcare.in', 'PPLPHARMA': 'piramalpharma.com', 'FORTIS': 'fortishealthcare.com', 'MANKIND': 'mankindpharma.com', 'ALKEM': 'alkemlabs.com', 'GLENMARK': 'glenmarkpharma.com', 'LUPIN': 'lupin.com', 'TORNTPHARM': 'torrentpharma.com', 'BIOCON': 'biocon.com', 'AUROPHARMA': 'aurobindo.com', 'ZYDUSLIFE': 'zyduslife.com', 'LAURUSLABS': 'lauruslabs.com', 'ABB': 'new.abb.com', 'ASTRAL': 'astralltd.com', 'BDL': 'bdl-india.in', 'COFORGE': 'coforge.com', 'OFSS': 'oracle.com', 'MPHASIS': 'mphasis.com', 'KPITTECH': 'kpit.com', 'CAMS': 'camsonline.com', 'CDSL': 'cdslindia.com', 'BSE': 'bseindia.com', 'MCX': 'mcxindia.com', 'IRFC': 'irfc.co.in', 'RVNL': 'rvnl.org', 'JIOFIN': 'jfs.in', 'ANGELONE': 'angelone.in', 'NYKAA': 'nykaa.com', 'VBL': 'varunbeverages.com', 'MARICO': 'marico.com', 'COLPAL': 'colgatepalmolive.co.in', 'JUBLFOOD': 'jublfood.com', 'GODREJCP': 'godrejcp.com', 'AUBANK': 'aubank.in', 'FEDERALBNK': 'federalbank.co.in', 'IDFCFIRSTB': 'idfcfirstbank.com', 'UNIONBANK': 'unionbankofindia.co.in', 'YESBANK': 'yesbank.in', 'RBLBANK': 'rblbank.com', 'BANDHANBNK': 'bandhanbank.com', 'BANKINDIA': 'bankofindia.co.in', 'INDIANB': 'indianbank.in', 'MUTHOOTFIN': 'muthootfinance.com', 'MANAPPURAM': 'manappuram.com', 'LTF': 'ltfinance.com', 'RECLTD': 'recindia.nic.in', 'PFC': 'pfcindia.com', 'SHRIRAMFIN': 'shriramfinance.in', 'CHOLAFIN': 'cholamandalam.com', 'POLICYBZR': 'policybazaar.com', 'PAYTM': 'paytm.com', 'KFINTECH': 'kfintech.com', 'HDFCAMC': 'hdfcfund.com', 'ICICIPRULI': 'iciciprulife.com', 'ICICIGI': 'icicilombard.com', 'MOTHERSON': 'motherson.com', 'TVSMOTOR': 'tvsmotor.com', 'BALKRISIND': 'bkt-tires.com', 'BOSCHLTD': 'bosch.in', 'ASHOKLEY': 'ashokleyland.com', 'M_AND_M': 'mahindra.com', 'UNOMINDA': 'unominda.com', 'TIINDIA': 'tiiindia.com', 'SIEMENS': 'siemens.com', 'HAVELLS': 'havells.com', 'VOLTAS': 'voltas.com', 'POLYCAB': 'polycab.com', 'KEI': 'kei-ind.com', 'DIXON': 'dixoninfo.com', 'CUMMINSIND': 'cummins.com', 'MAZDOCK': 'mazagondock.in', 'COCHINSHIP': 'cochinshipyard.in', 'SOLARINDS': 'solargroup.com', 'INDHOTEL': 'ihcltata.com', 'CONCOR': 'concorindia.co.in', 'DELHIVERY': 'delhivery.com', 'NAUKRI': 'infoedge.in', 'INDUSTOWER': 'industowers.com', 'IDEA': 'myvi.in', 'PAGEIND': 'jockey.in', 'SWIGGY': 'swiggy.com', 'ATHER': 'atherenergy.com', 'SAGILITY': 'sagilityhealth.com', 'HYUNDAI': 'hyundai.com', 'FORCEMOT': 'forcemotors.com', 'TMPV': 'tatamotors.com', 'TMCV': 'tatamotors.com', 'SONACOMS': 'sonacomstar.com', 'LTM': 'ltimindtree.com', 'TMPVL': 'tatamotors.com'}
SFP_LOGO_CACHE_DIR = os.path.join(basedir, 'static', 'logos')
SFP_LOGO_LOCK = threading.RLock()

@app.route('/api/company-logo/<symbol>')
def sfp_company_logo(symbol):
    from flask import Response
    symbol = symbol.upper().strip()
    domain = SFP_LOGO_DOMAINS.get(symbol)
    if not domain:
        abort(404)
    os.makedirs(SFP_LOGO_CACHE_DIR, exist_ok=True)
    cache_file = os.path.join(SFP_LOGO_CACHE_DIR, symbol + '.png')
    for ext, mime in [('.png','image/png'),('.ico','image/x-icon'),('.gif','image/gif'),('.jpg','image/jpeg'),('.svg','image/svg+xml')]:
        cached = os.path.join(SFP_LOGO_CACHE_DIR, symbol + ext)
        if os.path.isfile(cached) and os.path.getsize(cached) > 100:
            return send_from_directory(SFP_LOGO_CACHE_DIR, symbol + ext, mimetype=mime, max_age=86400)
    # Only configured domains are requested; no user-supplied URL is accepted.
    sources = [
        'https://www.google.com/s2/favicons?domain=' + urllib.parse.quote(domain) + '&sz=128',
        'https://icons.duckduckgo.com/ip3/' + domain + '.ico',
    ]
    for url in sources:
        try:
            resp = HTTP_SESSION.get(url, timeout=6, headers={'User-Agent': 'Mozilla/5.0'})
            data = resp.content
            ctype = resp.headers.get('Content-Type', '').lower()
            if resp.status_code != 200 or len(data) < 100 or len(data) > 250000:
                continue
            if data.startswith(b'\x89PNG\r\n\x1a\n'):
                ext, mime = '.png', 'image/png'
            elif data[:3] == b'\x00\x00\x01':
                ext, mime = '.ico', 'image/x-icon'
            elif data.startswith(b'GIF8'):
                ext, mime = '.gif', 'image/gif'
            elif data.startswith(b'\xff\xd8\xff'):
                ext, mime = '.jpg', 'image/jpeg'
            elif data.lstrip().startswith(b'<svg') and 'svg' in ctype:
                ext, mime = '.svg', 'image/svg+xml'
            else:
                continue
            with SFP_LOGO_LOCK:
                target = os.path.join(SFP_LOGO_CACHE_DIR, symbol + ext)
                with open(target + '.tmp', 'wb') as f:
                    f.write(data)
                os.replace(target + '.tmp', target)
            return Response(data, mimetype=mime, headers={'Cache-Control': 'public, max-age=86400'})
        except (requests.RequestException, OSError) as exc:
            app.logger.debug('Logo fetch failed for %s: %s', symbol, exc)
    abort(404)


# Broker connection test: user-isolated Upstox OAuth; other brokers report configuration requirements.
# Requires: pip install cryptography; set BROKER_TOKEN_ENCRYPTION_KEY (Fernet key),
# UPSTOX_CLIENT_ID, UPSTOX_CLIENT_SECRET, UPSTOX_REDIRECT_URI.
class BrokerConnection(db.Model):
    __tablename__ = 'broker_connection'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    broker = db.Column(db.String(20), nullable=False)
    token_ciphertext = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('user_id', 'broker', name='uq_user_broker'),)

with app.app_context():
    db.create_all()

BROKER_NAMES = {'dhan':'Dhan','zerodha':'Zerodha','upstox':'Upstox','angelone':'Angel One'}

def broker_cipher():
    from cryptography.fernet import Fernet
    key = os.getenv('BROKER_TOKEN_ENCRYPTION_KEY','').strip()
    if not key:
        raise RuntimeError('BROKER_TOKEN_ENCRYPTION_KEY is missing')
    return Fernet(key.encode())

@app.route('/api/brokers/status')
def broker_status():
    user = current_user()
    if not user: return jsonify(error='Login required'), 401
    records = {r.broker:r for r in BrokerConnection.query.filter_by(user_id=user.id).all()}
    if not is_admin(user):
        options=[dict(id=k,name=v,connected=k in records,oauth_configured=False) for k,v in BROKER_NAMES.items() if k!='upstox']
        if 'upstox' in records:
            options.append(dict(id='linked',name='Linked brokerage account',connected=True,oauth_configured=False))
        return jsonify(brokers=options)
    return jsonify(brokers=[{'id':k,'name':v,'connected':k in records,
        'oauth_configured': bool(os.getenv('UPSTOX_CLIENT_ID') and os.getenv('UPSTOX_CLIENT_SECRET') and os.getenv('UPSTOX_REDIRECT_URI') and os.getenv('BROKER_TOKEN_ENCRYPTION_KEY')) if k=='upstox' else False}
        for k,v in BROKER_NAMES.items()])

@app.route('/api/brokers/connect/<broker>')
def broker_connect(broker):
    user = current_user()
    if not user: return jsonify(error='Login required'), 401
    if broker not in BROKER_NAMES: return jsonify(error='Unknown broker'), 404
    if broker != 'upstox':
        return jsonify(error=f'{BROKER_NAMES[broker]} partner authentication is not configured yet. Official developer approval and broker-specific credentials are needed; no account was connected.'), 501
    client_id=os.getenv('UPSTOX_CLIENT_ID','').strip()
    redirect_uri=os.getenv('UPSTOX_REDIRECT_URI','').strip()
    if not client_id or not redirect_uri or not os.getenv('UPSTOX_CLIENT_SECRET') or not os.getenv('BROKER_TOKEN_ENCRYPTION_KEY'):
        return jsonify(error='Configure UPSTOX_CLIENT_ID, UPSTOX_CLIENT_SECRET, UPSTOX_REDIRECT_URI and BROKER_TOKEN_ENCRYPTION_KEY on the server.'), 503
    state=secrets.token_urlsafe(32)
    session['broker_oauth_state']=state
    session['broker_oauth_user_id']=user.id
    params=urllib.parse.urlencode({'response_type':'code','client_id':client_id,'redirect_uri':redirect_uri,'state':state})
    return redirect('https://api.upstox.com/v2/login/authorization/dialog?'+params)

@app.route('/api/brokers/callback/upstox')
def upstox_broker_callback():
    user=current_user()
    expected=session.pop('broker_oauth_state',None)
    uid=session.pop('broker_oauth_user_id',None)
    if not user or not expected or uid != user.id or not hmac.compare_digest(expected,request.args.get('state','')):
        return 'Invalid or expired broker login session', 403
    if request.args.get('error'):
        return 'Broker declined authorization', 400
    code=request.args.get('code','')
    if not code: return 'Missing authorization code',400
    try:
        res=requests.post('https://api.upstox.com/v2/login/authorization/token',data={
            'code':code,'client_id':os.environ['UPSTOX_CLIENT_ID'],
            'client_secret':os.environ['UPSTOX_CLIENT_SECRET'],
            'redirect_uri':os.environ['UPSTOX_REDIRECT_URI'],'grant_type':'authorization_code'
        },headers={'accept':'application/json','Content-Type':'application/x-www-form-urlencoded'},timeout=15)
        res.raise_for_status()
        token=res.json().get('access_token')
        if not token: raise ValueError('Broker returned no access token')
        cipher=broker_cipher().encrypt(token.encode()).decode()
        rec=BrokerConnection.query.filter_by(user_id=user.id,broker='upstox').first()
        if not rec:
            rec=BrokerConnection(user_id=user.id,broker='upstox',token_ciphertext=cipher)
            db.session.add(rec)
        else: rec.token_ciphertext=cipher
        rec.updated_at=datetime.utcnow()
        db.session.commit()
        return redirect('/terminal?broker_connected=upstox')
    except Exception:
        app.logger.exception('Upstox broker authorization failed')
        return 'Broker connection failed. Check server logs and API credentials.',502

@app.route('/api/brokers/disconnect/<broker>',methods=['POST'])
def broker_disconnect(broker):
    user=current_user()
    if not user: return jsonify(error='Login required'),401
    if broker=='linked': broker='upstox'
    if broker not in BROKER_NAMES: return jsonify(error='Unknown broker'),404
    BrokerConnection.query.filter_by(user_id=user.id,broker=broker).delete()
    db.session.commit()
    return jsonify(status='disconnected',broker='linked' if broker=='upstox' else broker)

@app.route("/terminal")
def terminal_app():
    if not current_user():
        return redirect(url_for('login_page'))
    if not active_subscription(current_user()):
        return redirect(url_for('subscription_details'))
    user = current_user()
    sub = Subscription.query.filter_by(user_id=user.id).first()
    if sub and not is_admin(user):
        from markupsafe import escape
        expiry = sub.expires_at.replace(tzinfo=timezone.utc).astimezone(pytz.timezone('Asia/Kolkata')).strftime('%d %b %Y, %I:%M %p IST')
        remaining = max(0, math.ceil((sub.expires_at-datetime.utcnow()).total_seconds()/86400))
        membership_css = """<style>
#sfp-membership{position:fixed;bottom:16px;right:16px;z-index:9999;box-sizing:border-box;width:390px;max-width:calc(100vw - 32px);padding:16px 54px 15px 17px;background:var(--panel,#10232b);color:var(--strong-text,#e6f4ef);border:1px solid var(--primary,#f39c12);border-radius:14px;box-shadow:0 8px 30px #0006,0 0 18px rgba(243,156,18,.12);font:500 14px/1.5 'Plus Jakarta Sans',system-ui,sans-serif;overflow-wrap:anywhere;}
#sfp-membership[hidden]{display:none!important}
#sfp-membership .sfp-email{font-weight:700;font-size:14px;margin-bottom:4px}
#sfp-membership .sfp-meta{color:var(--text,#a9bbc7);font-size:13px}
#sfp-membership .sfp-manage{display:inline-flex;align-items:center;min-height:44px;margin-top:8px;padding:8px 13px;border:1px solid var(--primary,#f39c12);border-radius:8px;color:var(--primary,#f39c12);text-decoration:none;font-weight:700;transition:background .18s,color .18s,transform .18s,box-shadow .18s;}
#sfp-membership .sfp-close{position:absolute;top:7px;right:7px;width:44px;height:44px;display:grid;place-items:center;border:1px solid transparent;border-radius:10px;background:transparent;color:var(--strong-text,#e6f4ef);font:500 26px/1 system-ui;cursor:pointer;transition:transform .18s,background .18s,color .18s,border-color .18s;}
#sfp-membership .sfp-manage:hover,#sfp-membership .sfp-manage:focus-visible,#sfp-membership .sfp-manage:active{background:var(--primary,#f39c12);color:#080b11;box-shadow:0 0 14px rgba(243,156,18,.28);transform:translateY(-1px)}
#sfp-membership .sfp-close:hover,#sfp-membership .sfp-close:focus-visible,#sfp-membership .sfp-close:active{transform:scale(1.12);background:rgba(231,76,60,.16);color:#ff8075;border-color:rgba(231,76,60,.55)}
@media(max-width:1024px){#sfp-membership{bottom:calc(76px + env(safe-area-inset-bottom,0px));right:12px;max-width:calc(100vw - 24px)}}
@media(prefers-reduced-motion:reduce){#sfp-membership .sfp-manage,#sfp-membership .sfp-close{transition:none;transform:none}}
</style>"""
        banner = (membership_css + '<aside id="sfp-membership" aria-label="Subscription status">'
                  '<button type="button" class="sfp-close" aria-label="Close subscription notification" onclick="this.closest(\'#sfp-membership\').hidden=true">×</button>'
                  '<div class="sfp-email">' + str(escape(user.email)) + '</div>'
                  '<div>' + str(escape(sub.plan.title())) + ' · ' + str(remaining) + ' days left</div>'
                  '<div class="sfp-meta">Expires: ' + expiry + '</div>'
                  '<a class="sfp-manage" href="/account/subscription">Manage plan</a></aside>')
        script = "<script>setTimeout(function(){location.replace('/account/subscription')}," + str(min(2147483647,max(0,int((sub.expires_at-datetime.utcnow()).total_seconds()*1000)))) + ");</script>" if (sub.expires_at-datetime.utcnow()).total_seconds() < 2147483 else ''
        html = Path(basedir, 'index.html').read_text(encoding='utf-8')
        return html.replace('</body>', banner + script + '</body>', 1) if '</body>' in html else html + banner + script
    return send_from_directory(basedir, 'index.html')

@app.route("/logout")
def logout():
    revoke_device_login()
    response = redirect(url_for('landing_page'))
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private'
    response.headers['Pragma'] = 'no-cache'
    return response


SHARED_PAGE_THEME = '\n<style id="sfp-shared-theme">\n@import url(\'https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600;700&display=swap\');\n:root{--sf-bg:#05080d;--sf-panel:#0d121b;--sf-text:#94a3b8;--sf-strong:#f1f5f9;--sf-gold:#f39c12;--sf-border:#f39c122e;--sf-input:#080b11;--sf-hover:#f39c1210;color-scheme:dark}\nhtml[data-theme=light]{--sf-bg:#f3f4f6;--sf-panel:#fff;--sf-text:#475569;--sf-strong:#111827;--sf-gold:#b45309;--sf-border:#d5d9df;--sf-input:#f8fafc;--sf-hover:#f59e0b12;color-scheme:light}\nhtml[data-theme=ocean]{--sf-bg:#061e32;--sf-panel:#0d2d47;--sf-text:#b5d5e8;--sf-strong:#edfaff;--sf-gold:#44c9ff;--sf-border:#216389;--sf-input:#0a2a43;--sf-hover:#123c5b}\nhtml[data-theme=amoled]{--sf-bg:#000;--sf-panel:#090909;--sf-text:#c4c4c4;--sf-strong:#fff;--sf-gold:#bfc5ce;--sf-border:#303030;--sf-input:#0b0b0b;--sf-hover:#171717}\nbody{min-height:100dvh!important;background:radial-gradient(ellipse at 85% 8%,rgba(171,105,16,.12),transparent 48%),radial-gradient(ellipse at 15% 85%,rgba(115,76,20,.08),transparent 55%),var(--sf-bg)!important;color:var(--sf-text)!important;font-family:\'Plus Jakarta Sans\',sans-serif!important;position:relative;isolation:isolate}\nbody::before{content:\'\';position:fixed;inset:0;z-index:-1;pointer-events:none;background-image:linear-gradient(to right,#f39c1209 1px,transparent 1px),linear-gradient(to bottom,#f39c1209 1px,transparent 1px);background-size:48px 48px;mask-image:none}\nbody::after{content:\'\';position:fixed;inset:0;z-index:-1;pointer-events:none;background:radial-gradient(420px circle at var(--sf-x,50%) var(--sf-y,30%),#f39c120c,transparent 75%)}\nhtml:not([data-theme=dark])[data-theme] body{background-color:var(--sf-bg)!important}\n.card,.plan,.hero,.topbar,.login-card,.signup-card,.reset-card,.otp-card,.forgot-card,body.sfp-auth main{background:var(--sf-panel)!important;border:1px solid var(--sf-border)!important;box-shadow:0 16px 44px #0003!important;transition:border-color .22s,box-shadow .22s,transform .22s}\n.card:hover,.plan:hover,.hero:hover{border-color:var(--sf-gold)!important;box-shadow:0 0 24px #f39c1212!important}\n.plan:hover{transform:translateY(-3px)}\nh1,h2,h3,strong,.value,.logo,.brand-signup{color:var(--sf-strong)!important}p,.muted,.fine,.sub,.label,.meta,.footer-note,.card p{color:var(--sf-text)!important}a,.logo em,.logo .mark,.brand-pro,.brand-signup span,.price{color:var(--sf-gold)!important}a:hover{text-shadow:0 0 14px #f39c1244}\ninput:not([type=checkbox]):not([type=hidden]),select{background:var(--sf-input)!important;color:var(--sf-strong)!important;border:1px solid var(--sf-border)!important}input:focus,select:focus{border-color:var(--sf-gold)!important;box-shadow:0 0 0 3px #f39c121c!important}\n.btn:not(.secondary),.primary,.btn-login,.nav-link.active,#pay{background:linear-gradient(180deg,#ffc45c,#f39c12)!important;color:#101820!important;border:1px solid #ffc45c!important;box-shadow:0 5px 18px #f39c121c;transition:transform .2s,box-shadow .2s}\n.btn:hover,.primary:hover,.btn-login:hover,#pay:hover{transform:translateY(-2px);box-shadow:0 6px 24px #f39c1238}\n.btn.secondary,.nav-link,.links a{color:var(--sf-text)!important}.nav-link.active{color:#101820!important}.links a:hover,.nav-link:hover{color:var(--sf-gold)!important;background:var(--sf-hover)}\nbody.sfp-account .wrap,body.sfp-policy .shell{width:100%;max-width:1680px!important;margin:0 auto!important;padding:26px clamp(16px,3vw,48px) 32px!important;min-height:100dvh}\nbody.sfp-account .top{padding:16px 20px;background:var(--sf-panel);border:1px solid var(--sf-border);border-radius:12px;margin-bottom:30px!important}body.sfp-account .links a{padding:9px 13px;border-radius:8px}\nbody.sfp-account .account-layout{grid-template-columns:minmax(220px,260px) minmax(0,1fr)!important;gap:22px!important;align-items:stretch!important}body.sfp-account .account-layout>aside{align-self:start;position:sticky;top:20px}body.sfp-account .account-layout>section{padding:clamp(20px,3vw,36px)!important}body.sfp-account aside a:hover,body.sfp-account aside a[aria-current=page]{background:var(--sf-hover)!important;border-left:3px solid var(--sf-gold);color:var(--sf-gold)!important}body.sfp-account .plan-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}body.sfp-account .plan{padding:22px 16px!important;min-width:0}body.sfp-account .plan .price{font:700 clamp(20px,2vw,30px) \'JetBrains Mono\',monospace;margin:16px 0}body.sfp-account .plan .btn{padding:14px 8px!important}body.sfp-account .membership-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:22px 0 30px}body.sfp-account .membership-grid>div{padding:16px;background:var(--sf-input);border:1px solid var(--sf-border);border-radius:10px;overflow-wrap:anywhere}body.sfp-account .membership-grid small{display:block;margin-bottom:8px;color:var(--sf-text)}body.sfp-account .membership-grid b{color:var(--sf-strong);font-size:17px}\nbody.sfp-policy .content{grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}body.sfp-policy .card{padding:26px!important}body.sfp-policy .hero{padding:30px!important}body.sfp-policy .support a{background:var(--sf-hover)!important;border-color:var(--sf-border)!important;color:var(--sf-gold)!important}\nbody.sfp-auth{height:auto!important;min-height:100dvh!important}body.sfp-auth main{max-width:480px;width:100%;margin:auto}body.sfp-auth nav{background:var(--sf-input)!important;border-color:var(--sf-border)!important}body.sfp-auth nav a.active{background:var(--sf-hover)!important;color:var(--sf-gold)!important}\n@media(max-width:1000px){body.sfp-account .plan-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}\n@media(max-width:720px){body.sfp-account .account-layout,body.sfp-policy .content{grid-template-columns:1fr!important}body.sfp-account .account-layout>aside{position:static}body.sfp-account .top{padding:12px!important}body.sfp-account .links{gap:4px}body.sfp-account .links a{padding:8px}body.sfp-account .membership-grid{gap:8px}body.sfp-account .membership-grid>div{padding:12px}body.sfp-account .plan{padding:14px 10px!important}body.sfp-policy .card{padding:18px!important}}\n@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}\n</style><script>try{const t=localStorage.getItem(\'theme\');if([\'dark\',\'light\',\'ocean\',\'amoled\'].includes(t))document.documentElement.setAttribute(\'data-theme\',t)}catch(e){};document.addEventListener(\'pointermove\',e=>{document.documentElement.style.setProperty(\'--sf-x\',e.clientX+\'px\');document.documentElement.style.setProperty(\'--sf-y\',e.clientY+\'px\')},{passive:true});</script>\n<style id="sfp-master-theme">\n@import url(\'https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600;700&display=swap\');\nhtml:root{--sf-bg:#05080d;--sf-panel:#111925;--sf-input:#080b11;--sf-text:#94a3b8;--sf-strong:#f1f5f9;--sf-gold:#f39c12;--sf-border:rgba(243,156,18,.18);--sf-hover:rgba(243,156,18,.08);--sf-side:#06090f;--sf-head:#161e2b;--sf-bg-image:radial-gradient(ellipse at 85% 8%,rgba(171,105,16,.10),transparent 42%),radial-gradient(ellipse at 15% 85%,rgba(115,76,20,.055),transparent 48%);color-scheme:dark}\nhtml:root[data-theme=light]{--sf-bg:#f3f4f6;--sf-panel:#fff;--sf-input:#f8fafc;--sf-text:#475569;--sf-strong:#111827;--sf-gold:#b45309;--sf-border:#d5d9df;--sf-hover:#f59e0b12;--sf-side:#fff;--sf-head:#e5e7eb;--sf-bg-image:none;color-scheme:light}\nhtml:root[data-theme=ocean]{--sf-bg:#061e32;--sf-panel:#0d2d47;--sf-input:#0a2a43;--sf-text:#b5d5e8;--sf-strong:#edfaff;--sf-gold:#44c9ff;--sf-border:#216389;--sf-hover:#123c5b;--sf-side:#061a2b;--sf-head:#0c2c45;--sf-bg-image:none}\nhtml:root[data-theme=amoled]{--sf-bg:#000;--sf-panel:#090909;--sf-input:#0b0b0b;--sf-text:#c4c4c4;--sf-strong:#fff;--sf-gold:#bfc5ce;--sf-border:#303030;--sf-hover:#171717;--sf-side:#000;--sf-head:#080808;--sf-bg-image:none}\nhtml:root[data-theme],html:root{--bg:var(--sf-bg)!important;--panel:var(--sf-panel)!important;--card:var(--sf-panel)!important;--border:var(--sf-border)!important;--line:var(--sf-border)!important;--primary:var(--sf-gold)!important;--gold:var(--sf-gold)!important;--text:var(--sf-text)!important;--muted:var(--sf-text)!important;--strong-text:var(--sf-strong)!important;--input-bg:var(--sf-input)!important;--hover-bg:var(--sf-hover)!important;--sidebar-bg:var(--sf-side)!important;--th-bg:var(--sf-head)!important;--glass-border:1px solid var(--sf-border)!important}\nhtml body{background:var(--sf-bg-image),var(--sf-bg)!important;color:var(--sf-text)!important;font-family:\'Plus Jakarta Sans\',sans-serif!important;isolation:isolate;min-height:100dvh}\nhtml body::before{content:\'\';position:fixed;inset:0;pointer-events:none;z-index:-1;opacity:1;background-image:linear-gradient(to right,rgba(243,156,18,.025) 1px,transparent 1px),linear-gradient(to bottom,rgba(243,156,18,.025) 1px,transparent 1px);background-size:48px 48px;animation:sfp-master-grid 32s linear infinite}\n@keyframes sfp-master-grid{to{background-position:48px 48px}}\nhtml body::after{content:\'\';position:fixed;inset:0;pointer-events:none;z-index:-1;background:radial-gradient(420px circle at var(--sfp-mx,50%) var(--sfp-my,40%),rgba(243,156,18,.075),transparent 75%)}\nbody.sfp-auth{padding:24px 12px!important;min-height:100dvh!important;display:grid!important;place-items:center!important}body.sfp-auth main,body.sfp-auth .login-card,body.sfp-auth .reset-card,body.sfp-auth .otp-card,body.sfp-auth .forgot-card{width:min(100%,480px)!important;margin:auto!important;padding:clamp(20px,4vw,30px)!important;border-radius:16px!important}\nbody[class*="sfp-"] :is(.card,.plan,.login-card,.reset-card,.otp-card,.forgot-card,.hero,.topbar),body.sfp-auth main,body.sfp-admin section,body.sfp-account aside{background:var(--sf-panel)!important;border-color:var(--sf-border)!important;box-shadow:0 16px 40px #0003!important}\nbody.sfp-admin .admin-side,body.sfp-landing .header,body.sfp-landing .nav.open{background:var(--sf-side)!important;border-color:var(--sf-border)!important}\nbody[class*="sfp-"] :is(h1,h2,h3,strong,label,.logo,.brand,.brand-signup){color:var(--sf-strong)!important}body[class*="sfp-"] :is(.fine,.muted,.sub,.lead,.label,.meta){color:var(--sf-text)!important}\nbody[class*="sfp-"] :is(.brand-signup span,.brand em,.logo em,.brand-pro,.sfp-brand-mark,.sfp-brand-name em,.price,.mark){color:var(--sf-gold)!important}\nbody[class*="sfp-"] :is(input:not([type=checkbox]):not([type=hidden]),select,textarea){background:var(--sf-input)!important;color:var(--sf-strong)!important;border:1px solid var(--sf-border)!important}\nbody[class*="sfp-"] :is(input,select,textarea):focus{border-color:var(--sf-gold)!important;outline:1px solid var(--sf-gold);box-shadow:0 0 12px var(--sf-hover)!important}\nbody[class*="sfp-"] :is(.primary,.btn-login,.btn.gold,.btn:not(.secondary),#pay){background:var(--sf-gold)!important;color:#101820!important;border:1px solid var(--sf-gold)!important;transition:transform .2s,box-shadow .2s}\nbody[class*="sfp-"] :is(.primary,.btn-login,.btn,#pay):hover{transform:translateY(-2px);box-shadow:0 0 22px var(--sf-border)!important}\nbody[class*="sfp-"] :is(.card,.plan,.feature,.step,.help):hover,body.sfp-auth main:hover{border-color:var(--sf-gold)!important;box-shadow:0 0 22px var(--sf-hover)!important}\nbody.sfp-auth nav a,body.sfp-admin .admin-side nav a{color:var(--sf-text)!important}body.sfp-auth nav a.active,body.sfp-auth nav a:hover,body.sfp-admin .admin-side nav a.active,body.sfp-admin .admin-side nav a:hover{background:var(--sf-hover)!important;color:var(--sf-gold)!important;border-color:var(--sf-gold)!important}\nbody.sfp-admin th{background:var(--sf-head)!important}body.sfp-admin td,body.sfp-admin th{border-color:var(--sf-border)!important}body.sfp-admin tr:hover td{background:var(--sf-hover)!important}\nbody.sfp-landing :is(.feature,.step,.help,.plan,.preview,.terminal-pro,.faq-list details,.strip,.terminal-bar,.terminal-chart,.terminal-watch,.terminal-toolbar>span,.showcase-metrics>div,.showcase-chart,.showcase-side,.preview-foot div){background:var(--sf-panel)!important;border-color:var(--sf-border)!important;color:var(--sf-strong)}body.sfp-landing .hero{background:transparent!important;border-color:var(--sf-border)!important;box-shadow:none!important}body.sfp-landing :is(.terminal-plot,.chart,.showcase-plot){background-color:var(--sf-input)!important}body.sfp-landing :is(.terminal-tabs,.terminal-footer,.terminal-chart-head,.watch-row,section.block,.strip span){border-color:var(--sf-border)!important}body.sfp-landing .plan.popular{border-color:var(--sf-gold)!important}body.sfp-landing .wrap{width:min(1440px,calc(100% - 48px))}body.sfp-landing .footnav a:hover{color:var(--sf-gold)}\nbody.sfp-auth .brand-signup,body.sfp-auth .sfp-auth-logo{font-size:20px!important;letter-spacing:-.6px!important;font-weight:800!important;color:var(--sf-strong)!important;text-decoration:none}body.sfp-auth .sfp-auth-logo span{color:var(--sf-gold)!important}\n@media(max-width:700px){html body::after{display:none}body.sfp-landing .wrap{width:calc(100% - 30px)}body.sfp-auth{padding:14px 12px!important}}\n@media(prefers-reduced-motion:reduce){html body::before{animation:none!important}body[class*="sfp-"] *{transition:none!important}}\n</style><script>(function(){try{const t=localStorage.getItem(\'theme\');if([\'dark\',\'light\',\'ocean\',\'amoled\'].includes(t))document.documentElement.setAttribute(\'data-theme\',t)}catch(e){};document.addEventListener(\'pointermove\',function(e){document.documentElement.style.setProperty(\'--sfp-mx\',e.clientX+\'px\');document.documentElement.style.setProperty(\'--sfp-my\',e.clientY+\'px\')},{passive:true});})();</script>'

AUTH_PREMIUM_CSS = '<style id="sfp-auth-premium">\nhtml body.sfp-auth{display:grid!important;grid-template-columns:minmax(0,1fr)!important;align-items:center!important;justify-items:center!important;padding:32px 18px!important;min-height:100vh!important;min-height:100dvh!important;overflow-x:hidden;}\nhtml body.sfp-auth > :is(.card,.login-card,main,.forgot-card,.otp-card,.reset-card){box-sizing:border-box!important;width:100%!important;max-width:500px!important;min-width:0!important;margin:auto!important;padding:clamp(24px,4vw,42px)!important;border-radius:22px!important;background:var(--sf-panel)!important;border:1px solid var(--sf-border)!important;box-shadow:0 24px 85px #0005,0 0 45px var(--sf-hover)!important;position:relative;z-index:1;}\nhtml body.sfp-auth > :is(.card,.login-card,main):hover{border-color:var(--sf-gold)!important;box-shadow:0 24px 85px #0005,0 0 35px var(--sf-border)!important}\n.sfp-auth .brand{font-size:26px!important;line-height:1.25;text-transform:none!important;margin-bottom:14px!important;letter-spacing:-.8px!important}.sfp-auth .brand:before{display:none!important}.sfp-auth .auth-mark{display:block;text-align:center;font-size:22px;font-weight:800;margin:0 0 24px;color:var(--sf-strong)!important;text-decoration:none}.sfp-auth .auth-mark span{color:var(--sf-gold)}.sfp-auth .auth-intro{text-align:center;font-size:14px;line-height:1.65;margin-bottom:25px}.sfp-auth label{font-size:13px!important;text-transform:none!important}.sfp-auth input:not([type=checkbox]):not([type=hidden]){min-height:50px!important;font-size:15px!important}.sfp-auth :is(.btn,.btn-login,.primary){min-height:50px!important;font-size:15px!important;cursor:pointer}.sfp-auth .back-link{font-size:13px!important;margin-top:20px!important}.sfp-auth .sfp-market-art{position:fixed;inset:0;overflow:hidden;pointer-events:none;z-index:-1;isolation:isolate}.sfp-market-art svg{position:absolute;width:110%;height:100%;left:-5%;top:0;opacity:.55}.sfp-market-art .market-wave{animation:sfp-wave 18s ease-in-out infinite alternate;transform-origin:center}.sfp-market-art .market-candles{animation:sfp-candles 24s ease-in-out infinite alternate}.sfp-market-art .market-glow{position:absolute;width:55vw;height:55vw;max-width:680px;max-height:680px;left:-15%;top:-25%;background:radial-gradient(circle,var(--sf-gold),transparent 65%);opacity:.14;animation:sfp-orbit 16s ease-in-out infinite alternate}.sfp-market-art .market-glow.second{left:auto;right:-15%;top:auto;bottom:-25%;animation-direction:alternate-reverse}.sfp-market-art .market-sweep{position:absolute;inset:0;background:linear-gradient(110deg,transparent 40%,var(--sf-hover) 50%,transparent 60%);animation:sfp-sweep 12s linear infinite;transform:translateX(-100%)}\n@keyframes sfp-wave{to{transform:translateY(-35px) scale(1.06)}}@keyframes sfp-candles{to{transform:translateX(-55px)}}@keyframes sfp-orbit{to{transform:translate(22vw,12vh)}}@keyframes sfp-sweep{to{transform:translateX(100%)}}\n@media(max-width:600px){html body.sfp-auth{padding:20px 12px!important}.sfp-market-art svg{opacity:.28}.sfp-market-art .market-glow{width:100vw;height:100vw}.sfp-auth .brand{font-size:24px!important}}\n@media(prefers-reduced-motion:reduce){.sfp-market-art *{animation:none!important}}\n</style>'
AUTH_MARKET_ART = '<canvas id="sfp-net" aria-hidden="true"></canvas><script id="sfp-market-script">(()=>{\nconst c=document.getElementById(\'sfp-net\'),g=c&&c.getContext(\'2d\');if(!g)return;\nconst motion=matchMedia(\'(prefers-reduced-motion: reduce)\');let w,h,t=0,last=0,raf=0,px=0,py=0,mx=0,my=0;\nconst noise=i=>{let n=Math.sin(i*127.1+311.7)*43758.5453;return n-Math.floor(n)};\nconst price=i=>.5+.20*Math.sin(i*.13)+.11*Math.sin(i*.29+2)+.035*Math.sin(i*1.2)+.035*(noise(i)-.5);\nfunction draw(){let theme=document.documentElement.dataset.theme,light=theme===\'light\',rgb=theme===\'ocean\'?\'65,190,250\':theme===\'amoled\'?\'205,210,220\':\'255,177,54\',col=a=>`rgba(${rgb},${a})`;g.clearRect(0,0,w,h);g.fillStyle=light?\'#edf1f6\':\'#04070d\';g.fillRect(0,0,w,h);\npx+=(mx-px)*.06;py+=(my-py)*.06;\nfor(const [x,y,r,a] of [[.13,.65,.55,.13],[.88,.32,.5,.12],[.5,.85,.45,.06]]){let q=g.createRadialGradient(w*x,h*y,0,w*x,h*y,Math.max(w,h)*r);q.addColorStop(0,col(a));q.addColorStop(1,col(0));g.fillStyle=q;g.fillRect(0,0,w,h)}\n// A luminous, layered ribbon curves behind the financial chart.\nconst ribbons=w<700?15:34;\nfor(let j=0;j<ribbons;j++){g.beginPath();for(let i=0;i<=90;i++){let x=w*i/90, u=i/90, envelope=Math.sin(Math.PI*u), y=h*(.68-.33*u+.17*Math.sin(u*6.1+t*.25)+.05*Math.sin(u*12-t*.2))+(j-ribbons/2)*h*.009*envelope+py*12; i?g.lineTo(x,y):g.moveTo(x,y)}g.strokeStyle=col(.035+.15*Math.sin(Math.PI*(j+1)/(ribbons+1)));g.lineWidth=j%7===0?1.4:.65;g.stroke()}\n// One continuous OHLC illustration; new candles enter from the right.\nlet spacing=w<700?21:32, offset=t*9, first=Math.floor(offset/spacing), shift=offset%spacing;let n=Math.ceil(w/spacing)+3;\nfor(let k=-1;k<n;k++){let i=first+k,x=k*spacing-shift+px*12, a=price(i),b=price(i+1), y=v=>h*(.82-v*.61)+py*9, yo=y(a),yc=y(b), yh=y(Math.max(a,b)+.025+noise(i+11)*.045),yl=y(Math.min(a,b)-.025-noise(i+23)*.04),bw=spacing*.39, top=Math.min(yo,yc),bh=Math.max(4,Math.abs(yo-yc)), up=b>=a, hue=up?\'45,231,177\':\'255,90,105\';g.strokeStyle=`rgba(${hue},.72)`;g.lineWidth=1;g.beginPath();g.moveTo(x,yh);g.lineTo(x,yl);g.stroke();let grad=g.createLinearGradient(x-bw/2,0,x+bw/2,0);grad.addColorStop(0,`rgba(${hue},.15)`);grad.addColorStop(.5,`rgba(${hue},.65)`);grad.addColorStop(1,`rgba(${hue},.28)`);g.fillStyle=grad;g.fillRect(x-bw/2,top,bw,bh);g.strokeRect(x-bw/2,top,bw,bh);g.fillStyle=`rgba(${hue},.18)`;g.fillRect(x+bw/2,top-3,3,bh);g.fillStyle=`rgba(${hue},.13)`;g.fillRect(x-bw/2,h*.94-(8+noise(i+40)*36),bw,8+noise(i+40)*36)}\n// Sparse moving highlights, not a second chart.\nfor(let j=0;j<(w<700?12:28);j++){let u=(noise(j+90)+t*(.008+noise(j+4)*.015))%1,x=u*w,y=h*(.68-.33*u+.17*Math.sin(u*6.1+t*.25)+.05*Math.sin(u*12-t*.2));g.fillStyle=col(.35+noise(j)*.35);g.beginPath();g.arc(x,y,1+noise(j)*1.3,0,Math.PI*2);g.fill()}\nlet v=g.createRadialGradient(w*.5,h*.49,h*.11,w*.5,h*.49,Math.max(w,h)*.63);v.addColorStop(0,light?\'rgba(237,241,246,.35)\':\'rgba(4,7,13,.38)\');v.addColorStop(.55,\'rgba(0,0,0,0)\');v.addColorStop(1,light?\'rgba(237,241,246,.18)\':\'rgba(0,0,0,.35)\');g.fillStyle=v;g.fillRect(0,0,w,h);\n}\nfunction resize(){w=innerWidth;h=innerHeight;let d=Math.min(devicePixelRatio||1,w<700?1:1.5);c.width=Math.round(w*d);c.height=Math.round(h*d);g.setTransform(d,0,0,d,0,0);draw()}\nfunction frame(now){raf=0;if(document.hidden||motion.matches)return;if(now-last>=33){t+=Math.min((now-last)/1000,.066);last=now;draw()}raf=requestAnimationFrame(frame)}\nfunction start(){if(raf)cancelAnimationFrame(raf);raf=0;last=performance.now();if(!document.hidden&&!motion.matches)raf=requestAnimationFrame(frame);else draw()}\naddEventListener(\'resize\',resize,{passive:true});addEventListener(\'pointermove\',e=>{mx=e.clientX/w-.5;my=e.clientY/h-.5},{passive:true});document.addEventListener(\'visibilitychange\',start);motion.addEventListener(\'change\',start);new MutationObserver(draw).observe(document.documentElement,{attributes:true,attributeFilter:[\'data-theme\']});resize();start();\n})();\n</script>'
NET_EFFECT_CSS = '<style id="sfp-market-style">\nbody.sfp-auth,body.sfp-landing{isolation:isolate;position:relative}\n#sfp-net{position:fixed!important;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none;display:block;background:#05080d}\nbody.sfp-auth::before,body.sfp-auth::after{display:none!important}\nbody.sfp-auth{overflow-y:auto!important;overflow-x:hidden!important}\nhtml body.sfp-auth>:is(.card,.login-card,.signup-card,main,.forgot-card,.otp-card,.reset-card){width:100%!important;max-width:520px!important;min-width:0!important;position:relative;z-index:1;background:color-mix(in srgb,var(--sf-panel) 94%,transparent)!important;box-shadow:0 24px 85px #0008,0 0 34px var(--sf-border)!important}\nbody.sfp-landing .hero{background:transparent!important}\nhtml[data-theme=light] #sfp-net{background:#f3f4f6}html[data-theme=ocean] #sfp-net{background:#061e32}html[data-theme=amoled] #sfp-net{background:#000}\n@media(max-width:600px){html body.sfp-auth{padding:20px 14px!important}html body.sfp-auth>:is(.card,.login-card,.signup-card,main,.forgot-card,.otp-card,.reset-card){padding:24px 20px!important}}\n\nhtml body.sfp-auth>:is(.card,.login-card,.signup-card,main,.forgot-card,.otp-card,.reset-card){background:color-mix(in srgb,var(--sf-panel) 85%,transparent)!important;border-color:var(--sf-border)!important;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px)}\n</style><style>html body.sfp-auth>:is(.card,.login-card,.signup-card,main,.forgot-card,.otp-card,.reset-card){background:color-mix(in srgb,var(--sf-panel) 88%,transparent)!important;border-color:color-mix(in srgb,var(--sf-gold) 42%,transparent)!important;box-shadow:0 24px 80px #0007,0 0 36px var(--sf-hover)!important;backdrop-filter:blur(10px)}html body.sfp-auth>:is(.card,.login-card,main):hover{border-color:var(--sf-gold)!important}</style>'

SFP_V2_BRAND = '<span class="sfp-v2-icon"><svg viewBox="0 0 48 48" width="40" height="40" aria-hidden="true" fill="none"><rect x="1" y="1" width="46" height="46" rx="12" fill="#b88b3a" fill-opacity=".10" stroke="currentColor" stroke-opacity=".42"/><circle cx="21" cy="21" r="13" stroke="currentColor" stroke-width="2"/><path d="M31 31L39 39" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/><path d="M15 17v11M21 12v15M27 10v12" stroke="currentColor" stroke-width="1.3"/><path d="M13 20h4v5h-4zM19 16h4v7h-4zM25 13h4v6h-4z" fill="currentColor"/></svg></span><span class="sfp-v2-copy"><span class="sfp-v2-word">stockfinder<em>pro</em></span><small>MARKET INTELLIGENCE<br class="sfp-v2-break"> &amp; ANALYTICS</small></span>'
SFP_V2_CSS = '<style id="sfp-brand-v2">.sfp-v2{display:inline-flex!important;align-items:center!important;gap:10px!important;text-decoration:none!important;white-space:normal!important;min-width:0;line-height:1.1!important;text-shadow:none!important;color:var(--strong-text,var(--sf-strong,#f4f6fa))!important}.sfp-v2-icon{display:grid!important;place-items:center;flex:0 0 40px;color:var(--primary,var(--sf-gold,#eab65c))!important;transition:filter .25s,transform .25s}.sfp-v2:hover .sfp-v2-icon{filter:drop-shadow(0 0 7px #eab65c88);transform:translateY(-1px)}.sfp-v2-copy{display:flex!important;flex-direction:column;min-width:0;text-align:left}.sfp-v2-word{font-family:\'Plus Jakarta Sans\',Inter,\'Segoe UI\',sans-serif!important;font-size:23px!important;font-weight:800!important;letter-spacing:-1px!important;color:var(--strong-text,var(--sf-strong,#f4f6fa))!important;white-space:nowrap}.sfp-v2-word em{font-style:normal;color:var(--primary,var(--sf-gold,#eab65c))!important}.sfp-v2-copy small{display:block!important;margin:5px 0 0!important;font-size:8px!important;line-height:1.35!important;letter-spacing:.65px!important;font-weight:700!important;color:var(--muted,var(--sf-text,#a1a9b7))!important;white-space:normal!important}.sfp-v2-break{display:none}.sfp-sidebar-brand.sfp-v2{padding:12px 2px 16px!important;border-bottom:1px solid var(--border)!important;gap:7px!important}.sfp-sidebar-brand .sfp-v2-word{font-size:19px!important}.sfp-sidebar-brand .sfp-v2-icon{flex-basis:34px}.sfp-sidebar-brand .sfp-v2-icon svg{width:34px;height:34px}.sfp-sidebar-brand .sfp-v2-break{display:block}.sfp-sidebar-brand #api-status{align-self:flex-start;margin-top:8px!important}.header{border-bottom:1px solid #b88b3a55!important;box-shadow:0 8px 30px #0003}.header .top{gap:16px}.header .nav a:not(.btn):hover{color:#eab65c!important}.sfp-ticker-brand{display:none!important}@media(max-width:768px){.sfp-ticker-brand{display:inline-flex!important;flex-shrink:0;padding:0 8px;gap:5px!important}.sfp-ticker-brand .sfp-v2-icon{flex-basis:25px}.sfp-ticker-brand svg{width:25px;height:25px}.sfp-ticker-brand .sfp-v2-word{font-size:14px!important}.sfp-ticker-brand small{display:none!important}.header .sfp-v2-word{font-size:20px!important}.header .sfp-v2-icon{flex-basis:34px}.header .sfp-v2-icon svg{width:34px;height:34px}}@media(prefers-reduced-motion:reduce){.sfp-v2-icon{transition:none!important}}</style>'
SFP_V2_PATTERN = '(<a\\b[^>]*class="(?:brand(?: sfp-sidebar-brand)?|logo|sfp-auth-logo|brand-signup)"[^>]*>)(.*?)(</a>)'

@app.after_request
def sfp_premium_brand(response):
    if response.mimetype != 'text/html' or response.is_streamed or response.direct_passthrough or 300 <= response.status_code < 400:
        return response
    html = response.get_data(as_text=True)
    if '</head>' not in html or 'id="sfp-brand-v2"' in html:
        return response
    def replace_brand(match):
        if not re.search(r'stockfinder', match.group(2), re.I):
            return match.group(0)
        opening = re.sub(r'class="([^"]+)"', lambda m: 'class="'+m.group(1)+' sfp-v2"', match.group(1))
        return opening + SFP_V2_BRAND + match.group(3)
    updated = re.sub(SFP_V2_PATTERN, replace_brand, html, flags=re.S)
    if updated != html:
        response.set_data(updated.replace('</head>', SFP_V2_CSS+'</head>', 1))
    return response

@app.after_request
def unify_secondary_page_theme(response):
    path=request.path
    if path == '/' and response.status_code == 200 and response.mimetype == 'text/html' and not response.is_streamed and not response.direct_passthrough:
        html = response.get_data(as_text=True)
        if '</head>' in html.lower() and '</body>' in html.lower() and 'id="sfp-net"' not in html:
            html = re.sub(r'<body\s*>', '<body class="sfp-landing">', html, count=1, flags=re.I)
            html = re.sub(r'</head>', lambda m: NET_EFFECT_CSS + m.group(0), html, count=1, flags=re.I)
            html = re.sub(r'</body>', lambda m: AUTH_MARKET_ART + m.group(0), html, count=1, flags=re.I)
            response.set_data(html)
        return response
    kind = ('account' if path in ('/account','/settings','/support') or path.startswith(('/account/','/settings/')) else 'policy' if path in ('/terms','/privacy','/refund-policy') else 'auth' if path in ('/login','/signup','/forgot-password','/verify-otp','/reset-password') else 'checkout' if path=='/checkout' else 'admin' if path=='/admin' or path.startswith('/admin/') else 'landing' if path=='/' else '')
    if not kind or response.is_streamed or response.direct_passthrough or response.mimetype!='text/html' or 300 <= response.status_code < 400:
        return response
    html=response.get_data(as_text=True)
    if '</head>' not in html.lower() or not re.search(r'<body\s*>',html,re.I): return response
    # Append after existing style rules without changing form scripts or routes.
    if 'id="sfp-shared-theme"' not in html:
        html=re.sub(r'</head>',lambda m:SHARED_PAGE_THEME+m.group(0),html,count=1,flags=re.I)
    html=re.sub(r'<body\s*>',lambda m:'<body class="sfp-'+kind+'">',html,count=1,flags=re.I)
    if kind == 'auth':
        html = re.sub(r'</head>', lambda m: AUTH_PREMIUM_CSS + NET_EFFECT_CSS + m.group(0), html, count=1, flags=re.I)
        if not re.search(r'<meta[^>]+name=["\']viewport["\']', html, re.I):
            html = re.sub(r'</head>', '<meta name="viewport" content="width=device-width,initial-scale=1">' + '</head>', html, count=1, flags=re.I)
        html = re.sub(r'</body>', lambda m: AUTH_MARKET_ART + m.group(0), html, count=1, flags=re.I)
    response.set_data(html)
    return response

@app.after_request
def _public_feed_response(response):
    if not request.path.startswith('/api/') or not response.is_json or response.is_streamed or response.direct_passthrough:
        return response
    raw=response.get_data()
    secret=UPSTOX_ACCESS_TOKEN
    if not re.search(rb'upstox|UDAPI[0-9]+|bearer |access_token|api_secret|client_secret',raw,re.I) and not (secret and secret.encode() in raw):
        return response
    if request.path.startswith('/api/brokers/') and is_admin(current_user()) and response.status_code<400:
        return response
    def scrub(x):
        if isinstance(x,list): return [scrub(t) for t in x]
        if isinstance(x,dict): return {k:scrub(v) for k,v in x.items() if not re.search(r'upstox|access_token|api_secret|client_secret',k,re.I)}
        if isinstance(x,str) and ((secret and secret in x) or re.search(r'upstox|UDAPI[0-9]+|bearer |access_token|client_secret|api_secret',x,re.I)):
            return '' if x.startswith(('http://','https://')) else 'Market data unavailable'
        return x
    response.set_data(app.json.dumps(scrub(response.get_json())))
    return response


@app.after_request
def prevent_auth_page_caching(response):
    # Avoid restoring a previous account or login screen from mobile browser cache.
    if request.path in ('/login', '/signup', '/logout', '/account', '/admin', '/terminal', '/checkout', '/') or request.path.startswith(('/account/', '/admin/')):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response

# Persistent invite-only access, independent of hostname.
@app.before_request
def restrict_private_access():
    path = request.path
    if path in ('/', '/plans', '/landing-hero.png', '/healthz', '/logout', '/sitemap.xml', '/robots.txt', '/favicon.png', '/terms', '/privacy', '/refund-policy'):
        return None
    if path in ('/account','/account/profile','/account/subscription','/account/billing') and is_admin(current_user()):
        return redirect(url_for('admin_console'))
    if path == '/checkout' and not access_setting('payments'):
        return 'Payments are temporarily disabled during private beta.', 503
    if path == '/api/payment/verify':
        # Preserve verification of previously created orders.
        pass
    if path in ('/login', '/signup', '/forgot-password', '/verify-otp', '/reset-password'):
        if request.method == 'POST' and path in ('/login', '/signup', '/forgot-password'):
            if not email_allowed(request.form.get('email', '')):
                if path == "/login" and access_setting("payments") and not session.get("selected_plan"):
                    return redirect(url_for("plans_page"))
                return render_template_string(LOGIN_PAGE_HTML if path == '/login' else (FORGOT_PASSWORD_HTML if path == '/forgot-password' else SIGNUP_PAGE_HTML), error=PRIVATE_MESSAGE), 403
        return None
    user = current_user()
    if user and not email_allowed(user.email):
        return jsonify(message=PRIVATE_MESSAGE), 403
    if not user and not access_setting('public') and path not in ('/admin/access', '/checkout'):
        if path.startswith('/api/'):
            return jsonify(message='Login required'), 401
        return redirect(url_for('login_page'))

ADMIN_CSS = '<style>@import url(\'https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600;700&display=swap\');*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 85% 8%,rgba(171,105,16,.10),transparent 42%),#05080d;color:#94a3b8;font:14px \'Plus Jakarta Sans\',sans-serif}a{color:#f39c12;text-decoration:none}.admin-side{position:fixed;inset:0 auto 0 0;width:260px;background:#06090f;border-right:1px solid #49351b;padding:24px 16px;overflow:auto}.logo{font:800 19px \'JetBrains Mono\',monospace;color:#f39c12;text-shadow:0 0 15px #805310}.admin-side small{display:block;margin:12px 0 28px;color:#64748b}.admin-side nav{display:grid;gap:8px}.admin-side nav a{padding:13px;border-radius:10px;color:#94a3b8;border:1px solid transparent}.admin-side nav a:hover,.admin-side nav a.active{background:#f39c121a;border-color:#f39c1250;color:#f39c12;box-shadow:0 0 20px #f39c1215}.wrap{margin-left:260px;padding:30px;min-width:0}.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:24px}.card,section{background:rgba(13,18,27,.88);border:1px solid #f39c122e;border-radius:12px;padding:20px;margin:16px 0;box-shadow:0 12px 30px #0005;scroll-margin-top:20px}.card:hover{border-color:#f39c1250}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.grid .card{margin:0}.value{font:700 25px \'JetBrains Mono\',monospace;color:white;margin-top:12px;overflow-wrap:anywhere}.label,.tag{font-size:12px;color:#f39c12;text-transform:uppercase;font-weight:700}h1,h2{color:#fff}h1{font-size:28px}h2{font-size:17px}p{line-height:1.7}.actions{display:flex;gap:10px;flex-wrap:wrap;margin:20px 0}.btn,button{display:inline-block;background:#f39c12;color:#030508;border:1px solid #f39c12;border-radius:8px;padding:10px 14px;font-weight:700;cursor:pointer}.btn.secondary{background:#f39c1210;color:#f39c12;border-color:#f39c1250}input,select{background:#080b11;color:#fff;border:1px solid #f39c1240;border-radius:8px;padding:10px;margin:5px;max-width:100%}table{border-collapse:collapse;width:100%;text-align:left;font:12px \'JetBrains Mono\',monospace}th,td{padding:13px 10px;border-bottom:1px solid #f39c1220}th{color:#f39c12;background:#0d121b}tr:hover td{background:#f39c120b}.table-wrap{overflow:auto}form{margin:8px 0} @media(max-width:1000px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:700px){.admin-side{position:static;width:100%;padding:16px}.admin-side nav{display:flex;overflow:auto}.admin-side nav a{white-space:nowrap}.admin-side small{margin:8px 0}.wrap{margin:0;padding:14px}.grid{gap:8px}.card,section{padding:12px}.value{font-size:18px}}</style><link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600;700&display=swap" rel="stylesheet"><style>\n:root{--bg:#080d16;--panel:#101a29;--sidebar-bg:#0a101b;--border:rgba(232,183,91,.16);--primary:#f6aa2a;--text:#c3d0d8;--muted:#93a5b1;--strong-text:#eef4f7;--input-bg:#0b1420;--th-bg:#172235;--hover-bg:rgba(232,183,91,.055);color-scheme:dark}\n:root[data-theme=light]{--bg:#f4f7fb;--panel:#fff;--sidebar-bg:#fff;--border:#dbe3ec;--primary:#92590b;--text:#374151;--muted:#64748b;--strong-text:#142235;--input-bg:#fff;--th-bg:#edf2f7;--hover-bg:#f1f5f9;color-scheme:light}\n:root[data-theme=ocean]{--bg:#071c2b;--panel:#0c2b41;--sidebar-bg:#071b2b;--border:#245571;--primary:#40caff;--text:#b5d5e8;--muted:#a2bfd1;--strong-text:#effaff;--input-bg:#0a2a43;--th-bg:#0c2c45;--hover-bg:#123c5b}\n:root[data-theme=amoled]{--bg:#000;--panel:#080808;--sidebar-bg:#000;--border:#2d2d2d;--primary:#ffb342;--text:#c4c4c4;--muted:#a5a5a5;--strong-text:#f5f5f5;--input-bg:#0b0b0b;--th-bg:#080808;--hover-bg:#171717}\nbody{background:radial-gradient(ellipse 70% 45% at 80% -10%,rgba(181,121,31,.105),transparent),var(--bg)!important;color:var(--text);font:14px \'Plus Jakarta Sans\',sans-serif;min-height:100vh}body:before{content:\'\';position:fixed;inset:0;pointer-events:none;background-image:linear-gradient(to right,var(--border) 1px,transparent 1px),linear-gradient(to bottom,var(--border) 1px,transparent 1px);background-size:48px 48px;opacity:.12;z-index:-1}html[data-theme] body{background:var(--bg)!important}h1,h2,h3,.value,.logo{color:var(--strong-text)}p,.muted,.label,.admin-side small{color:var(--muted)}a{color:var(--primary)}.admin-side{background:var(--sidebar-bg);border-color:var(--border)}.admin-side nav a{color:var(--muted);font-weight:600;min-height:43px;transition:all .2s}.admin-side nav a:hover,.admin-side nav a.active{background:var(--hover-bg);color:var(--primary);border-color:var(--primary);box-shadow:inset 3px 0 var(--primary)}.admin-side nav a:hover{transform:translateX(3px)}.card,section,.plan{background:var(--panel);border:1px solid var(--border);border-radius:13px;box-shadow:none;color:var(--text)}.card:hover,.plan:hover{border-color:var(--primary)}.grid .card{position:relative;overflow:hidden}.grid .card:before{content:\'\';position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--primary);opacity:.55}.label,th{font-size:11px;text-transform:uppercase;color:var(--muted)}th{background:var(--th-bg)}td,th{border-color:var(--border);font-family:\'JetBrains Mono\',monospace}tr:hover td{background:var(--hover-bg)}input,select,textarea{background:var(--input-bg);color:var(--strong-text);border:1px solid var(--border);border-radius:8px;padding:10px;font:inherit}input:focus,select:focus{outline:1px solid var(--primary)}.btn,button{background:var(--primary);color:var(--bg);border:1px solid var(--primary);font-family:inherit}.btn.secondary{background:var(--input-bg);color:var(--primary);border-color:var(--border)}.links a,.plan strong{color:var(--strong-text)}.plan .price,.logo b{color:var(--primary)}.logo{font:850 19px Inter,\'Segoe UI\',Arial,sans-serif;text-shadow:none;letter-spacing:-.7px}.logo em{color:var(--primary);font-style:normal}.logo .mark{color:var(--primary);margin-right:6px;font-size:23px}.logo .sub{display:block;font-size:8px;letter-spacing:.8px;color:var(--muted);margin-top:5px}.account-layout aside a[aria-current=page]{background:var(--hover-bg)!important;color:var(--primary);box-shadow:inset 3px 0 var(--primary)}.theme-choice{border-color:var(--border)!important}.theme-choice[aria-pressed=true]{outline-color:var(--primary)!important}body:has(.admin-side) .grid{grid-template-columns:repeat(5,minmax(0,1fr))}body:has(.admin-side) .top,body:has(.admin-side) .actions{display:none}body:has(.admin-side) .wrap{padding:20px clamp(14px,2.2vw,34px) 36px} @media(max-width:1200px){body:has(.admin-side) .grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:700px){.account-layout{grid-template-columns:1fr!important}.wrap{padding:14px!important}}@media(prefers-reduced-motion:reduce){*{transition:none!important}}\n</style><script>(function(){try{const t=localStorage.getItem(\'theme\');if([\'light\',\'ocean\',\'amoled\'].includes(t))document.documentElement.setAttribute(\'data-theme\',t);else document.documentElement.removeAttribute(\'data-theme\')}catch(e){}})();</script>'

def database_status(url, backup=False):
    if not url:
        return {'status': 'Not configured', 'last_backup': None}
    engine = None
    try:
        if url.startswith('postgres://'):
            url = 'postgresql+psycopg://' + url[len('postgres://'):]
        elif url.startswith('postgresql://'):
            url = 'postgresql+psycopg://' + url[len('postgresql://'):]
        engine = create_engine(url, poolclass=NullPool, connect_args={'connect_timeout': 5})
        with engine.connect() as conn:
            conn.execute(text('SELECT 1'))
            stamp = None
            if backup and conn.execute(text("SELECT to_regclass('sfp_backup_meta.status')")).scalar():
                stamp = conn.execute(text('SELECT completed_at FROM sfp_backup_meta.status WHERE id=1')).scalar()
            return {'status': 'Connected', 'last_backup': stamp}
    except Exception as exc:
        app.logger.warning('Database status check failed: %s', type(exc).__name__)
        return {'status': 'Unavailable', 'last_backup': None}
    finally:
        if engine is not None: engine.dispose()

@app.errorhandler(OperationalError)
@app.errorhandler(InterfaceError)
def database_unavailable(exc):
    try: db.session.rollback()
    except Exception: pass
    app.logger.warning('Database operation unavailable: %s', type(exc).__name__)
    if request.path.startswith('/api/'):
        return jsonify(message='Database temporarily unavailable. Check transaction status before retrying.'), 503
    return '<h1>StockFinderPro — temporary maintenance</h1><p>Database connection unavailable. Please try again later.</p>', 503

@app.route('/admin/database-health')
def admin_database_health():
    if not is_admin(current_user()): abort(403)
    primary = database_status(os.getenv('NEON_DATABASE_URL', '').strip())
    standby = database_status(os.getenv('AIVEN_DATABASE_URL', '').strip(), True)
    active = database_status(database_url) if database_url else {'status': 'Local SQLite'}
    return render_template_string('''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">{{css|safe}}</head><body><main style="max-width:850px;margin:auto;padding:20px"><a href="/admin#system">← System Health</a><h1>Database Recovery</h1><section><h2>Active database: {{active.status}}</h2><p>Configured provider: {{provider}}</p></section><section><h2>Neon: {{primary.status}}</h2><h2>Aiven: {{standby.status}}</h2><p>Last recorded backup: {{standby.last_backup or 'Not recorded'}}</p></section><section><h2>Manual recovery only</h2><p>Disable the GitHub backup workflow and wait for running jobs to finish before promoting Aiven. Stop application writes, verify backup freshness and reconcile payments before changing DATABASE_URL in Render. Do not resume Neon-to-Aiven backups while Aiven is active.</p></section></main></body></html>''', css=ADMIN_CSS, primary=primary, standby=standby, active=active, provider=('Neon' if '.neon.tech' in database_url else 'Aiven' if '.aivencloud.com' in database_url else 'Other / local'))

@app.route('/admin')
def admin_console():
    user = current_user()
    if not user: return redirect(url_for('login_page'))
    if not is_admin(user): abort(403)
    users = User.query.order_by(User.created_at.desc()).all()
    subs = Subscription.query.all()
    now = datetime.utcnow()
    sub_map = {r.user_id:r for r in subs}
    email_map = {u.id:u.email for u in users}
    active_count = sum(r.expires_at > now for r in subs)
    payments = Payment.query.order_by(Payment.created_at.desc()).all()
    active_ids = {r.user_id for r in DeviceLogin.query.filter(DeviceLogin.revoked == False, DeviceLogin.expires_at > datetime.utcnow()).all()}
    paid = [p for p in payments if p.status in ('paid','captured','success')]
    return render_template_string('''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Administrator Console</title>{{css|safe}}</head><body><aside class="admin-side"><a href="/admin/fo-sync">F&amp;O Sync</a><a class="logo" href="/admin"><span class="mark">⌕</span>stockfinder<em>pro</em><span class="sub">TRADING SCREENER &amp; ZONE ANALYSIS</span></a><small>ADMINISTRATOR / OWNER</small><nav>{% for label,href in [('Dashboard','/admin'),('User Management','/admin#users'),('Login Activity','/admin/login-activity'),('Access Management','/admin/access'),('Subscriptions','/admin#subscriptions'),('Payments','/admin#payments'),('System Health','/admin#system'),('Account Settings','/settings'),('Open Screener','/terminal'),('Logout','/logout')] %}<a href="{{href}}" {% if request.path == href %}class="active"{% endif %}>{{ {'Dashboard':'◈','User Management':'👥','Login Activity':'◷','Access Management':'🔐','Subscriptions':'▤','Payments':'₹','System Health':'⚙','Account Settings':'⚙','Open Screener':'📊','Logout':'↪'}.get(label,'') }} &nbsp; {{label}}</a>{% endfor %}</nav></aside><main class="wrap"><header class="top"><a class="logo" href="/admin">STOCKFINDER <b>PRO</b></a><a href="/logout">Logout</a></header><span class="tag">ADMINISTRATOR · OWNER</span><h1>Administrator Console</h1><p>{{user.email}} · Lifetime access · No subscription required</p><div class="actions"><a class="btn" href="/terminal">Open Screener</a><a class="btn secondary" href="/admin/access">Invite & Access Management</a><a class="btn secondary" href="/admin/login-activity">User Login Activity</a><a class="btn secondary" href="/settings">Account Settings</a></div><div class="grid">{% for label,value in metrics %}<section class="card"><div class="label">{{label}}</div><div class="value">{{value}}</div></section>{% endfor %}</div><section class="card" id="users"><h2>User Management</h2><div class="table-wrap"><table><tr><th>Email</th><th>Role</th><th>Access</th><th>Valid session</th><th>Registered (UTC)</th><th>Plan</th><th>Expiry (IST)</th><th>Subscription status</th></tr>{% for u in users %}<tr><td>{{u.email}}</td><td>{{'Owner' if admin(u) else 'User'}}</td><td>{{'Allowed' if allowed(u.email) else 'Restricted'}}</td><td>{{'Yes' if u.id in active_ids else 'No'}}</td><td>{{u.created_at}}</td>{% set sub=sub_map.get(u.id) %}<td>{{sub.plan|title if sub else '—'}}</td><td>{{ist(sub.expires_at) if sub else '—'}}</td><td>{{'Lifetime' if admin(u) else ('Active' if sub.expires_at>now else 'Expired') if sub else 'Not subscribed'}}</td></tr>{% endfor %}</table></div></section><section class="card" id="subscriptions"><h2>All subscriptions</h2><div class="table-wrap"><table><tr><th>Email</th><th>Plan</th><th>Expiry (IST)</th><th>Status</th></tr>{% for r in subs %}<tr><td>{{email_map.get(r.user_id,r.user_id)}}</td><td>{{r.plan}}</td><td>{{ist(r.expires_at)}}</td><td>{{"Active" if r.expires_at>now else "Expired"}}</td></tr>{% else %}<tr><td colspan="4">No paid subscriptions</td></tr>{% endfor %}</table></div></section><section class="card" id="payments"><h2>Payment history</h2><div class="table-wrap"><table><tr><th>Email</th><th>Plan</th><th>Amount</th><th>Status</th><th>Date (IST)</th></tr>{% for p in payments %}<tr><td>{{email_map.get(p.user_id,p.user_id)}}</td><td>{{p.plan}}</td><td>₹{{'%.2f'|format(p.amount_paise/100)}}</td><td>{{p.status}}</td><td>{{ist(p.created_at)}}</td></tr>{% else %}<tr><td colspan="5">No payments</td></tr>{% endfor %}</table></div></section><section class="card" id="system"><h2>System configuration</h2><p><a class="btn secondary" href="/admin/database-health">Database Health &amp; Recovery</a></p><p>Market feed: {{'Configured' if token else 'Missing'}} (connectivity not tested)</p><p>Resend: {{'Configured' if resend else 'Missing'}} · Telegram: {{'Configured' if telegram else 'Missing'}} (connectivity not tested)</p><p>Registration: {{'Public' if public else 'Invite only'}} · Payments: {{'Enabled' if pay else 'Disabled'}}</p><a href="/admin/access">Manage access settings</a></section></main><script>(function(){function view(){const ids=['users','subscriptions','payments','system'];const id=location.hash.slice(1);const selected=ids.includes(id);const grid=document.querySelector('main.wrap > .grid');if(!grid)return;grid.hidden=selected;grid.style.display=selected?'none':'';ids.forEach(k=>{const e=document.getElementById(k);if(e)e.hidden=selected&&k!==id});document.querySelectorAll('.admin-side nav a').forEach(a=>a.classList.toggle('active',a.getAttribute('href')==='/admin'+(selected?'#'+id:'')));}addEventListener('hashchange',view);view()})();</script></body></html>''',css=ADMIN_CSS,user=user,users=users,admin=is_admin,allowed=email_allowed,active_ids=active_ids,subs=subs,sub_map=sub_map,email_map=email_map,now=now,ist=lambda d:d.replace(tzinfo=timezone.utc).astimezone(pytz.timezone("Asia/Kolkata")).strftime("%d %b %Y %H:%M") if d else "—",payments=payments,token=bool(UPSTOX_ACCESS_TOKEN),resend=bool(os.getenv("RESEND_API_KEY") and os.getenv("RESEND_FROM_EMAIL")),telegram=tg_ready(),public=access_setting('public'),pay=access_setting('payments'),metrics=[('Registered users',len(users)),('Today’s logins (IST)',LoginActivity.query.filter(LoginActivity.login_at >= datetime.now(pytz.timezone('Asia/Kolkata')).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)).count()),('Users with valid sessions',len(active_ids)),('Active subscriptions',active_count),('Expired subscriptions',len(subs)-active_count),('Recorded paid revenue','₹{:,.2f}'.format(sum(p.amount_paise for p in paid)/100))])


def end_login_session(rec, reason):
    rec.revoked = True
    activity = db.session.get(LoginActivity, rec.id)
    if activity and not activity.ended_at:
        activity.ended_at = datetime.utcnow()
        activity.end_reason = reason


def login_ist(value):
    if not value: return 'Not recorded'
    return value.replace(tzinfo=timezone.utc).astimezone(pytz.timezone('Asia/Kolkata')).strftime('%d %b %Y %I:%M:%S %p')


@app.route('/admin/login-activity', methods=['GET','POST'])
def admin_login_activity():
    owner = current_user()
    if not owner: return redirect(url_for('login_page'))
    if not is_admin(owner): abort(403)
    if 'activity_csrf' not in session: session['activity_csrf'] = secrets.token_urlsafe(32)
    if request.method == 'POST':
        if not hmac.compare_digest(session['activity_csrf'], request.form.get('csrf','')): abort(403)
        rec = db.session.get(DeviceLogin, request.form.get('session_id',type=int)) if request.form.get('session_id',type=int) else None
        if not rec or rec.user_id == owner.id: abort(400)
        end_login_session(rec, 'Admin revoked')
        db.session.commit()
        return redirect(url_for('admin_login_activity'))
    q = db.session.query(DeviceLogin, User, LoginActivity).join(User, User.id == DeviceLogin.user_id).outerjoin(LoginActivity, LoginActivity.session_id == DeviceLogin.id)
    selected = request.args.get('day','')
    if selected:
        try: start = datetime.strptime(selected,'%Y-%m-%d') - timedelta(hours=5,minutes=30)
        except ValueError: abort(400)
        q = q.filter(LoginActivity.login_at >= start, LoginActivity.login_at < start+timedelta(days=1))
    rows=[]
    now=datetime.utcnow()
    ips = {r.session_id:r.address for r in LoginIP.query.all()}
    for rec,u,a in q.order_by(DeviceLogin.id.desc()).all():
        valid = not rec.revoked and rec.expires_at > now and email_allowed(u.email)
        status = 'Valid session' if valid else ('Revoked' if rec.revoked else ('Expired' if rec.expires_at <= now else 'Restricted'))
        rows.append(dict(id=rec.id,email=u.email,ip=ips.get(rec.id,'Not recorded'),login=login_ist(a.login_at if a else None),seen=login_ist(a.last_seen if a else None),end=login_ist(a.ended_at if a else None),reason=a.end_reason if a and a.end_reason else '',device=a.device if a else 'Not recorded',status=status,can_revoke=valid and u.id != owner.id))
    if request.args.get('format')=='csv':
        out=io.StringIO(); writer=csv.writer(out)
        writer.writerow(['Email','Login IST','Last request IST','Logout/revocation IST','Reason','Device','IP address','Status'])
        def safe(v):
            v=str(v); return "'"+v if v.lstrip().startswith(('=','+','-','@')) or v.startswith(('\t','\r','\n')) else v
        for r in rows: writer.writerow([safe(r[k]) for k in ('email','login','seen','end','reason','device','ip','status')])
        return app.response_class(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=login_activity.csv','Cache-Control':'no-store'})
    return render_template_string(LOGIN_ACTIVITY_HTML,css=ADMIN_CSS,rows=rows,day=selected,csrf=session['activity_csrf'],counts={r['email']:sum(x['email']==r['email'] and x['login']!='Not recorded' for x in rows) for r in rows})

LOGIN_ACTIVITY_HTML = """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Login Activity</title>{{css|safe}}<style>.table-wrap{overflow:auto}td{max-width:320px;overflow-wrap:anywhere}table{width:100%}form{margin:12px 0}</style></head><body><aside class="admin-side"><a class="logo" href="/admin"><span class="mark">⌕</span>stockfinder<em>pro</em><span class="sub">TRADING SCREENER &amp; ZONE ANALYSIS</span></a><small>ADMINISTRATOR / OWNER</small><nav>{% for label,href in [('Dashboard','/admin'),('User Management','/admin#users'),('Login Activity','/admin/login-activity'),('Access Management','/admin/access'),('Subscriptions','/admin#subscriptions'),('Payments','/admin#payments'),('System Health','/admin#system'),('Account Settings','/settings'),('Open Screener','/terminal'),('Logout','/logout')] %}<a href="{{href}}" {% if request.path == href %}class="active"{% endif %}>{{ {'Dashboard':'◈','User Management':'👥','Login Activity':'◷','Access Management':'🔐','Subscriptions':'▤','Payments':'₹','System Health':'⚙','Account Settings':'⚙','Open Screener':'📊','Logout':'↪'}.get(label,'') }} &nbsp; {{label}}</a>{% endfor %}</nav></aside><main class="wrap"><a href="/admin">← Administrator Console</a><h1>User Login Activity</h1><p>All times IST. Valid session does not mean currently online. Last request updates at most once per minute. Older sessions have no recorded login time.</p><form method="get"><label>Login date <input type="date" name="day" value="{{day}}"></label><button class="btn">Filter</button> <a href="/admin/login-activity">Clear</a> · <a href="{{url_for('admin_login_activity',day=day,format='csv')}}">Download CSV</a></form><section class="card"><h2>Sessions ({{rows|length}})</h2><div class="table-wrap"><table><thead><tr><th>Email</th><th>Login (IST)</th><th>Last request</th><th>Logout / revoked</th><th>Device / browser</th><th>IP address</th><th>Status</th><th>Recorded logins in view</th><th>Action</th></tr></thead><tbody>{% for r in rows %}<tr><td>{{r.email}}</td><td>{{r.login}}</td><td>{{r.seen}}</td><td>{{r.end}} {{r.reason}}</td><td>{{r.device}}</td><td>{{r.ip}}</td><td>{{r.status}}</td><td>{{counts[r.email]}}</td><td>{% if r.can_revoke %}<form method="post"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="session_id" value="{{r.id}}"><button class="btn secondary">Force logout</button></form>{% endif %}</td></tr>{% else %}<tr><td colspan="9">No sessions found</td></tr>{% endfor %}</tbody></table></div></section></main></body></html>"""

@app.route('/admin/access-status')
def access_status():
    return jsonify(admin=is_admin(current_user()))

@app.route('/admin/access', methods=['GET','POST'])
def manage_access():
    if not is_admin(current_user()):
        abort(403)
    if 'access_csrf' not in session:
        session['access_csrf'] = secrets.token_urlsafe(32)
    if request.method == 'POST':
        if not hmac.compare_digest(session['access_csrf'], request.form.get('csrf','')):
            abort(403)
        action = request.form.get('action')
        email = request.form.get('email','').strip().lower()
        if action in ('add','remove'):
            if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email) or len(email)>120:
                abort(400)
            row = db.session.get(InviteEmail,email)
            if not row:
                row = InviteEmail(email=email); db.session.add(row)
            row.allowed = action == 'add'
            if action == 'remove':
                u = User.query.filter_by(email=email).first()
                if u and not is_admin(u):
                    for rec in DeviceLogin.query.filter_by(user_id=u.id, revoked=False).all():
                        end_login_session(rec, 'Access removed')
        elif action in ('public','payments'):
            row = db.session.get(AccessSetting,action)
            if not row:
                row = AccessSetting(key=action); db.session.add(row)
            row.enabled = request.form.get('enabled') == '1'
        else: abort(400)
        db.session.commit()
        return redirect(url_for('manage_access'))
    emails = {e: True for e in INITIAL_INVITES}
    emails.update({r.email:r.allowed for r in InviteEmail.query.all()})
    return render_template_string('''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Access Management</title>{{css|safe}}</head><body><aside class="admin-side"><a class="logo" href="/admin"><span class="mark">⌕</span>stockfinder<em>pro</em><span class="sub">TRADING SCREENER &amp; ZONE ANALYSIS</span></a><small>ADMINISTRATOR / OWNER</small><nav>{% for label,href in [('Dashboard','/admin'),('User Management','/admin#users'),('Login Activity','/admin/login-activity'),('Access Management','/admin/access'),('Subscriptions','/admin#subscriptions'),('Payments','/admin#payments'),('System Health','/admin#system'),('Account Settings','/settings'),('Open Screener','/terminal'),('Logout','/logout')] %}<a href="{{href}}" {% if request.path == href %}class="active"{% endif %}>{{ {'Dashboard':'◈','User Management':'👥','Login Activity':'◷','Access Management':'🔐','Subscriptions':'▤','Payments':'₹','System Health':'⚙','Account Settings':'⚙','Open Screener':'📊','Logout':'↪'}.get(label,'') }} &nbsp; {{label}}</a>{% endfor %}</nav></aside><main class="wrap"><a href="/admin">← Administrator Console</a><h1>Access Management</h1><p>Private beta. Enable public access or payments only after permission is confirmed.</p><section>{% for key,label,enabled in settings %}<form method="post"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="action" value="{{key}}"><label>{{label}} <select name="enabled"><option value="0" {% if not enabled %}selected{% endif %}>Disabled</option><option value="1" {% if enabled %}selected{% endif %}>Enabled</option></select></label><button>Save</button></form><br>{% endfor %}</section><section><h2>Approve email</h2><form method="post"><input type="hidden" name="csrf" value="{{csrf}}"><input type="email" name="email" required><button name="action" value="add">Grant access</button></form></section><section><h2>Approved users</h2>{% for email,allowed in emails|dictsort %}<p>{{email}} — {{'Allowed' if allowed else 'Removed'}} <form method="post"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="email" value="{{email}}"><button name="action" value="{{'remove' if allowed else 'add'}}">{{'Remove' if allowed else 'Restore'}}</button></form></p>{% endfor %}</section></main></body></html>''', css=ADMIN_CSS, csrf=session['access_csrf'], emails=emails, settings=[('public','Public registration',access_setting('public')),('payments','Payments',access_setting('payments'))])

@app.before_request
def protect_market_apis():
    path = request.path

    if not path.startswith('/api/') or path.startswith('/api/payment/'):
        return None

    # Allow diagnostics only for local development, never on Render.
    local_hosts = {"localhost", "127.0.0.1", "::1"}

    is_local_dev = (
        os.getenv("LOCAL_DEV_SUBSCRIPTION", "0") == "1"
        and request.remote_addr in {"127.0.0.1", "::1"}
        and request.host.split(":")[0].strip("[]").lower() in local_hosts
    )

    if is_local_dev and path in {
        "/api/zone-regression",
        "/api/zone-debug"
    }:
        return None

    if (path in ('/api/zone-debug','/api/zone-regression','/api/brokers/connect/upstox','/api/brokers/callback/upstox')
            and not is_admin(current_user())):
        return jsonify(error='Not available'),404

    if not active_subscription(current_user()):
        return jsonify({
            "status": "error",
            "message": "Active subscription required. Please renew your plan.", "redirect": "/account/subscription"
        }), 403

@app.route('/checkout')
def checkout():
    plan = request.args.get('plan', '')
    if not plan: return redirect(url_for('subscription_details') if current_user() else url_for('login_page'))
    if plan not in PLAN_DETAILS: abort(400)
    if not current_user():
        session['selected_plan'] = plan
        return redirect(url_for('login_page', plan=plan))
    user = current_user()
    if active_subscription(user) and request.args.get('renew') != '1':
        return redirect(url_for('terminal_app'))
    if not RAZORPAY_KEY_ID or not RAZORPAY_KEY_SECRET:
        app.logger.error('Razorpay credentials missing: configure both RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET')
        return ('Payment setup is incomplete. Please contact support (Razorpay credentials missing).', 503)
    remember_checkout(user, plan)
    amount, _ = PLAN_DETAILS[plan]
    previous = Payment.query.filter_by(user_id=user.id, plan=plan, status='created', amount_paise=amount).order_by(Payment.id.desc()).first()
    if previous:
        try:
            r = requests.get('https://api.razorpay.com/v1/orders/'+previous.order_id, auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET), timeout=15)
            r.raise_for_status()
            order = r.json()
            if order.get('status') == 'paid':
                return 'Payment already received or awaiting confirmation. Please contact support before paying again.', 409
            if order.get('status') in ('created','attempted') and order.get('amount') == amount and order.get('currency') == 'INR' and order.get('amount_paid',0)==0:
                return render_template_string(CHECKOUT_HTML, key_id=RAZORPAY_KEY_ID, order_id=previous.order_id, amount=amount, plan=plan, email=user.email)
            return 'Previous payment needs review. Please contact support before retrying.', 409
        except Exception:
            return 'Unable to check your previous payment. Please retry later or contact support.', 503
    try:
        r = requests.post('https://api.razorpay.com/v1/orders',
            auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET),
            json={'amount':amount,'currency':'INR','receipt':f'u{user.id}_{int(time.time())}',
                  'notes':{'plan':plan,'user_id':str(user.id)}}, timeout=20)
    except requests.RequestException:
        app.logger.exception('Razorpay network error during order creation')
        return ('Payment gateway is temporarily unreachable. Please retry in a moment.', 502)
    if not r.ok:
        try:
            gateway_error = r.json().get('error', {})
            reason = str(gateway_error.get('description') or gateway_error.get('code') or 'Unknown gateway error')[:250]
        except (ValueError, AttributeError, TypeError):
            reason = 'Unexpected gateway response'
        app.logger.error('Razorpay order rejected: HTTP %s; reason=%s', r.status_code, reason)
        if r.status_code in (401, 403):
            return ('Razorpay authentication failed. Check that the configured Key ID and Secret belong to the same test/live mode.', 503)
        return ('Payment order could not be created: ' + reason, 502)
    try:
        order = r.json()
        order_id = order['id']
        payment = Payment(user_id=user.id, order_id=order_id,plan=plan,amount_paise=amount)
        db.session.add(payment)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception('Payment order created but local database save failed')
        return ('Payment order could not be saved. Please contact support.', 500)
    return render_template_string(CHECKOUT_HTML, key_id=RAZORPAY_KEY_ID,
        order_id=order['id'], amount=amount, plan=plan, email=current_user().email)

CHECKOUT_HTML = """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Secure Checkout - Stock Finder Pro</title><script src="https://checkout.razorpay.com/v1/checkout.js"></script>
<style>body{background:radial-gradient(ellipse at 75% 0%,#12352d,#070d12 60%);color:#eef4f7;font-family:Plus Jakarta Sans,Arial,sans-serif;text-align:center;padding:70px 16px;min-height:100vh}button{background:#f6aa2a;color:#101820;font-weight:800;border:0;border-radius:9px;padding:14px 24px;font-weight:bold;cursor:pointer}a{color:#ff9e0b}</style></head>
<body><h2>Stock Finder Pro</h2><p>Selected plan: {{plan|title}} — ₹{{'%.2f'|format(amount/100)}}</p>
<button id="pay">Open Razorpay Payment</button><p id="status"></p><p><a href="/account/subscription">Change plan</a></p>
<script>
const opts={key:{{key_id|tojson}},amount:{{amount|tojson}},currency:'INR',name:'Stock Finder Pro',
 description:{{(plan+' plan')|tojson}},order_id:{{order_id|tojson}},prefill:{email:{{email|tojson}}},
 handler:async function(response){document.getElementById('status').textContent='Verifying payment...';
 try{const r=await fetch('/api/payment/verify',{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify(response)});const data=await r.json();if(!r.ok)throw Error(data.message||'Verification failed');
 location.href=data.redirect||'/terminal';}catch(e){document.getElementById('status').textContent=e.message+' Please contact support if charged.';}},
 theme:{color:'#ff9e0b'}};
document.getElementById('pay').onclick=()=>new Razorpay(opts).open();
window.addEventListener('load',()=>{if(typeof Razorpay==='function')new Razorpay(opts).open();});
</script></body></html>"""

@app.route('/api/payment/verify', methods=['POST'])
def verify_payment():
    user=current_user()
    if not user: return jsonify({'message':'Login required'}),401
    data=request.get_json(silent=True) or {}
    order_id=data.get('razorpay_order_id','')
    payment_id=data.get('razorpay_payment_id','')
    signature=data.get('razorpay_signature','')
    payment=Payment.query.filter_by(order_id=order_id,user_id=user.id).first()
    if not payment or not all((order_id,payment_id,signature)):
        return jsonify({'message':'Unknown payment order'}),400
    digest=hmac.new(RAZORPAY_KEY_SECRET.encode(),f'{order_id}|{payment_id}'.encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(digest,signature):
        return jsonify({'message':'Invalid payment signature'}),400
    if payment.status == 'paid':
        return jsonify({'status':'success'}) if active_subscription(user) else (jsonify({'message':'Subscription unavailable'}),409)
    try:
        r=requests.get('https://api.razorpay.com/v1/payments/'+payment_id,
            auth=(RAZORPAY_KEY_ID,RAZORPAY_KEY_SECRET),timeout=15)
        r.raise_for_status(); gateway_payment=r.json()
    except Exception:
        app.logger.exception('Razorpay payment lookup failed')
        return jsonify({'message':'Could not confirm payment. Please retry.'}),502
    if (gateway_payment.get('status') != 'captured' or gateway_payment.get('order_id') != order_id
        or gateway_payment.get('amount') != payment.amount_paise or gateway_payment.get('currency') != 'INR'):
        return jsonify({'message':'Payment not captured or amount mismatch'}),409
    existing=Payment.query.filter_by(payment_id=payment_id).first()
    if existing and existing.id != payment.id:
        return jsonify({'message':'Payment already used'}),409
    sub=Subscription.query.filter_by(user_id=user.id).first()
    base=max(datetime.utcnow(),sub.expires_at) if sub else datetime.utcnow()
    expires=add_months(base,PLAN_DETAILS[payment.plan][1])
    if sub: sub.plan=payment.plan;sub.expires_at=expires
    else: db.session.add(Subscription(user_id=user.id,plan=payment.plan,expires_at=expires))
    payment.payment_id=payment_id;payment.status='paid'
    pending = db.session.get(PendingCheckout,user.id)
    if pending: db.session.delete(pending)
    db.session.commit()
    return jsonify({'status':'success','redirect':'/terminal'})

def _watch_state(value):
    # Read legacy comma-separated stars without modifying data on a GET.
    value=(value or '').strip()
    if value.startswith('{'):
        state=json.loads(value)
        if state.get('version')!=1 or state['active'] not in state['lists']:
            raise ValueError('Unknown watchlist format')
        return state
    symbols=list(dict.fromkeys(x.strip().upper() for x in value.split(',') if x.strip()))
    return {'version':1,'active':'main','lists':{'main':{'name':'My Watchlist','symbols':symbols}}}


def _watch_response(state):
    lists=state['lists']
    return jsonify(status='success',active=state['active'],
                   data=lists[state['active']]['symbols'],
                   lists=[dict(id=k,name=v['name'],count=len(v['symbols'])) for k,v in lists.items()])


_WATCH_MASTER_LOCK=threading.Lock()
def _watch_instruments():
    with _WATCH_MASTER_LOCK:
        master=ALL_NSE_EQ_MAP or load_all_upstox_instruments()
    stocks={sym:dict(symbol=sym,name=x.get('name') or sym,isin=x['inst_key'],
                     sector=TARGET_FO_SYMBOLS.get(sym,'NSE'),is_fo=sym in TARGET_FO_SYMBOLS)
            for sym,x in master.items() if re.fullmatch(r'[A-Z0-9&._~-]{1,50}',sym)}
    for _,members,_ in list(_INDEX_STATE.values()):
        for x in members:
            sym=x['symbol']
            stocks[sym]=dict(x,sector=TARGET_FO_SYMBOLS.get(sym) or x.get('sector') or 'NSE',is_fo=sym in TARGET_FO_SYMBOLS)
    stocks.update({x['symbol']:x for x in GLOBAL_MARKET_UNIVERSE})
    return stocks


@app.route('/api/watchlist/search')
def watchlist_search():
    if not current_user(): return jsonify(message='Unauthorized'),401
    q=request.args.get('q','').strip().upper()
    if not q or len(q)>100: return jsonify(data=[])
    stocks=_watch_instruments()
    matches=[x for sym,x in stocks.items() if q in sym or q in x['name'].upper()]
    matches.sort(key=lambda x:(x['symbol']!=q,not x['symbol'].startswith(q),not x['name'].upper().startswith(q),x['symbol']))
    return jsonify(data=[dict(symbol=x['symbol'],name=x['name']) for x in matches[:15]],partial=not bool(ALL_NSE_EQ_MAP))


@app.route('/api/watchlist/quotes')
def watchlist_quotes():
    user=current_user()
    if not user: return jsonify(message='Unauthorized'),401
    state=_watch_state(user.watchlist)
    key=request.args.get('id',state['active'])
    if key not in state['lists']: return jsonify(message='Watchlist unavailable'),404
    symbols=state['lists'][key]['symbols']
    stocks=_watch_instruments() if symbols else {}
    items=[stocks[x] for x in symbols if x in stocks]
    rows=_attach_quote_oi(_fetch_equity_quotes(instruments=items)) if items else []
    return jsonify(id=key,data=rows if isinstance(rows,list) else [])


@app.route("/api/watchlist", methods=["GET"])
def get_watchlist():
    user=current_user()
    if not user: return jsonify(status='error',message='Unauthorized'),401
    return _watch_response(_watch_state(user.watchlist))


@app.route("/api/watchlist/toggle", methods=["POST"])
@app.route("/api/watchlist/clear", methods=["POST"])
@app.route("/api/watchlist/create", methods=["POST"])
@app.route("/api/watchlist/rename", methods=["POST"])
@app.route("/api/watchlist/select", methods=["POST"])
@app.route("/api/watchlist/delete", methods=["POST"])
def toggle_watchlist():
    user=current_user()
    if not user: return jsonify(status='error', message='Unauthorized'),401
    if not request.is_json or request.headers.get('X-SFP-Watchlist')!='1':
        return jsonify(status='error',message='Invalid request'),400
    data=request.get_json(silent=True)
    if not isinstance(data,dict): return jsonify(status='error',message='Invalid request'),400
    action=request.path.rsplit('/',1)[-1]
    def invalid(message):
        db.session.rollback()
        return jsonify(status='error',message=message),400
    try:
        symbol=str(data.get('symbol','')).strip().upper()
        if action=='toggle' and data.get('manual') and data.get('saved') is True:
            if symbol not in _watch_instruments(): return invalid('Choose a valid NSE stock from the search results.')
        user=User.query.filter_by(id=user.id).populate_existing().with_for_update().first()
        state=_watch_state(user.watchlist)
        lists=state['lists']
        key=data.get('id',state['active'])
        if not isinstance(key,str) or key not in lists: return invalid('Watchlist changed. Reopen My Watchlist.')
        if action in ('create','rename'):
            name=data.get('name')
            if not isinstance(name,str) or not 1<=len(name.strip())<=60: return invalid('Enter a name of 1 to 60 characters.')
            name=name.strip()
            if any(v['name'].casefold()==name.casefold() and (action=='create' or k!=key) for k,v in lists.items()):
                return invalid('You already have a watchlist with this name.')
            if action=='create':
                key=secrets.token_hex(12)
                lists[key]={'name':name,'symbols':[]}
            else: lists[key]['name']=name
        elif action=='delete':
            if len(lists)==1: return invalid('Keep at least one watchlist.')
            del lists[key]
            key=next(iter(lists))
        elif action=='clear': lists[key]['symbols']=[]
        elif action=='toggle':
            symbols=lists[key]['symbols']
            if not re.fullmatch(r'[A-Z0-9&._~ -]{1,50}',symbol): return invalid('Invalid symbol')
            if data.get('saved') is True:
                if symbol not in symbols: symbols.append(symbol)
            elif data.get('saved') is False:
                if symbol in symbols: symbols.remove(symbol)
            else: return invalid('Invalid saved state')
        elif action!='select': return invalid('Invalid action')
        state['active']=key
        user.watchlist=json.dumps(state,ensure_ascii=False,separators=(',',':'))
        db.session.commit()
        return _watch_response(state)
    except Exception:
        db.session.rollback()
        app.logger.exception('Watchlist update failed')
        return jsonify(status='error',message='Watchlist update failed. Please retry.'),500

@app.route("/api/smart-orb", methods=["GET"])
def get_smart_orb():
    try:
        force_refresh = request.args.get("refresh", "0") == "1"
        if SMART_ORB_SIGNALS and not force_refresh:
            return jsonify({"status": "success", "timestamp": datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%H:%M:%S"), "data": SMART_ORB_SIGNALS})
        stocks = fetch_live_upstox_quotes("FO")
        if isinstance(stocks, dict) and "error" in stocks or not isinstance(stocks, list):
            return jsonify({"status": "success", "data": []})
        advances = sum(1 for s in stocks if s.get('pricePct', 0) > 0)
        declines = sum(1 for s in stocks if s.get('pricePct', 0) < 0)
        market_is_bullish = advances >= declines
        scored_stocks = []
        for stock in stocks:
            score, bias = 0, "NEUTRAL"
            price_pct, buildup, candle_tag, vol_multiplier = stock.get('pricePct', 0), stock.get('buildup', ''), stock.get('candleTag', ''), stock.get('volMultiplier', 1.0)
            if market_is_bullish:
                if candle_tag == 'OPEN=LOW': score += 40
                if buildup in ['Long Buildup', 'Short Covering']: score += 30
                if vol_multiplier >= 1.1: score += 20
                if price_pct > 0: score += 10
                if score >= 10: bias = "BULLISH_ORB"
            else:
                if candle_tag == 'OPEN=HIGH': score += 40
                if buildup in ['Short Buildup', 'Long Unwinding']: score += 30
                if vol_multiplier >= 1.1: score += 20
                if price_pct < 0: score += 10
                if score >= 10: bias = "BEARISH_ORB"
            if bias != "NEUTRAL":
                scored_stocks.append({
                    "symbol": stock["symbol"], "bias": bias, "score": score,
                    "ltp": stock["ltp"], "sector": stock["sector"],
                    "reason": f"Score: {score} | Tag: {candle_tag or 'N/A'} | Buildup: {buildup or 'N/A'} | Vol: {vol_multiplier}x"
                })
        scored_stocks.sort(key=lambda x: x['score'], reverse=True)
        if force_refresh:
            SMART_ORB_SIGNALS[:] = scored_stocks[:2]
        return jsonify({"status": "success", "timestamp": datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%H:%M:%S"), "data": scored_stocks[:2]})
    except Exception:
        return jsonify({"status": "success", "data": []})

ZONE_ALGORITHM_VERSION = 'v34_two_base_rbr'

def _zone_store_key(univ_key, tf):
    suffix = ''
    if univ_key == 'FO':
        suffix = ':' + hashlib.sha256(','.join(sorted(r['symbol'] for r in GLOBAL_MARKET_UNIVERSE)).encode()).hexdigest()[:12]
    if univ_key in _INDEX_FILES:
        suffix = ':' + _INDEX_STATE.get(univ_key,(0,[], 'pending'))[2]
    return f'{ZONE_ALGORITHM_VERSION}:{univ_key}:{tf}{suffix}'

ZONE_SCAN_LOCKS = {}
ZONE_SCAN_LOCKS_GUARD = threading.Lock()

# Progressive scan jobs: return immediately, stream completed batches via polling.
# Jobs are shared by all subscribers selecting the same universe/timeframe.
ZONE_JOBS = {}
ZONE_JOBS_LOCK = threading.RLock()
ZONE_JOB_TTL = 600
# Scans run before the user clicks; requests serve stored results immediately.
# Prewarm is opt-in on local Windows, so it does not spawn per Gunicorn worker.
ZONE_SEGMENTS = ('FO','NIFTY500','MIDCAP','SMALLCAP','TOTALMARKET')
PRECOMPUTE_UNIVERSES = tuple(dict.fromkeys(x.strip().upper() for x in
    os.getenv('SFP_PRECOMPUTE_UNIVERSES', ','.join(ZONE_SEGMENTS)).split(',')
    if x.strip().upper() in ZONE_SEGMENTS))
PRECOMPUTE_TIMEFRAMES = ('15minute', '125minute', 'day', 'week', 'month', 'quarter', 'halfyear')
PRECOMPUTE_REFRESH_SECONDS = int(os.getenv('SFP_PRECOMPUTE_REFRESH_SECONDS', '180'))
PRECOMPUTE_STOP = threading.Event()
PRECOMPUTE_THREAD = None

# Optional durable cache uses the existing zone_result_store table only.
# At most one compact complete snapshot per FO timeframe/completed period.
import base64
ZONE_INCOMPLETE_RETRY = 180
ZONE_DURABLE_MAX_BYTES = 256 * 1024
ZONE_DURABLE_READ_COOLDOWN = 600
ZONE_DURABLE_READ_AT = {}
ZONE_DURABLE_LOCK = threading.Lock()

def _durable_zone_enabled(univ_key, tf):
    return bool(database_url and univ_key == 'FO' and tf in _ZONE_LONG_TFS and os.getenv('SFP_DURABLE_ZONE_SNAPSHOTS','1') == '1')

def _zone_unpack_snapshot(value):
    if isinstance(value,list): return value,0  # backward-compatible local cache
    if isinstance(value,dict) and isinstance(value.get('data'),list):
        return value['data'],max(0,int(value.get('missing',0)))
    return None,0

def _zone_result_fresh(tf, stamp, missing=0, now=None):
    now=time.time() if now is None else now
    return _zone_snapshot_fresh(tf,stamp,now) and (not missing or now-stamp < ZONE_INCOMPLETE_RETRY)

def _stored_zone_snapshot(univ_key, tf):
    key = _zone_store_key(univ_key, tf)
    value, updated = _market_cache_read('zones', key)
    data,missing = _zone_unpack_snapshot(value)
    if data is not None: return data,updated,missing
    if not _durable_zone_enabled(univ_key, tf): return None,None,0
    with ZONE_DURABLE_LOCK:
        now = time.monotonic()
        if key in ZONE_DURABLE_READ_AT and now-ZONE_DURABLE_READ_AT[key] < ZONE_DURABLE_READ_COOLDOWN:
            return None,None,0
        ZONE_DURABLE_READ_AT[key] = now
    try:
        with app.app_context():
            with db.engine.connect() as conn:
                row = conn.execute(text('SELECT zones_json, updated_at FROM zone_result_store WHERE cache_key=:key AND length(zones_json)<=:lim'), {'key':'snap:'+key,'lim':ZONE_DURABLE_MAX_BYTES}).first()
        if not row or not row[0].startswith('gz1:'): return None,None,0
        encoded=row[0].split(':',2)[-1]
        with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded,validate=True))) as compressed:
            payload=compressed.read(16*1024*1024+1)
        if len(payload)>16*1024*1024: return None,None,0
        value=json.loads(payload)
        data,missing=_zone_unpack_snapshot(value)
        if data is None: return None,None,0
        updated=row[1] if isinstance(row[1],datetime) else datetime.fromisoformat(row[1])
        _market_cache_write('zones',key,{'data':data,'missing':missing},updated_at=updated)
        app.logger.warning('Restored compact zone snapshot %s/%s: %s zones, %s bytes, missing=%s',univ_key,tf,len(data),len(row[0]),missing)
        return data,updated,missing
    except Exception as exc:
        app.logger.warning('Durable zone snapshot read %s/%s: %s',univ_key,tf,type(exc).__name__)
        return None,None,0

def _persist_zone_snapshot(univ_key, tf, key, data, stamp, missing=0):
    if not _durable_zone_enabled(univ_key,tf): return
    try:
        raw=json.dumps({'data':data,'missing':missing},separators=(',',':')).encode('utf-8')
        if len(raw)>16*1024*1024: return
        packed='gz1:'+str(missing)+':'+base64.b64encode(gzip.compress(raw,compresslevel=3)).decode('ascii')
        if len(packed)>ZONE_DURABLE_MAX_BYTES:
            app.logger.warning('Zone snapshot %s/%s over compact limit; local only',univ_key,tf)
            return
        updated=datetime.fromtimestamp(stamp,timezone.utc).replace(tzinfo=None)
        with app.app_context():
            with db.engine.begin() as conn:
                remote_key='snap:'+key
                previous=conn.execute(text('SELECT updated_at, substr(zones_json,1,24) FROM zone_result_store WHERE cache_key=:key'),{'key':remote_key}).first()
                if previous is not None:
                    old_stamp,head=previous
                    if not isinstance(old_stamp,datetime): old_stamp=datetime.fromisoformat(old_stamp)
                    old_epoch=_zone_epoch(old_stamp)
                    old_parts=head.split(':',2)
                    old_missing=int(old_parts[1]) if len(old_parts)==3 and old_parts[1].isdigit() else 0
                    if old_epoch>=stamp: return
                    # At most one write per completed period, except an improved
                    # partial snapshot. A complete snapshot is not overwritten by
                    # poorer data within that period.
                    if _zone_snapshot_fresh(tf,old_epoch,stamp) and missing>=old_missing: return
                conn.execute(text('INSERT INTO zone_result_store(cache_key,zones_json,updated_at) VALUES(:key,:payload,:updated) ON CONFLICT(cache_key) DO UPDATE SET zones_json=excluded.zones_json,updated_at=excluded.updated_at WHERE zone_result_store.updated_at < excluded.updated_at'),{'key':remote_key,'payload':packed,'updated':updated})
        app.logger.warning('Persisted compact zone snapshot %s/%s: %s bytes; missing=%s',univ_key,tf,len(packed),missing)
    except Exception as exc:
        app.logger.warning('Durable zone snapshot write %s/%s: %s',univ_key,tf,type(exc).__name__)


def zone_universe(items):
    result = list(items)
    known = {x['symbol'] for x in result}
    for idx in MARKET_INDICES[:3]:
        if idx['symbol'] not in known:
            result.append(dict(idx, sector='Indices'))
    return result

def _segment_preview(name,tf,items,shared,allow_reuse):
    """Caller holds ZONE_JOBS_LOCK. Only match the same symbol AND exchange instrument.
    Previews are response-only. Never insert an incomplete segment into ZONE_CACHE.
    """
    wanted={r['symbol']:r for r in items}
    best={}
    # On restart the warm F&O snapshot can precede the first worker. Use
    # stored rows only for preview unless their recorded ID is available.
    with ZONE_CACHE_LOCK:
        saved=[(src,entry[tf]) for src,entry in ZONE_CACHE.items() if src!=name and entry.get(tf)]
    for src,rows in saved:
        # Never combine two copies of the same formation from different segments.
        existing=set(best)
        for z in rows:
            sym=z.get('symbol')
            if sym not in existing and sym in wanted and z.get('instrumentKey')==wanted[sym]['isin']:
                best.setdefault(sym,((False,0),[]))[1].append(z)
    for (source,interval),other in ZONE_JOBS.items():
        if interval!=tf or name==source or other.get('error') or not other.get('started'): continue
        members=other.get('members',{})
        seen=other.get('verifiedSymbols',set())
        failed=set(other.get('missingSymbols',()))
        stamp=other['started']
        current=_zone_snapshot_fresh(tf,stamp)
        matching={sym for sym in seen if sym in wanted and members.get(sym)==wanted[sym]['isin']}
        if not matching: continue
        groups=defaultdict(list)
        for z in other.get('data',()):
            if z['symbol'] in matching: groups[z['symbol']].append(z)
        for sym in matching:
            rows=groups[sym]
            verified=current and sym not in failed and not any(z.get('historyStale') for z in rows)
            rank=(verified,stamp)
            if sym not in best or rank>best[sym][0]: best[sym]=(rank,rows)
    preview=[]
    for sym,((verified,stamp),rows) in best.items():
        item=wanted[sym]
        identity=(item['isin'],sym)
        if verified and allow_reuse and (identity not in shared or shared[identity][0]<stamp):
            shared[identity]=(stamp,rows)
        preview.extend(dict(z,sector=item['sector'],historyStale=not verified) for z in rows)
    return preview


def _begin_zone_job(univ_key, tf, target_universe, force=False, shared=None):
    target_universe = zone_universe(target_universe)
    key = (univ_key, tf)
    with ZONE_JOBS_LOCK:
        job = ZONE_JOBS.get(key)
        if job and not job.get('done'):
            return False
        if not force and job:
            if job.get('missing') and time.time()-job.get('finished',0)<ZONE_INCOMPLETE_RETRY: return False
            if job.get('error') and time.time()-job.get('finished',job['started'])<60: return False
            if not job.get('error') and _zone_result_fresh(tf,job['started'],job.get('missing',0)): return False
        # If only a subset failed, reuse this job's verified results until
        # the next close. Manual Rescan still checks every instrument.
        if (not force and job and not job.get('error') and job.get('missingSymbols')
                and _zone_snapshot_fresh(tf,job['started'])
                and job.get('snapshotKey')==_zone_store_key(univ_key,tf)):
            if shared is None: shared={}
            by_symbol=defaultdict(list)
            for z in job.get('data',[]):
                if not z.get('historyStale'): by_symbol[z['symbol']].append(z)
            missing_set=set(job['missingSymbols'])
            for item in target_universe:
                symbol=item['symbol']
                if symbol not in missing_set and symbol in job.get('verifiedSymbols',()):
                    shared.setdefault((item['isin'],symbol),(job['started'],by_symbol[symbol]))
        if shared is None: shared={}
        preview=_segment_preview(univ_key,tf,target_universe,shared,not force)
        # Reuse complete matches first, then process uncached symbols.
        target_universe.sort(key=lambda x: (x['isin'],x['symbol']) not in shared)
        quotes = QUOTE_CACHE.get(univ_key, {})
        live_quotes = {x['symbol']: x['ltp'] for x in quotes.get('data', [])} if time.time()-quotes.get('last_updated',0)<90 else {}
        ZONE_JOBS[key] = {'started':time.time(),'snapshotKey':_zone_store_key(univ_key,tf),
                          'members':{x['symbol']:x['isin'] for x in target_universe},
                          'preview':preview,'completed':0,'total':len(target_universe),
                          'done':False,'data':[],'error':None,'verifiedSymbols':set()}
        threading.Thread(target=_zone_scan_background, args=(key,tf,list(target_universe),live_quotes,shared), daemon=True).start()
        return True

def _precompute_sweep():
    # One bounded worker pool, no fan-out of 35 simultaneous scans. A daily
    # check includes longer periods even when their latest close hasn't moved.
    segments={}
    for universe in PRECOMPUTE_UNIVERSES:
        if PRECOMPUTE_STOP.is_set(): return
        try:
            name,items=get_active_universe_list(universe)
            if items: segments[name]=items
        except Exception:
            app.logger.exception('Zone universe unavailable: %s',universe)
    now_ist=datetime.now(_ZONE_IST)
    intraday_first=zs.session(now_ist.date()) and (9,15)<=(now_ist.hour,now_ist.minute)<(15,32)
    order=(PRECOMPUTE_TIMEFRAMES if intraday_first else
           ('day','week','month','quarter','halfyear','15minute','125minute'))
    for tf in order:
        shared={}
        for name,items in segments.items():
            if PRECOMPUTE_STOP.is_set(): return
            with ZONE_CACHE_LOCK:
                entry=ZONE_CACHE.get(name,{})
                stamp=entry.get('last_updated',{}).get(tf,0)
                missing=entry.get('missing',{}).get(tf,0)
            if not stamp:
                rows,updated,count=_stored_zone_snapshot(name,tf)
                if rows is not None:
                    with ZONE_CACHE_LOCK:
                        entry=ZONE_CACHE.setdefault(name,{'last_updated':{}})
                        if tf not in entry:
                            entry[tf]=rows
                            entry['last_updated'][tf]=_zone_epoch(updated)
                            entry.setdefault('missing',{})[tf]=count
                        stamp=entry['last_updated'][tf]
                        missing=entry.get('missing',{}).get(tf,0)
            now=time.time()
            daily_due=(tf in _ZONE_LONG_TFS and stamp and
                       zs.expected(datetime.fromtimestamp(stamp,_ZONE_IST),'day') !=
                       zs.expected(datetime.fromtimestamp(now,_ZONE_IST),'day'))
            if not daily_due and _zone_result_fresh(tf,stamp,missing,now): continue
            _begin_zone_job(name,tf,items,force=bool(daily_due),shared=shared)
            while not PRECOMPUTE_STOP.wait(0.5):
                with ZONE_JOBS_LOCK:
                    job=ZONE_JOBS.get((name,tf))
                    if not job or job.get('done'): break


def _precompute_loop():
    while not PRECOMPUTE_STOP.is_set():
        try:
            _precompute_sweep()
        except Exception:
            app.logger.exception('Zone precompute sweep interrupted')
        PRECOMPUTE_STOP.wait(max(60,PRECOMPUTE_REFRESH_SECONDS))


def start_zone_precompute():
    global PRECOMPUTE_THREAD
    if PRECOMPUTE_THREAD and PRECOMPUTE_THREAD.is_alive(): return
    PRECOMPUTE_THREAD = threading.Thread(target=_precompute_loop, name='sfp-zone-precompute', daemon=True)
    PRECOMPUTE_THREAD.start()

def _zone_confirmation(value,tf):
    try: return zs.confirmation(value,tf)
    except (ValueError,TypeError,KeyError,OverflowError): return str(value or '')[:10]


def _zone_confirm_date(value,tf):
    return _zone_confirmation(value,tf)[:10]


def _sfp_zone_history_verified(instrument,tf,candles):
    if tf in ('15minute','125minute'):
        unit=15 if tf=='15minute' else 5
        key=f'{instrument}:zone-intraday:{unit}'
        with CANDLE_CACHE_LOCK:
            verified=bool(CANDLE_CACHE.metadata(key).get('verified'))
        # A complete final five-minute source bar alone does not prove the
        # assembled 125-minute candle actually exists.
        expected=zs.last_intraday_start(datetime.now(_ZONE_IST),tf)
        return verified and any(zs.local(c[0])==expected for c in reversed(candles or []))
    with CANDLE_CACHE_LOCK:
        meta=CANDLE_CACHE.metadata(f'{instrument}_{tf}_4y_v1')
    return _zone_snapshot_fresh(tf,meta.get('ts',0)) and _zone_has_period(candles,tf)


# Shared across all timeframes and universes. Submit a small rolling window
# per scan so a large universe cannot fill the queue ahead of a new scan.
_ZONE_WORKERS = max(1, int(os.getenv('SFP_ZONE_WORKERS', '1')))
_ZONE_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=_ZONE_WORKERS, thread_name_prefix='zone')

# Reserve one foreground lane for the most recently viewed segment. It
# shares the same history semaphore and backoff as background work.
_ZONE_FOCUS=(None,0)
_ZONE_VIEW_POOL=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix='zone-view')


def _zone_window(worker, items, key=None):
    items = iter(items)
    pending = {}
    while True:
        while len(pending) < _ZONE_WORKERS * 2:
            item = next(items, None)
            if item is None:
                break
            focus,until=_ZONE_FOCUS
            pool=_ZONE_VIEW_POOL if focus==key and time.monotonic()<until else _ZONE_POOL
            pending[pool.submit(worker, item)] = item
        if not pending:
            break
        done, _ = concurrent.futures.wait(pending, return_when=concurrent.futures.FIRST_COMPLETED)
        for future in done:
            yield future, pending.pop(future)

def _zone_scan_background(key, tf, target_universe, live_quotes, shared=None):
    started = time.time()
    app.logger.warning('Zone scan started %s: %s instruments pid=%s instance=%s', key, len(target_universe),os.getpid(),os.getenv('RENDER_INSTANCE_ID','local'))
    results = []
    missing_history = 0
    failed_symbols = set()
    stale_symbols_with_rows = set()
    univ_key = key[0]
    snapshot_key=_zone_store_key(univ_key,tf)
    def worker(item):
        try:
            # Share verified results only inside this timeframe sweep. Rebind
            # universe-specific sector/price metadata and never cross a close.
            identity=(item['isin'],item['symbol'])
            if shared is not None and identity in shared:
                scanned, rows=shared[identity]
                if _zone_snapshot_fresh(tf,scanned):
                    return [dict(z,sector=item['sector'],ltp=live_quotes.get(item['symbol'],z['ltp'])) for z in rows],True
            candles = fetch_historical_candles(item["isin"], tf)
            verified = _sfp_zone_history_verified(item['isin'],tf,candles)
            if candles is None or (not candles and not verified): return None,False
            if len(candles)<2: return [],verified
            ltp = live_quotes.get(item["symbol"], max(candles, key=lambda c: str(c[0]))[4] if candles else 0)
            zones = scan_four_institutional_zones(candles, ltp, item["symbol"], tf, apply_cmp_filter=False)
            ema_context = zone_ema20(candles, tf)
            return [{
            "symbol": item["symbol"], "instrumentKey":item['isin'], "sector": item["sector"], "ltp": ltp,
            "zonePriceSource": "quote_at_scan" if item["symbol"] in live_quotes else "historical_close",
            "pattern": z["pattern"], "continuationPattern": z.get("continuationPattern"), "bias": z["bias"], "proximal": z["proximal"], "distal": z["distal"],
            "entry": z["entry"], "stopLoss": z["stopLoss"], "risk": z["risk"], "riskPct": z["riskPct"],
            "target1R2": z["target1R2"], "target1R3": z["target1R3"],
            "strongZone": z.get("strongZone", False),
            "status": z["status"], "testCount": z.get("testCount", 0), "distancePct": z.get("distancePct"), "multiplier": z.get("multiplier", 1.0),
            "tvUrl": ({"NIFTY 50":"https://www.tradingview.com/chart/?symbol=NSE:NIFTY", "NIFTY BANK":"https://www.tradingview.com/chart/?symbol=NSE:BANKNIFTY", "SENSEX":"https://www.tradingview.com/chart/?symbol=BSE:SENSEX"}.get(item["symbol"], z["tvUrl"])), "brokerUrl": z["brokerUrl"], "timeframe": z["timeframe"],
            "baseCandles": z.get("baseCandles"), "exitCandles": z.get("exitCandles", 1),
            "zoneCandleDate": z.get("zoneCandleDate"), "zoneCandleOpen": z.get("zoneCandleOpen"),
            "zoneCandleHigh": z.get("zoneCandleHigh"), "zoneCandleLow": z.get("zoneCandleLow"),
            "zoneCandleClose": z.get("zoneCandleClose"),
            "exitCandleDate": z.get("exitCandleDate"),
            "incomingCandleDate": z.get("incomingCandleDate"),
            "zoneBoundarySource": z.get("zoneBoundarySource"),
            "historyStale": not verified, "confirmation": "Confirmed", "ema20": ema_context, "confirmedDate": _zone_confirm_date(z.get("exitCandleDate"),tf)
            } for z in zones],verified
        except Exception as exc:
            app.logger.exception("Zone worker %s/%s failed", tf, item.get("symbol"))
            return None,False


    try:
        # Controlled concurrency to reduce Upstox throttling. Publish partial results.
        for future, item in _zone_window(worker, target_universe, key):
            found = []
            try:
                found,verified = future.result()
                if shared is not None and verified:
                    identity=(item['isin'],item['symbol'])
                    if identity not in shared or not _zone_snapshot_fresh(tf,shared[identity][0]):
                        shared[identity]=(started,found)
                if not verified:
                    missing_history += 1
                    failed_symbols.add(item['symbol'])
                    if found: stale_symbols_with_rows.add(item['symbol'])
                if found: results.extend(found)
            except Exception as exc:
                missing_history+=1
                failed_symbols.add(item['symbol'])
                print('Zone worker error:', str(exc)[:180])
            reason=''
            if item['symbol'] in failed_symbols and tf in _ZONE_LONG_TFS:
                info=CANDLE_CACHE.metadata(f"{item['isin']}_{tf}_4y_v1")
                reason=info.get('feed_issue')
            with ZONE_JOBS_LOCK:
                job = ZONE_JOBS.get(key)
                if job:
                    job['completed'] += 1
                    if isinstance(reason,str) and reason: job['feedIssue']=reason
                    job['missing'] = missing_history
                    job['missingSymbols'] = sorted(failed_symbols)
                    if job['completed'] == 1 or job['completed'] % 25 == 0:
                        app.logger.warning('Zone scan %s: %s/%s completed; missing=%s; elapsed=%.1fs', key, job['completed'], job['total'], missing_history, time.time()-started)
                    if item['symbol'] not in failed_symbols or found:
                        job.setdefault('verifiedSymbols',set()).add(item['symbol'])
                    if found:
                        job['data'].extend(found)
        # Keep newly verified stocks even if other instruments fail. Only retain old
        # rows for failed instruments, explicitly marked stale; successful zero-zone
        # stocks replace their old rows too.
        with ZONE_CACHE_LOCK:
            old=list(ZONE_CACHE.get(univ_key,{}).get(tf,[]))
        if not old and failed_symbols:
            old,_,_=_stored_zone_snapshot(univ_key,tf)
            old=old or []
        if failed_symbols:
            with ZONE_JOBS_LOCK:
                preview=ZONE_JOBS.get(key,{}).get('preview',[])
            known={z['symbol'] for z in old}
            old=list(old)+[z for z in preview if z['symbol'] not in known]
        results.extend(dict(z,historyStale=True) for z in old if z.get('symbol') in failed_symbols and z.get('symbol') not in stale_symbols_with_rows)
        # Sort once at completion, after all stock requests finish.
        def cmp_distance(zone):
            cmp = float(zone.get("ltp") or 0)
            proximal = float(zone.get("proximal") or 0)
            distal = float(zone.get("distal") or 0)
            if cmp <= 0 or proximal <= 0 or distal <= 0:
                return float("inf")
            if min(proximal, distal) <= cmp <= max(proximal, distal):
                return 0.0
            if zone["bias"] == "DEMAND" and proximal <= cmp:
                return (cmp - proximal) / cmp * 100
            if zone["bias"] == "SUPPLY" and proximal >= cmp:
                return (proximal - cmp) / cmp * 100
            return float("inf")


        results.sort(key=lambda x: (cmp_distance(x), x.get('symbol', '')))
        if snapshot_key != _zone_store_key(univ_key,tf):
            with ZONE_JOBS_LOCK:
                if key in ZONE_JOBS: ZONE_JOBS[key].update(done=True,finished=time.time(),error='Stock universe changed during scan; reopen to refresh')
            return
        _market_cache_write('zones',snapshot_key,{'data':results,'missing':missing_history},updated_at=datetime.fromtimestamp(started,timezone.utc).replace(tzinfo=None))
        with ZONE_CACHE_LOCK:
            entry = ZONE_CACHE.setdefault(univ_key, {'last_updated': {}})
            entry[tf] = results
            entry['last_updated'][tf] = started
            entry.setdefault('missing',{})[tf]=missing_history
        with ZONE_JOBS_LOCK:
            if key in ZONE_JOBS:
                ZONE_JOBS[key].update(data=results, preview=[], done=True, finished=time.time(), completed=len(target_universe),missing=missing_history, missingSymbols=sorted(failed_symbols))
        print(f'Zone scan completed {univ_key}/{tf}: {len(results)} zones in {time.time()-started:.1f}s')
        _persist_zone_snapshot(univ_key,tf,snapshot_key,results,started,missing_history)
    except Exception as exc:
        print('Zone background scan failed:', repr(exc))
        with ZONE_JOBS_LOCK:
            if key in ZONE_JOBS:
                ZONE_JOBS[key].update(done=True, finished=time.time(), error='Scan failed; check Render logs')

# Gunicorn imports this module rather than executing __main__. Enable only with
# SFP_PRECOMPUTE=1 and ONE Gunicorn worker; otherwise each worker starts its own scans.


# Sector context is cached independently of stock scans.
SECTOR_ZONE_KEYS = {x:'NSE_INDEX|'+x for x in (
    'Nifty Bank','Nifty IT','Nifty Auto','Nifty Pharma','Nifty Metal','Nifty Energy',
    'Nifty FMCG','Nifty Chemicals','Nifty Realty','Nifty Healthcare Index','Nifty Consumer Durables')}
SECTOR_ZONE_KEYS['Fin Service'] = 'NSE_INDEX|Nifty Fin Service'

def _sector_label(value):
    return ' '.join(str(value or '').casefold().replace('&',' and ').split())

_SZ_ALIASES = {_sector_label(k):k for k in SECTOR_ZONE_KEYS}
_SZ_ALIASES.update({
    'automobile and auto components':'Nifty Auto','automobile':'Nifty Auto',
    'financial services':'Fin Service','nifty financial services':'Fin Service',
    'nifty fin service':'Fin Service','chemicals':'Nifty Chemicals',
    'information technology':'Nifty IT','fast moving consumer goods':'Nifty FMCG',
    'metals and mining':'Nifty Metal','realty':'Nifty Realty','banks':'Nifty Bank',
    'healthcare':'Nifty Healthcare Index','consumer durables':'Nifty Consumer Durables'
})

# Prefer the exact spelling supplied by the existing instrument master when available.
def _sector_instrument(sector):
    key=SECTOR_ZONE_KEYS[sector]
    return _SZ_INDEX_NAMES.get(_sector_label(key.split('|',1)[1]),key)

SZ_TFS = ('15minute','125minute','day','week','month','quarter','halfyear')
SZ_CACHE = {}
SZ_LOCK = threading.Lock()
SZ_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2)
def zone_ema20(candles, tf):
    now = datetime.now(pytz.timezone('Asia/Kolkata'))
    rows = sorted({str(c[0]):c for c in candles if len(c)>=5}.values(), key=lambda c:str(c[0]))
    if tf.endswith('minute'): rows = completed_zone_intraday(rows,int(tf[:-6]))
    elif tf in _ZONE_LONG_TFS:
        end=zs.expected(now,tf).isoformat()
        rows=[c for c in rows if str(c[0])[:10]<=end]
    if len(rows)<20: return {'state':'Unavailable'}
    ema=float(pd.Series([float(c[4]) for c in rows]).ewm(span=20,adjust=False).mean().iloc[-1])
    o,h,l,c=map(float,rows[-1][1:5]); tol=ema*.002
    state='Support' if l<=ema+tol and l>=ema-tol and c>ema and c>o else 'Resistance' if h>=ema-tol and h<=ema+tol and c<ema and c<o else 'Near EMA' if abs(c-ema)<=ema*.01 else 'No Retest'
    return {'state':state,'value':round(ema,2)}
def _sector_zone_task(sector,tf):
    try:
        rows=fetch_historical_candles(_sector_instrument(sector),tf)
        if not rows: raise ValueError('No history')
        price=float(max(rows,key=lambda c:str(c[0]))[4])
        zones=scan_four_institutional_zones(rows,price,sector,tf)
        selected=[]
        for bias in ('DEMAND','SUPPLY'):
            candidates=[z for z in zones if z['bias']==bias and int(z.get('testCount',0) or 0)<=1 and abs(price-float(z['proximal']))/price<=.02]
            if candidates: selected.append(dict(min(candidates,key=lambda z:abs(price-float(z['proximal']))),symbol=sector,timeframe=tf))
        result={'zones':selected,'ema':zone_ema20(rows,tf),'state':'ready'}
    except Exception as exc:
        app.logger.warning('Sector history unavailable %s %s: %s', sector, tf, type(exc).__name__)
        result={'state':'unavailable','zones':[]}
    with SZ_LOCK: SZ_CACHE[(sector,tf)]=(time.time(),result)
@app.route('/api/sector-zone-context')
def sector_zone_context():
    requested=request.args.getlist('sector') or request.args.get('sectors','').split(',')
    labels={x:_SZ_ALIASES.get(_sector_label(x)) for x in requested[:100] if x and len(x)<=100}
    priority=request.args.get('tf')
    order=sorted(SZ_TFS,key=lambda tf:tf!=priority)
    states={sector:{} for sector in labels.values() if sector}
    with SZ_LOCK:
        for tf in order:
            for sector in states:
                key=(sector,tf)
                old=SZ_CACHE.get(key)
                ttl=60 if old and old[1]['state']=='unavailable' else 600
                if not old or (old[1]['state']!='loading' and time.time()-old[0]>ttl):
                    old=(time.time(),{'state':'loading','zones':[]})
                    SZ_CACHE[key]=old
                    SZ_POOL.submit(_sector_zone_task,sector,tf)
                value=old[1]
                if value.get('ema',{}).get('state')=='Unavailable':
                    value=dict(value,reason='Insufficient completed candles')
                states[sector][tf]=dict(value,benchmark=sector)
    return jsonify({label:states.get(sector,{}) for label,sector in labels.items()})

def _zone_response_rows(rows, univ_key):
    quotes = QUOTE_CACHE.get(univ_key, {})
    stamp = float(quotes.get('last_updated') or 0)
    fresh = time.time()-stamp < 90
    prices = {r.get('symbol'): r.get('ltp') for r in quotes.get('data', [])} if fresh else {}
    output = []
    for z in rows:
        if int(z.get('testCount', 0) or 0) > 1:
            continue
        item = dict(z)
        if z.get('exitCandleDate') and z.get('timeframe'):
            item['confirmedAt']=_zone_confirmation(z['exitCandleDate'],str(z['timeframe']).lower())
            item['confirmedDate']=item['confirmedAt'][:10]
        try:
            live = float(prices.get(z.get('symbol')) or 0)
            cmp = live if math.isfinite(live) and live > 0 else float(z.get('ltp') or 0)
            p, d = float(z['proximal']), float(z['distal'])
            if math.isfinite(cmp) and cmp > 0:
                item['ltp'] = cmp
                item['distancePct'] = round(max(min(p,d)-cmp, cmp-max(p,d), 0)/cmp*100, 2)
                if live > 0 and math.isfinite(live):
                    item['zonePriceSource'] = 'live_quote_cache'
                    item['quoteTimestamp'] = stamp
                else:
                    item['zonePriceSource'] = 'last_known_price'
                item['inZone'] = min(p,d) <= cmp <= max(p,d)
        except (ValueError, TypeError, KeyError, OverflowError):
            pass
        output.append(item)
    output.sort(key=lambda z: (z.get('distancePct') if isinstance(z.get('distancePct'), (int,float)) else float('inf'), z.get('symbol','')))
    return output


@app.route('/api/zone-screener', methods=['GET'])
def zone_screener():
    global _ZONE_FOCUS
    tf = request.args.get('tf', 'day').lower()
    if tf not in ('day','week','month','quarter','halfyear','year','5minute','15minute','125minute','30minute','60minute'):
        tf = 'day'
    univ_key, target_universe = get_active_universe_list()
    if not target_universe:
        return jsonify(status='error', data=[], done=True, message='Index list unavailable. Retry in 30 seconds.' if univ_key in _INDEX_FILES else 'Stock universe unavailable. Check instrument master / FO sync.'), 503
    target_universe = zone_universe(target_universe)
    key = (univ_key, tf)
    force_refresh = request.args.get('refresh') == '1'
    if request.args.get('snapshot')!='1':
        _ZONE_FOCUS=(key,time.monotonic()+30)
    with ZONE_CACHE_LOCK:
        cache = ZONE_CACHE.setdefault(univ_key, {'last_updated': {}})
        cached = cache.get(tf)
        age = time.time() - cache['last_updated'].get(tf, 0)
        missing=cache.get('missing',{}).get(tf,0)
    # During a cold scan only send rows appended since the previous poll.
    # A different job or a final response always replaces the whole table.
    with ZONE_JOBS_LOCK:
        active = ZONE_JOBS.get(key)
        running = active and not active.get('done')
        same_job = active and request.args.get('scan') == str(active['started'])
    if cached is None and not running:
        persisted, updated_at, stored_missing = _stored_zone_snapshot(univ_key, tf)
        if persisted is not None:
            with ZONE_CACHE_LOCK:
                cache = ZONE_CACHE.setdefault(univ_key, {'last_updated': {}})
                if cache.get(tf) is None:
                    cache[tf] = persisted
                    cache['last_updated'][tf] = _zone_epoch(updated_at)
                    cache.setdefault('missing',{})[tf]=stored_missing
                cached = cache[tf]
                age = time.time() - cache['last_updated'].get(tf, 0)
                missing=cache.get('missing',{}).get(tf,0)
    if cached is not None:
        stale = not _zone_result_fresh(tf,time.time()-age,missing)
        if (force_refresh or (stale and not same_job)) and request.args.get('snapshot') != '1':
            _begin_zone_job(univ_key, tf, target_universe, force=force_refresh)
        with ZONE_JOBS_LOCK:
            job = ZONE_JOBS.get(key)
            refreshing = bool(job and not job.get('done'))
            completed = job['completed'] if refreshing else len(target_universe)
            error = job.get('error') if job and job.get('done') and stale else None
            # A progress-only request must match the current scan. Always
            # return full data on completion or if another scan took over.
            if refreshing and request.args.get('progress_only')=='1' and request.args.get('scan')==str(job['started']):
                return jsonify(status='success',data=[],append=True,scan=str(job['started']),
                               done=False,completed=completed,total=len(target_universe),
                               refreshing=True,stale=True,missing=missing,source='progress',
                               updatedAt=datetime.fromtimestamp(time.time()-age,timezone.utc).isoformat() if age<1e9 else None)
            # A retry for missing instruments does not invalidate other verified rows.
            expired=not _zone_snapshot_fresh(tf,time.time()-age)
            visible_rows=[dict(z,historyStale=True) for z in cached] if expired else cached
            if refreshing:
                verified=job.get('verifiedSymbols',set())
                pending=[z for z in visible_rows if z.get('symbol') not in verified]
                cached_symbols={z['symbol'] for z in pending}
                pending.extend(z for z in job.get('preview',[]) if z['symbol'] not in verified and z['symbol'] not in cached_symbols)
                visible_rows=list(job.get('data',[]))+pending
        return jsonify(status='success', data=_zone_response_rows(visible_rows, univ_key),
                       scan=str(job['started']) if refreshing else None, done=not refreshing, completed=completed, total=len(target_universe), source='memory',
                       feedIssue=job.get('feedIssue') if job else None,
                       stale=stale or refreshing, refreshing=refreshing, message=error, missing=job.get('missing',missing) if job else missing, missingSymbols=job.get('missingSymbols',[]) if job else [],
                       updatedAt=datetime.fromtimestamp(time.time()-age, timezone.utc).isoformat() if age < 1e9 else None)
    if request.args.get('snapshot') == '1':
        return jsonify(status='success', data=[], done=False, source='snapshot', completed=0, total=len(target_universe))
    _begin_zone_job(univ_key, tf, target_universe, force=force_refresh)
    with ZONE_JOBS_LOCK:
        job = ZONE_JOBS.get(key)
        if job:
            token = str(job['started'])
            if not job['done'] and job.get('preview'):
                # Replacement, not append. A verified zero-zone result also
                # removes any older preview for that stock.
                visible=list(job['data'])+[r for r in job['preview'] if r['symbol'] not in job['verifiedSymbols']]
                progress=dict(scan=token,offset=0,append=False,done=False,
                              completed=job['completed'],total=job['total'],source='preview',
                              missing=job.get('missing',0),missingSymbols=job.get('missingSymbols',[]),
                              stale=any(r.get('historyStale') for r in visible))
            else:
                visible=None
            offset = request.args.get('offset',0,type=int)
            if job['done'] or request.args.get('scan') != token or not 0 <= offset <= len(job['data']):
                offset = 0
            if visible is None:
                rows = job['data'][offset:]
                progress = dict(scan=token,offset=len(job['data']),append=bool(offset),
                                done=job['done'],completed=job['completed'],total=job['total'],
                                message=job.get('error'),missing=job.get('missing',0),
                                missingSymbols=job.get('missingSymbols',[]),source='scan')
            else:
                rows=visible
    if job:
        return jsonify(status='success', data=_zone_response_rows(rows,univ_key),feedIssue=job.get('feedIssue'), **progress)
    return jsonify(status='error', data=[], done=True, message='Scan could not start'), 503

@app.route('/api/zone-debug', methods=['GET'])
def zone_debug():
    """Authenticated single-symbol diagnostic, no secrets or API tokens exposed."""
    user = current_user()
    if not user:
        return jsonify(status='error', message='Login required'), 401
    if not active_subscription(user):
        return jsonify(status='error', message='Active subscription required'), 403
    symbol = request.args.get('symbol', 'COCHINSHIP').strip().upper()
    tf = request.args.get('tf', 'week').strip().lower()
    if tf not in ('day', 'week', 'month', 'quarter', 'halfyear'):
        return jsonify(status='error', message='Invalid timeframe'), 400
    universe_key, universe = get_active_universe_list(request.args.get('universe', 'FO'))
    item = next((x for x in universe if str(x.get('symbol', '')).strip().upper() == symbol), None)
    lookup_source = universe_key
    if not item:
        inst = load_all_upstox_instruments().get(symbol)
        if inst and inst.get('inst_key'):
            item = {'symbol': symbol, 'isin': inst['inst_key']}
            lookup_source = 'NSE instrument master'
    if not item:
        return jsonify(status='error', message='Symbol not found in universe or NSE instrument master', symbol=symbol, universe=universe_key, universeCount=len(universe)), 404
    candles = fetch_historical_candles(item['isin'], tf)
    if not candles:
        return jsonify(status='error', message='No historical candles returned'), 502
    ordered = sorted((c for c in candles if len(c) >= 5), key=lambda c: str(c[0]))
    ltp = float(request.args.get('ltp') or ordered[-1][4])
    zones = scan_four_institutional_zones(ordered, ltp, symbol, tf)
    # Report all price structure candidates without falsely labelling them as
    # confirmed supply/demand zones. This makes missed formations inspectable.
    candidates = []
    for i in range(len(ordered)-2):
        try:
            a, b, c = ordered[i:i+3]
            def strength(x):
                o,h,l,cl = map(float, (x[1],x[2],x[3],x[4]))
                return abs(cl-o)/max(h-l, 0.000001)
            a_down = float(a[4]) < float(a[1]); c_down = float(c[4]) < float(c[1])
            a_up = float(a[4]) > float(a[1]); c_up = float(c[4]) > float(c[1])
            if ((a_down and c_down) or (a_up and c_up)) and strength(a) >= 0.50 and strength(c) >= 0.55:
                candidates.append({'legIn':str(a[0]),'base':str(b[0]),'legOut':str(c[0]),
                                   'direction':'SUPPLY' if c_down else 'DEMAND',
                                   'baseHigh':float(b[2]),'baseLow':float(b[3]),
                                   'legInBodyRatio':round(strength(a),3),
                                   'legOutBodyRatio':round(strength(c),3),
                                   'note':'Candidate only; check base, departure, retests and invalidation'})
        except (ValueError,TypeError,IndexError):
            continue
    # Inspect every 1-2-base formation near a supplied reference, including rejected ones.
    # No reference price is ever used by the scanner to create or retain zones.
    rejection_trace = []
    for legin_idx in range(len(ordered) - 2):
        for base_count in (1, 2):
            exit_idx = legin_idx + base_count + 1
            if exit_idx >= len(ordered):
                continue
            trio = ordered[legin_idx:exit_idx + 1]
            try:
                def describe(x):
                    o,h,l,c = map(float, x[1:5]); span = h-l
                    return dict(date=str(x[0]), open=o, high=h, low=l, close=c,
                                body=round(abs(c-o), 4), bodyPct=round(100*abs(c-o)/span,2) if span>0 else 0)
                legin = describe(trio[0]); legout = describe(trio[-1]); bases = [describe(x) for x in trio[1:-1]]
                if legout['close'] <= legout['open']:
                    continue  # This reference trace focuses on demand formations.
                prox = max(max(x['open'],x['close']) for x in bases)
                dist = min(x['low'] for x in bases)
                reasons = []
                if round(legin['bodyPct']) < 70: reasons.append('LEG_IN_BODY_BELOW_70')
                if round(legout['bodyPct']) < 70: reasons.append('LEG_OUT_BODY_BELOW_70')
                if legout['body'] <= legin['body']: reasons.append('LEG_OUT_NOT_LARGER')
                if any(x['bodyPct'] > 40 or x['body'] > 0.40*legin['body'] for x in bases):
                    reasons.append('BASE_NOT_COMPACT')
                if legout['close'] <= max(x['high'] for x in bases): reasons.append('NO_BASE_BREAKOUT_CLOSE')
                if max(x['high'] for x in bases)-dist > max(legin['body'],legout['body']):
                    reasons.append('BASE_RANGE_TOO_WIDE')
                if base_count == 2 and legin['close'] > legin['open'] and not _two_base_rbr_clear(
                        legin['high'], max(x['high'] for x in bases), dist, legout['close']):
                    reasons.append('TWO_BASE_RBR_INSUFFICIENT_CLEARANCE')
                rejection_trace.append(dict(proximal=round(prox,2),distal=round(dist,2),
                                            legIn=legin,bases=bases,legOut=legout,
                                            rejectionReasons=reasons or ['CHECK_RETEST_OR_OTHER_FILTERS']))
            except (ValueError, TypeError, IndexError, ZeroDivisionError):
                continue
    try:
        ref_value = float(request.args.get('reference',''))
        rejection_trace.sort(key=lambda x: min(abs(x['proximal']-ref_value),abs(x['distal']-ref_value)))
    except ValueError:
        rejection_trace.sort(key=lambda x: x['legOut']['date'], reverse=True)
    rejection_trace = rejection_trace[:25]
    reference = request.args.get('reference', '').strip()
    reference_analysis = None
    if reference:
        try:
            ref_price = float(reference)
            nearby = sorted(zones, key=lambda z: min(abs(z['proximal']-ref_price), abs(z['distal']-ref_price)))[:8]
            reference_analysis = {'price': ref_price, 'nearestConfirmedZones': nearby}
        except ValueError:
            return jsonify(status='error', message='reference must be a number'), 400
    return jsonify(status='success',lookupSource=lookup_source,referenceAnalysis=reference_analysis,symbol=symbol,timeframe=tf,ltp=ltp,
                   candleCount=len(ordered),firstCandle=str(ordered[0][0]),
                   lastCandle=str(ordered[-1][0]),confirmedZones=zones,
                   recentCandles=ordered[-26:],historicalCandidates=candidates[-100:],rejectionTrace=rejection_trace,
                   note='Single-exit diagnostic candidates are not confirmed zones. Two-exit patterns are in confirmedZones. No levels are hardcoded.')

def _zone_v19_audit(candles, tf, expected_proximal=None, expected_distal=None):
    """Read-only formation audit; references rank results but NEVER affect detection."""
    ordered = sorted((c for c in candles if len(c) >= 5), key=lambda c: str(c[0]))
    now_ist = datetime.now(pytz.timezone('Asia/Kolkata'))
    if tf == 'month':
        ordered = [c for c in ordered if (pd.to_datetime(c[0]).year, pd.to_datetime(c[0]).month) < (now_ist.year, now_ist.month)]
    elif tf == 'week':
        monday = now_ist.date() - timedelta(days=now_ist.weekday())
        ordered = [c for c in ordered if pd.to_datetime(c[0]).date() < monday]
    def detail(c):
        o,h,l,cl = map(float, c[1:5])
        span=h-l
        return dict(date=str(c[0]), open=o, high=h, low=l, close=cl,
                    body=round(abs(cl-o),4), bodyPct=round(100*abs(cl-o)/span,2) if span>0 else 0,
                    valid=span>0 and l<=min(o,cl)<=max(o,cl)<=h)
    rows=[detail(c) for c in ordered]
    findings=[]
    for i in range(len(rows)-2):
        for n in (1,2):
            j=i+n+1
            if j>=len(rows): continue
            incoming=rows[i]; bases=rows[i+1:j]; outgoing=rows[j]
            if outgoing['close']<=outgoing['open']: continue
            proximal=max(max(b['open'],b['close']) for b in bases)
            distal=min(b['low'] for b in bases)
            reasons=[]
            if not incoming['valid'] or not outgoing['valid'] or not all(b['valid'] for b in bases): reasons.append('INVALID_OHLC')
            if round(incoming['bodyPct']) < 70: reasons.append('LEG_IN_BODY_BELOW_70')
            if round(outgoing['bodyPct']) < 70: reasons.append('LEG_OUT_BODY_BELOW_70')
            if outgoing['body']<=incoming['body']: reasons.append('LEG_OUT_NOT_LARGER')
            if any(b['bodyPct']>40 or b['body']>0.4*incoming['body'] for b in bases): reasons.append('BASE_NOT_COMPACT')
            if i>0 and rows[i]['bodyPct']<=40 and rows[i-1]['bodyPct']<=40: reasons.append('POSSIBLE_EXTENDED_BASE_BEFORE_LEGIN')
            if n==2 and i+3<len(rows) and rows[i+1]['bodyPct']<=40 and rows[i+2]['bodyPct']<=40 and rows[i+3]['bodyPct']<=40: reasons.append('MORE_THAN_TWO_BASES')
            base_high=max(b['high'] for b in bases)
            if outgoing['close']<=base_high: reasons.append('NO_BASE_BREAKOUT_CLOSE')
            if n == 2 and incoming['close'] > incoming['open'] and not _two_base_rbr_clear(
                    incoming['high'], base_high, distal, outgoing['close']):
                reasons.append('TWO_BASE_RBR_INSUFFICIENT_CLEARANCE')
            if base_high-distal>max(incoming['body'],outgoing['body']): reasons.append('BASE_RANGE_TOO_WIDE')
            if base_high-distal>0.70*outgoing['body']: reasons.append('IMPULSE_ORIGIN_BASE_TOO_WIDE')
            if outgoing['body']<1.30*(base_high-distal): reasons.append('IMPULSE_ORIGIN_DEPARTURE_TOO_SMALL')
            touched_count=0; was_touching=False; invalidated_at=None
            for later in rows[j+1:]:
                if later['close']<distal:
                    invalidated_at=later['date']; reasons.append('INVALIDATED_CLOSE_BELOW_DISTAL'); break
                touched=later['low']<=proximal and later['high']>=distal
                if touched and not was_touching: touched_count+=1
                was_touching=touched
            findings.append(dict(pattern='-'.join(['Rally' if incoming['close']>incoming['open'] else 'Drop'] + ['Base']*n + ['Rally']),
                proximal=round(proximal,2),distal=round(distal,2),baseCandles=n,
                legIn=incoming,base=bases,legOut=outgoing,rejectionReasons=reasons,
                testCount=touched_count,invalidatedAt=invalidated_at))
    if expected_proximal is not None and expected_distal is not None:
        findings.sort(key=lambda x: abs(x['proximal']-expected_proximal)+abs(x['distal']-expected_distal))
    else:
        findings.sort(key=lambda x: x['legOut']['date'], reverse=True)
    return dict(completedCandles=len(rows),nearestCandidates=findings[:12],
                note='Single-exit audit only; reasons describe candidate constraints, not proof of a valid zone. Reference prices only sort audit output.')

@app.route('/api/zone-regression', methods=['GET'])
def zone_regression():
    """Live diagnostics for reference formations."""
    user = current_user()

    if not user:
        return jsonify(
            status='error',
            message='Login required'
        ), 401

    # Allow regression testing on localhost only.
    local_hosts = {'localhost', '127.0.0.1', '::1'}
    is_local = (
        os.getenv('LOCAL_DEV_SUBSCRIPTION', '0') == '1'
        and request.remote_addr in {'127.0.0.1', '::1'}
        and request.host.split(':')[0].strip('[]').lower() in local_hosts
    )

    if not is_local and not active_subscription(user):
        return jsonify(
            status='error',
            message='Active subscription required'
        ), 403

    _, universe = get_active_universe_list('FO')
    by_symbol = {item['symbol']: item for item in universe}

    cases = [
        ('COCHINSHIP', 'week', 1106.10, 1016.20),
        ('INDHOTEL', 'month', 438.35, 416.90),
        ('INDHOTEL', 'week', None, None)
    ]

    report = []

    for symbol, tf, expected_proximal, expected_distal in cases:
        item = by_symbol.get(symbol)

        if not item:
            report.append(dict(
                symbol=symbol,
                timeframe=tf,
                error='Missing from FO universe'
            ))
            continue

        try:
            candles = fetch_historical_candles(item['isin'], tf)

            if not candles:
                report.append(dict(
                    symbol=symbol,
                    timeframe=tf,
                    error='No candles available'
                ))
                continue

            ordered = sorted(
                (c for c in candles if len(c) >= 5),
                key=lambda c: str(c[0])
            )

            ltp = float(ordered[-1][4])

            zones = scan_four_institutional_zones(
                ordered, ltp, symbol, tf
            )

            if expected_proximal is None:
                matches = [
                    z for z in zones
                    if z['bias'] == 'DEMAND'
                    and z.get('baseCandles') in (1, 2)
                ]
                nearest = matches[-12:]
            else:
                matches = [
                    z for z in zones
                    if z['bias'] == 'DEMAND'
                    and abs(z['proximal'] - expected_proximal)
                    <= max(2.0, expected_proximal * 0.01)
                    and abs(z['distal'] - expected_distal)
                    <= max(2.0, expected_distal * 0.01)
                ]

                nearest = sorted(
                    (z for z in zones if z['bias'] == 'DEMAND'),
                    key=lambda z:
                    abs(z['proximal'] - expected_proximal)
                    + abs(z['distal'] - expected_distal)
                )[:5]

            audit = _zone_v19_audit(ordered, tf, expected_proximal, expected_distal)
            report.append(dict(
                audit=audit,
                symbol=symbol,
                timeframe=tf,
                candles=len(ordered),
                firstCandle=str(ordered[0][0]),
                lastCandle=str(ordered[-1][0]),
                reference=dict(
                    proximal=expected_proximal,
                    distal=expected_distal
                ),
                referenceMatched=(
                    bool(matches)
                    if expected_proximal is not None else None
                ),
                patternCounts={
                    p: sum(z['pattern'] == p for z in zones)
                    for p in sorted({z['pattern'] for z in zones})
                },
                matches=matches,
                nearestDemandZones=nearest,
                totalZones=len(zones)
            ))

        except Exception as exc:
            report.append(dict(
                symbol=symbol,
                timeframe=tf,
                error=type(exc).__name__ + ': ' + str(exc)[:160]
            ))

    return jsonify(
        status='success',
        algorithmVersion=ZONE_ALGORITHM_VERSION,
        auditVersion='v19_diagnostic',
        results=report,
        note='Reference prices used only to test matches; never to generate zones.'
    )

@app.route('/api/zone-recent')
def zone_recent():
    # This overview reads memory only. Opening a cell uses the regular scanner.
    now=datetime.now(_ZONE_IST)
    today=now.date().isoformat()
    week=(now.date()-timedelta(days=6)).isoformat()
    month=(now.date()-timedelta(days=29)).isoformat()
    summary={}
    for name in ZONE_SEGMENTS:
        cells=summary[name]={}
        for tf in PRECOMPUTE_TIMEFRAMES:
            with ZONE_CACHE_LOCK:
                entry=ZONE_CACHE.get(name,{})
                rows=entry.get(tf)
                stamp=entry.get('last_updated',{}).get(tf,0)
                missing=entry.get('missing',{}).get(tf,0)
            with ZONE_JOBS_LOCK:
                job=ZONE_JOBS.get((name,tf))
                scanning=bool(job and not job['done'])
                total=job.get('total',0) if job else 0
                completed=job.get('completed',0) if job else 0
                if scanning:
                    previous=rows if rows and _zone_snapshot_fresh(tf,stamp,now.timestamp()) else []
                    known=job.get('verifiedSymbols',set())
                    rows=list(job['data'])+[z for z in previous if z.get('symbol') not in known]
                    stamp=job['started']
                    missing=job.get('missing',0)
            if rows is None:
                cells[tf]=None
                continue
            dates=[z.get('confirmedDate','') or '' for z in rows
                   if not z.get('historyStale') and int(z.get('testCount') or 0)<=1]
            dates=[d for d in dates if d and d<=today]
            latest=max(dates,default=None)
            cells[tf]=dict(today=dates.count(today),week=sum(d>=week for d in dates),
                           month=sum(d>=month for d in dates),latest=latest,
                           latestCount=dates.count(latest),scanning=scanning,missing=missing,
                           checked=completed,total=total,
                           unavailable=bool(not scanning and missing and not dates and
                                            (not total or missing>=total)),
                           stale=not _zone_snapshot_fresh(tf,stamp,now.timestamp()))
    return jsonify(summary=summary,day=today,scheduled=list(PRECOMPUTE_UNIVERSES)
                   if PRECOMPUTE_THREAD and PRECOMPUTE_THREAD.is_alive() else [])


@app.route('/api/zone-cache-status', methods=['GET'])
def zone_cache_status():
    # Used by local testing to confirm each timeframe is precomputed.
    universe = request.args.get('universe', 'FO').upper()
    if universe not in ('FO','NIFTY500','MIDCAP','SMALLCAP','TOTALMARKET'):
        return jsonify(status='error', message='Unknown universe'), 400
    output = {}
    for tf in PRECOMPUTE_TIMEFRAMES:
        with ZONE_CACHE_LOCK:
            entry = ZONE_CACHE.get(universe, {})
            rows = entry.get(tf)
            stamp = entry.get('last_updated', {}).get(tf, 0)
            missing=entry.get('missing',{}).get(tf,0)
        if rows is not None:
            updated = datetime.fromtimestamp(stamp, timezone.utc) if stamp else None
        else:
            rows, updated, missing = _stored_zone_snapshot(universe, tf)
        with ZONE_JOBS_LOCK:
            job = ZONE_JOBS.get((universe, tf))
            progress = {'completed':job['completed'], 'total':job['total'], 'running':not job['done']} if job else None
        # Preserve 'ready' for older clients. It only means a snapshot exists.
        current=rows is not None and _zone_snapshot_fresh(tf,_zone_epoch(updated))
        running=bool(progress and progress['running'])
        fresh=bool(current and not missing and not running and not (job and job.get('error')))
        state=('scanning' if running else 'error' if job and job.get('error') else
               'pending' if rows is None else 'saved' if not current else
               'partial' if missing else 'current')
        output[tf] = {'ready':rows is not None, 'fresh':fresh, 'state':state,
                      'zones':len(rows) if rows is not None else 0,
                      'updatedAt':updated.isoformat() if updated else None, 'scan':progress, 'missing':missing}
    return jsonify(status='success', universe=universe, timeframes=output)


# ---- Intraday Pullback Scanner: sector-confirmed, no future candles ----
PULLBACK_LOCK = threading.RLock()
PULLBACK_JOBS = {}
PULLBACK_TTL = 180
PULLBACK_STALE_SECONDS = 150
PULLBACK_IST = pytz.timezone('Asia/Kolkata')
# Use only actual exchange indices. Unmapped/custom sectors are intentionally excluded.
PULLBACK_SECTOR_INDICES = {
    'Nifty Bank':'Nifty Bank', 'Nifty IT':'Nifty IT', 'Nifty Auto':'Nifty Auto',
    'Nifty Pharma':'Nifty Pharma', 'Nifty Metal':'Nifty Metal',
    'Nifty Energy':'Nifty Energy', 'Nifty FMCG':'Nifty FMCG',
    'Fin Service':'Nifty Fin Service',
}

def _pb_candles(key, unit, days=1, diagnostic=False):
    if not UPSTOX_ACCESS_TOKEN:
        if diagnostic: raise RuntimeError('UPSTOX_ACCESS_TOKEN is not configured')
        return []
    url = ('https://api.upstox.com/v3/historical-candle/intraday/'
           + urllib.parse.quote(key, safe='') + '/minutes/' + str(unit))
    try:
        with HISTORY_API_SLOTS:
            response = HTTP_SESSION.get(url, headers={'Accept':'application/json',
                'Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN}, timeout=(5,13))
        if response.status_code != 200:
            if diagnostic:
                try: detail = response.json().get('message') or response.json().get('errors') or response.text[:200]
                except ValueError: detail = response.text[:200]
                raise RuntimeError('Upstox intraday HTTP %s: %s' % (response.status_code, detail))
            return []
        candles = response.json().get('data',{}).get('candles',[])
        if not candles:
            today=datetime.now(PULLBACK_IST).date()
            history_url=('https://api.upstox.com/v3/historical-candle/'+urllib.parse.quote(key,safe='')+'/minutes/'+str(unit)+'/'+str(today)+'/'+str(today))
            with HISTORY_API_SLOTS:
                response=HTTP_SESSION.get(history_url,headers={'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN},timeout=(5,13))
            if response.status_code!=200:
                if diagnostic: raise RuntimeError('Upstox historical HTTP %s' % response.status_code)
                return []
            candles=response.json().get('data',{}).get('candles',[])
        return sorted([c for c in candles if isinstance(c, (list, tuple)) and len(c)>=6],key=lambda c:str(c[0]))
    except (ValueError, KeyError, requests.RequestException) as exc:
        if diagnostic: raise RuntimeError('Upstox intraday request failed: %s' % type(exc).__name__) from exc
        return []

def _pb_frame(candles,unit):
    if not candles: return pd.DataFrame()
    try:
        f=pd.DataFrame(candles,columns=['ts','open','high','low','close','volume']+['oi']*(len(candles[0])-6))
        f=f.iloc[:,:6].copy()
        f['ts']=pd.to_datetime(f['ts'],utc=True).dt.tz_convert(PULLBACK_IST)
        for col in ['open','high','low','close','volume']: f[col]=pd.to_numeric(f[col],errors='coerce')
        f=f.dropna().sort_values('ts').drop_duplicates('ts')
        now=datetime.now(PULLBACK_IST)
        f=f[(f.ts.dt.time>=datetime.strptime('09:15','%H:%M').time()) & (f.ts.dt.time<datetime.strptime('15:30','%H:%M').time())]
        f=f[f.ts.dt.date<=now.date()]
        if not f.empty: f=f[f.ts.dt.date==f.ts.dt.date.max()]
        f=f[f.ts+pd.to_timedelta(unit,unit='m')<=pd.Timestamp(now)]
        return f.reset_index(drop=True)
    except (ValueError,TypeError,KeyError): return pd.DataFrame()

def _pb_trend(frame):
    if len(frame)<8: return 0
    c=frame.close
    fast=c.ewm(span=9,adjust=False).mean()
    slow=c.ewm(span=20,adjust=False).mean()
    vwap=( ((frame.high+frame.low+frame.close)/3)*frame.volume ).cumsum()/frame.volume.cumsum().replace(0,np.nan)
    # NSE index candles often have zero volume. VWAP is undefined for indices;
    # use price-only trend confirmation rather than rejecting every sector.
    if not np.isfinite(vwap.iloc[-1]):
        vwap = (frame.high + frame.low + frame.close) / 3
        vwap = vwap.expanding().mean()
    last=float(c.iloc[-1]); prev=float(c.iloc[-4])
    if last>float(vwap.iloc[-1]) and fast.iloc[-1]>slow.iloc[-1] and last>prev: return 1
    if last<float(vwap.iloc[-1]) and fast.iloc[-1]<slow.iloc[-1] and last<prev: return -1
    return 0

def _pb_index_trend(frame):
    """Classify actual index price direction without requiring index VWAP/volume.

    A neutral result remains possible for genuinely mixed or flat trends.
    """
    if len(frame) < 8:
        return 0
    close = frame.close.astype(float)
    ema9 = close.ewm(span=9, adjust=False).mean()
    ema20 = close.ewm(span=20, adjust=False).mean()
    last = float(close.iloc[-1])
    recent = float(close.iloc[-4])
    spread = (float(ema9.iloc[-1]) - float(ema20.iloc[-1])) / max(abs(last), 1e-9)
    slope = (last - recent) / max(abs(recent), 1e-9)
    # Both EMA alignment and recent price direction must agree.
    if spread > 0.00005 and slope > 0:
        return 1
    if spread < -0.00005 and slope < 0:
        return -1
    return 0

def _pb_daily_levels(key):
    # Prior completed daily candle and completed-day EMA (never use today's unfinished candle).
    now=datetime.now(PULLBACK_IST).date()
    start=now-timedelta(days=100)
    url=('https://api.upstox.com/v3/historical-candle/'
         +urllib.parse.quote(key,safe='')+'/days/1/'+str(now)+'/'+str(start))
    try:
        with HISTORY_API_SLOTS:
            response=HTTP_SESSION.get(url,headers={'Accept':'application/json',
                 'Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN},timeout=(5,13))
        candles=response.json().get('data',{}).get('candles',[]) if response.status_code==200 else []
    except (requests.RequestException,ValueError,KeyError):candles=[]
    data=[]
    for c in candles:
        try:
            dt=pd.to_datetime(c[0],utc=True).tz_convert(PULLBACK_IST).date()
            if dt<now: data.append((dt,float(c[2]),float(c[3]),float(c[4])))
        except (ValueError,TypeError,IndexError): pass
    data=sorted(data,key=lambda a:a[0])
    if len(data)<21:return None
    closes=pd.Series([r[3] for r in data])
    return {'pdh':data[-1][1],'pdl':data[-1][2],
            'ema20':float(closes.ewm(span=20,adjust=False).mean().iloc[-1])}

def _pb_reaction(frame,level,name):
    if level is None or len(frame)<2:return 'Unavailable'
    a=frame.iloc[-2]; b=frame.iloc[-1]
    tolerance=max(level*.002,1e-6)
    touched=min(abs(float(a.low)-level),abs(float(a.high)-level),abs(float(b.low)-level),abs(float(b.high)-level))<=tolerance or (float(b.low)<=level<=float(b.high))
    if b.close>level and a.close<=level and b.close>b.open:return name+' Breakout'
    if b.close<level and a.close>=level and b.close<b.open:return name+' Breakdown'
    if touched and b.close>level and b.close>b.open:return name+' Support Holding'
    if touched and b.close<level and b.close<b.open:return name+' Resistance Rejection'
    if abs(float(b.close)-level)/level<=.005:return 'Near '+name
    return 'Above '+name if b.close>level else 'Below '+name

def _pb_swing_patterns(f):
    """Completed OHLC bars only; wick crossing of prior impulse extreme."""
    n=len(f); found=[]
    for d in (1,-1):
        # Normalize bearish prices so both directions share identical rules.
        hi=(f.high if d==1 else -f.low).to_numpy(); lo=(f.low if d==1 else -f.high).to_numpy()
        op=(d*f.open).to_numpy(); cl=(d*f.close).to_numpy()
        for peak_i in range(2,n-2):
            peak=hi[peak_i]
            for length in range(3,9):
                start=peak_i-length+1
                if start<0: continue
                origin=min(lo[start:peak_i+1]); move=peak-origin
                if move<=0 or peak<max(hi[start:peak_i+1]): continue
                typical=float(np.median(hi[max(0,start-10):peak_i+1]-lo[max(0,start-10):peak_i+1]))
                if move<max(2.5*typical,.003*abs(origin)): continue
                if cl[peak_i]-op[start]<.55*move or sum(cl[start:peak_i+1]>op[start:peak_i+1])<max(2,length//2): continue
                for j in range(peak_i+3,min(n,peak_i+11)):
                    if hi[j]<=peak: continue
                    if max(hi[peak_i+1:j])>peak: break
                    extreme=min(lo[peak_i+1:j]); depth=(peak-extreme)/move
                    if not .15<=depth<=.55 or extreme<=origin: break
                    if lo[j]<=extreme or cl[j]<=op[j]: break
                    if cl[j]<peak-.15*move: break
                    found.append((j,d,peak*d,extreme*d,depth,j-peak_i-1,peak_i))
                    break
    # One event per direction and breakout candle; overlapping windows are not separate pullbacks.
    unique={}
    for event in found:
        k=(event[0],event[1]); old=unique.get(k)
        if old is None or event[6]>old[6]: unique[k]=event
    return sorted(unique.values())


def _pb_scan_stock(item, tf, market, sector):
    f=_pb_frame(_pb_candles(item['isin'],tf,diagnostic=True),tf)
    if len(f)<6: return None,'insufficient_stock_candles'
    events=_pb_swing_patterns(f)
    if not events: return None,'no_swing_breakout'
    valid=[]
    for event in events:
        j,d,trigger,stop,depth,count,peak_i=event
        valid.append(event)
    if not valid: return None,'expired_or_invalidated'
    j,d,trigger,stop,depth,count,peak_i=valid[-1]
    name=item.get('sector','General'); sf=sector.get(name,{})
    c,h,l,v=f.close,f.high,f.low,f.volume
    vw=((h+l+c)/3*v).cumsum()/v.cumsum().replace(0,np.nan)
    level=float(vw.iloc[j]); ratio=float(v.iloc[j]/max(1,v.iloc[max(0,j-10):j].mean()))
    alignment='Aligned' if market==d and sf.get('trend')==d else 'Mixed / unavailable'
    risk=abs(trigger-stop); target=trigger+d*1.5*risk
    later=f.iloc[j+1:]
    state='TRIGGERED'
    for bar in later.itertuples():
        if (d==1 and bar.low<=stop) or (d==-1 and bar.high>=stop):
            state='STOP HIT'; break
        if (d==1 and bar.high>=target) or (d==-1 and bar.low<=target):
            state='TARGET HIT'; break
    number=sum(1 for e in events if e[1]==d and e[0]<=j)
    return {'symbol':item['symbol'],'sector':name,'direction':'Bullish' if d==1 else 'Bearish',
        'state':state,'sessionDate':str(f.ts.iloc[j].date()),'time':(f.ts.iloc[j]+pd.Timedelta(minutes=tf)).strftime('%I:%M %p'),
        'momentum':'Strong' if ratio>=1.2 else 'Moderate','vwap':('Above VWAP' if c.iloc[j]>level else 'Below VWAP') if np.isfinite(level) else 'Unavailable',
        'sectorChange':round(sf.get('change',0),2),'marketChange':round(sf.get('market_change',0),2),
        'ltp':round(float(c.iloc[-1]),2),'volumeRatio':round(ratio,2),'pattern':'Swing Pullback','alignment':alignment,
        'pullbackCandles':count,'pullbackNumber':number,'depth':round(depth*100,1),'triggerPrice':round(trigger,2),
        'stopPrice':round(stop,2),'targetPrice':round(target,2)},'qualified'

def _pb_worker(tf):
    key=str(tf)
    try:
        # A true sector index is mandatory; never substitute a custom bucket's average.
        with PULLBACK_LOCK: PULLBACK_JOBS[key]['stage']='Loading NIFTY 50 index'
        market_f=_pb_frame(_pb_candles('NSE_INDEX|Nifty 50',tf),tf)
        # Index feed is optional confluence; never block stock pattern scanning.
        market=_pb_index_trend(market_f)
        # Sideways (0) is valid: scan both directions with matching sector and stock trends.
        market_change=(float(market_f.close.iloc[-1])/float(market_f.open.iloc[0])-1)*100 if len(market_f) else 0
        sectors={}
        sector_diagnostics=[]
        with PULLBACK_LOCK: PULLBACK_JOBS[key]['stage']='Checking sector indices'
        for label,index in PULLBACK_SECTOR_INDICES.items():
            f=_pb_frame(_pb_candles('NSE_INDEX|'+index,tf),tf)
            trend=_pb_index_trend(f)
            if trend and len(f):
                sectors[label]={'trend':trend,'change':(float(f.close.iloc[-1])/float(f.open.iloc[0])-1)*100,'market_change':market_change}
            else:
                sector_diagnostics.append('%s: %s completed candles, trend=%s' % (label,len(f),trend))
        universe=GLOBAL_MARKET_UNIVERSE
        with PULLBACK_LOCK:
            PULLBACK_JOBS[key]['diagnostics']={'universe':len(universe),'sectorsAvailable':len(sectors),'sectorDetails':sector_diagnostics,'rejections':{},'qualified':0}
        with PULLBACK_LOCK:
            PULLBACK_JOBS[key]['stage']='Scanning eligible stocks'
            PULLBACK_JOBS[key]['total']=len(universe)
        if not universe: raise ValueError('FO universe is empty. Check instrument loading.')
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            futures={pool.submit(_pb_scan_stock,s,tf,market,sectors):s for s in universe}
            for future in concurrent.futures.as_completed(futures):
                try:
                    result, reason=future.result()
                    with PULLBACK_LOCK:
                        counts=PULLBACK_JOBS[key]['diagnostics']['rejections']
                        if result:
                            PULLBACK_JOBS[key]['data'].append(result)
                            PULLBACK_JOBS[key]['diagnostics']['qualified']+=1
                        else: counts[reason]=counts.get(reason,0)+1
                except Exception as exc:
                    app.logger.warning('Pullback symbol %s failed: %s', futures[future].get('symbol'),type(exc).__name__)
                    with PULLBACK_LOCK:
                        counts=PULLBACK_JOBS[key]['diagnostics']['rejections']
                        reason=str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
                        reason=reason.split(':')[0][:100]
                        counts[reason]=counts.get(reason,0)+1
                with PULLBACK_LOCK:
                    PULLBACK_JOBS[key]['completed']+=1
                    PULLBACK_JOBS[key]['updated']=time.time()
        with PULLBACK_LOCK:
            PULLBACK_JOBS[key]['data'].sort(key=lambda s:(s['state']!='TRIGGERED',s['momentum']!='Strong',s['symbol']))
    except Exception as exc:
        with PULLBACK_LOCK:PULLBACK_JOBS[key]['message']=str(exc)
    finally:
        with PULLBACK_LOCK:
            PULLBACK_JOBS[key]['done']=True
            PULLBACK_JOBS[key]['stage']='Finished'
            PULLBACK_JOBS[key]['updated']=time.time()

@app.route('/api/pullback-scanner',methods=['GET'])
def pullback_scanner():
    user=current_user()
    if not user:return jsonify(status='error',message='Login required'),401
    if not active_subscription(user):return jsonify(status='error',message='Active subscription required'),403
    try:tf=int(request.args.get('tf','5'))
    except ValueError:return jsonify(status='error',message='Invalid timeframe'),400
    if tf not in (5,15):return jsonify(status='error',message='Timeframe must be 5 or 15'),400
    key=str(tf)
    refresh=request.args.get('refresh')=='1'
    with PULLBACK_LOCK:
        job=PULLBACK_JOBS.get(key)
        stale=bool(job and not job['done'] and time.time()-job['updated']>PULLBACK_STALE_SECONDS)
        if stale:
            job['done']=True
            job['message']='Scanner timed out. Please retry.'
        if not job or (job['done'] and (refresh or time.time()-job['updated']>PULLBACK_TTL)):
            job={'data':[],'completed':0,'total':0,'stage':'Starting scan','done':False,'updated':time.time(),'message':None,'diagnostics':{}}
            PULLBACK_JOBS[key]=job
            threading.Thread(target=_pb_worker,args=(tf,),daemon=True).start()
        return jsonify(status='success',data=list(job['data']),completed=job['completed'],
                       total=job.get('total',0),stage=job.get('stage','Starting scan'),
                       done=job['done'],message=job['message'],timeframe=tf,diagnostics=job.get('diagnostics',{}))



# ================= STOCK NEWS (UPSTOX API) =================
# 5-second cache is shared between logged-in visitors in this Flask process.
STOCK_NEWS_CACHE = {}
STOCK_NEWS_LOCK = threading.RLock()
STOCK_NEWS_TTL = 5

def _news_instrument_key(symbol):
    record = ALL_NSE_EQ_MAP.get(symbol) or {}
    return record.get("inst_key") or (FO_INSTRUMENT_MAP.get(symbol) if "FO_INSTRUMENT_MAP" in globals() else None)

def _upstox_news_batch(symbols):
    keys = {symbol: _news_instrument_key(symbol) for symbol in symbols}
    keys = {symbol: key for symbol, key in keys.items() if isinstance(key, str) and key.startswith("NSE_EQ|")}
    if not keys:
        return {symbol: [] for symbol in symbols}
    token = os.getenv("UPSTOX_ANALYTICS_TOKEN", "").strip() or UPSTOX_ACCESS_TOKEN
    response = HTTP_SESSION.get("https://api.upstox.com/v2/news", params={
        "category": "instrument_keys", "instrument_keys": ",".join(dict.fromkeys(keys.values())),
        "page_number": 1, "page_size": 100
    }, headers={"Accept":"application/json", "Authorization":"Bearer " + token}, timeout=(4, 12))
    response.raise_for_status()
    payload = response.json()
    if payload.get("status") != "success" or not isinstance(payload.get("data"), dict):
        raise ValueError("Upstox news returned an invalid response")
    result = {}
    for symbol in symbols:
        raw = payload["data"].get(keys.get(symbol), [])
        items = []
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict):
                continue
            # Reject items explicitly tagged to a different listed company.
            tagged = item.get("instrument_key") or item.get("instrumentKey")
            if tagged and tagged != keys.get(symbol):
                continue
            tagged_list = item.get("instrument_keys")
            if isinstance(tagged_list, list) and tagged_list and keys.get(symbol) not in tagged_list:
                continue
            url = item.get("article_link", "")
            if not isinstance(url, str) or not url.startswith("https://"):
                continue
            if 'upstox' in urllib.parse.unquote(url).lower(): continue
            published_ms = item.get("published_time")
            try:
                published = datetime.fromtimestamp(int(published_ms) / 1000, tz=timezone.utc).isoformat()
            except (ValueError, TypeError, OverflowError):
                published = None
            items.append({"title": str(item.get("heading") or ""), "url": url,
                          "source": "Market news", "summary": str(item.get("summary") or ""),
                          "publishedAt": published, "publishedTime": published_ms})
        items.sort(key=lambda x: x.get("publishedTime") or 0, reverse=True)
        result[symbol] = items[:20]
    return result

def _news_cached_batch(symbols):
    now = time.monotonic()
    with STOCK_NEWS_LOCK:
        missing = [symbol for symbol in symbols if symbol not in STOCK_NEWS_CACHE or
                   now - STOCK_NEWS_CACHE[symbol]["time"] >= STOCK_NEWS_TTL]
    # A request may contain up to 30 instruments (Upstox limit).
    if missing:
        fresh = _upstox_news_batch(missing)
        with STOCK_NEWS_LOCK:
            for symbol in missing:
                STOCK_NEWS_CACHE[symbol] = {"time": time.monotonic(), "news": fresh.get(symbol, [])}
    with STOCK_NEWS_LOCK:
        return {symbol: list(STOCK_NEWS_CACHE.get(symbol, {}).get("news", [])) for symbol in symbols}

@app.route("/api/stock-news-status", methods=["GET"])
def stock_news_status():
    user = current_user()
    if not user:
        return jsonify(status="error", message="Login required"), 401
    if not active_subscription(user):
        return jsonify(status="error", message="Active subscription required"), 403
    raw = request.args.get("symbols", "")
    symbols = list(dict.fromkeys(x.strip().upper() for x in raw.split(",") if x.strip()))
    if not symbols or len(symbols) > 30 or any(not re.fullmatch(r"[A-Z0-9&.-]{1,24}", x) for x in symbols):
        return jsonify(status="error", message="Supply 1-30 valid symbols"), 400
    try:
        news = _news_cached_batch(symbols)
    except (requests.RequestException, ValueError) as exc:
        app.logger.warning("Upstox news status error: %s", exc)
        return jsonify(status="unavailable", message="News temporarily unavailable"), 503
    return jsonify(status="success", pollSeconds=5,
                   hasNews={s: bool(news[s]) for s in symbols},
                   latest={s: (news[s][0].get("publishedAt") if news[s] else None) for s in symbols})

@app.route("/api/stock-news", methods=["GET"])
def stock_news():
    user = current_user()
    if not user:
        return jsonify(status="error", message="Login required"), 401
    if not active_subscription(user):
        return jsonify(status="error", message="Active subscription required"), 403
    symbol = request.args.get("symbol", "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9&.-]{1,24}", symbol):
        return jsonify(status="error", message="Invalid symbol"), 400
    try:
        items = _news_cached_batch([symbol])[symbol]
    except (requests.RequestException, ValueError) as exc:
        app.logger.warning("Upstox news error for %s: %s", symbol, exc)
        return jsonify(status="unavailable", message="News temporarily unavailable", news=[]), 503
    return jsonify(status="success", symbol=symbol,
                   count=len(items), news=items)

@app.route("/api/oi-status", methods=["GET"])
def oi_status():
    user = current_user()
    if not user: return jsonify(status="error", message="Login required"), 401
    if not active_subscription(user): return jsonify(status="error", message="Active subscription required"), 403
    if request.args.get("refresh") == "1":
        with FUTURES_OI_LOCK:
            FUTURES_MAP_CACHE["until"] = 0
            FUTURES_OI_CACHE["until"] = 0
    values = _actual_futures_oi()
    return jsonify(status="success", diagnostic=dict(FUTURES_OI_DIAGNOSTICS),
                   samples=[{"symbol":k, "contract":v.get("oiContract"), "oi":v.get("oi"),
                             "prevOi":v.get("prevOi"), "oiPct":v.get("oiPct"),
                             "futuresLtp":v.get("futuresLtp"), "futuresPrevClose":v.get("futuresPrevClose"),
                             "futuresPricePct":v.get("futuresPricePct"), "buildup":v.get("buildup"),
                             "previousSessionDate":v.get("previousSessionDate")} for k,v in list(values.items())[:5]])

# Compress only large market payloads, never session pages or errors.
@app.after_request
def sfp_market_transfer(response):
    if request.path not in ('/api/screener','/api/zone-screener','/api/zone-recent','/api/zone-chart','/api/mover-mini-charts','/api/index-price','/api/index-oi'):
        return response
    if response.status_code!=200 or not response.is_json or response.is_streamed or response.direct_passthrough:
        return response
    response.headers['Cache-Control']='private, no-store'
    response.vary.add('Accept-Encoding')
    if 'Content-Encoding' not in response.headers and request.accept_encodings['gzip']>0:
        raw=response.get_data()
        if len(raw)>=8192:
            body=gzip.compress(raw,compresslevel=1)
            if len(body)<len(raw):
                response.set_data(body)
                response.headers['Content-Encoding']='gzip'
    return response

# Cache only the shared ALL view. Access checks still run on every request.
_SCREENER_VIEWS={}
_VIEW_LOCKS={name: threading.Lock() for name in ('FO', *_INDEX_FILES)}
@app.route("/api/screener", methods=["GET"])
def screener():
    filter_val, search_val, univ_type = request.args.get("filter", "ALL"), request.args.get("search", "").strip().lower(), request.args.get("universe", "FO").upper()
    if univ_type == 'FO':
        _warm_index_lists()
    if univ_type in _INDEX_FILES and request.args.get('preview')=='1':
        # Only already loaded lists may be used for a nonblocking preview.
        until,items,_ = _INDEX_STATE.get(univ_type,(0,[],None))
        return jsonify(symbols=[x['symbol'] for x in items] if until>time.time() else [])
    if filter_val=='ALL' and not search_val and univ_type in _VIEW_LOCKS:
        with _VIEW_LOCKS[univ_type]:
            snapshot=QUOTE_CACHE.get(univ_type,{})
            stamp=snapshot.get('last_updated',0)
            view=_SCREENER_VIEWS.get(univ_type)
            if (view and 0<=time.time()-stamp<5 and view[0]==stamp
                    and view[1]==id(snapshot.get('data')) and view[2] is FUTURES_OI_CACHE['values']):
                return jsonify(dict(view[3],age=max(0,time.time()-stamp)))
            with _QUOTE_FETCH_LOCKS[univ_type]:
                rows=_fetch_equity_quotes(univ_type)
                snapshot=dict(QUOTE_CACHE.get(univ_type,{}))
                stamp=snapshot.get('last_updated',0)
                oi=FUTURES_OI_CACHE['values']
                stocks=_attach_quote_oi(rows)
            if isinstance(stocks,dict): return jsonify(status='error',message=stocks.get('error','Quotes unavailable'))
            payload=_screener_payload(stocks,filter_val,search_val,univ_type,snapshot)
            if stamp and snapshot.get('data') is rows and oi is FUTURES_OI_CACHE['values']:
                _SCREENER_VIEWS[univ_type]=(stamp,id(rows),oi,payload)
            return jsonify(payload)
    stocks = fetch_live_upstox_quotes(univ_type)
    if isinstance(stocks, dict) and "error" in stocks: return jsonify({"status": "error", "message": stocks["error"]})
    return jsonify(_screener_payload(stocks,filter_val,search_val,univ_type,QUOTE_CACHE.get(univ_type,{})))

def _screener_payload(stocks,filter_val,search_val,univ_type,snapshot):
    top_gainers = [s for s in sorted(stocks, key=lambda x: float(x.get("pricePct", 0)), reverse=True) if float(s.get("pricePct", 0)) > 0][:20]
    top_losers = [s for s in sorted(stocks, key=lambda x: float(x.get("pricePct", 0))) if float(s.get("pricePct", 0)) < 0][:20]
    filtered = list(stocks)
    if filter_val and filter_val != "ALL":
        if filter_val in ["OPEN=LOW", "OPEN=HIGH"]: filtered = [x for x in filtered if x.get("candleTag") == filter_val]
        elif filter_val == "VOL_SHOCKER": filtered = [x for x in filtered if x.get("volMultiplier", 0) >= 1.5]
        else: filtered = [x for x in filtered if x.get("buildup", "").lower() == filter_val.lower()]
    if search_val: filtered = [x for x in filtered if search_val in x["symbol"].lower() or search_val in x["name"].lower()]
    stamp = snapshot.get('last_updated') or time.time()
    return {"status": "success", "universe": univ_type, "expected":snapshot.get('expected',len(stocks)), "age":max(0,time.time()-stamp), "timestamp": datetime.fromtimestamp(stamp,pytz.timezone("Asia/Kolkata")).strftime("%H:%M:%S"), "count": len(filtered), "data": filtered, "topGainers": top_gainers, "topLosers": top_losers, "sectorSummary": _sector_summary(stocks, univ_type)}

@app.route("/api/sectors", methods=["GET"])
def get_sectors():
    univ_type = request.args.get("universe", "FO").upper()
    stocks = fetch_live_upstox_quotes(univ_type)
    if isinstance(stocks, dict) and "error" in stocks: return jsonify({"status": "error", "message": stocks["error"]})
    return jsonify(_sector_summary(stocks, univ_type))


def _sector_summary(stocks, univ_type):
    target_stocks = [s for s in stocks if s.get("is_fo", True)] if univ_type == "FO" else stocks
    sec_map = defaultdict(lambda: {"stocks": 0, "total_pct": 0.0, "total_vol": 0, "advances": 0, "declines": 0})
    total_vol = total_adv = total_dec = 0
    for s in target_stocks:
        sec, p_pct, vol = s.get("sector", "Market"), float(s.get("pricePct", 0.0)), int(s.get("volume", 0))
        total_vol += vol
        if p_pct >= 0: total_adv += 1
        else: total_dec += 1
        sec_map[sec]["stocks"] += 1
        sec_map[sec]["total_pct"] += p_pct
        sec_map[sec]["total_vol"] += vol
        if p_pct >= 0: sec_map[sec]["advances"] += 1
        else: sec_map[sec]["declines"] += 1
    summary = [{"sector": sec, "avgChange": round(val["total_pct"] / val["stocks"], 2) if val["stocks"] > 0 else 0.0, "stocksCount": val["stocks"], "advances": val["advances"], "declines": val["declines"], "totalVolume": val["total_vol"]} for sec, val in sec_map.items()]
    summary.sort(key=lambda x: x["avgChange"], reverse=True)
    return {"status": "success", "universe": univ_type, "data": summary, "marketBreadth": {"totalVolume": total_vol, "advances": total_adv, "declines": total_dec}}


# Market pulse: Upstox index quotes and optional Brent feed.
# Brent uses an unofficial delayed/indicative Yahoo Finance futures endpoint; not an exchange live feed.
_MARKET_PULSE_CACHE = {"at": 0.0, "payload": None, "retry_after": 0.0}
_BRENT_OBSERVATIONS = []

@app.route('/api/market-pulse', methods=['GET'])
def market_pulse():
    if not current_user():
        return jsonify({"status": "error", "message": "Login required"}), 401
    if not active_subscription(current_user()):
        return jsonify({"status": "error", "message": "Active subscription required"}), 403
    now = time.time()
    if _MARKET_PULSE_CACHE['payload'] is not None and (now - _MARKET_PULSE_CACHE['at'] < 60 or now < _MARKET_PULSE_CACHE['retry_after']):
        return jsonify(_MARKET_PULSE_CACHE['payload'])
    index_keys = ["NSE_INDEX|Nifty 50", "NSE_INDEX|Nifty Bank", "BSE_INDEX|SENSEX"]
    names = ["NIFTY 50", "BANK NIFTY", "SENSEX"]
    charts = ["NSE:NIFTY", "NSE:BANKNIFTY", "BSE:SENSEX"]
    result = [{'symbol':name,'price':None,'change':None,'percent':None,'chart':chart,'currency':'INR','source':'Market feed','available':False} for name,chart in zip(names,charts)]
    try:
        r = HTTP_SESSION.get('https://api.upstox.com/v2/market-quote/quotes',
            headers={'Accept':'application/json','Authorization':f'Bearer {UPSTOX_ACCESS_TOKEN}'},
            params={'instrument_key':','.join(index_keys)}, timeout=4)
        r.raise_for_status()
        data = r.json().get('data') or {}
        for key, name, chart in zip(index_keys, names, charts):
            quote = data.get(key) or data.get(key.replace('|', ':'))
            if not quote:
                # Upstox can key quote responses by trading symbol.
                quote = next((v for v in data.values() if isinstance(v,dict) and v.get('instrument_token') == key), None)
            if not quote: continue
            ltp = float(quote.get('last_price') or 0)
            if ltp <= 0: continue
            change = float(quote.get('net_change') or 0)
            prev = float(quote.get('prev_close') or ltp-change)
            result[names.index(name)] = {'symbol':name,'price':round(ltp,2),'change':round(change,2),
                'percent':round(100*change/prev,2) if prev else None,
                'chart':chart,'currency':'INR','source':'Market feed','available':True}
    except Exception as exc:
        if isinstance(exc, requests.HTTPError) and exc.response is not None and exc.response.status_code == 429:
            _MARKET_PULSE_CACHE['retry_after'] = now + 180
        app.logger.warning('Market pulse indices unavailable: %s', str(exc)[:180])

    brent = {'symbol':'BRENT CRUDE','price':None,'change':None,'percent':None,
             'chart':'TVC:UKOIL','currency':'USD/bbl','source':'Yahoo Finance (indicative)',
             'alert':False,'alertText':'','available':False}
    try:
        import os as _os
        # Optional provider override; JSON fields: price, change, percent.
        custom_url = _os.getenv('BRENT_QUOTE_URL', '').strip()
        if custom_url and not custom_url.startswith('https://'):
            raise ValueError('BRENT_QUOTE_URL must use HTTPS')
        if custom_url:
            j = HTTP_SESSION.get(custom_url, timeout=4).json()
            q = j.get('data',j)
            brent['price'] = float(q['price'])
            brent['change'] = float(q.get('change',0))
            brent['percent'] = float(q.get('percent',0))
            brent['source'] = 'Configured Brent provider'
        else:
            j = HTTP_SESSION.get('https://query1.finance.yahoo.com/v8/finance/chart/BZ=F',
                params={'interval':'1m','range':'1d'},
                headers={'User-Agent':'Mozilla/5.0'},timeout=4).json()
            meta = j['chart']['result'][0]['meta']
            price = float(meta['regularMarketPrice'])
            previous = float(meta.get('chartPreviousClose') or meta.get('previousClose') or price)
            brent['price'] = price
            brent['change'] = round(price-previous,2)
            brent['percent'] = round((price-previous)*100/previous,2) if previous else None
        brent['available'] = True
        _BRENT_OBSERVATIONS.append((now,brent['price']))
        _BRENT_OBSERVATIONS[:] = [(t,p) for t,p in _BRENT_OBSERVATIONS if now-t <= 300]
        if len(_BRENT_OBSERVATIONS) > 1:
            base = _BRENT_OBSERVATIONS[0][1]
            move = (brent['price']-base)/base*100 if base else 0
            if abs(move) >= 1.0:
                brent['alert'] = True
                brent['alertText'] = f"Brent {'surged' if move>0 else 'fell'} {abs(move):.2f}% in last 5 min"
    except Exception as exc:
        app.logger.info('Brent quote unavailable: %s', str(exc)[:160])
    result.append(brent)
    payload={'status':'success','data':result,'asOf':datetime.now(pytz.timezone('Asia/Kolkata')).isoformat(),
             'refreshSeconds':60}
    _MARKET_PULSE_CACHE.update(at=now,payload=payload)
    return jsonify(payload)

@app.route("/api/ticker-bar", methods=["GET"])
def ticker_bar():
    univ_type = request.args.get("universe", "FO").upper()
    headers = {"Accept": "application/json", "Authorization": f"Bearer {UPSTOX_ACCESS_TOKEN}"}
    ticker_results = []
    index_isins = [idx["isin"] for idx in MARKET_INDICES]
    url = "https://api.upstox.com/v2/market-quote/quotes"
    
    try:
        res = HTTP_SESSION.get(url, headers=headers, params={"instrument_key": ",".join(index_isins)}, timeout=4)
        if res.status_code == 200:
            data = res.json().get("data", {})
            for idx in MARKET_INDICES:
                q = data.get(idx["isin"]) or data.get(idx["isin"].replace("|", ":"))
                if q:
                    ltp = float(q.get("last_price", 0.0))
                    net_change = float(q.get("net_change", 0.0))
                    prev_close = float(q.get("prev_close") or (ltp - net_change))
                    price_pct = round(((ltp - prev_close) / prev_close) * 100, 2) if prev_close > 0 else 0.0
                    ticker_results.append({
                        "symbol": idx["symbol"], "dayQuote": _zone_today_quote(q), "price": f"{ltp:,.2f}",
                        "change": f"{net_change:+,.2f} ({price_pct:+.2f}%)", "isPositive": net_change >= 0
                    })
    except Exception:
        pass

    stocks = fetch_live_upstox_quotes(univ_type)
    if isinstance(stocks, list) and len(stocks) > 0:
        sec_map = defaultdict(lambda: {"total_pct": 0.0, "stocks": 0})
        for s in stocks:
            sec = s.get("sector", "")
            if sec:
                sec_map[sec]["total_pct"] += float(s.get("pricePct", 0.0))
                sec_map[sec]["stocks"] += 1
        
        for sec, val in sec_map.items():
            if val["stocks"] > 0:
                avg_pct = round(val["total_pct"] / val["stocks"], 2)
                ticker_results.append({
                    "symbol": sec,
                    "price": "",
                    "change": f"{avg_pct:+.2f}%",
                    "isPositive": avg_pct >= 0
                })

        sorted_by_gain = sorted(stocks, key=lambda x: float(x.get("pricePct", 0.0)), reverse=True)
        if len(sorted_by_gain) > 0:
            top_gainer = sorted_by_gain[0]
            ticker_results.append({"symbol": f"TOP GAINER: {top_gainer['symbol']}", "price": f"{top_gainer['ltp']:,.2f}", "change": f"{top_gainer['pricePct']:+.2f}%", "isPositive": True})
            top_loser = sorted_by_gain[-1]
            ticker_results.append({"symbol": f"TOP LOSER: {top_loser['symbol']}", "price": f"{top_loser['ltp']:,.2f}", "change": f"{top_loser['pricePct']:+.2f}%", "isPositive": False})

    return jsonify({"status": "success", "data": ticker_results})

# StockFinder Pro: verified index overview, independent of the FO screener universe.
_INDEX_OVERVIEW_CACHE = {}
_INDEX_CONSTITUENTS = {
    'NIFTY 50': ('NSE_INDEX|Nifty 50', 'https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv', 50),
    'BANK NIFTY': ('NSE_INDEX|Nifty Bank', 'https://nsearchives.nseindia.com/content/indices/ind_niftybanklist.csv', None),
    'SENSEX': ('BSE_INDEX|SENSEX', None, 30),
}

@app.route('/api/index-overview', methods=['GET'])
def index_overview():
    user = current_user()
    if not user:
        return jsonify(status='error', message='Login required'), 401
    if not active_subscription(user):
        return jsonify(status='error', message='Active subscription required'), 403
    name = request.args.get('index', 'NIFTY 50').upper().strip()
    if name not in _INDEX_CONSTITUENTS:
        return jsonify(status='error', message='Unsupported index'), 400
    cached = _INDEX_OVERVIEW_CACHE.get(name)
    if cached and time.time() - cached[0] < 30:
        return jsonify(cached[1])
    instrument, csv_url, expected = _INDEX_CONSTITUENTS[name]
    headers = {'Accept': 'application/json', 'Authorization': f'Bearer {UPSTOX_ACCESS_TOKEN}'}
    try:
        response = HTTP_SESSION.get('https://api.upstox.com/v2/market-quote/quotes',
            headers=headers, params={'instrument_key': instrument}, timeout=8)
        response.raise_for_status()
        quotes = response.json().get('data') or {}
        quote = quotes.get(instrument) or quotes.get(instrument.replace('|', ':'))
        if not quote:
            quote = next((q for q in quotes.values() if isinstance(q,dict)
                          and q.get('instrument_token') == instrument), None)
        if not quote:
            raise ValueError('Index quote missing')
        price = float(quote.get('last_price') or 0)
        if price <= 0:
            raise ValueError('Invalid index price')
        change = float(quote.get('net_change') or 0)
        prev = float(quote.get('prev_close') or quote.get('prev_close_price') or price-change)
        percent = (100 * change / prev) if prev > 0 else None
    except Exception as exc:
        app.logger.warning('Index overview quote unavailable: %s', str(exc)[:150])
        return jsonify(status='error', message='Index quote unavailable'), 503
    breadth = {'complete': False, 'message': 'Verified index constituent quotes unavailable'}
    if csv_url:
        try:
            csv_response = HTTP_SESSION.get(csv_url,
                headers={'User-Agent':'Mozilla/5.0','Accept':'text/csv',
                         'Referer':'https://www.nseindia.com/'}, timeout=8)
            csv_response.raise_for_status()
            rows = list(csv.DictReader(io.StringIO(csv_response.text)))
            symbols = [str(row.get('Symbol') or '').strip() for row in rows]
            symbols = list(dict.fromkeys(s for s in symbols if s))
            inst_map = load_all_upstox_instruments()
            if expected and len(symbols) != expected:
                raise ValueError('Unexpected constituent count')
            if not symbols or any(s not in inst_map for s in symbols):
                raise ValueError('Incomplete constituent instrument mapping')
            keys = [inst_map[s]['inst_key'] for s in symbols]
            advances = declines = unchanged = 0
            for offset in range(0, len(keys), 100):
                batch = keys[offset:offset+100]
                r = HTTP_SESSION.get('https://api.upstox.com/v2/market-quote/quotes',
                    headers=headers, params={'instrument_key':','.join(batch)}, timeout=8)
                r.raise_for_status()
                data = r.json().get('data') or {}
                for symbol, key in zip(symbols[offset:offset+100], batch):
                    q = data.get(key) or data.get(key.replace('|', ':')) or data.get('NSE_EQ:'+symbol)
                    if not q:
                        raise ValueError('Missing constituent quote')
                    last = float(q.get('last_price') or 0)
                    prior = float(q.get('prev_close') or q.get('prev_close_price') or (last-float(q.get('net_change') or 0)))
                    if last <= 0 or prior <= 0:
                        raise ValueError('Invalid constituent price')
                    if last > prior: advances += 1
                    elif last < prior: declines += 1
                    else: unchanged += 1
            breadth = {'complete':True,'total':len(symbols),'advances':advances,
                       'declines':declines,'unchanged':unchanged}
        except Exception as exc:
            app.logger.info('Index constituent breadth unavailable for %s: %s',name,str(exc)[:150])
    payload = {'status':'success','index':name,'price':round(price,2),
               'change':round(change,2),'percent':round(percent,2) if percent is not None else None,
               'breadth':breadth,'asOf':datetime.now(pytz.timezone('Asia/Kolkata')).isoformat()}
    _INDEX_OVERVIEW_CACHE[name] = (time.time(),payload)
    return jsonify(payload)



class TelegramLink(db.Model):
    user_id = db.Column(db.Integer, primary_key=True)
    chat_id = db.Column(db.String(24), unique=True, nullable=True)
    code = db.Column(db.String(64), unique=True, nullable=True)
    expires = db.Column(db.DateTime, nullable=True)

def tg_api(method, payload):
    token=os.getenv('TG_BOT_TOKEN','').strip()
    if not token: return None
    try:
        r=requests.post('https://api.telegram.org/bot'+token+'/'+method,json=payload,timeout=15)
        j=r.json()
        if r.ok and j.get('ok'): return j.get('result')
        app.logger.warning('Telegram %s failed: HTTP %s, API code %s: %s', method, r.status_code, j.get('error_code'), str(j.get('description',''))[:200])
        if method=='getUpdates' and r.status_code==409:
            app.logger.warning('Telegram polling conflict: check webhook or another instance using the same bot token')
        return None
    except Exception as exc:
        app.logger.warning('Telegram %s failed: %s', method, type(exc).__name__)
        return None

def tg_ready():
    return bool(os.getenv('TG_BOT_TOKEN','').strip() and os.getenv('TG_WORKER','1')=='1')

def alert_ready():
    return tg_ready() or (wa_configured() and os.getenv('WA_WORKER')=='1')

def alert_destination(d,u):
    if d.get('channel')=='telegram':
        link=db.session.get(TelegramLink,u.id)
        return 'T'+str(u.id) if link and link.chat_id else ''
    phone=re.sub(r'[ +()-]','',str(d.get('phone','')))
    if len(phone)==10: phone='91'+phone
    return phone if re.fullmatch(r'[1-9][0-9]{9,14}',phone) else ''

def destination_ready(phone):
    if phone.startswith('T'):
        link=db.session.get(TelegramLink,int(phone[1:]))
        return tg_ready() and bool(link and link.chat_id)
    return wa_configured() and os.getenv('WA_WORKER')=='1'

@app.route('/api/telegram-link',methods=['GET','POST'])
def telegram_link():
    u=current_user()
    if not u or not active_subscription(u): return jsonify(message='Active subscription required'),403
    link=db.session.get(TelegramLink,u.id)
    if request.method=='POST':
        if request.headers.get('X-SFP-Alert')!='1': return jsonify(message='Invalid request'),403
        d=request.get_json(silent=True) or {}
        if d.get('action')=='disconnect':
            if link: db.session.delete(link); db.session.commit()
            return jsonify(connected=False,configured=tg_ready())
        if d.get('action')=='test':
            if not link or not link.chat_id or not tg_ready(): return jsonify(message='Connect Telegram first'),400
            if not tg_api('sendMessage',{'chat_id':link.chat_id,'text':'StockFinder Pro — Telegram test alert'}): return jsonify(message='Telegram delivery failed'),502
            return jsonify(message='Test message accepted by Telegram')
        if not tg_ready(): return jsonify(message='Set TG_BOT_TOKEN and TG_WORKER=1 on server'),400
        bot=tg_api('getMe',{})
        if not bot or not bot.get('username'): return jsonify(message='Bot token invalid or Telegram unavailable'),502
        if not link: link=TelegramLink(user_id=u.id); db.session.add(link)
        link.code=secrets.token_urlsafe(24); link.expires=datetime.utcnow()+timedelta(minutes=10); db.session.commit()
        return jsonify(url='https://t.me/'+bot['username']+'?start='+link.code,connected=bool(link.chat_id),configured=True)
    return jsonify(connected=bool(link and link.chat_id),configured=tg_ready())

def telegram_poll():
    offset=0
    while True:
        updates=tg_api('getUpdates',{'offset':offset,'timeout':8,'allowed_updates':['message']})
        for update in updates or []:
            try:
                m=update.get('message',{}); chat=m.get('chat',{}); parts=m.get('text','').split()
                if chat.get('type')=='private' and len(parts)==2 and parts[0]=='/start':
                    with app.app_context():
                        link=TelegramLink.query.filter_by(code=parts[1]).first()
                        if link and link.expires and link.expires>datetime.utcnow():
                            cid=str(chat['id']); other=TelegramLink.query.filter_by(chat_id=cid).first()
                            if not other or other.user_id==link.user_id:
                                link.chat_id=cid; link.code=None; link.expires=None; db.session.commit()
                                tg_api('sendMessage',{'chat_id':cid,'text':'StockFinder Pro connected. Return to the website and save your alerts.'})
                offset=update['update_id']+1
            except Exception: app.logger.warning('Telegram linking failed'); break
        time.sleep(2)

class ZoneWhatsAppAlert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    phone = db.Column(db.String(16), nullable=False)
    symbol = db.Column(db.String(40), nullable=False)
    tf = db.Column(db.String(12), nullable=False)
    bias = db.Column(db.String(8), nullable=False)
    low = db.Column(db.Float, nullable=False)
    high = db.Column(db.Float, nullable=False)
    trigger = db.Column(db.String(8), nullable=False)
    status = db.Column(db.String(16), default='armed', nullable=False)

class AlertHistoryDetail(db.Model):
    key = db.Column(db.String(64), primary_key=True)
    symbol = db.Column(db.String(40), nullable=False)
    kind = db.Column(db.String(80), nullable=False)
    detail = db.Column(db.Text, nullable=False)
    channel = db.Column(db.String(16), nullable=False)
    timestamp = db.Column(db.String(40), nullable=False)

@app.route('/api/alert-history')
def alert_history():
    u=current_user()
    if not u: return jsonify(message='Login required'),401
    rows=WhatsAppDelivery.query.filter_by(user_id=u.id).order_by(WhatsAppDelivery.day.desc()).limit(200).all()
    result=[]
    for r in rows:
        d=db.session.get(AlertHistoryDetail,r.key)
        result.append(dict(day=r.day,status=r.status,symbol=d.symbol if d else '',kind=d.kind if d else 'Previous notification',detail=d.detail if d else 'Details were not recorded',channel=d.channel if d else '',timestamp=d.timestamp if d else r.day))
    return jsonify(deliveries=sorted(result,key=lambda x:x['timestamp'],reverse=True))

@app.route('/api/zone-whatsapp', methods=['GET','POST'])
def zone_whatsapp():
    u=current_user()
    if not u or not active_subscription(u): return jsonify(message='Active subscription required'),403
    if request.method=='GET':
        return jsonify(alerts=[dict(id=a.id,symbol=a.symbol,tf=a.tf,bias=a.bias,low=a.low,high=a.high,status=a.status,trigger=a.trigger) for a in ZoneWhatsAppAlert.query.filter_by(user_id=u.id).order_by(ZoneWhatsAppAlert.id.desc()).limit(100)],configured=alert_ready())
    if request.headers.get('X-SFP-Alert')!='1': return jsonify(message='Invalid request'),403
    d=request.get_json(silent=True) or {}
    if 'cancel' in d:
        a=ZoneWhatsAppAlert.query.filter_by(id=d['cancel'],user_id=u.id,status='armed').first()
        if a: a.status='cancelled'; db.session.commit()
        return jsonify(message='Alert cancelled')
    phone=alert_destination(d,u)
    if not phone or d.get('consent') is not True: return jsonify(message='Connect Telegram or enter WhatsApp number and consent'),400
    if not destination_ready(phone): return jsonify(message='Selected alert channel is not ready. Connect Telegram and enable its worker, or configure WhatsApp.'),400
    trigger=d.get('trigger')
    if trigger not in ('touch','near','above','below'): return jsonify(message='Invalid trigger'),400
    if trigger in ('above','below'):
        try:
            sym=str(d['symbol']).strip().upper(); target=float(d['price'])
            if (sym not in load_all_upstox_instruments() and sym not in {x['symbol'] for x in MARKET_INDICES}) or not math.isfinite(target) or target<=0: raise ValueError()
        except (KeyError,TypeError,ValueError): return jsonify(message='Invalid stock or target price'),400
        if ZoneWhatsAppAlert.query.filter_by(user_id=u.id,status='armed').count()>=50: return jsonify(message='Maximum 50 active alerts'),400
        if not ZoneWhatsAppAlert.query.filter_by(user_id=u.id,phone=phone,symbol=sym,tf='price',bias='PRICE',low=target,high=target,trigger=trigger,status='armed').first():
            db.session.add(ZoneWhatsAppAlert(user_id=u.id,phone=phone,symbol=sym,tf='price',bias='PRICE',low=target,high=target,trigger=trigger)); db.session.commit()
        return jsonify(message='Custom price alert saved')
    rows=d.get('zones')
    if not isinstance(rows,list) or not 1<=len(rows)<=20: return jsonify(message='Select 1–20 zones'),400
    if ZoneWhatsAppAlert.query.filter_by(user_id=u.id,status='armed').count()+len(rows)>50: return jsonify(message='Maximum 50 active alerts'),400
    for z in rows:
        try:
            sym=str(z['symbol']); tf=z['tf']; bias=z['bias']; lo,hi=sorted([float(z['proximal']),float(z['distal'])])
            assert re.fullmatch(r'[A-Z0-9&._ -]{1,40}',sym) and tf in ('day','week','month','quarter','halfyear','15minute','125minute') and bias in ('DEMAND','SUPPLY') and 0<lo<hi and math.isfinite(hi)
        except (KeyError,TypeError,ValueError,AssertionError): db.session.rollback(); return jsonify(message='Invalid zone'),400
        existing=ZoneWhatsAppAlert.query.filter_by(user_id=u.id,phone=phone,symbol=sym,tf=tf,bias=bias,low=lo,high=hi,trigger=trigger,status='armed').first()
        if not existing: db.session.add(ZoneWhatsAppAlert(user_id=u.id,phone=phone,symbol=sym,tf=tf,bias=bias,low=lo,high=hi,trigger=trigger))
    db.session.commit()
    return jsonify(message='Zone alerts saved. Monitoring during market hours.')

def zone_whatsapp_loop():
    while True:
        try:
            now=datetime.now(pytz.timezone('Asia/Kolkata'))
            if alert_ready() and now.weekday()<5 and (9,15)<=(now.hour,now.minute)<=(15,30):
                with app.app_context():
                    alerts=ZoneWhatsAppAlert.query.filter_by(status='armed').all()
                    if alerts:
                        # Query only watched instruments; do not request futures OI.
                        instruments=load_all_upstox_instruments()
                        symbols={a.symbol for a in alerts}; prices={}
                        keys={sym:instruments[sym]['inst_key'] for sym in symbols if sym in instruments}
                        keys.update({x['symbol']:x['isin'] for x in MARKET_INDICES if x['symbol'] in symbols})
                        for i in range(0,len(keys),100):
                            batch=list(keys.items())[i:i+100]
                            r=HTTP_SESSION.get('https://api.upstox.com/v2/market-quote/quotes',headers={'Authorization':f'Bearer {UPSTOX_ACCESS_TOKEN}'},params={'instrument_key':','.join(k for _,k in batch)},timeout=8)
                            if not r.ok:
                                app.logger.warning('Manual alert quotes unavailable: HTTP %s',r.status_code)
                                continue
                            data=r.json().get('data',{})
                            for sym,k in batch:
                                q=data.get(k) or data.get(k.replace('|',':')) or data.get('NSE_EQ:'+sym) or {}
                                prices[sym]=float(q.get('last_price') or 0)
                        for a in alerts:
                            u=db.session.get(User,a.user_id); price=prices.get(a.symbol,0)
                            if not u or not wa_eligible(u) or not math.isfinite(price) or price<=0: continue
                            hit=a.low<=price<=a.high
                            if a.trigger=='near': hit=hit or (a.bias=='DEMAND' and a.high<price<=a.high*1.01) or (a.bias=='SUPPLY' and a.low*.99<=price<a.low)
                            if a.trigger=='above': hit=price>=a.low
                            if a.trigger=='below': hit=price<=a.low
                            if not hit or not destination_ready(a.phone): continue
                            day=now.date().isoformat()
                            if WhatsAppDelivery.query.filter_by(user_id=a.user_id,day=day).filter(WhatsAppDelivery.status!='failed').count()>=20: continue
                            if ZoneWhatsAppAlert.query.filter_by(id=a.id,status='armed').update({'status':'sending'})!=1: db.session.rollback(); continue
                            db.session.commit()
                            detail=f"{a.tf.upper()} | {a.bias} zone INR {a.low:.2f}–{a.high:.2f} | CMP INR {price:.2f} | {now:%d %b %H:%M} IST | {'Inside zone' if a.low<=price<=a.high else 'Near zone'}"
                            if a.tf=='price': detail=f'Custom target INR {a.low:.2f} | CMP INR {price:.2f} | At or {a.trigger} target | {now:%d %b %H:%M} IST'
                            ok=wa_deliver(a,'Custom price alert' if a.tf=='price' else 'Zone alert',a.symbol,detail,str(a.id))
                            a.status='accepted' if ok else 'armed'; db.session.commit()
        except Exception as exc: app.logger.warning('Zone alert worker: %s',type(exc).__name__)
        time.sleep(30)

class AutoZonePreference(db.Model):
    user_id = db.Column(db.Integer, primary_key=True)
    settings = db.Column(db.Text, nullable=False)

@app.route('/api/auto-zone-alerts', methods=['GET','POST'])
def auto_zone_settings():
    u=current_user()
    if not u: return jsonify(message='Login required'),401
    if not active_subscription(u) and not (request.method=='POST' and (request.get_json(silent=True) or {}).get('enabled') is False): return jsonify(message='Active subscription required'),403
    p=db.session.get(AutoZonePreference,u.id)
    defaults=dict(enabled=False,phone='',biases=['DEMAND','SUPPLY'],tfs=['day','week','quarter'],distance=1,edge='distal',tested=False)
    if request.method=='POST':
        if request.headers.get('X-SFP-Alert')!='1' or not request.is_json: return jsonify(message='Invalid request'),400
        d=request.get_json(silent=True)
        if not isinstance(d,dict): return jsonify(message='Invalid settings'),400
        if d.get('enabled') is False:
            if p:
                old=json.loads(p.settings); old['enabled']=False; p.settings=json.dumps(old); db.session.commit()
        else:
            phone=alert_destination(d,u)
            tfs=d.get('tfs'); biases=d.get('biases'); distance=d.get('distance'); edge=d.get('edge')
            if not phone: return jsonify(message='Connect Telegram and press Start first' if d.get('channel')=='telegram' else 'Enter a valid WhatsApp number'),400
            if not destination_ready(phone): return jsonify(message='Selected alert channel is not ready; check bot connection and worker settings'),400
            if d.get('consent') is not True: return jsonify(message='Tick the consent checkbox before activating alerts'),400
            if not isinstance(tfs,list) or not tfs or any(x not in PRECOMPUTE_TIMEFRAMES for x in tfs) or not isinstance(biases,list) or not biases or any(x not in ('DEMAND','SUPPLY') for x in biases) or distance not in (0.25,0.5,1,2) or edge not in ('proximal','distal'): return jsonify(message='Check phone, consent and filters'),400
            settings=dict(enabled=True,phone=phone,tfs=tfs,biases=biases,distance=distance,edge=edge,tested=d.get('tested') is True)
            if not p: p=AutoZonePreference(user_id=u.id,settings='{}'); db.session.add(p)
            p.settings=json.dumps(settings); db.session.commit()
    settings=json.loads(p.settings) if p else defaults
    return jsonify(settings=settings,configured=destination_ready(settings['phone']) if settings.get('phone') else False)

def auto_zone_distance(price, proximal, distal, bias, edge):
    if not all(math.isfinite(x) and x>0 for x in (price,proximal,distal)): return None
    if bias=='DEMAND' and distal<proximal and price>=distal: pass
    elif bias=='SUPPLY' and proximal<distal and price<=distal: pass
    else: return None
    if edge=='proximal' and min(proximal,distal)<=price<=max(proximal,distal): return 0.0
    reference = distal if edge=='distal' else proximal
    return abs(price-reference)/reference*100

def auto_zone_tick(now):
    prefs=[]
    for p in AutoZonePreference.query.all():
        s=json.loads(p.settings); u=db.session.get(User,p.user_id)
        if s.get('enabled') and u and wa_eligible(u) and destination_ready(s['phone']): prefs.append((p.user_id,s))
    if not prefs: return
    univ,items=get_active_universe_list('FO')
    snapshots={}
    wanted={tf for _,s in prefs for tf in s['tfs']}
    missing=[]
    for tf in PRECOMPUTE_TIMEFRAMES:
        if tf not in wanted: continue
        rows,updated,missing_count=_stored_zone_snapshot(univ,tf)
        if updated is None or not _zone_result_fresh(tf,_zone_epoch(updated),missing_count):
            missing.append(tf)
            continue
        snapshots[tf]=rows or []
    with ZONE_JOBS_LOCK:
        scanning=any(not job.get('done') for job in ZONE_JOBS.values())
    if not scanning:
        for tf in missing:
            if _begin_zone_job(univ,tf,items): break
    if not snapshots:
        app.logger.info('Auto zone alerts: waiting for current zone snapshots')
        return
    quotes=QUOTE_CACHE.get('FO', {})
    if time.time()-quotes.get('last_updated',0)<30 and quotes.get('data'):
        prices={q['symbol']:q['ltp'] for q in quotes['data']}
    else:
        prices={}
        for i in range(0,len(items),100):
            batch=items[i:i+100]
            r=HTTP_SESSION.get('https://api.upstox.com/v2/market-quote/quotes', headers={'Authorization':f'Bearer {UPSTOX_ACCESS_TOKEN}'},params={'instrument_key':','.join(x['isin'] for x in batch)},timeout=8)
            if not r.ok:
                app.logger.warning('Auto alert quotes unavailable: HTTP %s',r.status_code)
                continue
            data=r.json().get('data',{})
            for x in batch:
                q=data.get(x['isin']) or data.get(x['isin'].replace('|',':')) or data.get('NSE_EQ:'+x['symbol']) or {}
                prices[x['symbol']]=float(q.get('last_price') or 0)
    from types import SimpleNamespace
    for uid,s in prefs:
        nearest={}
        for tf in s['tfs']:
            for z in snapshots.get(tf,[]):
                if z.get('historyStale'): continue
                bias=z.get('bias'); sym=z.get('symbol'); price=prices.get(sym,0)
                tests=int(z.get('testCount',0) or 0)
                if bias not in s['biases'] or tests not in ((0,1) if s['tested'] else (0,)): continue
                prox=float(z['proximal']); dist=float(z['distal'])
                gap=auto_zone_distance(price,prox,dist,bias,s['edge'])
                if gap is None or gap>s['distance']: continue
                rank=auto_zone_distance(price,prox,dist,bias,'proximal')
                key=(sym,bias,tf,prox,dist,z.get('zoneCandleDate'))
                item=(rank,gap,tf,z,price,prox,dist)
                if key not in nearest or (gap,rank)<(nearest[key][1],nearest[key][0]): nearest[key]=item
        app.logger.info('Auto zone alerts: %s timeframe snapshots, %s quotes, %s qualifying zones', len(snapshots), len(prices), len(nearest))
        for _,gap,tf,z,price,prox,dist in sorted(nearest.values(),key=lambda x:x[1]):
            if gap>s['distance']: continue
            event=hashlib.sha256(f"auto:{uid}:{tf}:{z['symbol']}:{z['bias']}:{prox}:{dist}:{z.get('zoneCandleDate')}".encode()).hexdigest()
            previous=db.session.get(WhatsAppDelivery,event)
            if previous and previous.status!='failed': continue
            db.session.expire_all()
            current=db.session.get(AutoZonePreference,uid)
            if not current or json.loads(current.settings)!=s: break
            day=now.date().isoformat()
            if WhatsAppDelivery.query.filter_by(user_id=uid,day=day).filter(WhatsAppDelivery.status!='failed').count()>=20: break
            if previous:
                previous.status='pending'; previous.day=day
            else:
                db.session.add(WhatsAppDelivery(key=event,user_id=uid,day=day,status='pending'))
            try: db.session.commit()
            except Exception: db.session.rollback(); continue
            label={'day':'Daily','week':'Weekly','month':'Monthly','quarter':'Quarterly','halfyear':'Half-yearly'}.get(tf,tf)
            detail=f"{label} | {z.get('pattern','')} | CMP INR {price:.2f} | Proximal {prox:.2f} | Wick {dist:.2f} | Distance {gap:.2f}% ({s['edge']}) | {z.get('status','')} | {now:%d %b %H:%M} IST"
            db.session.merge(AlertHistoryDetail(key=event,symbol=z['symbol'],kind=z['bias']+' zone nearby',detail=detail,channel='Telegram' if str(s['phone']).startswith('T') else 'WhatsApp',timestamp=now.isoformat()))
            db.session.commit()
            ok=wa_send(s['phone'],z['bias']+' zone nearby',z['symbol'],detail)
            db.session.get(WhatsAppDelivery,event).status='accepted' if ok else 'failed'; db.session.commit()

def auto_zone_loop():
    while True:
        try:
            now=datetime.now(pytz.timezone('Asia/Kolkata'))
            if alert_ready() and now.weekday()<5 and (9,15)<=(now.hour,now.minute)<(15,30):
                with app.app_context(): auto_zone_tick(now)
        except Exception as exc: app.logger.warning('Auto zone alerts: %s',type(exc).__name__)
        time.sleep(30)

with app.app_context():
    db.create_all()
if os.getenv('WA_WORKER')=='1' or tg_ready():
    threading.Thread(target=zone_whatsapp_loop,daemon=True,name='zone-whatsapp').start()
    threading.Thread(target=auto_zone_loop,daemon=True,name='auto-zone-whatsapp').start()



app.logger.warning('Telegram alert worker: %s (market hours only for automatic alerts)', 'enabled' if tg_ready() else 'disabled: check TG_BOT_TOKEN and TG_WORKER')
if tg_ready():
    threading.Thread(target=telegram_poll,daemon=True,name='telegram-link').start()


# Shared mini-chart snapshots; no synthetic candles or browser-side broker tokens.
MINI_CACHE = {}
MINI_HISTORY = {}
MINI_HISTORY_BUSY = set()
MINI_HISTORY_RETRY = {}
MINI_HISTORY_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=1)
MINI_LOCK = threading.Lock()
MINI_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix='mini-feed')
_MINI_RATE_LOCK = threading.Lock()
_MINI_NEXT = 0.0
_MINI_HTTP = requests.Session()
_MINI_HTTP.mount('https://',_EgressHTTPAdapter(pool_maxsize=2,max_retries=0))

def _mini_fetch(key, start=None, end=None):
    global _MINI_NEXT
    if not UPSTOX_ACCESS_TOKEN: raise RuntimeError('Market token missing')
    instrument=urllib.parse.quote(key,safe='')
    base='https://api.upstox.com/v3/historical-candle/'
    url=(base+'intraday/'+instrument+'/minutes/1' if start is None else
         base+instrument+'/minutes/1/'+str(end)+'/'+str(start))
    with _MINI_RATE_LOCK:
        delay=_MINI_NEXT-time.monotonic()
        if delay>0: time.sleep(delay)
        _MINI_NEXT=time.monotonic()+0.30
    response=_MINI_HTTP.get(url,headers={'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN},timeout=(3,7))
    if response.status_code!=200:
        if response.status_code==429:
            with _MINI_RATE_LOCK: _MINI_NEXT=max(_MINI_NEXT,time.monotonic()+3)
        raise RuntimeError('Feed HTTP '+str(response.status_code))
    return (response.json().get('data') or {}).get('candles') or []


# Optional official Upstox SDK stream, shared by all chart viewers in this process.
MINI_STREAM = None
MINI_STREAM_LOCK = threading.RLock()
MINI_STREAM_KEYS = set()
MINI_STREAM_BARS = {}
MINI_STREAM_CONNECTED = False

def _mini_stream_message(message):
    if isinstance(message, str): message = json.loads(message)
    with MINI_STREAM_LOCK:
        for key, feed in message.get('feeds', {}).items():
            market = feed.get('fullFeed', {}).get('marketFF', {})
            for bar in market.get('marketOHLC', {}).get('ohlc', []):
                if bar.get('interval') != 'I1': continue
                try:
                    stamp = int(bar['ts']) / 1000
                    dt = datetime.fromtimestamp(stamp, pytz.timezone('Asia/Kolkata'))
                    row = [dt.isoformat(), *[float(bar[k]) for k in ('open','high','low','close')], float(bar.get('vol',0))]
                    bucket = MINI_STREAM_BARS.setdefault(key,{})
                    bucket[stamp] = row
                    for old in sorted(bucket)[:-390]: del bucket[old]
                except (ValueError, TypeError, KeyError): continue

def _mini_stream_open(*args):
    global MINI_STREAM_CONNECTED
    with MINI_STREAM_LOCK:
        MINI_STREAM_CONNECTED = True
        if MINI_STREAM_KEYS: MINI_STREAM.subscribe(list(MINI_STREAM_KEYS), 'full')

def _mini_stream_close(*args):
    global MINI_STREAM_CONNECTED
    MINI_STREAM_CONNECTED = False

def _mini_stream_ensure(keys):
    global MINI_STREAM
    if os.getenv('SFP_MINI_STREAM','0') != '1': return
    with MINI_STREAM_LOCK:
        new = set(keys)-MINI_STREAM_KEYS
        new = set(sorted(new)[:max(0,400-len(MINI_STREAM_KEYS))])
        MINI_STREAM_KEYS.update(new)
        if MINI_STREAM is None:
            try:
                import upstox_client
                cfg = upstox_client.Configuration(); cfg.access_token = UPSTOX_ACCESS_TOKEN
                MINI_STREAM = upstox_client.MarketDataStreamerV3(upstox_client.ApiClient(cfg))
                MINI_STREAM.on('open',_mini_stream_open)
                MINI_STREAM.on('message',_mini_stream_message)
                MINI_STREAM.on('close',_mini_stream_close)
                MINI_STREAM.on('error',_mini_stream_close)
                MINI_STREAM.auto_reconnect(True, 5, 10)
                threading.Thread(target=MINI_STREAM.connect,daemon=True).start()
            except Exception:
                MINI_STREAM = None
        elif new and MINI_STREAM_CONNECTED:
            try: MINI_STREAM.subscribe(list(new),'full')
            except Exception: MINI_STREAM_KEYS.difference_update(new)

def _mini_aggregate(rows, unit):
    if unit == 1: return rows
    buckets = {}
    ist = pytz.timezone('Asia/Kolkata')
    for r in rows:
        try:
            dt = datetime.fromisoformat(str(r[0]))
            dt = ist.localize(dt) if dt.tzinfo is None else dt.astimezone(ist)
            minute = dt.hour * 60 + dt.minute - 555
            if not 0 <= minute < 375: continue
            start = dt.replace(hour=9, minute=15, second=0, microsecond=0) + timedelta(minutes=(minute // unit)*unit)
            o,h,l,c,v = map(float,r[1:6])
            if not all(math.isfinite(x) for x in (o,h,l,c,v)): continue
            if start not in buckets: buckets[start] = [start.isoformat(),o,h,l,c,v]
            else:
                bar=buckets[start]; bar[2]=max(bar[2],h); bar[3]=min(bar[3],l); bar[4]=c; bar[5]+=v
        except (ValueError,TypeError,IndexError): continue
    return [buckets[k] for k in sorted(buckets)]

def _mini_merge(key, unit, rows):
    with MINI_STREAM_LOCK:
        bars = list(MINI_STREAM_BARS.get(key,{}).values())
        connected = MINI_STREAM_CONNECTED
    merged = {str(r[0])[:16]:r for r in rows}
    for r in bars: merged[str(r[0])[:16]]=r
    ordered = [merged[k] for k in sorted(merged)]
    if ordered:
        cutoff = (datetime.now(PULLBACK_IST).date()-timedelta(days=25)).isoformat()
        ordered = [r for r in ordered if str(r[0])[:10] >= cutoff]
    return _mini_aggregate(ordered,unit), bool(bars and connected)

def _mini_latest(rows, today):
    # Never combine two sessions in a small chart.
    valid = {str(r[0])[:16]:r[:6] for r in rows if isinstance(r,(tuple,list)) and len(r)>=6
             and str(today-timedelta(days=25)) <= str(r[0])[:10] <= str(today)}
    if not valid: return []
    last=max(valid)[:10]
    return [valid[k] for k in sorted(valid) if k[:10]==last]


def _mini_load(key, unit):
    now = datetime.now(PULLBACK_IST)
    today = now.date()
    with MINI_LOCK:
        old = MINI_CACHE.get((key,unit), (0,[],False,''))[1]
        hist_day, history = MINI_HISTORY.get(key,(None,[]))
    rows = old
    error = ''
    try:
        before_open = now.weekday()>=5 or (now.hour,now.minute)<(9,15)
        live=[]
        if not before_open:
            try:
                live=_mini_fetch(key)
            except Exception as exc:
                if str(exc) in ('Feed HTTP 401','Feed HTTP 403','Feed HTTP 429','Market token missing'): raise
                # Dated history can still work while the intraday endpoint is down.
                end=today
                rows=_mini_latest(old+_mini_fetch(key,today-timedelta(days=7),end),today)
                error='Intraday unavailable' if rows else 'No candles returned'
                return
        rows=_mini_latest(old+(history if hist_day==today else [])+live,today)
        if not live and not before_open:
            # Some sessions become available in dated history before intraday.
            live=_mini_fetch(key,today,today)
            rows=_mini_latest(rows+live,today)
        if not rows or (str(rows[-1][0])[:10]<str(today) and hist_day!=today and not before_open):
            end=today-timedelta(days=1) if before_open else today
            rows=_mini_latest(rows+_mini_fetch(key,today-timedelta(days=10),end),today)
        if not rows:error='No candles returned'
        elif not live and not before_open:error='Intraday unavailable'
    except Exception as exc:
        error=str(exc) if isinstance(exc,RuntimeError) and str(exc).startswith(('Feed HTTP ','Market token missing')) else 'Candle request failed'
        app.logger.warning('Mini chart %s: %s (%s)',key,error,type(exc).__name__)
    finally:
        with MINI_LOCK:
            MINI_CACHE[(key,unit)] = (time.time(),rows,False,error)
            if len(MINI_CACHE)>100:
                idle=sorted((v[0],k) for k,v in MINI_CACHE.items() if not v[2])
                for _,k in idle[:len(MINI_CACHE)-100]: MINI_CACHE.pop(k,None)

def _mini_history_load(key, today):
    try:
        url = ('https://api.upstox.com/v3/historical-candle/' + urllib.parse.quote(key,safe='') + '/minutes/1/' + str(today-timedelta(days=1)) + '/' + str(today-timedelta(days=25)))
        with HISTORY_API_SLOTS:
            response = HTTP_SESSION.get(url,headers={'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN},timeout=(5,20))
        if response.status_code != 200: raise RuntimeError('Historical HTTP '+str(response.status_code))
        rows = [r[:6] for r in response.json().get('data',{}).get('candles',[]) if len(r)>=6 and str(r[0])[:10]<str(today)]
        days = sorted({str(r[0])[:10] for r in rows})[-10:]
        with MINI_LOCK:
            MINI_HISTORY.pop(key,None)
            MINI_HISTORY[key]=(today,[r for r in rows if str(r[0])[:10] in days])
            if len(MINI_HISTORY)>6: MINI_HISTORY.pop(next(iter(MINI_HISTORY)))
    except Exception as exc:
        app.logger.warning('Mini history %s: %s',key,str(exc)[:200])
    finally:
        with MINI_LOCK:
            MINI_HISTORY_BUSY.discard(key)
            MINI_HISTORY_RETRY[key]=time.time()+30

# Chart updates never write into the completed-candle cache or zone results.
_CHART_TAIL_LOCKS = [threading.Lock() for _ in range(32)]


def _chart_cached(key, ttl, load):
    with _CHART_TAIL_LOCKS[hash(key) % len(_CHART_TAIL_LOCKS)]:
        with CANDLE_CACHE_LOCK:
            hit=CANDLE_CACHE.get(key)
        if hit and time.time()-hit['ts'] < hit['ttl']:
            return hit['candles']
        rows=load()
        CANDLE_CACHE.put(key,dict(candles=rows,ts=time.time(),ttl=ttl if rows else 12))
        return rows


def _chart_days(key,tf,now):
    # Reuse scanned daily history where possible. A missing chart needs only
    # this period, not another four-year history download.
    day=now.date()
    start=zs.first(day,tf)
    end=zs.previous(day-timedelta(days=1))
    if start>end: return []
    ck=f'{key}_day_4y_v1'
    with CANDLE_CACHE_LOCK:
        cached=CANDLE_CACHE.get(ck,{})
    rows=cached.get('candles')
    saved_at=cached.get('ts',0)
    if not rows:
        rows,updated=_market_cache_read('candles',ck)
        saved_at=_zone_epoch(updated)
    # Yesterday's pre-close quote must not be mistaken for the official close.
    verified_through=zs.expected(datetime.fromtimestamp(saved_at,_ZONE_IST),'day') if saved_at else date.min
    selected=[r for r in (rows or []) if start.isoformat()<=str(r[0])[:10]<=min(end,verified_through).isoformat()]
    if (selected and max(str(r[0])[:10] for r in selected)==end.isoformat()
            and min(str(r[0])[:10] for r in selected)<=(start+timedelta(days=5)).isoformat()):
        return selected
    url=('https://api.upstox.com/v2/historical-candle/'+urllib.parse.quote(key,safe='')+
         f'/day/{end}/{start}')
    try:
        with HISTORY_API_SLOTS:
            r=HTTP_SESSION.get(url,headers={'Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN},timeout=(3,6))
        if r.ok:
            data=r.json().get('data',{}).get('candles') or []
            if data and isinstance(data,list): return data
    except (requests.RequestException,ValueError,AttributeError):
        pass
    return []


def _chart_tail(key,tf,now):
    day=now.date()
    current=day.isoformat()
    active=zs.session(day) and (9,15)<=(now.hour,now.minute)<(15,30)
    started=zs.session(day) and (now.hour,now.minute)>=(9,15)
    intraday=tf in zs.INTRADAY
    bars=[]
    as_of=None
    source='history'
    if started and not intraday:
        # Immutable copies only. Validate identity even for overlapping universes.
        for cache in list(QUOTE_CACHE.values()):
            for item in cache.get('data',[]):
                q=item.get('dayQuote')
                if item.get('_instrument')!=key or not q or q.get('time')!=current: continue
                if not -30<=now.timestamp()-q['asOf']<90 or not active: continue
                if not as_of or q['asOf']>as_of:
                    bars=[{k:q[k] for k in ('time','open','high','low','close')}]
                    as_of=q['asOf']
                    source='quote'
        if not active:
            # After close prefer the final official daily candle.
            with CANDLE_CACHE_LOCK:
                entry=CANDLE_CACHE.get(f'{key}_day_4y_v1',{})
            if entry.get('ts') and datetime.fromtimestamp(entry['ts'],_ZONE_IST)>=now.replace(hour=15,minute=32,second=0,microsecond=0):
                for row in reversed(entry['candles']):
                    if str(row[0])[:10]==current:
                        bars=[zs.combine(current,[zs.prices(row)])]
                        as_of=int(now.replace(hour=15,minute=30,second=0,microsecond=0).timestamp())
                        break
    if started and not bars:
        minutes=_chart_cached(f'{key}:chart:{current}:minutes:{active}',12 if active else 90,
                              lambda: _pb_candles(key,1))
        bars,as_of=zs.minute_tail(minutes,tf,now)
        source='minutes'
    today=bars[-1] if bars and not intraday else None
    if tf!='day' and not intraday:
        daily=_chart_cached(f'{key}:chart:{current}:{tf}',900,lambda: _chart_days(key,tf,now))
        period=zs.period_tail(daily,today,tf,now)
        bars=[period] if period else []
    recent=bool(as_of and -30 <= now.timestamp()-as_of < 125)
    running=bool(active and bars and recent)
    if intraday and running:
        running=now.timestamp() < bars[-1]['time']+60*zs.INTRADAY[tf]
    if not today and not intraday and started:
        # No same-session data. Retain the last plotted bar rather than rolling
        # an already-updated candle back to yesterday.
        bars=[]
    return dict(candles=bars,running=running,asOf=as_of,active=active,source=source,
                session=current,today=today,periodStart=None if intraday else zs.first(day,tf).isoformat())


@app.route('/api/zone-chart')
def zone_chart():
    tf = request.args.get('tf', 'day')
    if tf not in ('15minute','125minute','day','week','month','quarter','halfyear'):
        return jsonify(error='Invalid timeframe'), 400
    symbol = request.args.get('symbol','').strip().upper()
    _, universe = get_active_universe_list(request.args.get('universe','FO'))
    key = next((x['isin'] for x in list(universe)+MARKET_INDICES if x['symbol'].upper()==symbol), None)
    key = key or next((_sector_instrument(k) for k in SECTOR_ZONE_KEYS if k.upper()==symbol),None)
    if not key: return jsonify(error='Instrument mapping unavailable'), 404
    if request.args.get('tail')=='1':
        try:
            return jsonify(**_chart_tail(key,tf,datetime.now(_ZONE_IST)))
        except (TypeError,ValueError,KeyError,IndexError,OverflowError,AttributeError):
            app.logger.warning('Zone chart tail unavailable for %s',symbol)
            return jsonify(error='Chart update unavailable'),503
    # The chart can display the same local candles as the scan without
    # waiting behind another symbol's history refresh.
    saved = False
    history = None
    if request.args.get('refresh')!='1' and tf in ('day','week','month','quarter','halfyear'):
        source='month' if tf in ('quarter','halfyear') else tf
        ck=f'{key}_{source}_4y_v1'
        with CANDLE_CACHE_LOCK:
            entry=CANDLE_CACHE.get(ck) or {}
        cached=entry.get('candles')
        stamp=entry.get('ts',0)
        if not cached:
            cached,updated=_market_cache_read('candles',ck)
            stamp=_zone_epoch(updated)
        if cached:
            history=aggregate_candles(cached,tf) if source!=tf else cached
            saved=not (_zone_snapshot_fresh(source,stamp) and _zone_has_period(history,tf))
            if saved:
                # Recheck the latest completed period and keep saved history on failure.
                try:
                    updated_rows=fetch_historical_candles(key,tf)
                    if updated_rows and _sfp_zone_history_verified(key,tf,updated_rows):
                        history,saved=updated_rows,False
                except Exception:
                    app.logger.warning('Daily chart refresh unavailable for %s',symbol)
    if not history:
        history=fetch_historical_candles(key,tf)
        saved=not _sfp_zone_history_verified(key,tf,history)
    now=datetime.now(_ZONE_IST)
    end=zs.expected(now,tf) if tf in _ZONE_LONG_TFS else None
    rows = {}
    for c in history or []:
        try:
            stamp = pd.Timestamp(c[0])
            stamp = stamp.tz_localize('Asia/Kolkata') if stamp.tzinfo is None else stamp.tz_convert('Asia/Kolkata')
            t = int(stamp.timestamp()) if tf.endswith('minute') else stamp.date().isoformat()
            if tf in _ZONE_LONG_TFS:
                if stamp.date()>now.date(): continue
                if saved and zs.first(stamp.date(),tf)==zs.first(now.date(),tf): continue
                if zs.first(stamp.date(),tf)==zs.first(now.date(),tf) and stamp.date()>end:
                    # Omit the provider's cached partial. The chart tail supplies it.
                    continue
            o,h,l,cl = zs.prices(c)
            if not all(float("-inf") < v < float("inf") and v>0 for v in (o,h,l,cl)): continue
            rows[t] = dict(time=t,open=o,high=h,low=l,close=cl)
        except (ValueError, TypeError, IndexError, OverflowError): continue
    return jsonify(candles=[rows[t] for t in sorted(rows)],saved=saved)

@app.route('/api/mover-mini-charts')
def mover_mini_charts():
    unit = request.args.get('tf', '1')
    if unit not in ('1','5','15'): return jsonify(error='Invalid timeframe'),400
    unit = int(unit)
    symbols = list(dict.fromkeys(request.args.get('symbols','').upper().split(',')))[:40]
    _, universe = get_active_universe_list(request.args.get("universe","FO"))
    mapping = {str(x['symbol']).upper():x['isin'] for x in universe}
    for idx in MARKET_INDICES:
        mapping.setdefault(str(idx['symbol']).upper(),idx['isin'])
    _mini_stream_ensure([mapping[s] for s in symbols if s in mapping])
    out = {}
    now = time.time()
    local = datetime.now(PULLBACK_IST)
    today = local.date()
    expanded = request.args.get('history') == '1' and len(symbols)==1
    for symbol in symbols:
        key = mapping.get(symbol)
        if not key:
            out[symbol] = {"candles":[],"error":"Instrument mapping unavailable","streaming":False}
            continue
        ck = (key,1)
        with MINI_LOCK:
            stamp, rows, busy, error = MINI_CACHE.get(ck,(0,[],False,''))
            outside = local.weekday()>=5 or (local.hour,local.minute)<(9,15) or (local.hour,local.minute)>=(15,40)
            ttl = 60 if error or not rows else (1800 if outside else 30)
            if not busy and (now-stamp >= ttl or datetime.fromtimestamp(stamp,PULLBACK_IST).date()!=today):
                busy = True
                MINI_CACHE[ck] = (now,rows,True,error)
                MINI_POOL.submit(_mini_load,key,1)
        history_ready = False
        if expanded:
            with MINI_LOCK:
                hist_day, history = MINI_HISTORY.get(key,(None,[]))
                history_ready = hist_day == today
                if not history_ready and key not in MINI_HISTORY_BUSY and now >= MINI_HISTORY_RETRY.get(key,0):
                    MINI_HISTORY_BUSY.add(key)
                    MINI_HISTORY_POOL.submit(_mini_history_load,key,today)
            rows = history + rows if history_ready else rows
        rows, streaming = _mini_merge(key,unit,rows)
        if not expanded: rows = _mini_latest(rows,today)
        if rows and str(rows[-1][0])[:10]<str(today):
            streaming = False
            error = 'Previous trading session'
        out[symbol] = {'candles':rows,'updated':stamp,'error':error,'streaming':streaming,'history_ready':history_ready,'loading':busy}
    return jsonify(out)


# ================= MOMENTUM STABILITY (F&O) =================
MS_LOCK = threading.Lock()
MS_STATE = {'busy': False, 'started': 0, 'updated': 0, 'date': '', 'rows': [], 'qualifiedRows': [], 'warnings': [], 'message': 'Waiting for completed candles', 'checked': 0, 'diagnostics': {}, 'universeCount': 0, 'quoteCount': 0}
MS_FRAMES = {}
MS_FRAME_LOCK = threading.Lock()
MS_ROTATE = 0


def _ms_stock(item, quote, market, sector, now):
    def reject(reason): return None, reason
    bucket = pd.Timestamp(now).floor('5min')
    key = item['isin']
    with MS_FRAME_LOCK: cached = MS_FRAMES.get(key)
    if cached and cached[0] == bucket:
        f = cached[1]
    else:
        try: f = _pb_frame(_pb_candles(key, 5, diagnostic=True), 5)
        except Exception: return reject('Candle API unavailable / rate limited')
        if not f.empty: f=f[(f.ts.dt.date==now.date()) & (f.ts+pd.Timedelta(minutes=5)<=pd.Timestamp(now))].reset_index(drop=True)
        if len(f)<9: return reject('Insufficient completed 5m candles')
        if f.ts.iloc[0].strftime('%H:%M')!='09:15': return reject('Session opening candles missing')
        if not all(f.ts.diff().dropna()==pd.Timedelta(minutes=5)): return reject('Incomplete candle sequence')
        if f.ts.iloc[-1]+pd.Timedelta(minutes=5)!=bucket: return reject('Latest 5m candle delayed')
        with MS_FRAME_LOCK: MS_FRAMES[key]=(bucket,f)
    last_end=f.ts.iloc[-1]+pd.Timedelta(minutes=5)
    c,h,l,v=f.close,f.high,f.low,f.volume
    if (v<0).any() or v.sum()<=0: return reject('Volume unavailable')
    vw=((h+l+c)/3*v).cumsum()/v.cumsum().replace(0,np.nan)
    if not np.isfinite(vw.iloc[-1]): return reject('VWAP unavailable')
    g=f.set_index('ts').resample('15min',origin='start_day').agg({'open':'first','high':'max','low':'min','close':'last','volume':'sum'})
    counts=f.set_index('ts').close.resample('15min',origin='start_day').count()
    g=g[(counts==3)&(g.index+pd.Timedelta(minutes=15)<=pd.Timestamp(now))].dropna()
    if len(g)<3: return reject('Insufficient completed 15m candles')
    p=float(quote['ltp']); day=float(quote['pricePct']); vwap=float(vw.iloc[-1])
    ema=g.close.ewm(span=3,adjust=False).mean()
    d=1 if g.close.iloc[-1]>ema.iloc[-1] and g.close.iloc[-1]>g.close.iloc[-3] else -1 if g.close.iloc[-1]<ema.iloc[-1] and g.close.iloc[-1]<g.close.iloc[-3] else 0
    if not d: return reject('15m directional trend not confirmed')
    stable=0
    for i in range(len(f)-1,-1,-1):
        if not np.isfinite(vw.iloc[i]) or d*(float(c.iloc[i])-float(vw.iloc[i]))<=0: break
        stable+=5
    if stable<15: return reject('VWAP-side momentum below 15 minutes')
    if d*(p-vwap)<=0: return reject('Live price crossed VWAP')
    structure=float(l.iloc[-3:].min() if d==1 else h.iloc[-3:].max())
    if d*(p-structure)<=0: return reject('Live price broke recent structure')
    sector_rel=d*(day-sector) if sector is not None else None
    market_rel=d*(day-market)
    baseline=float(v.iloc[-7:-1].mean()); ratio=float(v.iloc[-1]/baseline) if baseline>0 else None
    # Confirm structure first; market, sector, OI and volume adjust rank only.
    score=65+min(10,max(0,(stable-15)/6))
    score+=5 if d*market>0 else 0
    score+=5 if sector is not None and d*sector>0 else 0
    score+=min(5,max(0,sector_rel or 0)*5)+min(3,max(0,market_rel)*3)
    score+=min(5,max(0,(ratio or 0)-0.5)*5)
    oi=quote.get('buildup','Unavailable') if quote.get('oiVerified') else 'Unavailable'
    if oi==('Long Buildup' if d==1 else 'Short Buildup'): score+=5
    elif oi==('Short Buildup' if d==1 else 'Long Buildup'): score-=5
    notes=[]
    if d*market<=0: notes.append('Against / flat market')
    if sector is None: notes.append('Sector unavailable')
    elif d*sector<=0: notes.append('Against / flat sector')
    if d*(float(c.iloc[-1])-float(c.iloc[-4]))<=0: notes.append('Recent pullback / weakening')
    return {'symbol':item['symbol'],'sector':item.get('sector','General'),'direction':'Bullish' if d==1 else 'Bearish','score':int(round(min(100,score))),'minutes':stable,'ltp':p,'vwap':round(vwap,2),'structure':round(structure,2),'volumeRatio':round(ratio,2) if ratio is not None else None,'oi':oi,'relativeSector':round(sector_rel,2) if sector_rel is not None else None,'relativeMarket':round(market_rel,2),'barTime':last_end.strftime('%H:%M'),'history':[],'context':'; '.join(notes)}, 'Qualified'

def _ms_select(candidates, previous):
    selected=[]
    for direction in ('Bullish','Bearish'):
        available={r['symbol']:r for r in candidates if r['direction']==direction}
        incumbents=[available.pop(r['symbol']) for r in previous if r['direction']==direction and r['symbol'] in available]
        incumbents.sort(key=lambda r:-r['score'])
        for r in sorted(available.values(),key=lambda r:-r['score']):
            if len(incumbents)<3: incumbents.append(r)
            else:
                weakest=min(incumbents,key=lambda x:x['score'])
                if r['score']>=weakest['score']+10: incumbents.remove(weakest); incumbents.append(r)
        selected.extend(sorted(incumbents,key=lambda r:-r['score'])[:3])
    return selected

def _ms_worker(now, previous):
    global MS_ROTATE
    try:
        with MS_LOCK: MS_STATE.update(progressMessage='Fetching F&O quotes',scanCompleted=0,scanTotal=0)
        quotes=fetch_live_upstox_quotes('FO')
        if not isinstance(quotes,list) or not quotes: raise RuntimeError('Quote feed unavailable')
        _, universe=get_active_universe_list('FO')
        mapping={x['symbol']:x for x in universe}
        qmap={q['symbol']:q for q in quotes if q['symbol'] in mapping and math.isfinite(float(q['pricePct'])) and float(q['ltp'])>0}
        quotes=list(qmap.values())
        if not quotes or len(quotes)<max(1,len(mapping)*0.8): raise RuntimeError('Incomplete quote feed')
        market=sum(float(q['pricePct']) for q in quotes)/len(quotes)
        buckets={}
        for q in quotes: buckets.setdefault(q['sector'],[]).append(float(q['pricePct']))
        sectors={k:sum(vals)/len(vals) for k,vals in buckets.items() if len(vals)>=2}
        chosen={r['symbol'] for r in previous if r['symbol'] in qmap}
        def open_move(q):
            op=float(q.get('openPrice') or 0)
            return 100*(float(q['ltp'])/op-1) if op>0 else float(q['pricePct'])
        for d in (1,-1):
            for ranker,limit in ((lambda q:d*float(q['pricePct']),5),(lambda q:d*open_move(q),5),(lambda q:d*(float(q['pricePct'])-sectors.get(q['sector'],market)),4)):
                chosen.update(q['symbol'] for q in sorted(quotes,key=ranker,reverse=True)[:limit] if ranker(q)>0)
        # Rotate through the remainder so quieter stocks can qualify too.
        rotating=sorted(qmap)
        start=MS_ROTATE%len(rotating)
        chosen.update((rotating+rotating)[start:start+8]); MS_ROTATE=(start+8)%len(rotating)
        candidates=[]; checked=0; errors=0
        diagnostics={}
        with MS_LOCK: MS_STATE.update(progressMessage='Checking completed 5m and 15m candles',scanCompleted=0,scanTotal=len(chosen),universeCount=len(mapping),quoteCount=len(quotes))
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            jobs={pool.submit(_ms_stock,mapping[s],qmap[s],market,sectors.get(qmap[s]['sector']),now):s for s in chosen if s in mapping}
            for job in concurrent.futures.as_completed(jobs):
                checked+=1; symbol=jobs[job]
                with MS_LOCK: MS_STATE['scanCompleted']=checked
                try:
                    row,reason=job.result(); diagnostics[symbol]=reason
                    if row: candidates.append(row)
                except Exception as exc:
                    errors+=1; diagnostics[symbol]='Candle processing error'
                    app.logger.warning('Momentum candle processing failed for %s: %s',symbol,type(exc).__name__)
        old={r['symbol']:r for r in previous}; warnings=[]
        # A previous structural boundary must not silently move against a shortlisted stock.
        invalidated=set()
        for prior in previous:
            q=qmap.get(prior['symbol']); d=1 if prior['direction']=='Bullish' else -1
            if q and (d*(q['ltp']-prior['structure'])<=0 or d*(q['ltp']-prior['vwap'])<=0):
                invalidated.add(prior['symbol'])
        for sym in invalidated: diagnostics[sym]='Previous VWAP / structure breached'
        candidates=[r for r in candidates if r['symbol'] not in invalidated]
        selected=_ms_select(candidates,previous)
        for r in selected:
            prior=old.get(r['symbol'],{})
            history=list(prior.get('history',[])) if prior.get('direction')==r['direction'] else []
            if not history or history[-1]['time']!=r['barTime']: history.append({'time':r['barTime'],'score':r['score']})
            r['history']=history[-12:]
            r['warning']='Weakening' if prior and prior['score']-r['score']>=10 else 'Monitoring'
            if prior and prior.get('direction')==r['direction']:
                r['structure']=max(r['structure'],prior['structure']) if r['direction']=='Bullish' else min(r['structure'],prior['structure'])
        selected_symbols={r['symbol'] for r in selected}
        for r in candidates: diagnostics[r['symbol']]='Qualified — shortlisted' if r['symbol'] in selected_symbols else 'Qualified — below shortlist rank'
        qualified={r['symbol'] for r in candidates}
        for r in previous:
            if r['symbol'] in qualified: continue
            q=qmap.get(r['symbol']); d=1 if r['direction']=='Bullish' else -1
            reason='Confirmation lost or candle data unavailable'
            if q and d*(q['ltp']-r['structure'])<=0: reason='Structure level breached'
            elif q and d*(q['ltp']-r['vwap'])<=0: reason='VWAP level breached'
            warnings.append({'symbol':r['symbol'],'reason':reason})
        with MS_LOCK: MS_STATE.update(rows=selected,qualifiedRows=sorted(candidates,key=lambda r:(r['direction'],-r['score'],r['symbol'])),warnings=warnings,checked=checked,updated=time.time(),diagnostics=diagnostics,universeCount=len(mapping),quoteCount=len(quotes),message=('Observational shortlist' if selected else 'No confirmed stocks in this scan — see diagnostics') + (f' · {errors} candidate errors' if errors else ''))
    except Exception as exc:
        reason=str(exc) if isinstance(exc,RuntimeError) and str(exc) in ('Quote feed unavailable','Incomplete quote feed') else type(exc).__name__
        app.logger.warning('Momentum scan failed: %s',reason)
        with MS_LOCK: MS_STATE.update(rows=[],qualifiedRows=[],warnings=[],updated=time.time(),message='Market data unavailable — '+reason+'; shortlist withheld',checked=0,diagnostics={},universeCount=0,quoteCount=0)
    finally:
        with MS_LOCK: MS_STATE['busy']=False

@app.route('/api/momentum-stability')
def momentum_stability():
    now=datetime.now(PULLBACK_IST); date=str(now.date()); clock=now.hour*60+now.minute
    with MS_LOCK:
        if MS_STATE['date']!=date and not MS_STATE['busy']:
            MS_STATE.update(date=date,started=0,updated=0,rows=[],qualifiedRows=[],warnings=[],checked=0,diagnostics={},universeCount=0,quoteCount=0,message='Waiting for completed candles')
        if now.weekday()>=5 or not 600<=clock<930:
            return jsonify(status='success',rows=[],qualifiedRows=[],warnings=[],checked=0,message='Scanner active 10:00–15:30 IST on trading weekdays',busy=False)
        if not MS_STATE['busy'] and time.time()-MS_STATE['started']>=60:
            MS_STATE.update(busy=True,started=time.time(),scanCompleted=0,scanTotal=0,progressMessage='Starting momentum scan')
            threading.Thread(target=_ms_worker,args=(now,list(MS_STATE['rows'])),daemon=True).start()
        payload=dict(MS_STATE)
        if not payload['updated'] or time.time()-payload['updated']>120:
            payload.update(rows=[],qualifiedRows=[],warnings=[],diagnostics={})
            if payload['busy']: payload['message']='Refreshing / awaiting verified candle data'
            elif not payload['updated']: payload['message']='Waiting for verified candle data'
        return jsonify(status='success',**payload)

# Support assistant: local help is always available; external model is opt-in.
_SUPPORT_RATE = {}
_SUPPORT_LOCK = threading.Lock()
@app.route('/api/support-chat', methods=['POST'])
def support_chat():
    u = current_user()
    if not u: return jsonify(message='Login required'), 401
    if request.headers.get('X-SFP-Support') != '1' or not request.is_json: return jsonify(message='Invalid request'), 400
    d = request.get_json(silent=True) or {}
    q = d.get('question', '') if isinstance(d, dict) else ''
    if not isinstance(q,str) or not q.strip() or len(q)>400: return jsonify(message='Invalid question'),400
    now=time.monotonic()
    with _SUPPORT_LOCK:
        for k,v in list(_SUPPORT_RATE.items()):
            if now-v[0]>60: _SUPPORT_RATE.pop(k,None)
        start,n=_SUPPORT_RATE.get(u.id,(now,0))
        if n>=8: return jsonify(message='Please retry later'),429
        _SUPPORT_RATE[u.id]=(start,n+1)
    topics = [
        (r'payment|subscription|plan|billing|refund|renew', 'Open My Subscription to see your plan, expiry and renewal options. If checkout was interrupted, sign in to resume. If money was deducted but the plan is inactive, contact support before paying again. Review the Refund Policy for applicable conditions.'),
        (r'\b(rbr|dbr|rbd|dbd|dbbr|rbbr|dbrr|rbrr)\b|pattern', 'Zone patterns describe the direction of the incoming and outgoing candles. R = Rally, D = Drop, B = Base. RBR and DBR are demand patterns; RBD and DBD are supply patterns. Extra letters describe additional candles. Use the pattern filter in Demand & Supply to isolate the pattern you want.'),
        (r'fresh|tested|retest|touch', 'Fresh zones have not been retested after formation. Tested zones have been revisited. Use the Fresh/Tested filter to compare them; multiple retests may invalidate a zone under the scanner rules. A zone is not a guarantee of a reversal.'),
        (r'proximal|distal|wick|base candle', 'Proximal and distal are the two boundaries of a zone. The proximal edge is nearer the approach price; the distal edge is the far boundary. Base candles and their wicks help define those edges. Open the stock chart to inspect the underlying candles.'),
        (r'cmp|nearest|distance|near zone', 'CMP means current market price. Open Demand & Supply, select a timeframe, then use the CMP proximity filter (2%, 5% or 10% where available). A narrower range shows fewer nearby zones. Clear the filter if no results appear.'),
        (r'no zones|not loading|delay|slow|loading|refresh|data|rav(at|atle|atled)|late', '1. Check the selected universe and timeframe.\n2. In Demand & Supply, clear pattern, status and CMP filters, then use Refresh Zones.\n3. Allow the historical scan to finish; switching timeframes may require fresh candles.\n4. If it persists, contact support with the timeframe, universe and error message. Broker API limits, connectivity and market hours can affect updates. I cannot inspect your live feed from this chat.'),
        (r'125|15.?min|quarterly|half.?yearly|timeframe|weekly|monthly|daily', 'In Demand & Supply, choose 15-minute, 125-minute, Daily, Weekly, Monthly, Quarterly or Half-Yearly from the available timeframe selector. Higher timeframes use aggregated candles; forming candles are excluded. Results may differ between timeframes.'),
        (r'pullback|vwap|pdh|pdl|adx', 'Open the Pullback Scanner and select 5M or 15M. A pullback is a retracement within a trend; the scanner looks for VWAP retests and trend alignment. PDH/PDL mean previous-day high/low, and ADX measures trend strength. Review the chart and confirmation status rather than treating a match as an entry recommendation.'),
        (r'\boi\b|open interest|buildup|covering|unwinding', 'Open interest (OI) is the number of outstanding futures contracts. Price up + OI up = long buildup; price down + OI up = short buildup; price up + OI down = short covering; price down + OI down = long unwinding. These are descriptive classifications, not predictions.'),
        (r'ema|crossover|moving average', 'EMA is an exponential moving average. The 9/20 EMA crossover compares a faster and slower average on the selected timeframe. A crossover describes a change in relative momentum; it can reverse in sideways markets.'),
        (r'open.?=.?low|open.?=.?high|breakout|orb|inside bar|rsi', 'Open=Low and Open=High compare the opening price with the session candle extremes. ORB examines an opening range breakout. An inside bar has a range inside the previous bar; RSI divergence compares price and RSI movement. These are screening concepts, not trade instructions.'),
        (r'heatmap|sector|market overview|market trend', 'Open Market Overview or the sector view to compare market and sector performance. Heatmap colors represent relative movement, not guaranteed future direction. Select a sector to inspect its constituent stocks.'),
        (r'journal|brokerage|save trade', 'Open Trading Journal. Enter the instrument, direction, entry, stop, target, quantity and charges; for derivatives include expiry and contract details. Add exit details when closed to calculate net P/L. If saving fails, check required fields and valid prices.'),
        (r'chart|gocharting', 'Select a stock name to open its linked chart, or use the mini chart where available. Choose a chart timeframe and expand for a larger view. If the chart is blank, check the instrument and try again after data loads.'),
        (r'otp|password|login|verify|verification|signup', 'Check your email inbox and spam folder for the verification code. Codes expire after five minutes. For an existing verified account use Sign in; use Forgot password if needed. Never share your OTP or password in chat.'),
        (r'telegram|whatsapp|alert', 'Open Alerts settings and connect the available channel. Enable your chosen alert types, save consent and check delivery history. A saved alert does not guarantee delivery if the notification service or worker is unavailable.'),
        (r'watchlist|wishlist|star', 'Open My Watchlist to create or rename a list. Search by company or NSE symbol and select Add. Stars save to your active list. Clear stocks keeps the list name.'),
        (r'logout|sign out', 'Click Logout in the sidebar once. This ends your current device session. If it does not finish, check your connection and retry; do not share your credentials.'),
        (r'zone|demand|supply', 'Open Demand & Supply, choose the universe and timeframe, and use the pattern and Fresh/Tested filters. Demand zones describe areas of prior upward movement; supply zones describe prior downward movement. Compare the zone boundaries and CMP distance. These are informational observations, not guaranteed support or resistance.'),
        (r'\b(buy|sell|target|recommend|signal)\b|konala|ammala', 'I can explain the scanner and its indicators, but I cannot recommend a specific trade, target or guaranteed return. Ask about the meaning of a scanner field or setup.'),
    ]
    for pattern, answer in topics:
        if re.search(pattern,q,re.I): return jsonify(answer=answer,mode='local')
    return jsonify(answer='I do not have a verified answer to that question yet. Please mention the screener page or feature and the issue you see, or contact stockfinderpro2026@gmail.com for help.',mode='local')


# Index options: observed aggregate OI snapshots, never synthetic history.
INDEX_OI_KEYS={'NIFTY':'NSE_INDEX|Nifty 50','BANKNIFTY':'NSE_INDEX|Nifty Bank','SENSEX':'BSE_INDEX|SENSEX'}
INDEX_OI_LOCK={k:threading.Lock() for k in INDEX_OI_KEYS}
INDEX_OI_CACHE={}
_OI_RECENT = {}
_OI_RECENT_LOCK = threading.Lock()

def _oi_saved(name,expiry=''):
    # Snapshots are immutable, shared market data. Never return a different expiry.
    with _OI_RECENT_LOCK:
        saved = _OI_RECENT.get((name,expiry))
    if not saved or not 0 <= time.time()-saved['updated'] <= 900:
        return None
    if saved['expiry'] < datetime.now(pytz.timezone('Asia/Kolkata')).date().isoformat():
        return None
    return dict(saved,saved=True)

_OI_FEED_LOCK = {name:threading.Lock() for name in INDEX_OI_KEYS}
_OI_HTTP = requests.Session()
_OI_HTTP.mount('https://', _EgressHTTPAdapter(pool_maxsize=6,max_retries=0))
def index_oi_get(path,params=None):
    r=_OI_HTTP.get('https://api.upstox.com/v2/'+path,params=params,headers={'Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN,'Accept':'application/json'},timeout=(3,6))
    r.raise_for_status()
    return r.json()['data']


@app.route('/options')
def sfp_options_view():
    user=current_user()
    if not user: return redirect(url_for('login_page'))
    if not active_subscription(user): return redirect(url_for('subscription_details'))
    seed=json.dumps(_oi_saved('NIFTY'),separators=(',',':')).replace('<','\\u003c')
    body=Path(basedir,'options.html').read_text(encoding='utf-8').replace('__OI_DATA__',seed,1)
    return app.response_class(body,mimetype='text/html',headers={'Cache-Control':'private, no-store'})

@app.route('/api/index-oi')
def index_oi_api():
    u=current_user()
    if not u or not active_subscription(u): return jsonify(message='Access required'),403
    name=request.args.get('index','NIFTY')
    expiry=request.args.get('expiry','')
    tf=request.args.get('tf','5')
    summary=request.args.get('summary')=='1'
    separate=request.args.get('separate_price')=='1'
    if name not in INDEX_OI_KEYS or tf not in ('1','5','15','30'):
        return jsonify(message='Invalid selection'),400
    # Authentication is complete. Release the DB connection before broker IO.
    db.session.remove()
    if summary:
        saved=_oi_saved(name,expiry)
        if saved:
            saved['price_tf']=int(tf)
            return jsonify(saved)
    return index_oi_collect(name,expiry,tf,summary=summary,separate=separate)

def index_oi_top_rows(rows,spot):
    top=sorted(rows,key=lambda x:x['ce']+x['pe'],reverse=True)[:5]
    atm=min(rows,key=lambda x:abs(x['strike']-spot)) if spot else None
    if atm and atm not in top: top[-1]=atm
    return [dict(x,atm=(x is atm)) for x in sorted(top,key=lambda x:x['strike'])]

_OI_PRICE_LOCKS = {name:threading.Lock() for name in INDEX_OI_KEYS}
_OI_PRICE_CACHE = {}

def _oi_price_bars(raw, minutes, now, native=False):
    """Normalize feed timestamps to IST, then aggregate from 09:15 each session."""
    ist=pytz.timezone('Asia/Kolkata')
    now=now.astimezone(ist)
    points={}
    for row in raw:
        try:
            dt=datetime.fromisoformat(str(row[0]).replace('Z','+00:00'))
            dt=ist.localize(dt) if dt.tzinfo is None else dt.astimezone(ist)
            offset=dt.hour*60+dt.minute-555
            if dt>now or offset<0 or offset>=375 or dt.second or dt.microsecond: continue
            if native and offset%minutes: continue
            o,h,l,c=map(float,row[1:5])
            if not (0<l<=min(o,c)<=max(o,c)<=h and math.isfinite(h)): continue
            points[dt]=(o,h,l,c)
        except (ValueError,IndexError,TypeError,OverflowError): continue
    if not points: return []
    latest=max(points).date()
    grouped={}
    for dt in sorted(points):
        start=dt-timedelta(minutes=(dt.hour*60+dt.minute-555)%minutes)
        o,h,l,c=points[dt]
        bar=grouped.setdefault(start,dict(time=int(start.timestamp()),open=o,high=h,low=l,close=c,samples=0))
        bar.update(high=max(bar['high'],h),low=min(bar['low'],l),close=c,samples=bar['samples']+1)
    ema={}; result=[]; prior_end=None
    for i,(start,bar) in enumerate(grouped.items(),1):
        end=min(start+timedelta(minutes=minutes),start.replace(hour=15,minute=30))
        bar['forming']=end>now
        gap=(start!=prior_end if prior_end and prior_end.date()==start.date() else (start.hour,start.minute)!=(9,15))
        samples=bar.pop('samples')
        bar['incomplete']=gap or (not native and samples<int((min(now,end)-start).total_seconds()//60))
        prior_end=end
        for n in (9,20):
            prev=ema.get(n,bar['close'])
            ema[n]=prev+2.0/(n+1)*(bar['close']-prev)
            if i>=n: bar['ema'+str(n)]=ema[n]
        if start.date()==latest: result.append(bar)
    if result and prior_end+timedelta(minutes=1) <= min(now,prior_end.replace(hour=15,minute=30)):
        result[-1]['incomplete']=True
    return result

def _oi_candles(key,unit,history=False):
    # Dedicated index feed. Stock scans and mini charts have separate queues.
    path='https://api.upstox.com/v3/historical-candle/'
    part=urllib.parse.quote(key,safe='')+'/minutes/'+str(unit)
    if history:
        today=datetime.now(pytz.timezone('Asia/Kolkata')).date()
        url=path+part+'/'+str(today)+'/'+str(today-timedelta(days=21))
    else:
        url=path+'intraday/'+part
    response=_OI_HTTP.get(url,headers={'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN},timeout=(3,6))
    response.raise_for_status()
    return (response.json().get('data') or {}).get('candles') or []

def _oi_index_price(name,tf):
    key=INDEX_OI_KEYS[name]
    unit=int(tf)
    ist=pytz.timezone('Asia/Kolkata')
    with _OI_PRICE_LOCKS[name]:
        now=datetime.now(ist)
        today=now.date()
        live=now.weekday()<5 and (9,15)<=(now.hour,now.minute)<(15,30)
        cache=_OI_PRICE_CACHE.setdefault((name,unit),{})
        if cache.get('date')!=today:
            cache.update(date=today,next=0,retry=0,history=[])
        if time.time()<cache.get('next',0):
            return cache.get('display',[]),cache.get('stale',True)
        def fetch(n,history=False):
            try:
                return _oi_candles(key,n,history)
            except Exception as exc:
                code=getattr(getattr(exc,'response',None),'status_code',None)
                app.logger.warning('Index price %s %sm history=%s HTTP=%s error=%s',name,n,history,code,type(exc).__name__)
                return []
        def latest(bars):
            return datetime.fromtimestamp(bars[-1]['time'],ist).date() if bars else date.min
        def lagging(bars):
            return not bars or latest(bars)<today or (live and now.timestamp()-bars[-1]['time']>unit*60+75)
        recent=fetch(unit)
        bars=_oi_price_bars(recent,unit,now,native=True)
        minute=[]
        if unit>1 and (not bars or (live and (lagging(bars) or bars[-1]['incomplete'] or not bars[-1]['forming']))):
            minute=_oi_price_bars(fetch(1),unit,now)
        # First paint uses intraday data. Fetch longer EMA history on a later refresh.
        if time.time()>=cache.get('retry',0) and (not (bars or minute) or cache.get('display')):
            hist=fetch(unit,True)
            if hist: cache['history']=hist
            cache['retry']=time.time()+(900 if hist else 60)
        native=cache.get('history',[])+recent
        bars=_oi_price_bars(native,unit,now,native=True)
        if minute and latest(minute)>=latest(bars):
            existing={b['time'] for b in bars}
            extra=[b for b in minute if b['time'] not in existing]
            if extra:
                merged=native+[[datetime.fromtimestamp(b['time'],ist).isoformat(),b['open'],b['high'],b['low'],b['close']] for b in extra]
                bars=_oi_price_bars(merged,unit,now,native=True)
                gaps={b['time'] for b in extra if b['incomplete']}
                for b in bars:
                    if b['time'] in gaps:b['incomplete']=True
        saved=cache.get('display',[])
        regressed=bool(saved and (not bars or saved[-1]['time']>bars[-1]['time']))
        if regressed: bars=saved
        stale=regressed or lagging(bars) or bool(bars and bars[-1]['incomplete'])
        cache.update(display=bars,stale=stale,next=time.time()+(8 if live or not bars else 60))
        return bars,stale

# Chart history is optional. Never queue the option chain behind the D&S scan.
_OI_CHART_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix='oi-chart')
_OI_CHART_GUARD = threading.Lock()
_OI_CHART_TASKS = {}
_OI_CHART_LAST = {}
_OI_CHART_WAIT = 2.0

def _oi_chart_refresh(name, tf):
    with app.app_context():
        result = _oi_index_price(name, tf)
    with _OI_CHART_GUARD:
        if result[0]:
            _OI_CHART_LAST[name,tf] = result[0]
    return result

def _oi_chart_for_response(name, tf):
    # At most one future per validated index/timeframe. No option rows in futures.
    key = (name,tf)
    with _OI_CHART_GUARD:
        task = _OI_CHART_TASKS.get(key)
        if task is None or task.done():
            task = _OI_CHART_POOL.submit(_oi_chart_refresh,name,tf)
            _OI_CHART_TASKS[key] = task
    try:
        return task.result(timeout=_OI_CHART_WAIT)
    except concurrent.futures.TimeoutError:
        app.logger.info('OI chart still loading: %s %s', name, tf)
    except Exception as exc:
        app.logger.warning('OI chart unavailable: %s',type(exc).__name__)
    with _OI_CHART_GUARD:
        return _OI_CHART_LAST.get(key,[]), True

@app.route('/api/index-price')
def index_price_api():
    if not active_subscription(current_user()):
        return jsonify(message='Access required'),403
    name=request.args.get('index','NIFTY')
    tf=request.args.get('tf','5')
    if name not in INDEX_OI_KEYS or tf not in ('1','5','15','30'):
        return jsonify(message='Invalid index or interval'),400
    db.session.remove()
    bars,stale=_oi_chart_for_response(name,tf)
    with _OI_CHART_GUARD:
        task=_OI_CHART_TASKS.get((name,tf))
        pending=bool(task and not task.done())
    if not bars and not pending:
        return jsonify(message='No index candles returned by the feed'),503
    return jsonify(index=name,price_tf=int(tf),price=bars,price_stale=stale,pending=pending),202 if not bars else 200

def index_oi_collect(name,expiry='',tf='5',record_only=False,summary=False,separate=False):
    if name not in INDEX_OI_KEYS or tf not in ('1','5','15','30'): return jsonify(message='Invalid selection'),400
    key=INDEX_OI_KEYS[name]; now=datetime.now(pytz.timezone('Asia/Kolkata')); day=now.date().isoformat()
    try:
        with _OI_FEED_LOCK[name]:
            ck=('contracts',name); cached=INDEX_OI_CACHE.get(ck)
            if not cached or time.time()-cached[0]>300:
                # Only expiry dates are used by this endpoint.
                dates={str(contract.get('expiry','')) for contract in index_oi_get('option/contract',{'instrument_key':key})}
                cached=(time.time(),dates); INDEX_OI_CACHE[ck]=cached
            expiries=sorted(x for x in cached[1] if x>=day)
            if not expiries: raise ValueError('No available expiries')
            expiry=expiry or expiries[0]
            if expiry not in expiries: return jsonify(message='Expiry unavailable'),400
            ck=('chain',name,expiry); cached=INDEX_OI_CACHE.get(ck)
            if not cached or time.time()-cached[0]>=15:
                chain=index_oi_get('option/chain',{'instrument_key':key,'expiry_date':expiry})
                rows=[]
                for x in chain:
                    c=x['call_options']['market_data']; q=x['put_options']['market_data']
                    vals=[float(c['oi']),float(q['oi']),float(c['prev_oi']),float(q['prev_oi'])]
                    if any(not math.isfinite(v) or v<0 for v in vals): raise ValueError('Invalid OI')
                    rows.append(dict(spot=x.get('underlying_spot_price'),strike=float(x['strike_price']),ce=vals[0],pe=vals[1],dc=vals[0]-vals[2],dp=vals[1]-vals[3]))
                if not rows or len({x['strike'] for x in rows})!=len(rows): raise ValueError('Incomplete chain')
                del chain
                cached=(time.time(),rows); INDEX_OI_CACHE[ck]=cached
                for old in list(INDEX_OI_CACHE):
                    if old[:2]==('chain',name) and old!=ck and time.time()-INDEX_OI_CACHE[old][0]>=15:
                        INDEX_OI_CACHE.pop(old,None)
            stamp,rows=cached; ce=sum(x['ce'] for x in rows); pe=sum(x['pe'] for x in rows)
        spot=next((float(x['spot']) for x in rows if isinstance(x.get('spot'),(int,float)) and math.isfinite(x['spot']) and x['spot']>0),None)
        quick=dict(spot=spot,expiry=expiry,expiries=expiries,updated=stamp,
            ce=ce,pe=pe,dc=sum(x['dc'] for x in rows),dp=sum(x['dp'] for x in rows),
            rows=index_oi_top_rows(rows,spot),strike_rows=rows,baselines={},replay=[],
            price=[],price_stale=True,price_tf=int(tf),charts=[[],[]],source='Market snapshot',
            market_hours=now.weekday()<5 and (9,15)<=(now.hour,now.minute)<(15,30))
        with _OI_RECENT_LOCK:
            for selected in ([expiry,''] if expiry==expiries[0] else [expiry]):
                if _OI_RECENT.get((name,selected),{}).get('updated',0)<=stamp:
                    _OI_RECENT[name,selected]=quick
            while len(_OI_RECENT)>24:
                del _OI_RECENT[min(_OI_RECENT,key=lambda k:_OI_RECENT[k]['updated'])]
        if summary:
            return jsonify(quick)
        with INDEX_OI_LOCK[name]:
            storekey='indexoi:'+name+':'+expiry+':'+day
            samples=_market_cache_read('oi',storekey)[0] or []
            observed=datetime.fromtimestamp(stamp,pytz.timezone('Asia/Kolkata'))
            if observed.weekday()<5 and (9,15)<=(observed.hour,observed.minute)<(15,30) and (not samples or stamp>samples[-1][0]):
                samples.append([stamp,ce,pe]); _market_cache_write('oi',storekey,samples)
            strikekey='strikeoi:v2:'+name+':'+expiry+':'+day
            snapshots=_market_cache_read('oi',strikekey)[0] or []
            if observed.weekday()<5 and (9,15)<=(observed.hour,observed.minute)<(15,30) and (not snapshots or stamp-snapshots[-1][0]>=15):
                snapshots.append([stamp,[[x['strike'],x['ce'],x['pe'],x['dc'],x['dp']] for x in rows]])
                _market_cache_write('oi',strikekey,snapshots)
            if record_only: return None
            if not snapshots:
                snapshots=_market_cache_read('oi','strikeoi:v2:'+name+':'+expiry+':',prefix=True)[0] or []
            baselines={}
            for minutes in (5,10,15,30,60,120,180):
                target=stamp-minutes*60
                candidates=[a for a in snapshots if a[0]<=target and target-a[0]<=90 and datetime.fromtimestamp(a[0],pytz.timezone('Asia/Kolkata')).date()==observed.date() and (9,15)<=(observed.hour,observed.minute)<(15,30) and observed.weekday()<5]
                if candidates: baselines[str(minutes)]=candidates[-1]
            if not samples:
                samples=_market_cache_read('oi','indexoi:'+name+':'+expiry+':',prefix=True)[0] or []
            charts=[{},{}]; interval=int(tf)*60
            for t,c,q in samples:
                anchor=int(datetime.fromtimestamp(t,pytz.timezone('Asia/Kolkata')).replace(hour=9,minute=15,second=0,microsecond=0).timestamp())
                bucket=anchor+(int(t)-anchor)//interval*interval
                for chart,v in zip(charts,(c,q)):
                    if bucket not in chart: chart[bucket]=dict(time=bucket,open=v,high=v,low=v,close=v)
                    else:
                        b=chart[bucket]; b['high']=max(b['high'],v); b['low']=min(b['low'],v); b['close']=v
        spot=next((float(x['spot']) for x in rows if isinstance(x.get('spot'),(int,float)) and math.isfinite(x['spot']) and x['spot']>0),None)
        snapshot=dict(spot=spot,expiries=expiries,expiry=expiry,ce=ce,pe=pe,dc=sum(x['dc'] for x in rows),dp=sum(x['dp'] for x in rows),rows=index_oi_top_rows(rows,spot),strike_rows=rows,baselines=baselines,replay=snapshots,charts=[list(x.values()) for x in charts],price=[],price_stale=True,price_tf=int(tf),updated=stamp,source='Market snapshot',market_hours=now.weekday()<5 and (9,15)<=(now.hour,now.minute)<(15,30))
        price=[]; price_stale=True
        try:
            if not separate: price,price_stale=_oi_chart_for_response(name,tf)
        except Exception as exc:
            app.logger.warning('Index price candles unavailable: %s',type(exc).__name__)
        return jsonify(dict(snapshot,price=price,price_stale=price_stale))
    except Exception as e:
        db.session.rollback()
        code=getattr(getattr(e,'response',None),'status_code',None)
        app.logger.warning('Index OI unavailable: %s index=%s HTTP=%s',type(e).__name__,name,code)
        msg={401:'Broker session expired. Reconnect the market data feed.',403:'Broker denied options access.',429:'Broker request limit reached.'}.get(code)
        if isinstance(e,requests.Timeout): msg='Broker request timed out.'
        if str(e) in ('No available expiries','Incomplete chain','Invalid OI'): msg=str(e)
        return jsonify(message=msg or 'Option chain unavailable from the market feed.'),503


def index_oi_background():
    while True:
        try:
            now=datetime.now(pytz.timezone('Asia/Kolkata'))
            if now.weekday()<5 and (9,15)<=(now.hour,now.minute)<(15,30):
                for name in INDEX_OI_KEYS:
                    with app.app_context():
                        index_oi_collect(name,record_only=True)
        except Exception as exc:
            app.logger.warning('Index OI background: %s',type(exc).__name__)
        time.sleep(30)

# Zone Analytics: historical replay, separate from the current fresh-zone list.
SFP_ANALYTICS_JOBS = {}
SFP_ANALYTICS_LOCK = threading.RLock()
SFP_ANALYTICS_TFS = ('day','week','month','quarter','halfyear')


def _analytics_completed(rows, tf):
    now=datetime.now(_ZONE_IST)
    ordered=sorted({str(r[0]):r for r in rows if len(r)>=6}.values(),key=lambda r:str(r[0]))
    if tf in ('15minute','125minute'): return completed_zone_intraday(ordered,int(tf[:-6]))
    def closed(r):
        d=pd.Timestamp(r[0]).date()
        if tf=='day': return d<now.date() or (d==now.date() and now.hour*60+now.minute>=930)
        if tf=='week':
            monday=now.date()-timedelta(days=now.weekday())
            return d<monday or (d<=now.date() and (now.weekday()>=5 or (now.weekday()==4 and now.hour*60+now.minute>=930)))
        months={'month':1,'quarter':3,'halfyear':6}[tf]
        return (d.year*12+d.month-1)//months < (now.year*12+now.month-1)//months
    return [r for r in ordered if closed(r)]


def _analytics_replay(candles,symbol,sector,tf,body_min=0.70):
    rows=_analytics_completed(candles,tf)
    if len(rows)<2: return []
    zones=scan_four_institutional_zones(rows,float(rows[-1][4]),symbol,tf,apply_cmp_filter=False,historical=True)
    stamp={str(r[0]):i for i,r in enumerate(rows)}
    ohlc=[tuple(map(float,r[1:5])) for r in rows]
    ema=pd.Series([c[3] for c in ohlc]).ewm(span=20,adjust=False,min_periods=20).mean().tolist()
    events=[]
    for z in zones:
        i=stamp.get(z.get('exitCandleDate'))
        if i is None: continue
        p,d=float(z['proximal']),float(z['distal']); side=z['bias']; sign=1 if side=='DEMAND' else -1
        if sign*(p-d)<=0: continue
        entry=None; expiry=len(rows); inside=False; touches=0; stop=None
        for j in range(i+1,len(rows)):
            o,h,l,c=ohlc[j]
            touch=l<=p<=h
            band=l<=max(p,d) and h>=min(p,d)
            broken=zone_strong_stop(o,h,l,c,side,d,body_min)
            if entry is None and touch: entry=j
            if band and not inside:
                touches+=1
                if touches==2: expiry=min(expiry,j)
            inside=band
            if broken:
                stop=j; expiry=min(expiry,j); break
        events.append(dict(z=z,i=i,entry=entry,expiry=expiry,stop=stop,p=p,d=d,sign=sign))
    output=[]
    for e in events:
        z=e['z']; i=e['i']; entry=e['entry']; stop=e['stop']; p=e['p']; d=e['d']; sign=e['sign']; risk=abs(p-d)
        targets={'rr2':round(p+sign*2*risk,2),'ema20':None,'opposite':None}
        if entry is not None:
            v=ema[entry-1] if entry>0 else float('nan')
            if math.isfinite(v) and sign*(v-p)>0: targets['ema20']=round(v,2)
            opp=[a['p'] for a in events if a['sign']!=sign and a['i']<entry and a['expiry']>=entry and sign*(a['p']-p)>0]
            if opp: targets['opposite']=min(opp,key=lambda x:abs(x-p))
        results={}
        for kind,level in targets.items():
            status='NOT_TRIGGERED' if entry is None else ('UNAVAILABLE' if level is None or level<=0 else 'ACTIVE'); hit=None
            if status=='ACTIVE':
                for j in range(entry,(stop+1 if stop is not None else len(rows))):
                    o,h,l,c=ohlc[j]; reached=h>=level if sign==1 else l<=level
                    if j==entry and reached:
                        status='AMBIGUOUS'; hit=j; break # OHLC cannot order first touch and target
                    if reached: status='TARGET_HIT'; hit=j; break
                    if j==stop: status='STOP_CLOSED'; hit=j; break
            exit_price=float(rows[hit][4]) if status=='STOP_CLOSED' else level if status=='TARGET_HIT' else None
            results[kind]={'price':level,'status':status,'time':str(rows[hit][0]) if hit is not None else None,'exitPrice':exit_price,'returnPct':round(sign*(exit_price-p)/p*100,3) if exit_price is not None else None,'realizedR':round(sign*(exit_price-p)/risk,2) if exit_price is not None else None}
        # Excursion until strong exit / last available bar; exclude entry bar's uncertain high/low.
        excursion=None
        if entry is not None:
            after=ohlc[entry+1:stop+1 if stop is not None else len(rows)]
            excursion=round(max([0]+[sign*((c[1] if sign==1 else c[2])-p) for c in after]),2)
        output.append({'symbol':symbol,'sector':sector,'tf':tf,'bias':z['bias'],'pattern':z['pattern'],'formed':str(rows[i][0]),'entryTime':str(rows[entry][0]) if entry is not None else None,'entry':p,'distal':d,'stopTime':str(rows[stop][0]) if stop is not None and entry is not None else None,'stopClose':float(rows[stop][4]) if stop is not None and entry is not None else None,'maxFavorable':excursion,'targets':results})
    return output


# Rolling annual zone report. Shared across subscribers; one worker per process.
# Only simulated entries/zone formations in the report window are counted.
SFP_ANALYTICS_CACHE_DIR = Path(os.getenv('SFP_ANALYTICS_CACHE_DIR', os.path.join(basedir, '.sfp-zone-analytics')))
SFP_ANNUAL_JOB = None
SFP_ANNUAL_VERSION = 'location-execution-v7-two-base-rbr'
SFP_ANNUAL_BAR_VERSION = 'annual-v2'
SFP_ANNUAL_TARGETS = ('rr2','opposite','ema20','any')
SFP_ANNUAL_STATUSES = ('TARGET_HIT','STOP_CLOSED','ACTIVE','NOT_TRIGGERED','UNAVAILABLE','AMBIGUOUS')


def _annual_dates(now=None):
    now=now or datetime.now(_ZONE_IST)
    end=now.date() if (now.hour,now.minute)>=(15,32) else now.date()-timedelta(days=1)
    while end.weekday()>=5: end-=timedelta(days=1)
    try: start=end.replace(year=end.year-1)+timedelta(days=1)
    except ValueError: start=end.replace(year=end.year-1,day=28)+timedelta(days=1)
    return start,end


def _annual_stamp_date(row):
    return date.fromisoformat(str(row[0])[:10])


def _annual_period_end(row,tf):
    d=_annual_stamp_date(row)
    if tf=='week': return d+timedelta(days=4-d.weekday()) if d.weekday()<=4 else d
    months={'month':1,'quarter':3,'halfyear':6}.get(tf)
    if months:
        m=((d.month-1)//months+1)*months
        return date(d.year,m,calendar.monthrange(d.year,m)[1])
    return d


def _annual_completed(rows,tf,end):
    return [r for r in _analytics_completed(rows,tf) if _annual_period_end(r,tf)<=end]


def _annual_aggregate_5m(raw):
    # The NSE cash session is 09:15–15:30. Require every source bar in a bucket.
    # Build both timeframes from one download, not separate year-long API scans.
    sessions={}
    for r in raw:
        try:
            t=datetime.fromisoformat(str(r[0])); t=t.astimezone(_ZONE_IST) if t.tzinfo else _ZONE_IST.localize(t)
            off=t.hour*60+t.minute-555
            if not 0<=off<375 or off%5 or t.second: continue
            v=tuple(float(x) for x in r[1:6]); o,h,l,c,vol=v
            if not all(math.isfinite(x) for x in v) or not (0<l<=min(o,c)<=max(o,c)<=h) or vol<0: continue
            sessions.setdefault(t.date(),{})[off]=(t,*v)
        except (ValueError,TypeError,IndexError,OverflowError): continue
    out={'15minute':[],'125minute':[]}; incomplete=[]
    for day,group in sorted(sessions.items()):
        if len(group)!=75: incomplete.append(day.isoformat())
        for tf,minutes in (('15minute',15),('125minute',125)):
            for offset in range(0,375,minutes):
                bars=[group.get(i) for i in range(offset,offset+minutes,5)]
                if any(b is None for b in bars): continue
                out[tf].append([bars[0][0].isoformat(),bars[0][1],max(b[2] for b in bars),min(b[3] for b in bars),bars[-1][4],sum(b[5] for b in bars)])
    return out,incomplete


# Throttle annual requests independently to reserve bandwidth for the live scanner.
# Upstox standard API limit includes a 30-minute rolling window.
SFP_ANNUAL_API_LOCK=threading.Lock()
SFP_ANNUAL_API_NEXT=0.0

_annual_credit=300.0
_annual_tick=time.monotonic()

def _annual_wait():
    global _annual_credit,_annual_tick,SFP_ANNUAL_API_NEXT
    interval=max(1.2,float(os.getenv('SFP_ANNUAL_REQUEST_SPACING','1.2')))
    while True:
        with SFP_ANNUAL_API_LOCK:
            now=time.monotonic()
            _annual_credit=min(300.0,_annual_credit+(now-_annual_tick)/interval)
            _annual_tick=now
            delay=max(SFP_ANNUAL_API_NEXT-now,(1-_annual_credit)*interval)
            if delay<=0.000001:
                _annual_credit-=1
                SFP_ANNUAL_API_NEXT=now+(interval if 'SFP_ANNUAL_REQUEST_SPACING' in os.environ else 0.35)
                return
        time.sleep(delay)

def _annual_api_get(item,unit,interval,begin,end):
    global SFP_ANNUAL_API_NEXT
    instrument=urllib.parse.quote(item['isin'],safe='')
    url=f'https://api.upstox.com/v3/historical-candle/{instrument}/{unit}/{interval}/{end}/{begin}'
    headers={'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN}
    last='No response'
    for attempt in range(3):
        _annual_wait()
        try:
            with HISTORY_API_SLOTS:
                response=HTTP_SESSION.get(url,headers=headers,timeout=(5,30))
            if response.ok:
                rows=(response.json().get('data') or {}).get('candles')
                if isinstance(rows,list): return rows
                last='Invalid candle response'
            else:
                last=f'Upstox HTTP {response.status_code}'
                if response.status_code==429:
                    try: wait=max(60,min(1800,float(response.headers.get('Retry-After',120))))
                    except (ValueError,TypeError): wait=120
                    with SFP_ANNUAL_API_LOCK:
                        SFP_ANNUAL_API_NEXT=max(SFP_ANNUAL_API_NEXT,time.monotonic()+wait)
                    # Do not force every remaining window to fail immediately.
                    if attempt==2: break
                elif response.status_code not in (500,502,503,504): break
        except (requests.RequestException,ValueError,TypeError) as e:
            last=type(e).__name__
        if attempt<2: time.sleep(2**attempt)
    raise RuntimeError(f'{last} ({unit}/{interval}, {begin} to {end})')

def _annual_cache_read(path):
    try:
        with gzip.open(path,'rt',encoding='utf-8') as f: obj=json.load(f)
        return obj if obj.get('version')==SFP_ANNUAL_BAR_VERSION else {}
    except (OSError,ValueError,TypeError,AttributeError): return {}

def _annual_cache_write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(f'.{threading.get_ident()}.tmp')
    try:
        with gzip.open(tmp,'wt',encoding='utf-8') as f:
            json.dump(dict(obj,version=SFP_ANNUAL_BAR_VERSION),f,separators=(',',':'))
        os.replace(tmp,path)
    except OSError:
        app.logger.warning('Annual candle cache write unavailable')
        try: tmp.unlink(missing_ok=True)
        except OSError: pass

def _annual_intraday(item,start,end,expected_days):
    # Persist each successfully downloaded window. Recover missing sessions on retry
    # without restarting the entire annual scan; never discard other valid sessions.
    begin=start-timedelta(days=90)
    cache=SFP_ANALYTICS_CACHE_DIR/('intraday-v2-'+hashlib.sha256(item['isin'].encode()).hexdigest()[:32]+'.json.gz')
    stored=_annual_cache_read(cache)
    if not stored:
        # Reuse earlier successful annual snapshots after upgrading.
        legacy=SFP_ANALYTICS_CACHE_DIR/('bars-'+hashlib.sha256(item['isin'].encode()).hexdigest()[:32]+'.json.gz')
        try:
            with gzip.open(legacy,'rt',encoding='utf-8') as f: previous=json.load(f)
            if previous.get('version')=='annual-v1': stored=previous
        except (OSError,ValueError,TypeError,AttributeError): pass
    old=stored.get('bars',{})
    by_tf={tf:{str(r[0]):r for r in old.get(tf,[]) if begin<=_annual_stamp_date(r)<=end}
           for tf in ('15minute','125minute')}
    expected=sorted({d for d in expected_days if begin<=d<=end})
    if not expected: raise RuntimeError('No daily sessions available for intraday coverage validation')

    def gaps():
        result={}
        for tf,n in (('15minute',25),('125minute',3)):
            perday=defaultdict(int)
            for r in by_tf[tf].values(): perday[_annual_stamp_date(r)]+=1
            result[tf]={d for d in expected if perday.get(d,0)!=n}
        return result

    def save():
        _annual_cache_write(cache,{'bars':{tf:list(bars.values()) for tf,bars in by_tf.items()}})

    missing=gaps()
    needed=sorted(missing['15minute']|missing['125minute'])
    # Date-window packing, preserving upstream monthly date range limit.
    windows=[]
    for d in needed:
        if not windows or d>windows[-1][0]+timedelta(days=27):
            windows.append([d,d])
        else: windows[-1][1]=d
    errors=[]
    for first,last in windows:
        try:
            raw=_annual_api_get(item,'minutes',5,first,last)
            agg,_=_annual_aggregate_5m(raw)
            for tf,rows in agg.items():
                by_tf[tf].update({str(r[0]):r for r in rows})
            save()
        except Exception as exc:
            errors.append(str(exc)[:180])
            # Auth errors affect all subsequent windows for this scan.
            if 'HTTP 401' in str(exc) or 'HTTP 403' in str(exc): break
    missing=gaps()
    valid={}
    for tf,rows in by_tf.items():
        # Drop only incomplete sessions; the replay accounts for their dates.
        valid[tf]=sorted((r for r in rows.values() if _annual_stamp_date(r) not in missing[tf]),key=lambda r:str(r[0]))
    return valid,missing,errors

def _annual_long_history(item,source,end,base):
    # High timeframe formations (and 20 EMA warm-up) require more than four years.
    years={'day':4,'week':5,'month':12}[source]
    begin=end-timedelta(days=366*years)
    cache=SFP_ANALYTICS_CACHE_DIR/('long-'+source+'-'+hashlib.sha256(item['isin'].encode()).hexdigest()[:32]+'.json.gz')
    stored=_annual_cache_read(cache)
    rows=stored.get('rows',[])
    through=stored.get('through')
    if stored.get('begin')!=begin.isoformat() and (not stored.get('begin') or stored['begin']>begin.isoformat()):
        through=None
    try:
        if not through or through<end.isoformat():
            first=begin if not through else max(begin,date.fromisoformat(through)-timedelta(days=45))
            new=_annual_api_get(item,{'day':'days','week':'weeks','month':'months'}[source],1,first,end)
            if not new: raise RuntimeError(f'Empty {source} historical response')
            rows=sorted({str(r[0]):r for r in rows+new if len(r)>=6}.values(),key=lambda r:str(r[0]))
            completed=_annual_completed(rows,source,end)
            # On a stale/empty latest period, leave the cache eligible for retry.
            if completed and _annual_period_end(completed[-1],source)>=end-timedelta(days={'day':4,'week':14,'month':40}[source]):
                _annual_cache_write(cache,{'rows':rows,'through':end.isoformat(),'begin':min(begin.isoformat(),stored.get('begin',begin.isoformat()))})
    except Exception:
        if not base and not rows: raise
    return _annual_completed(_period_rows(base+rows,source),source,end)


# Location/Execution replay. All timestamps are completed candle closing times in IST.
SFP_EXECUTION_TF={'day':'15minute','week':'125minute','month':'day','quarter':'week','halfyear':'month'}

def _mtf_bar_times(rows,tf,sessions):
    from bisect import bisect_right
    starts=[]; ends=[]
    for r in rows:
        d=_annual_stamp_date(r)
        if tf in ('15minute','125minute'):
            t=pd.Timestamp(r[0]); t=t.tz_localize('Asia/Kolkata') if t.tzinfo is None else t.tz_convert('Asia/Kolkata')
            starts.append(t.timestamp()); ends.append((t+pd.Timedelta(minutes=int(tf[:-6]))).timestamp()); continue
        end=_annual_period_end(r,tf); k=bisect_right(sessions,end)-1
        last=sessions[k] if k>=0 and sessions[k]>=d else end
        starts.append(_ZONE_IST.localize(datetime.combine(d,datetime.min.time()).replace(hour=9,minute=15)).timestamp())
        ends.append(_ZONE_IST.localize(datetime.combine(last,datetime.min.time()).replace(hour=15,minute=30)).timestamp())
    return np.array(starts),np.array(ends)


def _mtf_iso(t):
    return datetime.fromtimestamp(float(t),_ZONE_IST).isoformat()


def _mtf_catalog(rows,tf,symbol,sessions,gap_days=()):
    starts,ends=_mtf_bar_times(rows,tf,sessions)
    vals=np.asarray([list(map(float,r[1:5])) for r in rows],dtype=float).reshape(-1,4)
    stamp={str(r[0]):i for i,r in enumerate(rows)}
    zones=[]
    gap_times=np.array([_ZONE_IST.localize(datetime.combine(d,datetime.min.time())).timestamp() for d in sorted(gap_days)],dtype=float)
    if len(rows)>=2:
        for z in scan_four_institutional_zones(rows,float(rows[-1][4]),symbol,tf,apply_cmp_filter=False,historical=True):
            i=stamp.get(z['exitCandleDate']); p=float(z['proximal']); d=float(z['distal']); sign=1 if z['bias']=='DEMAND' else -1
            if i is None or sign*(p-d)<=0: continue
            origin=stamp.get(z.get('incomingCandleDate'),i)
            if np.any((gap_times>=starts[origin])&(gap_times<=ends[i])): continue
            o,h,l,c=vals[i+1:].T; span=h-l
            stop=(span>0)&(np.abs(c-o)>=.70*span)&(sign*(c-o)<0)&(sign*(c-d)<0)
            a=np.flatnonzero(stop); stop_i=i+1+int(a[0]) if len(a) else None
            band=(l<=max(p,d))&(h>=min(p,d)); visits=np.flatnonzero(band&~np.r_[False,band[:-1]]) if len(band) else []
            second=i+1+int(visits[1]) if len(visits)>1 else None
            expiry=min([ends[k] for k in (stop_i,second) if k is not None],default=float('inf'))
            zones.append(dict(z=z,i=i,p=p,d=d,sign=sign,born=ends[i],stop=ends[stop_i] if stop_i is not None else float('inf'),stopPrice=float(vals[stop_i,3]) if stop_i is not None else None,expiry=expiry))
    ema=pd.Series(vals[:,3],dtype=float).ewm(span=20,adjust=False,min_periods=20).mean().to_numpy()
    return dict(rows=rows,starts=starts,ends=ends,vals=vals,zones=zones,ema=ema,gaps=gap_times)


def _mtf_period_group(ts,tf):
    d=datetime.fromtimestamp(float(ts),_ZONE_IST).date()
    if tf=='day': return d.toordinal()
    if tf=='week': return (d-timedelta(days=d.weekday())).toordinal()
    n={'month':1,'quarter':3,'halfyear':6}[tf]
    return (d.year*12+d.month-1)//n


def _mtf_replay(location,execution,outcome,tf,symbol,sector,start,end,diagnostics=None):
    # Retest events belong to the LOCATION timeframe, not execution candles.
    # A brief 15m/125m bounce cannot prematurely end a higher timeframe visit.
    # One confirmed entry per location zone, using the first location visit.
    E=execution; es,ee,ev=E['starts'],E['ends'],E['vals']; O=outcome
    stats=diagnostics if diagnostics is not None else {}
    for side in ('DEMAND','SUPPLY'):
        stats.setdefault(side,{'visits':0,'matched':0,'entries':0})
    if not len(ee): return []
    lo_start=_ZONE_IST.localize(datetime.combine(start,datetime.min.time())).timestamp()
    hi_end=_ZONE_IST.localize(datetime.combine(end+timedelta(days=1),datetime.min.time())).timestamp()
    groups=np.asarray([_mtf_period_group(t,tf) for t in es])
    _,group_ids=np.unique(groups,return_inverse=True)
    # Index the lower-timeframe zone catalog once by sign and proximal; do not
    # iterate every historical execution zone for each entry candle.
    by_sign={}
    for direction in (1,-1):
        ordered=sorted((x for x in E['zones'] if x['sign']==direction),key=lambda x:x['p'])
        by_sign[direction]=(np.asarray([x['p'] for x in ordered]),ordered)
    results=[]
    for loc in location['zones']:
        z=loc['z']; p,d,sign=loc['p'],loc['d'],loc['sign']; low,high=sorted((p,d))
        stage=stats[z['bias']]
        begin=int(np.searchsorted(es,loc['born'],side='left')); limit=int(np.searchsorted(ee,loc['stop'],side='left'))
        if begin>=limit: continue
        # A known earlier touch before execution data starts is not fresh.
        if loc['born']<es[0]:
            prior=location['vals'][(location['starts']>=loc['born'])&(location['ends']<=es[0])]
            if len(prior) and np.any((prior[:,2]<=high)&(prior[:,1]>=low)): continue
        o,h,l,c=ev[begin:limit].T; band=(l<=high)&(h>=low)
        touches=np.flatnonzero(band)
        if not len(touches): continue
        first=begin+int(touches[0])
        # A continuous location-timeframe visit may include multiple departures
        # and returns on the execution timeframe. End only after the first
        # location period without a touch (allow its first departure close).
        touched_groups=np.unique(group_ids[begin+touches])
        end_group=int(touched_groups[0])
        for g in touched_groups[1:]:
            if int(g)!=end_group+1: break
            end_group=int(g)
        last=min(limit-1,int(np.searchsorted(group_ids,end_group,side='right')))
        in_report=ee[last]>=lo_start and ee[first]<hi_end
        if in_report: stage['visits']+=1
        if ee[last]<lo_start: continue
        prices,ordered=by_sign[sign]
        j0=int(np.searchsorted(prices,low,side='left')); j1=int(np.searchsorted(prices,high,side='right'))
        # Same-area execution: proximal must actually be inside the location.
        # A distal wick beyond the location is allowed; location invalidation
        # is still solely a strong location candle close.
        candidates=[x for x in ordered[j0:j1] if x['born']<=ee[last] and x['expiry']>=es[first]]
        if candidates and in_report: stage['matched']+=1
        entry_idx=None; chosen=None; usable_candidates=False
        # Track each execution zone's first touch during this visit. A close
        # beyond proximal after the touch or the confirmed departure of a newly
        # formed zone is the signal; no extra entry-colour filter.
        for ex in candidates:
            born=ex['born']
            k=max(first,int(np.searchsorted(ee,born,side='right')))
            expiry=min(ex['expiry'],ex['stop'],loc['stop'])
            cap=min(last+1,int(np.searchsorted(ee,expiry,side='left')))
            if cap<=first: continue
            usable_candidates=True
            new_idx=int(ex['i'])
            if first<=new_idx<cap and es[first]<=born<=ee[new_idx] and ee[new_idx]==born:
                j=new_idx
                if sign*(ev[j,3]-ex['p'])>0 and sign*(ev[j,3]-d)>0:
                    # The new zone is confirmed at its departure close.
                    if entry_idx is None or j<entry_idx or (j==entry_idx and born>chosen['born']):
                        entry_idx=j; chosen=ex
            if k>=cap: continue
            segment=ev[k:cap]
            touched=(segment[:,2]<=max(ex['p'],ex['d']))&(segment[:,1]>=min(ex['p'],ex['d']))
            if not np.any(touched): continue
            # Actual cross or a candle that trades in the zone and closes
            # beyond its proximal. No entry after price is already far away.
            prev=np.r_[ev[k-1,3] if k else segment[0,0],segment[:-1,3]]
            confirmed=np.flatnonzero(np.maximum.accumulate(touched)&(sign*(segment[:,3]-ex['p'])>0)&(sign*(segment[:,3]-d)>0)&(touched|(sign*(prev-ex['p'])<=0)))
            if len(confirmed):
                j=k+int(confirmed[0])
                if entry_idx is None or j<entry_idx or (j==entry_idx and born>chosen['born']):
                    entry_idx=j; chosen=ex
        if entry_idx is None and not usable_candidates:
            # No valid execution zone: use the location base wick after a touch.
            # Require a completed execution candle back inside the valid side.
            for j in range(first,last+1):
                if sign*(ev[j,3]-d)>0 and ee[j]<loc['stop']:
                    entry_idx=j
                    chosen=dict(z={'pattern':'Base wick confirmation'},p=d,d=d,born=loc['born'])
                    break
        if entry_idx is None: continue
        et=float(ee[entry_idx]); price=float(ev[entry_idx,3]); risk=sign*(price-d)
        if np.any((E['gaps']>=min(loc['born'],chosen['born']))&(E['gaps']<=et)): continue
        if et<lo_start or et>=hi_end or risk<=0: continue
        stage['entries']+=1
        # Freeze the opposite location zone and latest completed location EMA at entry.
        targets={'rr2':round(price+sign*2*risk,2),'opposite':None,'ema20':None}
        li=int(np.searchsorted(location['ends'],et,side='right'))-1
        if li>=0:
            ema=location['ema'][li]
            if math.isfinite(ema) and sign*(ema-price)>0: targets['ema20']=round(float(ema),2)
        opp=[x['p'] for x in location['zones'] if x['sign']!=sign and x['born']<=et<x['expiry'] and sign*(x['p']-price)>0]
        if opp: targets['opposite']=min(opp,key=lambda x:abs(x-price))
        stop=loc['stop']; stop_known=math.isfinite(stop)
        # Targets are evaluated only on bars entirely after entry and not beyond the
        # location exit close. A target touched inside a stop bar occurs before its close.
        future_gaps=O['gaps'][O['gaps']>et]
        first_gap=float(future_gaps[0]) if len(future_gaps) else float('inf')
        a=int(np.searchsorted(O['starts'],et,side='left')); b=int(np.searchsorted(O['ends'],min(stop,first_gap),side='right'))
        bars=O['vals'][a:b]; times=O['ends'][a:b]
        favorable=(bars[:,1]-price) if sign==1 else (price-bars[:,2])
        outcomes={}
        for kind,level in targets.items():
            status='UNAVAILABLE' if level is None or level<=0 else 'ACTIVE'; when=exitprice=None
            if status=='ACTIVE':
                hit=np.flatnonzero((bars[:,1]>=level) if sign==1 else (bars[:,2]<=level))
                if len(hit): status='TARGET_HIT'; when=_mtf_iso(times[int(hit[0])]); exitprice=level
                elif first_gap<stop: status='UNAVAILABLE'
                elif stop_known: status='STOP_CLOSED'; when=_mtf_iso(stop); exitprice=loc['stopPrice']
            outcomes[kind]=dict(price=level,status=status,time=when,exitPrice=exitprice,returnPct=round(sign*(exitprice-price)/price*100,3) if exitprice is not None else None,realizedR=round(sign*(exitprice-price)/risk,3) if exitprice is not None else None)
        # Combined mode counts a confirmed trade once, using the earliest
        # of the three valid targets. If more than one target hits on the same
        # bar, the nearer target was reachable first in price terms.
        hits=[(k,v) for k,v in outcomes.items() if v['status']=='TARGET_HIT']
        losses=[(k,v) for k,v in outcomes.items() if v['status']=='STOP_CLOSED']
        running=[(k,v) for k,v in outcomes.items() if v['status']=='ACTIVE']
        if hits:
            key,chosen_result=min(hits,key=lambda item:(item[1]['time'],abs(item[1]['price']-price)))
        elif losses:
            key,chosen_result=losses[0]
        elif running:
            key,chosen_result=running[0]
        else:
            key,chosen_result=next(iter(outcomes.items()))
        outcomes['any']=dict(chosen_result,targetType=key if chosen_result['status']=='TARGET_HIT' else None)
        results.append(dict(symbol=symbol,sector=sector,tf=tf,executionTf=SFP_EXECUTION_TF[tf],bias=z['bias'],pattern=z['pattern'],formed=_mtf_iso(loc['born']),entryTime=_mtf_iso(et),entry=price,proximal=p,distal=d,executionPattern=chosen['z']['pattern'],executionProximal=chosen['p'],executionDistal=chosen['d'],executionFormed=_mtf_iso(chosen['born']),stopTime=_mtf_iso(stop) if stop_known else None,stopClose=loc['stopPrice'],maxFavorable=round(float(max(0,np.max(favorable))) if len(favorable) else 0,2),targets=outcomes))
    return results


def _annual_select_rows(rows,start,end):
    # Count first retests in the year even if their zone was created earlier.
    # Untriggered zones are counted only when formed during the year.
    return [r for r in rows if start.isoformat()<=str(r['entryTime'] or r['formed'])[:10]<=end.isoformat()]


def _annual_connect(path):
    con=sqlite3.connect(str(path),timeout=20)
    con.row_factory=sqlite3.Row
    return con


def _annual_init(path):
    with _annual_connect(path) as con:
        con.execute('PRAGMA journal_mode=WAL')
        con.executescript('''CREATE TABLE IF NOT EXISTS scan (tf TEXT, symbol TEXT, coverage TEXT, first TEXT, last TEXT, note TEXT, diagnostics TEXT, PRIMARY KEY(tf,symbol));
        CREATE TABLE IF NOT EXISTS result (tf TEXT, symbol TEXT, bias TEXT, event TEXT, entered INTEGER, rr2 TEXT, opposite TEXT, ema20 TEXT, any_target TEXT, payload TEXT);
        CREATE INDEX IF NOT EXISTS annual_result_tf ON result(tf,bias,event);
        CREATE INDEX IF NOT EXISTS annual_result_symbol ON result(tf,symbol);''')


def _annual_store(path,tf,symbol,coverage,first,last,note,rows,diagnostics=None):
    with _annual_connect(path) as con:
        # A transient retry failure must not erase previously verified partial results.
        previous=con.execute('SELECT coverage,note FROM scan WHERE tf=? AND symbol=?',(tf,symbol)).fetchone()
        if coverage=='missing' and previous and previous['coverage'] in ('full','partial'):
            con.execute('UPDATE scan SET note=? WHERE tf=? AND symbol=?',((previous['note'] or '')+' | Retry: '+note[:180],tf,symbol))
            return
        con.execute('DELETE FROM result WHERE tf=? AND symbol=?',(tf,symbol))
        con.executemany('INSERT INTO result VALUES (?,?,?,?,?,?,?,?,?,?)',[(tf,symbol,r['bias'],r['entryTime'] or r['formed'],int(bool(r['entryTime'])),r['targets']['rr2']['status'],r['targets']['opposite']['status'],r['targets']['ema20']['status'],r['targets']['any']['status'],json.dumps(r,separators=(',',':'),allow_nan=False)) for r in rows])
        con.execute('INSERT OR REPLACE INTO scan VALUES (?,?,?,?,?,?,?)',(tf,symbol,coverage,first,last,note,json.dumps(diagnostics or {})))


def _annual_worker(job,items,force=False):
    path=job['path']; start,end=job['start'],job['end']
    try:
        _annual_init(path)
        with _annual_connect(path) as con:
            existing={(r['tf'],r['symbol']):r['coverage'] for r in con.execute('SELECT tf,symbol,coverage FROM scan')}
        def work(item,phase):
            symbol=item['symbol']; instrument=item['isin']; sector=item.get('sector','')
            todo=[tf for tf in phase if (tf,symbol) not in existing or existing[(tf,symbol)]=='missing' or force]
            if not todo: return
            with SFP_ANALYTICS_LOCK: job['active'].add(symbol)
            data={}; errors={}; intraday_gaps={}; intraday_errors=[]
            for source in ('day','week','month'):
                if source!='day' and not (set(todo)&({'week','quarter'} if source=='week' else {'month','quarter','halfyear'})): continue
                try:
                    # Reuse verified live-scanner memory if present, otherwise use
                    # the annual V3 cache directly (no duplicate four-year V2 scan).
                    with CANDLE_CACHE_LOCK:
                        entry=CANDLE_CACHE.get(f'{instrument}_{source}_4y_v1',{})
                        cached=entry.get('candles',[]) if entry.get('ts') else []
                    base=_annual_completed(cached,source,end)
                    data[source]=_annual_long_history(item,source,end,base)
                except Exception as e: errors[source]=str(e)[:180]
            for source in ('week','month'):
                if data.get('day') and (source in data or source in errors):
                    try:
                        data[source]=_fill_closed_periods(data['day'],data.get(source,[]),source,end)
                    except Exception:
                        app.logger.warning('Period recovery skipped for %s %s',symbol,source)
            if 'month' in data:
                for tf in ('quarter','halfyear'): data[tf]=_annual_completed(aggregate_candles(data['month'],tf),tf,end)
            def load_intraday():
                nonlocal intraday_gaps,intraday_errors
                try:
                    if not data.get('day'): raise RuntimeError('Daily history unavailable for coverage validation')
                    bars,intraday_gaps,intraday_errors=_annual_intraday(item,start,end,{_annual_stamp_date(r) for r in data['day']})
                    data.update(bars)
                except Exception as e:
                    errors['15minute']=errors['125minute']=str(e)[:180]
            sessions=sorted({_annual_stamp_date(r) for r in data.get('day',[])})
            catalogs={}
            def catalog(tf):
                if tf not in catalogs: catalogs[tf]=_mtf_catalog(data.get(tf,[]),tf,symbol,sessions,intraday_gaps.get(tf,()))
                return catalogs[tf]
            for tf in sorted(todo,key=lambda t:t in ('day','week')):
                if tf in ('day','week') and '15minute' not in data and '15minute' not in errors: load_intraday()
                cs=data.get(tf) or []; first=last=None; note=''; coverage='missing'; rows=[]; diagnostics={}
                try:
                    if len(cs)<2: raise RuntimeError(errors.get(tf,errors.get('month','Insufficient completed candles')))
                    first=str(cs[0][0]); last=str(cs[-1][0]); firstday=_annual_stamp_date(cs[0]); lastday=_annual_period_end(cs[-1],tf)
                    tolerance={'15minute':7,'125minute':7,'day':7,'week':14,'month':40,'quarter':100,'halfyear':190}[tf]
                    if lastday<end-timedelta(days=tolerance): raise RuntimeError('Latest historical period missing')
                    if firstday>start:
                        coverage='partial'; note='Starts after report window (e.g. recent listing)'
                    elif tf in ('15minute','125minute') and firstday>start-timedelta(days=60):
                        coverage='partial'; note='Limited pre-window zone history'
                    elif tf in ('15minute','125minute') and ({_annual_stamp_date(c) for c in data.get('day',[]) if start-timedelta(days=90)<=_annual_stamp_date(c)<start} - {_annual_stamp_date(c) for c in cs}):
                        coverage='partial'; note='Missing pre-window sessions'
                    else: coverage='full'
                    ex_tf=SFP_EXECUTION_TF[tf]
                    ex=data.get(ex_tf) or []
                    if not sessions or len(ex)<2:
                        raise RuntimeError(errors.get(ex_tf, intraday_errors[0] if intraday_errors and ex_tf in ('15minute','125minute') else 'Execution history unavailable'))
                    ex_last=_annual_period_end(ex[-1],ex_tf)
                    if ex_last<end-timedelta(days={'15minute':7,'125minute':7,'day':7,'week':14,'month':40}[ex_tf]):
                        coverage='partial'; note='Latest execution history missing'
                    if _annual_stamp_date(ex[0])>start: coverage='partial'; note='Execution history starts after reporting window'
                    if ex_tf in ('15minute','125minute'):
                        missing_days=intraday_gaps.get(ex_tf,set())
                        report_gaps=sum(d>=start for d in missing_days)
                        if report_gaps or missing_days:
                            coverage='partial'; note=f'{report_gaps} missing reporting sessions; {len(missing_days)-report_gaps} warm-up gaps. Verified entries only.'
                            if intraday_errors: note+=' '+intraday_errors[0]
                        elif coverage=='full':
                            note='Full reporting-year sessions; 90-day execution warm-up limits older zones.'
                    if tf in ('quarter','halfyear') and len(cs)<12: coverage='partial'; note='Limited higher-timeframe formation history'
                    outcome_tf=ex_tf if tf in ('day','week') else 'day'
                    rows=_annual_select_rows(_mtf_replay(catalog(tf),catalog(ex_tf),catalog(outcome_tf),tf,symbol,sector,start,end,diagnostics),start,end)
                    from collections import Counter
                    app.logger.info('Zone replay %s %s detected=%s entered=%s', symbol, tf, dict(Counter(z['z']['pattern'] for z in catalog(tf)['zones'])), dict(Counter(r['pattern'] for r in rows)))
                except Exception as e: coverage='missing'; note=str(e)[:180]; rows=[]
                _annual_store(path,tf,symbol,coverage,first,last,note,rows,diagnostics)
                with SFP_ANALYTICS_LOCK:
                    job['checked']+=1
                    job['lastProgress']=time.time()
            with SFP_ANALYTICS_LOCK: job['active'].discard(symbol)
        # Complete higher timeframes for the entire universe before expensive intraday downloads.
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for phase in (('month','quarter','halfyear'), ('day','week')):
                with SFP_ANALYTICS_LOCK:
                    job['stage']='Monthly, quarterly and half-yearly' if 'month' in phase else 'Daily and weekly · intraday history'
                for future in concurrent.futures.as_completed(
                        [pool.submit(work,item,phase) for item in items]):
                    future.result()
        with SFP_ANALYTICS_LOCK: job.update(done=True,finished=time.time())
    except Exception:
        app.logger.exception('Annual zone replay failed')
        with SFP_ANALYTICS_LOCK: job.update(done=True,error='Report interrupted. Retry to resume.',finished=time.time())


def _annual_summary(con):
    counts={tf:{side:{k:{s:0 for s in SFP_ANNUAL_STATUSES} for k in SFP_ANNUAL_TARGETS} for side in ('DEMAND','SUPPLY')} for tf in SFP_ANALYTICS_TFS}
    coverage={tf:{'full':0,'partial':0,'missing':0,'zones':0,'entries':0,'diagnostics':{side:{'visits':0,'matched':0,'entries':0} for side in ('DEMAND','SUPPLY')}} for tf in SFP_ANALYTICS_TFS}
    for r in con.execute('SELECT tf,coverage,COUNT(*) n FROM scan GROUP BY tf,coverage'): coverage[r['tf']][r['coverage']]=r['n']
    for r in con.execute('SELECT tf,COUNT(*) n,SUM(entered) entries FROM result GROUP BY tf'): coverage[r['tf']].update(zones=r['n'],entries=r['entries'])
    for row in con.execute("SELECT tf,diagnostics FROM scan WHERE coverage!='missing'"):
        for side,values in json.loads(row['diagnostics'] or '{}').items():
            for key,value in values.items(): coverage[row['tf']]['diagnostics'][side][key]+=value
    for k in SFP_ANNUAL_TARGETS:
        column='any_target' if k=='any' else k
        for r in con.execute(f'SELECT tf,bias,{column} outcome,COUNT(*) n FROM result GROUP BY tf,bias,{column}'):
            counts[r['tf']][r['bias']][k][r['outcome']]=r['n']
    return counts,coverage


def _annual_get_job(refresh=False):
    global SFP_ANNUAL_JOB
    start,end=_annual_dates()
    _,items=get_active_universe_list('FO')
    # Equities only: index entries were not requested for the F&O stock report.
    items=list({x['symbol']:x for x in items if x.get('isin') and x.get('symbol')}.values())
    if not items: raise RuntimeError('F&O stock universe unavailable')
    fingerprint=hashlib.sha256(json.dumps(sorted((x['symbol'],x['isin']) for x in items)).encode()).hexdigest()[:12]
    key=f'{SFP_ANNUAL_VERSION}-{end.isoformat()}-{fingerprint}'
    with SFP_ANALYTICS_LOCK:
        job=SFP_ANNUAL_JOB
        if job and not job['done']: return job
        if job and job['key']==key and not refresh: return job
        SFP_ANALYTICS_CACHE_DIR.mkdir(parents=True,exist_ok=True)
        path=SFP_ANALYTICS_CACHE_DIR/(key+'.sqlite3'); _annual_init(path)
        with _annual_connect(path) as con: count=con.execute('SELECT COUNT(*) FROM scan').fetchone()[0]
        job={'key':key,'path':path,'start':start,'end':end,'instruments':len(items),'total':len(items)*len(SFP_ANALYTICS_TFS),'done':False,'finished':0}
        job.update(stage='Preparing history',active=set(),lastProgress=time.time(),checked=0,rebuilding=refresh)
        SFP_ANNUAL_JOB=job
        if count>=job['total'] and not refresh: job.update(done=True,finished=time.time())
        else: threading.Thread(target=_annual_worker,args=(job,items,refresh),name='sfp-annual-zones',daemon=True).start()
        return job


def _annual_filters():
    tf=request.args.get('tf','ALL'); side=request.args.get('bias','ALL'); target=request.args.get('target','any'); status=request.args.get('outcome','ALL')
    if tf not in ('ALL',*SFP_ANALYTICS_TFS) or side not in ('ALL','DEMAND','SUPPLY') or target not in SFP_ANNUAL_TARGETS or status not in ('ALL',*SFP_ANNUAL_STATUSES): raise ValueError('Invalid filters')
    cond=[]; args=[]
    for col,val in (('tf',tf),('bias',side),(('any_target' if target=='any' else target),status)):
        if val!='ALL': cond.append(col+'=?'); args.append(val)
    return (' WHERE '+' AND '.join(cond) if cond else ''),args,target


@app.route('/api/zone-analytics')
def sfp_zone_analytics():
    try:
        where,args,target=_annual_filters()
        page=max(0,min(100000,int(request.args.get('page','0'))))
        job=_annual_get_job(request.args.get('refresh')=='1')
        with _annual_connect(job['path']) as con:
            summary,coverage=_annual_summary(con)
            n=con.execute('SELECT COUNT(*) FROM result'+where,args).fetchone()[0]
            page=min(page,max(0,(n-1)//100))
            rows=[json.loads(r[0]) for r in con.execute('SELECT payload FROM result'+where+' ORDER BY event DESC,symbol,tf LIMIT 100 OFFSET ?',args+[page*100])]
        completed=sum(x['full']+x['partial']+x['missing'] for x in coverage.values())
        with SFP_ANALYTICS_LOCK:
            progress=dict(stage=job['stage'],active=sorted(job['active']) if not job['done'] else [],
                          idleSeconds=max(0,int(time.time()-job['lastProgress'])),rebuilding=job['rebuilding'],
                          checked=job['checked'] if job['rebuilding'] else completed)
        public_coverage={tf:{'missing':v['missing'],'partial':v['partial'],'available':v['full']+v['partial'],'diagnostics':v['diagnostics']} for tf,v in coverage.items()}
        return jsonify(status='success',start=job['start'].isoformat(),end=job['end'].isoformat(),instruments=job['instruments'],total=job['total'],done=job['done'],error=job.get('error'),completed=completed,progress=progress,summary=summary,coverage=public_coverage,rows=rows,rowCount=n,page=page)
    except ValueError as e: return jsonify(status='error',message=str(e)),400
    except Exception:
        app.logger.exception('Annual report request failed'); return jsonify(status='error',message='Annual report unavailable'),503


@app.route('/api/zone-analytics/csv')
def sfp_zone_analytics_csv():
    from flask import Response
    try: where,args,target=_annual_filters(); job=_annual_get_job()
    except (ValueError,RuntimeError): return jsonify(message='Report unavailable'),400
    if not job['done'] or job.get('error'): return jsonify(message='Report is still calculating or interrupted'),409
    def generate():
        buf=io.StringIO(); writer=csv.writer(buf)
        writer.writerow(['Symbol','Sector','Timeframe','Side','Pattern','Location confirmed','Entry close','Entry','Location distal','Execution TF','Execution proximal','Execution distal','Target type','Target price','Outcome','Outcome bar','Exit price','Return %','Realized R','1:2 outcome','Opposite outcome','20 EMA outcome','SL bar','SL close'])
        yield buf.getvalue(); buf.seek(0);buf.truncate(0)
        with _annual_connect(job['path']) as con:
            for row in con.execute('SELECT payload FROM result'+where+' ORDER BY event DESC,symbol,tf',args):
                r=json.loads(row[0]); t=r['targets'][target]
                writer.writerow([r['symbol'],r['sector'],r['tf'],r['bias'],r['pattern'],r['formed'],r['entryTime'],r['entry'],r['distal'],r.get('executionTf'),r.get('executionProximal'),r.get('executionDistal'),(t.get('targetType') or target),t['price'],t['status'],t['time'],t['exitPrice'],t['returnPct'],t['realizedR'],r['targets']['rr2']['status'],r['targets']['opposite']['status'],r['targets']['ema20']['status'],r['stopTime'],r['stopClose']])
                yield buf.getvalue();buf.seek(0);buf.truncate(0)
    return Response(generate(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=zone-performance-1year.csv','Cache-Control':'no-store'})


app.logger.warning('StockFinderPro performance-v1 index-price=%s', '/api/index-price' in {r.rule for r in app.url_map.iter_rules()})
if os.getenv('INDEX_OI_BACKGROUND','1')=='1':
    threading.Thread(target=index_oi_background,daemon=True,name='index-oi-recorder').start()


if os.getenv('SFP_PRECOMPUTE', '0') == '1' and __name__ != '__main__':
    start_zone_precompute()

# Paper-only V1 integration. One process; state intentionally session-only.
from paper_algo import plan as _paper_plan, clear_path as _paper_clear
_PAPER_LOCK=threading.RLock()
_PAPER={'running':False,'position':None,'pending':[],'history':[],'day':'','entered':0,'gross':0.,'capital':100000,'risk':250,'dailyLoss':500,'maxTrades':3,'score':85,'message':'Stopped'}
_PAPER_THREAD=None

def _paper_fresh(q,now):
    try: return 0<=now.timestamp()-q['dayQuote']['asOf']<=60 and float(q['ltp'])>0
    except (KeyError,TypeError,ValueError): return False

def _paper_indices(now):
    keys=[x['isin'] for x in MARKET_INDICES[:3]]
    r=HTTP_SESSION.get('https://api.upstox.com/v2/market-quote/quotes',headers={'Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN},params={'instrument_key':','.join(keys)},timeout=8); r.raise_for_status()
    signs=[]
    for key in keys:
        q=next((v for k,v in r.json().get('data',{}).items() if k in (key,key.replace('|',':')) or v.get('instrument_token')==key),{})
        bar=_zone_today_quote(q,now)
        if not bar or not 0<=now.timestamp()-bar['asOf']<=60: return 0
        change=float(q.get('net_change',0)); signs.append(1 if change>0 and bar['close']>bar['open'] else -1 if change<0 and bar['close']<bar['open'] else 0)
    return signs[0] if len(set(signs))==1 else 0

def _paper_candidate(item,q,market,sector,d,now,settings):
    bar=q['dayQuote']; p=float(q['ltp'])
    if abs(bar['open']-(bar['low'] if d==1 else bar['high']))>bar['open']*.0005: return None
    row,_=_ms_stock(item,q,market,sector,now)
    if not row or row['direction']!=('Bullish' if d==1 else 'Bearish') or row['score']<settings['score'] or (row['volumeRatio'] or 0)<1.2: return None
    trade=_paper_plan(p,row['structure'],row['direction'],settings['capital'],min(settings['risk'],settings['dailyLoss']+min(0,settings['gross'])))
    if not trade: return None
    for tf in ('day','week','month','quarter','halfyear','125minute','15minute'):
        candles=fetch_historical_candles(item['isin'],tf)
        if not candles or not _sfp_zone_history_verified(item['isin'],tf,candles): return None
        if tf=='day':
            ema=zone_ema20(candles,tf).get('value')
            if not ema or d*(p-ema)<=0 or d*(bar['close']-bar['open'])<=0: return None
        zones=scan_four_institutional_zones(candles,p,item['symbol'],tf,apply_cmp_filter=False)
        if not _paper_clear(p,trade['target'],row['direction'],zones): return None
        if tf=='day':
            prev=[c for c in candles if zs.local(c[0]).date()<now.date()]
            if not prev: return None
            last=max(prev,key=lambda c:zs.local(c[0])); level=float(last[2 if d==1 else 3])
            if 0<=d*(level-p)<=d*(trade['target']-p): return None
    return dict(trade,symbol=item['symbol'],score=row['score'],trigger=p,ltp=p,unrealized=0,entryTime=now.isoformat())

def _paper_loop():
    while True:
        try:
            now=datetime.now(PULLBACK_IST); clock=now.hour*60+now.minute
            with _PAPER_LOCK: s=dict(_PAPER)
            if not s['running'] and not s['position']: return
            quotes=fetch_live_upstox_quotes('FO'); now=datetime.now(PULLBACK_IST); clock=now.hour*60+now.minute
            qmap={q['symbol']:q for q in quotes if _paper_fresh(q,now)} if isinstance(quotes,list) else {}
            if s['position']:
                p=dict(s['position']); q=qmap.get(p['symbol']); d=1 if p['direction']=='Bullish' else -1
                with _PAPER_LOCK:
                    if not q: _PAPER['message']='Open simulation: fresh quote unavailable; exit pending'
                    else:
                        ltp=float(q['ltp']); pnl=(ltp-p['entry'])*d*p['quantity']; p.update(ltp=ltp,unrealized=pnl)
                        reason='Emergency stop' if not _PAPER['running'] else 'Square off' if clock>=915 or str(now.date())!=s['day'] else 'Stop loss' if d*(ltp-p['stop'])<=0 else 'Target' if d*(ltp-p['target'])>=0 else None
                        if reason:
                            _PAPER['history'].append(dict(p,exit=ltp,pnl=pnl,reason=reason,exitTime=now.isoformat())); _PAPER['gross']+=pnl; _PAPER['position']=None
                        else: _PAPER['position']=p
            elif not zs.session(now.date()) or not 600<=clock<885 or s['entered']>=s['maxTrades'] or s['gross']<=-s['dailyLoss'] or s['gross']>=2000 or s['day']!=str(now.date()):
                with _PAPER_LOCK: _PAPER.update(running=False,message='Session or risk limit reached; stopped')
            else:
                universe=list(GLOBAL_MARKET_UNIVERSE); d=_paper_indices(now)
                vals=[float(q['pricePct']) for q in qmap.values()]; market=sum(vals)/len(vals) if vals else 0
                candidates=[]
                if d and len(qmap)>=.8*len(universe) and vals and d*market>0 and sum(d*v>0 for v in vals)/len(vals)>=.6:
                    groups=defaultdict(list)
                    for q in qmap.values(): groups[q['sector']].append(float(q['pricePct']))
                    for item in universe:
                        with _PAPER_LOCK:
                            if not _PAPER['running']: break
                            _PAPER['message']='Validating '+item['symbol']
                        q=qmap.get(item['symbol']); sec=groups[item['sector']]
                        if not q or len(sec)<3 or item['sector']=='Unclassified' or sum(d*v>0 for v in sec)/len(sec)<.6: continue
                        sector=sum(sec)/len(sec)
                        if d*sector<=0 or d*float(q['pricePct'])<=0: continue
                        try: candidate=_paper_candidate(item,q,market,sector,d,now,s)
                        except Exception: candidate=None
                        if candidate: candidates.append(candidate)
                candidates.sort(key=lambda x:-x['score'])
                with _PAPER_LOCK: _PAPER['pending']=candidates[:5]; _PAPER['message']='No verified entry' if not candidates else 'Revalidating best setup'
                # Never enter from an expired scan. Next cycle can retry.
                if candidates and time.time()-now.timestamp()<=30:
                    best=candidates[0]; fresh=datetime.now(PULLBACK_IST)
                    with _PAPER_LOCK:
                        if _PAPER['running'] and _paper_fresh(qmap[best['symbol']],fresh) and fresh.hour*60+fresh.minute<885:
                            _PAPER.update(position=best,entered=_PAPER['entered']+1,message='Paper position open',pending=[])
        except Exception as exc:
            with _PAPER_LOCK: _PAPER['message']='Feed or strategy unavailable: '+type(exc).__name__
        time.sleep(5 if s.get('position') else 15)

@app.route('/api/paper-auto',methods=['GET','POST'])
def paper_auto():
    global _PAPER_THREAD
    if not is_admin(current_user()): return jsonify(message='Admin only'),403
    with _PAPER_LOCK:
        if request.method=='POST':
            if request.headers.get('X-SFP-Paper')!='1' or not request.is_json: return jsonify(message='Invalid request'),400
            data=request.get_json(silent=True) or {}; action=data.get('action')
            if action=='stop': _PAPER.update(running=False,pending=[],message='Stopped; open position exits on next fresh quote')
            elif action=='start':
                if _PAPER['running'] or _PAPER['position'] or (_PAPER_THREAD and _PAPER_THREAD.is_alive()): return jsonify(message='Worker already active or stopping'),409
                now=datetime.now(PULLBACK_IST); day=str(now.date())
                if not zs.session(now.date()) or not 600<=now.hour*60+now.minute<885: return jsonify(message='Start during 10:00–14:45 IST trading session'),400
                try:
                    cfg={k:float(data[k]) for k in ('capital','risk','dailyLoss','maxTrades','score')}
                    if not all(math.isfinite(v) for v in cfg.values()) or not (1000<=cfg['capital']<=100000 and 1<=cfg['risk']<=cfg['capital']*.0025 and cfg['risk']<=cfg['dailyLoss']<=cfg['capital']*.005 and cfg['maxTrades'] in (1,2,3) and 85<=cfg['score']<=100): raise ValueError()
                except (ValueError,TypeError,KeyError): return jsonify(message='Invalid conservative paper risk settings'),400
                if _PAPER['day']==day and _PAPER['entered']: return jsonify(message='Already traded today; restart locked'),409
                if _PAPER['day']!=day: _PAPER.update(day=day,entered=0,gross=0.)
                _PAPER.update(cfg,running=True,message='Starting paper scan',pending=[])
                _PAPER_THREAD=threading.Thread(target=_paper_loop,daemon=True); _PAPER_THREAD.start()
            else: return jsonify(message='Unknown action'),400
        return jsonify(**_PAPER)


if __name__ == "__main__":
    start_smart_orb_background_thread()
    if os.getenv('SFP_PRECOMPUTE', '0') == '1':
        start_zone_precompute()
    port = int(os.environ.get('PORT', 5000))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False, threaded=True)



