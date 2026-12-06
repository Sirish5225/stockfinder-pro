import os
import re
import secrets
import json
import hmac
import hashlib
import calendar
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

from flask import Flask, jsonify, request, send_from_directory, render_template_string, redirect, url_for, session
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import create_engine, text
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
    database_url = 'postgresql://' + database_url[len('postgres://'):]
if os.getenv('RENDER') and not database_url and not os.getenv('DATABASE_PATH'):
    raise RuntimeError('Configure a persistent DATABASE_URL on Render; ephemeral SQLite loses user accounts and subscriptions')
app.config['SQLALCHEMY_DATABASE_URI'] = database_url or ('sqlite:///' + db_path)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
if database_url:
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True, 'pool_recycle': 300, 'connect_args': {'connect_timeout': 10}}

db = SQLAlchemy(app)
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
RAZORPAY_KEY_ID = os.getenv('RAZORPAY_KEY_ID', 'rzp_test_U19SAifu5yCSpA').strip()
RAZORPAY_KEY_SECRET = os.getenv('RAZORPAY_KEY_SECRET', 'BgsOKO8Ts1NBBUBbE8lUs9Ap').strip()

def current_user():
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
                for tf in (5,15):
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
adapter = HTTPAdapter(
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
CANDLE_CACHE = {}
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
    {"symbol": "NIFTY FIN SERVICE", "isin": "NSE_INDEX|Nifty Financial Services"},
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
                            if job.get('done'): job['started'] = 0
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

def load_midcap_universe():
    global MIDCAP_UNIVERSE_CACHE
    if MIDCAP_UNIVERSE_CACHE: return MIDCAP_UNIVERSE_CACHE
    inst_map = load_all_upstox_instruments()
    data = get_index_csv_data('https://nsearchives.nseindia.com/content/indices/ind_niftymidcap150list.csv')
    universe, seen = [], set()
    if data:
        for symbol, nse_sector in data.items():
            if symbol in inst_map and symbol not in seen:
                seen.add(symbol)
                universe.append({"symbol": symbol, "name": inst_map[symbol]["name"], "sector": TARGET_FO_SYMBOLS.get(symbol) or nse_sector or "Midcap", "isin": inst_map[symbol]["inst_key"], "is_fo": symbol in TARGET_FO_SYMBOLS})
    if not universe:
        for symbol, inst in inst_map.items():
            if symbol not in TARGET_FO_SYMBOLS and symbol not in seen:
                seen.add(symbol)
                universe.append({"symbol": symbol, "name": inst["name"], "sector": "Midcap", "isin": inst["inst_key"], "is_fo": False})
                if len(universe) >= 150: break
    MIDCAP_UNIVERSE_CACHE = universe
    return MIDCAP_UNIVERSE_CACHE

def load_smallcap_universe():
    global SMALLCAP_UNIVERSE_CACHE
    if SMALLCAP_UNIVERSE_CACHE: return SMALLCAP_UNIVERSE_CACHE
    inst_map = load_all_upstox_instruments()
    data = get_index_csv_data('https://nsearchives.nseindia.com/content/indices/ind_niftysmallcap250list.csv')
    universe, seen = [], set()
    if data:
        for symbol, nse_sector in data.items():
            if symbol in inst_map and symbol not in seen:
                seen.add(symbol)
                universe.append({"symbol": symbol, "name": inst_map[symbol]["name"], "sector": TARGET_FO_SYMBOLS.get(symbol) or nse_sector or "Smallcap", "isin": inst_map[symbol]["inst_key"], "is_fo": symbol in TARGET_FO_SYMBOLS})
    if not universe:
        sorted_insts = list(inst_map.items())
        for symbol, inst in sorted_insts[150:350]:
            if symbol not in seen:
                seen.add(symbol)
                universe.append({"symbol": symbol, "name": inst["name"], "sector": "Smallcap", "isin": inst["inst_key"], "is_fo": False})
    SMALLCAP_UNIVERSE_CACHE = universe
    return SMALLCAP_UNIVERSE_CACHE

def load_total_market_universe():
    global TOTAL_MARKET_UNIVERSE_CACHE
    if TOTAL_MARKET_UNIVERSE_CACHE: return TOTAL_MARKET_UNIVERSE_CACHE
    inst_map = load_all_upstox_instruments()
    universe, seen = [], set()
    for symbol, inst in inst_map.items():
        if symbol not in seen:
            seen.add(symbol)
            universe.append({"symbol": symbol, "name": inst["name"], "sector": TARGET_FO_SYMBOLS.get(symbol, "Total Market"), "isin": inst["inst_key"], "is_fo": symbol in TARGET_FO_SYMBOLS})
    TOTAL_MARKET_UNIVERSE_CACHE = universe
    return TOTAL_MARKET_UNIVERSE_CACHE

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
    with _QUOTE_FETCH_LOCKS[str(univ_type).upper()]:
        rows = _fetch_equity_quotes(univ_type)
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
        return enriched
    return rows

def _fetch_equity_quotes(univ_type="FO"):
    global QUOTE_CACHE
    if not UPSTOX_ACCESS_TOKEN or UPSTOX_ACCESS_TOKEN == "YOUR_NEW_TOKEN_HERE":
        return {"error": "Invalid API Token."}
    univ_key, target_universe = get_active_universe_list(univ_type)
    cache_entry = QUOTE_CACHE.setdefault(univ_key, {"data": [], "last_updated": 0})
    if time.time() - cache_entry["last_updated"] < 5 and cache_entry["data"]:
        return cache_entry["data"]

    futures_oi = {}
    results, chunk_size = [], 100
    headers = {"Accept": "application/json", "Authorization": f"Bearer {UPSTOX_ACCESS_TOKEN}"}

    def fetch_chunk(chunk):
        chunk_results = []
        keys_param = ",".join([item["isin"] for item in chunk])
        url = "https://api.upstox.com/v2/market-quote/quotes"
        try:
            res = HTTP_SESSION.get(url, headers=headers, params={"instrument_key": keys_param}, timeout=8)
            if res.status_code == 401: return {"error": "Upstox API Token Expired."}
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
                    "symbol": sym, "name": item["name"], "sector": item.get("sector", "NIFTY 500"),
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
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
        futures = [executor.submit(fetch_chunk, c) for c in chunks]
        for f in concurrent.futures.as_completed(futures):
            res = f.result()
            if isinstance(res, dict) and "error" in res: return res
            if isinstance(res, list): results.extend(res)

    if results:
        results.sort(key=lambda x: x["momentumScore"], reverse=True)
        cache_entry["data"], cache_entry["last_updated"] = results, time.time()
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
def aggregate_candles(candles, timeframe):
    """Build completed calendar quarter/half-year/year candles from Upstox monthly OHLC."""
    if not candles:
        return []
    period_months = {'quarter': 3, 'halfyear': 6, 'year': 12}.get(timeframe)
    if not period_months:
        return candles
    buckets = {}
    for c in candles:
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
    today = datetime.now(pytz.timezone('Asia/Kolkata')).date()
    rows = []
    for (year, start_month), entries in sorted(buckets.items()):
        entries.sort(key=lambda pair: pair[0])
        distinct_months = {int(stamp.month) for stamp, _ in entries}
        if len(distinct_months) != period_months or distinct_months != set(range(start_month, start_month + period_months)):
            continue
        # Do not build a higher-timeframe candle from the still-forming month.
        last_month = start_month + period_months - 1
        if year == today.year and start_month <= today.month <= last_month:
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


def scan_four_institutional_zones(candles, current_ltp, symbol, tf, max_dist_pct=None):
    """RBR/DBR/RBD/DBD: 1-2 compact bases; >=70% impulse bodies; leg-out > leg-in."""
    zones = []
    if not candles or len(candles) < 2 or current_ltp <= 0:
        return zones
    # Reject malformed rows before indexing or calculating metrics.
    valid_rows = []
    for row in candles:
        try:
            if not isinstance(row, (list, tuple)) or len(row) < 5 or pd.isna(pd.to_datetime(row[0], errors='coerce')):
                continue
            if not all(math.isfinite(float(v)) for v in row[1:5]):
                continue
            valid_rows.append(row)
        except (TypeError, ValueError, OverflowError):
            continue
    candles = valid_rows
    if len(candles) < 2:
        return zones
    # Daily candle is confirmed only after the regular NSE cash session closes.
    # Historical API can include a partial today's candle during market hours.
    if tf == 'day':
        now_ist = datetime.now(pytz.timezone('Asia/Kolkata'))
        today = now_ist.date()
        if now_ist.time() < datetime.strptime('15:30', '%H:%M').time():
            candles = [c for c in candles if pd.to_datetime(c[0], errors='coerce').date() < today]

    # A forming monthly candle is not a confirmed leg-in, base, or leg-out.
    # Derived quarterly/half-yearly candles are already restricted to completed periods.
    if tf == 'month':
        now_ist = datetime.now(pytz.timezone('Asia/Kolkata'))
        completed = []
        for candle in candles:
            stamp = pd.to_datetime(candle[0], errors='coerce')
            if pd.isna(stamp):
                continue
            if (int(stamp.year), int(stamp.month)) < (now_ist.year, now_ist.month):
                completed.append(candle)
        candles = completed
        if len(candles) < 3:
            return zones

    # Completed weekly candles only for confirmed patterns; incomplete current week
    # must not be used to confirm or invalidate zones.
    if tf == 'week':
        today_ist = datetime.now(pytz.timezone('Asia/Kolkata')).date()
        monday = today_ist - timedelta(days=today_ist.weekday())
        completed = []
        for candle in candles:
            stamp = pd.to_datetime(candle[0], errors='coerce')
            if pd.isna(stamp):
                continue
            # Upstox weekly stamps normally identify the beginning of the week.
            # Exclude only timestamps in the currently forming week.
            if stamp.date() < monday or (monday <= stamp.date() <= today_ist and (today_ist.weekday() >= 5 or (today_ist.weekday() == 4 and datetime.now(pytz.timezone('Asia/Kolkata')).hour * 60 + datetime.now(pytz.timezone('Asia/Kolkata')).minute >= 930))):
                completed.append(candle)
        candles = completed
        if len(candles) < 2:
            return zones

    if tf in ('15minute', '125minute'):
        candles = completed_zone_intraday(candles, int(tf[:-6]))
    # Scan the full available history, preserving all independent price levels.
    # Upstox may return newest-first; all structure/retest logic needs oldest-first.
    candles = sorted({str(c[0]): c for c in candles if len(c) >= 5}.values(), key=lambda c: str(c[0]))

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
        return bool(v and v['ratio'] <= 0.30 and v['body'] <= 0.40*leg_body)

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
        legout = m[legout_idx]
        if not legout or round(100 * legout['ratio']) < 70:
            continue
        if legout['body'] <= legin['body']:
            continue
        base = m[first_base:legout_idx]
        base_high = max(c['h'] for c in base)
        base_low = min(c['l'] for c in base)
        # Reject wide, scattered consolidation even if individual candles are dojis.
        if base_high-base_low > max(legin['body'], legout['body']):
            continue

        legin_rally = legin['c'] > legin['o']
        legout_rally = legout['c'] > legout['o']
        if legout_rally:
            bias = 'DEMAND'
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
        distance_pct = round(abs(current_ltp-proximal)/current_ltp*100, 2)
        # CMP proximity belongs in the UI; never erase historical zones here.
        # The optional max_dist_pct parameter is retained for API compatibility.

        # Count separate retest EVENTS, not every candle that touches the zone.
        test_count, violated, inside_previous = 0, False, False
        for later in m[legout_idx+1:]:
            if later is None:
                continue
            if bias == 'DEMAND':
                touched = later['l'] <= proximal and later['h'] >= distal
                violated = later['c'] < distal
            else:
                touched = later['h'] >= proximal and later['l'] <= distal
                violated = later['c'] > distal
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
        if bias == 'DEMAND' and current_ltp < distal:
            continue
        if bias == 'SUPPLY' and current_ltp > distal:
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
            'followupConfirmed': has_strong_exit_confirmation(candles, legout_idx, bias),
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
            if any(v['ratio'] > 0.30 or v['body'] > 0.40 * incoming['body'] for v in base):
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
                pattern = 'Rally-Base-Rally' if incoming['c'] >= incoming['o'] else 'Drop-Base-Rally'
            else:
                if out['c'] >= base_low or out['body'] < 1.30 * width:
                    continue
                proximal = min(min(v['o'], v['c']) for v in base)
                distal = base_high
                pattern = 'Rally-Base-Drop' if incoming['c'] >= incoming['o'] else 'Drop-Base-Drop'
            risk = abs(proximal - distal)
            if risk <= 0:
                continue
            # Count all subsequent retests; a CLOSE beyond distal invalidates.
            test_count, violated, inside_previous = 0, False, False
            for later in m[exit_idx+1:]:
                if later is None:
                    continue
                if direction == 'DEMAND':
                    touched = later['l'] <= proximal and later['h'] >= distal
                    violated = later['c'] < distal
                else:
                    touched = later['h'] >= proximal and later['l'] <= distal
                    violated = later['c'] > distal
                if violated:
                    break
                if touched and not inside_previous:
                    test_count += 1
                    if test_count >= 2:
                        break  # Second independent touch: permanently exclude this zone
                inside_previous = touched
            if violated or test_count > 1 or (direction == 'DEMAND' and current_ltp < distal) or (direction == 'SUPPLY' and current_ltp > distal):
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
                'followupConfirmed': has_strong_exit_confirmation(candles, exit_idx, direction),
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
        distance_pct = round(abs(current_ltp - proximal) / current_ltp * 100, 2)
        # CMP proximity belongs in the UI; never erase historical zones here.
        # The optional max_dist_pct parameter is retained for API compatibility.
        test_count, violated, inside_previous = 0, False, False
        for later in m[outgoing_idx + 1:]:
            if later is None:
                continue
            if bias == 'DEMAND':
                touched = later['l'] <= proximal and later['h'] >= distal
                violated = later['c'] < distal
            else:
                touched = later['h'] >= proximal and later['l'] <= distal
                violated = later['c'] > distal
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
        if bias == 'DEMAND' and current_ltp < distal:
            continue
        if bias == 'SUPPLY' and current_ltp > distal:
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
    # Base-free continuation origins: strong same-direction departure.
    # Both bodies >=70%; departure body at least twice origin body.
    # Separate continuation pattern; zero compact base candles.
    for incoming_idx in range(len(m) - 1):
        outgoing_idx = incoming_idx + 1
        incoming, outgoing = m[incoming_idx], m[outgoing_idx]
        if not incoming or not outgoing:
            continue
        if not (round(100 * incoming['ratio']) >= 70 and
                round(100 * outgoing['ratio']) >= 70 and
                outgoing['body'] >= 2 * incoming['body']):
            continue
        if incoming['c'] < incoming['o'] and outgoing['c'] < outgoing['o']:
            bias, pattern = 'SUPPLY', 'Strong Drop Origin'
            proximal = incoming['c']
            distal = incoming['h']
            if outgoing['c'] >= incoming['l'] or proximal >= distal:
                continue
        else:
            continue

        risk = abs(proximal - distal)
        if risk <= 0:
            continue
        distance_pct = round(abs(current_ltp - proximal) / current_ltp * 100, 2)
        # CMP proximity belongs in the UI; never erase historical zones here.
        # The optional max_dist_pct parameter is retained for API compatibility.
        test_count, violated, inside_previous = 0, False, False
        for later in m[outgoing_idx + 1:]:
            if later is None:
                continue
            if bias == 'DEMAND':
                touched = later['l'] <= proximal and later['h'] >= distal
                violated = later['c'] < distal
            else:
                touched = later['h'] >= proximal and later['l'] <= distal
                violated = later['c'] > distal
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
        if bias == 'DEMAND' and current_ltp < distal:
            continue
        if bias == 'SUPPLY' and current_ltp > distal:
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
            # Continuation boundaries come from the origin candle.
            'zoneCandleDate': str(candles[incoming_idx][0]),
            'zoneCandleOpen': incoming['o'],
            'zoneCandleHigh': incoming['h'],
            'zoneCandleLow': incoming['l'],
            'zoneCandleClose': incoming['c'],
            'incomingCandleDate': str(candles[incoming_idx][0]),
            'exitCandleDate': str(candles[outgoing_idx][0]),
            'exitCandleOpen': outgoing['o'],
            'exitCandleHigh': outgoing['h'],
            'exitCandleLow': outgoing['l'],
            'exitCandleClose': outgoing['c'],
            'zoneBoundarySource': 'CONTINUATION_ORIGIN'
        })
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
    for z in kept.values():
        if z.get('baseCandles') in (1, 2):
            parts = z['pattern'].split('-')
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

def _read_stored_candles(key):
    try:
        with app.app_context():
            row = db.session.get(HistoricalCandleStore, key)
            if row:
                return json.loads(row.candles_json), row.updated_at
    except Exception as exc:
        print('Historical DB read:', type(exc).__name__, str(exc)[:120])
    return None, None

def _save_stored_candles(key, candles):
    try:
        with app.app_context():
            row = db.session.get(HistoricalCandleStore, key)
            if row is None:
                row = HistoricalCandleStore(cache_key=key, candles_json='[]')
                db.session.add(row)
            row.candles_json = json.dumps(candles, separators=(',', ':'))
            row.updated_at = datetime.utcnow()
            db.session.commit()
    except Exception as exc:
        db.session.rollback()
        print('Historical DB write:', type(exc).__name__, str(exc)[:120])

HISTORY_API_SLOTS = threading.BoundedSemaphore(int(os.getenv('SFP_HISTORY_API_CONCURRENCY', '6')))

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
    with CANDLE_CACHE_LOCK:
        entry = CANDLE_CACHE.get(key)
        raw = entry['candles'] if entry and time.time()-entry['ts'] < 300 else None
    if raw is None:
        today = datetime.now(pytz.timezone('Asia/Kolkata')).date()
        base = 'https://api.upstox.com/v3/historical-candle/'
        instrument = urllib.parse.quote(instrument_key, safe='')
        headers = {'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN}
        rows = []
        for url in (f'{base}{instrument}/minutes/{unit}/{today}/{today-timedelta(days=28)}', f'{base}intraday/{instrument}/minutes/{unit}'):
            try:
                with HISTORY_API_SLOTS:
                    response = HTTP_SESSION.get(url, headers=headers, timeout=(5,13))
                if response.ok: rows.extend(response.json().get('data',{}).get('candles',[]))
                else: app.logger.warning('Intraday zone history HTTP %s', response.status_code)
            except (requests.RequestException, ValueError):
                app.logger.warning('Intraday zone history unavailable')
        raw = completed_zone_intraday(rows, unit)
        raw = list({str(c[0]):c for c in raw}.values())
        with CANDLE_CACHE_LOCK:
            CANDLE_CACHE[key] = {'candles':raw,'ts':time.time()}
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
            return entry['candles'] if entry and time.time()-entry['ts'] < HISTORY_CACHE_SECONDS else None
    cached = memory_get(derived_key)
    if cached is not None:
        return cached
    with HISTORY_FETCH_LOCKS_GUARD:
        lock = HISTORY_FETCH_LOCKS.setdefault(raw_key, threading.Lock())
    with lock:
        raw = memory_get(raw_key)
        if raw is None:
            stored, updated_at = _read_stored_candles(raw_key)
            fresh = stored is not None and updated_at is not None and (datetime.utcnow()-updated_at).total_seconds() < HISTORY_CACHE_SECONDS
            if fresh:
                raw = stored
            else:
                today = datetime.now(pytz.timezone('Asia/Kolkata')).date()
                oldest = today - timedelta(days=1461)
                windows = []
                if stored:
                    try:
                        last_date = max(pd.to_datetime(c[0], utc=True).date() for c in stored if isinstance(c, (list, tuple)) and len(c)>=6)
                        begin = max(oldest, last_date-timedelta(days=45))
                    except (ValueError, TypeError):
                        begin = max(oldest, today-timedelta(days=65))
                    windows = [(begin,today)]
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
                    by_stamp={str(c[0]):c for c in (stored or []) if isinstance(c, (list, tuple)) and len(c)>=6}
                    by_stamp.update({str(c[0]):c for c in downloaded if isinstance(c, (list, tuple)) and len(c)>=6})
                    raw=[by_stamp[k] for k in sorted(by_stamp)]
                    if raw: _save_stored_candles(raw_key,raw)
                else:
                    raw=stored if stored is not None else []
                    print(f'Historical refresh incomplete {instrument_key}/{api_interval}: {errors}/{len(windows)} windows failed')
            with CANDLE_CACHE_LOCK:
                CANDLE_CACHE[raw_key]={'candles':raw,'ts':time.time() if raw else time.time()-HISTORY_CACHE_SECONDS+60}
        if interval==api_interval: return raw
        derived=aggregate_candles(raw,interval)
        with CANDLE_CACHE_LOCK:
            CANDLE_CACHE[derived_key]={'candles':derived,'ts':time.time()}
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

LOGIN_PAGE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Login - Stock Finder Pro</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #0a0a0c; --card: rgba(24, 24, 28, 0.85); --border: rgba(255, 255, 255, 0.08);
      --text: #e0e0e0; --muted: #8b8b93; --primary: #f39c12; --strong-text: #ffffff; --red: #e74c3c;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Plus Jakarta Sans', sans-serif; }
    body { background-color: var(--bg); color: var(--text); height: 100vh; display: flex; justify-content: center; align-items: center; }
    .login-card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 2.5rem; width: 100%; max-width: 400px; box-shadow: 0 20px 50px rgba(0,0,0,0.8); backdrop-filter: blur(16px); }
    .brand { font-weight: 800; font-size: 1.25rem; color: var(--primary); margin-bottom: 1.5rem; text-align: center; }
    .form-group { margin-bottom: 1.2rem; }
    label { display: block; font-size: 0.75rem; font-weight: 700; color: var(--muted); margin-bottom: 0.4rem; text-transform: uppercase; }
    input { width: 100%; background: rgba(0, 0, 0, 0.4); border: 1px solid var(--border); padding: 0.8rem 1rem; border-radius: 10px; color: var(--strong-text); font-size: 0.9rem; outline: none; }
    input:focus { border-color: var(--primary); box-shadow: 0 0 10px rgba(243, 156, 18, 0.2); }
    .btn-login { width: 100%; background: var(--primary); color: #000; padding: 0.9rem; border-radius: 10px; font-weight: 700; border: none; cursor: pointer; font-size: 0.95rem; margin-top: 1rem; transition: background 0.2s; }
    .btn-login:hover { background: #e67e22; }
    .forgot-link { display: block; text-align: right; margin-top: 0.5rem; font-size: 0.75rem; color: var(--primary); text-decoration: none; }
    .forgot-link:hover { text-decoration: underline; }
    .back-link { display: block; text-align: center; margin-top: 1rem; font-size: 0.78rem; color: var(--muted); text-decoration: none; }
    .back-link:hover { color: var(--strong-text); }
    .error-msg { background: rgba(231, 76, 60, 0.15); border: 1px solid var(--red); color: var(--red); padding: 0.6rem; border-radius: 8px; font-size: 0.75rem; margin-bottom: 1rem; text-align: center; }
  
/* Unified StockFinder Pro visual system */
:root{--bg:#070d12!important;--card:#101b23!important;--border:#30414c!important;--text:#c3d0d8!important;--muted:#93a5b1!important;--primary:#f6aa2a!important;--strong-text:#eef4f7!important;--red:#ff5a65!important}
body{min-height:100dvh!important;height:auto!important;background:radial-gradient(ellipse at 75% 0%,rgba(32,207,131,.12),transparent 45%),#070d12!important;padding:80px 16px 30px!important;color:#c3d0d8!important}
.login-card,.signup-card,.reset-card,.otp-card,.forgot-card{background:linear-gradient(145deg,#14232c,#0c151c)!important;border:1px solid #30414c!important;border-radius:18px!important;box-shadow:0 24px 65px #0006!important;padding:clamp(22px,5vw,42px)!important;max-width:440px!important}
.brand{color:#eef4f7!important;letter-spacing:-.5px}.brand:before{content:'●';color:#20cf83;margin-right:8px;font-size:13px}input{background:#0a141b!important;border:1px solid #344754!important;color:#eef4f7!important;min-height:46px!important}input:focus{border-color:#f6aa2a!important;box-shadow:0 0 0 3px #f6aa2a18!important}.btn-login,.btn-signup,button[type=submit]{background:#f6aa2a!important;color:#101820!important;border-radius:10px!important;min-height:46px!important}.btn-login:hover,.btn-signup:hover,button[type=submit]:hover{background:#ffbf53!important}.back-link,.forgot-link{color:#f6aa2a!important}@media(max-width:500px){body{padding:55px 14px 25px!important}.login-card,.signup-card{width:100%!important}}
</style>
</head>
<body>
  <div class="login-card">
    <div style="text-align:center;margin-bottom:16px"><a href="/" class="sfp-auth-logo">stockfinder<span>pro</span></a></div>
    <div class="brand">Welcome Back</div>
    <p style="text-align:center;color:#9fb0bd;font-size:12px;line-height:1.7;margin:-12px 0 24px">Sign in to access your stock screener, demand &amp; supply zones and market analysis tools.</p>
    {% if error %}
      <div class="error-msg">{{ error }}</div>
    {% endif %}
    {% if resume %}<p style="color:#ffc365;font-size:13px">Your email is already registered. Sign in to continue your subscription or access your account.</p>{% endif %}
    <form action="/login" method="POST">
      <div class="form-group">
        <label>Email Address</label>
        <input type="email" name="email" placeholder="trader@example.com" value="{{ email|default('') }}" required />
      </div>
      <div class="form-group">
        <label>Password</label>
        <input type="password" name="password" placeholder="••••••••" required />
        <a href="/forgot-password" class="forgot-link">Forgot Password?</a>
      </div>
      <button type="submit" class="btn-login">Login to Terminal 🚀</button>
    </form>
    <a href="{{ url_for('signup', plan=session.get('selected_plan')) if session.get('selected_plan') else url_for('signup') }}" class="back-link">New to StockFinder Pro? Create an account</a>
    <div style="display:flex;justify-content:center;gap:17px;flex-wrap:wrap;margin-top:22px;font-size:12px"><a href="/#features" style="color:#9fb0bd">Features</a><a href="/plans" style="color:#9fb0bd">Plans</a><a href="/#contact" style="color:#9fb0bd">Contact Support</a><a href="/" style="color:#9fb0bd">Home</a></div>
  </div>
</body>
</html>
"""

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
    if broker not in BROKER_NAMES: return jsonify(error='Unknown broker'),404
    BrokerConnection.query.filter_by(user_id=user.id,broker=broker).delete()
    db.session.commit()
    return jsonify(status='disconnected',broker=broker)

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
            url = 'postgresql://' + url[len('postgres://'):]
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
    return render_template_string('''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Administrator Console</title>{{css|safe}}</head><body><aside class="admin-side"><a href="/admin/fo-sync">F&amp;O Sync</a><a class="logo" href="/admin"><span class="mark">⌕</span>stockfinder<em>pro</em><span class="sub">TRADING SCREENER &amp; ZONE ANALYSIS</span></a><small>ADMINISTRATOR / OWNER</small><nav>{% for label,href in [('Dashboard','/admin'),('User Management','/admin#users'),('Login Activity','/admin/login-activity'),('Access Management','/admin/access'),('Subscriptions','/admin#subscriptions'),('Payments','/admin#payments'),('System Health','/admin#system'),('Account Settings','/settings'),('Open Screener','/terminal'),('Logout','/logout')] %}<a href="{{href}}" {% if request.path == href %}class="active"{% endif %}>{{ {'Dashboard':'◈','User Management':'👥','Login Activity':'◷','Access Management':'🔐','Subscriptions':'▤','Payments':'₹','System Health':'⚙','Account Settings':'⚙','Open Screener':'📊','Logout':'↪'}.get(label,'') }} &nbsp; {{label}}</a>{% endfor %}</nav></aside><main class="wrap"><header class="top"><a class="logo" href="/admin">STOCKFINDER <b>PRO</b></a><a href="/logout">Logout</a></header><span class="tag">ADMINISTRATOR · OWNER</span><h1>Administrator Console</h1><p>{{user.email}} · Lifetime access · No subscription required</p><div class="actions"><a class="btn" href="/terminal">Open Screener</a><a class="btn secondary" href="/admin/access">Invite & Access Management</a><a class="btn secondary" href="/admin/login-activity">User Login Activity</a><a class="btn secondary" href="/settings">Account Settings</a></div><div class="grid">{% for label,value in metrics %}<section class="card"><div class="label">{{label}}</div><div class="value">{{value}}</div></section>{% endfor %}</div><section class="card" id="users"><h2>User Management</h2><div class="table-wrap"><table><tr><th>Email</th><th>Role</th><th>Access</th><th>Valid session</th><th>Registered (UTC)</th><th>Plan</th><th>Expiry (IST)</th><th>Subscription status</th></tr>{% for u in users %}<tr><td>{{u.email}}</td><td>{{'Owner' if admin(u) else 'User'}}</td><td>{{'Allowed' if allowed(u.email) else 'Restricted'}}</td><td>{{'Yes' if u.id in active_ids else 'No'}}</td><td>{{u.created_at}}</td>{% set sub=sub_map.get(u.id) %}<td>{{sub.plan|title if sub else '—'}}</td><td>{{ist(sub.expires_at) if sub else '—'}}</td><td>{{'Lifetime' if admin(u) else ('Active' if sub.expires_at>now else 'Expired') if sub else 'Not subscribed'}}</td></tr>{% endfor %}</table></div></section><section class="card" id="subscriptions"><h2>All subscriptions</h2><div class="table-wrap"><table><tr><th>Email</th><th>Plan</th><th>Expiry (IST)</th><th>Status</th></tr>{% for r in subs %}<tr><td>{{email_map.get(r.user_id,r.user_id)}}</td><td>{{r.plan}}</td><td>{{ist(r.expires_at)}}</td><td>{{"Active" if r.expires_at>now else "Expired"}}</td></tr>{% else %}<tr><td colspan="4">No paid subscriptions</td></tr>{% endfor %}</table></div></section><section class="card" id="payments"><h2>Payment history</h2><div class="table-wrap"><table><tr><th>Email</th><th>Plan</th><th>Amount</th><th>Status</th><th>Date (IST)</th></tr>{% for p in payments %}<tr><td>{{email_map.get(p.user_id,p.user_id)}}</td><td>{{p.plan}}</td><td>₹{{'%.2f'|format(p.amount_paise/100)}}</td><td>{{p.status}}</td><td>{{ist(p.created_at)}}</td></tr>{% else %}<tr><td colspan="5">No payments</td></tr>{% endfor %}</table></div></section><section class="card" id="system"><h2>System configuration</h2><p><a class="btn secondary" href="/admin/database-health">Database Health &amp; Recovery</a></p><p>Upstox token: {{'Configured' if token else 'Missing'}} (connectivity not tested)</p><p>Resend: {{'Configured' if resend else 'Missing'}} · Telegram: {{'Configured' if telegram else 'Missing'}} (connectivity not tested)</p><p>Registration: {{'Public' if public else 'Invite only'}} · Payments: {{'Enabled' if pay else 'Disabled'}}</p><a href="/admin/access">Manage access settings</a></section></main><script>(function(){function view(){const ids=['users','subscriptions','payments','system'];const id=location.hash.slice(1);const selected=ids.includes(id);const grid=document.querySelector('main.wrap > .grid');if(!grid)return;grid.hidden=selected;grid.style.display=selected?'none':'';ids.forEach(k=>{const e=document.getElementById(k);if(e)e.hidden=selected&&k!==id});document.querySelectorAll('.admin-side nav a').forEach(a=>a.classList.toggle('active',a.getAttribute('href')==='/admin'+(selected?'#'+id:'')));}addEventListener('hashchange',view);view()})();</script></body></html>''',css=ADMIN_CSS,user=user,users=users,admin=is_admin,allowed=email_allowed,active_ids=active_ids,subs=subs,sub_map=sub_map,email_map=email_map,now=now,ist=lambda d:d.replace(tzinfo=timezone.utc).astimezone(pytz.timezone("Asia/Kolkata")).strftime("%d %b %Y %H:%M") if d else "—",payments=payments,token=bool(UPSTOX_ACCESS_TOKEN),resend=bool(os.getenv("RESEND_API_KEY") and os.getenv("RESEND_FROM_EMAIL")),telegram=tg_ready(),public=access_setting('public'),pay=access_setting('payments'),metrics=[('Registered users',len(users)),('Today’s logins (IST)',LoginActivity.query.filter(LoginActivity.login_at >= datetime.now(pytz.timezone('Asia/Kolkata')).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)).count()),('Users with valid sessions',len(active_ids)),('Active subscriptions',active_count),('Expired subscriptions',len(subs)-active_count),('Recorded paid revenue','₹{:,.2f}'.format(sum(p.amount_paise for p in paid)/100))])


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

@app.route("/api/watchlist", methods=["GET"])
def get_watchlist():
    if not current_user():
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    user = current_user()
    if not user or not user.watchlist:
        return jsonify({"status": "success", "data": []})
    symbols = [s.strip().upper() for s in (user.watchlist or '').split(",") if s.strip()]
    return jsonify({"status": "success", "data": symbols})

@app.route("/api/watchlist/toggle", methods=["POST"])
@app.route("/api/watchlist/clear", methods=["POST"])
def toggle_watchlist():
    user = current_user()
    if not user: return jsonify(status='error', message='Unauthorized'), 401
    if not request.is_json or request.headers.get('X-SFP-Watchlist') != '1':
        return jsonify(status='error', message='Invalid request'), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict): return jsonify(status='error', message='Invalid request'), 400
    try:
        user = User.query.filter_by(id=user.id).with_for_update().first()
        symbols = list(dict.fromkeys(x.strip().upper() for x in (user.watchlist or '').split(',') if x.strip()))
        if request.path.endswith('/clear'):
            symbols = []
        else:
            symbol = str(data.get('symbol','')).strip().upper()
            if not re.fullmatch(r'[A-Z0-9&._ -]{1,50}', symbol):
                return jsonify(status='error', message='Invalid symbol'), 400
            if data.get('saved') is True:
                if symbol not in symbols: symbols.append(symbol)
            elif data.get('saved') is False:
                symbols = [x for x in symbols if x != symbol]
            else: return jsonify(status='error', message='Invalid saved state'), 400
        user.watchlist = ','.join(symbols)
        db.session.commit()
        return jsonify(status='success', data=symbols)
    except Exception:
        db.session.rollback()
        return jsonify(status='error', message='Watchlist update failed'), 500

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

ZONE_ALGORITHM_VERSION = 'v27_exact_pattern_names'

def _zone_store_key(univ_key, tf):
    suffix = ''
    if univ_key == 'FO':
        suffix = ':' + hashlib.sha256(','.join(sorted(r['symbol'] for r in GLOBAL_MARKET_UNIVERSE)).encode()).hexdigest()[:12]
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
PRECOMPUTE_UNIVERSES = tuple(x.strip().upper() for x in os.getenv('SFP_PRECOMPUTE_UNIVERSES', 'FO').split(',') if x.strip())
PRECOMPUTE_TIMEFRAMES = ('15minute', '125minute', 'month', 'quarter', 'halfyear', 'day', 'week')
PRECOMPUTE_REFRESH_SECONDS = int(os.getenv('SFP_PRECOMPUTE_REFRESH_SECONDS', '21600'))
PRECOMPUTE_STOP = threading.Event()
PRECOMPUTE_THREAD = None

def _stored_zone_snapshot(univ_key, tf):
    try:
        with app.app_context():
            row = db.session.get(ZoneResultStore, _zone_store_key(univ_key, tf))
            if row is not None:
                data = json.loads(row.zones_json)
                if isinstance(data, list):
                    return data, row.updated_at
    except Exception as exc:
        print('Zone snapshot read:', type(exc).__name__, str(exc)[:120])
    return None, None

def zone_universe(items):
    result = list(items)
    known = {x['symbol'] for x in result}
    for idx in MARKET_INDICES[:3]:
        if idx['symbol'] not in known:
            result.append(dict(idx, sector='Indices'))
    return result

def _begin_zone_job(univ_key, tf, target_universe, force=False):
    target_universe = zone_universe(target_universe)
    key = (univ_key, tf)
    with ZONE_JOBS_LOCK:
        job = ZONE_JOBS.get(key)
        if job and not job.get('done'):
            return False
        if not force and job and time.time() - job['started'] < ZONE_JOB_TTL:
            return False
        quotes = QUOTE_CACHE.get(univ_key, {})
        live_quotes = {x['symbol']: x['ltp'] for x in quotes.get('data', [])} if time.time()-quotes.get('last_updated',0)<90 else {}
        ZONE_JOBS[key] = {'started': time.time(), 'completed': 0, 'total': len(target_universe), 'done': False, 'data': [], 'error': None}
        threading.Thread(target=_zone_scan_background, args=(key,tf,list(target_universe),live_quotes), daemon=True).start()
        return True

def _precompute_loop():
    # Complete all five TF scans once, then refresh in the background.
    # A cached snapshot remains visible while refresh is underway.
    while not PRECOMPUTE_STOP.is_set():
        for universe in PRECOMPUTE_UNIVERSES:
            try:
                univ_key, items = get_active_universe_list(universe)
            except Exception as exc:
                print('Precompute universe:', str(exc)[:120]); continue
            for tf in PRECOMPUTE_TIMEFRAMES:
                if PRECOMPUTE_STOP.is_set(): return
                _begin_zone_job(univ_key, tf, items, force=True)
                key = (univ_key, tf)
                while not PRECOMPUTE_STOP.wait(1.0):
                    with ZONE_JOBS_LOCK:
                        job = ZONE_JOBS.get(key)
                        if not job or job.get('done'): break
        PRECOMPUTE_STOP.wait(max(300, PRECOMPUTE_REFRESH_SECONDS))

def start_zone_precompute():
    global PRECOMPUTE_THREAD
    if PRECOMPUTE_THREAD and PRECOMPUTE_THREAD.is_alive(): return
    PRECOMPUTE_THREAD = threading.Thread(target=_precompute_loop, name='sfp-zone-precompute', daemon=True)
    PRECOMPUTE_THREAD.start()

def _zone_scan_background(key, tf, target_universe, live_quotes):
    started = time.time()
    results = []
    missing_history = 0
    univ_key = key[0]
    def worker(item):
        try:
            candles = fetch_historical_candles(item["isin"], tf)
            if not candles or len(candles) < 2: return None
            ltp = live_quotes.get(item["symbol"], max(candles, key=lambda c: str(c[0]))[4] if candles else 0)
            zones = scan_four_institutional_zones(candles, ltp, item["symbol"], tf)
            return [{
            "symbol": item["symbol"], "sector": item["sector"], "ltp": ltp,
            "pattern": z["pattern"], "continuationPattern": z.get("continuationPattern"), "bias": z["bias"], "proximal": z["proximal"], "distal": z["distal"],
            "entry": z["entry"], "stopLoss": z["stopLoss"], "risk": z["risk"], "riskPct": z["riskPct"],
            "target1R2": z["target1R2"], "target1R3": z["target1R3"],
            "strongZone": z.get("strongZone", False),
            "status": z["status"], "testCount": z.get("testCount", 0), "distancePct": z.get("distancePct"), "multiplier": z.get("multiplier", 1.0),
            "tvUrl": ({"NIFTY 50":"https://www.tradingview.com/chart/?symbol=NSE:NIFTY", "NIFTY BANK":"https://www.tradingview.com/chart/?symbol=NSE:BANKNIFTY", "SENSEX":"https://www.tradingview.com/chart/?symbol=BSE:SENSEX"}.get(item["symbol"], z["tvUrl"])), "brokerUrl": z["brokerUrl"], "timeframe": z["timeframe"],
            "baseCandles": z.get("baseCandles"),
            "zoneCandleDate": z.get("zoneCandleDate"), "zoneCandleOpen": z.get("zoneCandleOpen"),
            "zoneCandleHigh": z.get("zoneCandleHigh"), "zoneCandleLow": z.get("zoneCandleLow"),
            "zoneCandleClose": z.get("zoneCandleClose"),
            "exitCandleDate": z.get("exitCandleDate"),
            "incomingCandleDate": z.get("incomingCandleDate"),
            "zoneBoundarySource": z.get("zoneBoundarySource"),
            "confirmation": "Confirmed"
            } for z in zones]
        except Exception as exc:
            app.logger.exception("Zone worker %s/%s failed", tf, item.get("symbol"))
            return None


    try:
        # Controlled concurrency to reduce Upstox throttling. Publish partial results.
        with concurrent.futures.ThreadPoolExecutor(max_workers=int(os.getenv("SFP_ZONE_WORKERS", "6"))) as executor:
            futures = {executor.submit(worker, item): item for item in target_universe}
            for future in concurrent.futures.as_completed(futures):
                found = []
                try:
                    found = future.result()
                    if found is None:
                        missing_history += 1
                    elif found:
                        results.extend(found)
                except Exception as exc:
                    print('Zone worker error:', str(exc)[:180])
                with ZONE_JOBS_LOCK:
                    job = ZONE_JOBS.get(key)
                    if job:
                        job['completed'] += 1
                        if found:
                            job['data'].extend(found)
        # Do not replace a known-good snapshot with a severely incomplete scan.
        if target_universe and missing_history > len(target_universe) * 0.05:
            with ZONE_JOBS_LOCK:
                if key in ZONE_JOBS:
                    ZONE_JOBS[key].update(done=True, error=f"Historical data missing for {missing_history}/{len(target_universe)} stocks; previous snapshot preserved")
            print(f"Incomplete zone scan {univ_key}/{tf}: missing history for {missing_history}/{len(target_universe)}")
            return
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
        try:
            with app.app_context():
                store_key = _zone_store_key(univ_key, tf)
                record = db.session.get(ZoneResultStore, store_key)
                if record is None:
                    record = ZoneResultStore(cache_key=store_key, zones_json='[]')
                    db.session.add(record)
                record.zones_json = json.dumps(results, separators=(',', ':'))
                record.updated_at = datetime.utcnow()
                db.session.commit()
        except Exception as exc:
            # app_context already closed; its scoped session is removed automatically.
            print('Zone result persistence:', type(exc).__name__, str(exc)[:120])
        with ZONE_CACHE_LOCK:
            entry = ZONE_CACHE.setdefault(univ_key, {'last_updated': {}})
            entry[tf] = results
            entry['last_updated'][tf] = time.time()
        with ZONE_JOBS_LOCK:
            if key in ZONE_JOBS:
                ZONE_JOBS[key].update(data=results, done=True, completed=len(target_universe))
        print(f'Zone scan completed {univ_key}/{tf}: {len(results)} zones in {time.time()-started:.1f}s')
    except Exception as exc:
        print('Zone background scan failed:', repr(exc))
        with ZONE_JOBS_LOCK:
            if key in ZONE_JOBS:
                ZONE_JOBS[key].update(done=True, error='Scan failed; check Render logs')

# Gunicorn imports this module rather than executing __main__. Enable only with
# SFP_PRECOMPUTE=1 and ONE Gunicorn worker; otherwise each worker starts its own scans.
if os.getenv('SFP_PRECOMPUTE', '0') == '1' and __name__ != '__main__':
    start_zone_precompute()

@app.route('/api/zone-screener', methods=['GET'])
def zone_screener():
    tf = request.args.get('tf', 'day').lower()
    if tf not in ('day','week','month','quarter','halfyear','year','5minute','15minute','125minute','30minute','60minute'):
        tf = 'day'
    univ_key, target_universe = get_active_universe_list()
    if not target_universe:
        return jsonify(status='error', data=[], done=True, message='Stock universe unavailable. Check instrument master / FO sync.'), 503
    target_universe = zone_universe(target_universe)
    key = (univ_key, tf)
    force_refresh = request.args.get('refresh') == '1'
    with ZONE_CACHE_LOCK:
        cache = ZONE_CACHE.setdefault(univ_key, {'last_updated': {}})
        cached = cache.get(tf)
        age = time.time() - cache['last_updated'].get(tf, 0)
    if cached is not None and age < ZONE_JOB_TTL and not force_refresh:
        cached = [z for z in cached if int(z.get('testCount', 0) or 0) <= 1]
        return jsonify(status='success', data=cached, done=True, completed=len(target_universe), total=len(target_universe), source='memory')
    persisted, updated_at = _stored_zone_snapshot(univ_key, tf)
    if persisted is not None and not force_refresh:
        persisted = [z for z in persisted if int(z.get('testCount', 0) or 0) <= 1]
        stale = not updated_at or (datetime.utcnow()-updated_at).total_seconds() >= ZONE_JOB_TTL
        if stale:
            _begin_zone_job(univ_key, tf, target_universe)
        with ZONE_JOBS_LOCK:
            job = ZONE_JOBS.get(key)
            refreshing = bool(job and not job.get('done'))
        if not persisted and stale and job:
            with ZONE_JOBS_LOCK:
                return jsonify(status='success', data=[z for z in job['data'] if int(z.get('testCount', 0) or 0) <= 1], done=job['done'], completed=job['completed'], total=job['total'], message=job.get('error'), source='scan')
        return jsonify(status='success', data=persisted, done=True, completed=len(target_universe), total=len(target_universe), source='database', stale=stale, refreshing=refreshing, updatedAt=updated_at.isoformat() if updated_at else None)
    _begin_zone_job(univ_key, tf, target_universe, force=force_refresh)
    with ZONE_JOBS_LOCK:
        job = ZONE_JOBS.get(key)
        if job:
            return jsonify(status='success', data=[z for z in job['data'] if int(z.get('testCount', 0) or 0) <= 1], done=job['done'], completed=job['completed'], total=job['total'], message=job.get('error'), source='scan')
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
                if any(x['bodyPct'] > 30 or x['body'] > 0.40*legin['body'] for x in bases):
                    reasons.append('BASE_NOT_COMPACT')
                if legout['close'] <= max(x['high'] for x in bases): reasons.append('NO_BASE_BREAKOUT_CLOSE')
                if max(x['high'] for x in bases)-dist > max(legin['body'],legout['body']):
                    reasons.append('BASE_RANGE_TOO_WIDE')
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
                   note='Candidates are not confirmed zones. No levels are hardcoded.')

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
            if any(b['bodyPct']>30 or b['body']>0.4*incoming['body'] for b in bases): reasons.append('BASE_NOT_COMPACT')
            if i>0 and rows[i]['bodyPct']<=30 and rows[i-1]['bodyPct']<=30: reasons.append('POSSIBLE_EXTENDED_BASE_BEFORE_LEGIN')
            if n==2 and i+3<len(rows) and rows[i+1]['bodyPct']<=30 and rows[i+2]['bodyPct']<=30 and rows[i+3]['bodyPct']<=30: reasons.append('MORE_THAN_TWO_BASES')
            base_high=max(b['high'] for b in bases)
            if outgoing['close']<=base_high: reasons.append('NO_BASE_BREAKOUT_CLOSE')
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
                note='Audit only; reasons describe candidate constraints, not proof of a valid zone. Reference prices only sort audit output.')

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

@app.route('/api/zone-cache-status', methods=['GET'])
def zone_cache_status():
    # Used by local testing to confirm each timeframe is precomputed.
    universe = request.args.get('universe', 'FO').upper()
    if universe not in ('FO','NIFTY500','MIDCAP','SMALLCAP','TOTALMARKET'):
        return jsonify(status='error', message='Unknown universe'), 400
    output = {}
    for tf in PRECOMPUTE_TIMEFRAMES:
        rows, updated = _stored_zone_snapshot(universe, tf)
        with ZONE_JOBS_LOCK:
            job = ZONE_JOBS.get((universe, tf))
            progress = {'completed':job['completed'], 'total':job['total'], 'running':not job['done']} if job else None
        output[tf] = {'ready':rows is not None, 'zones':len(rows) if rows is not None else 0,
                      'updatedAt':updated.isoformat() if updated else None, 'scan':progress}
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
            job['message']='Scanner timed out. Refresh to retry; check Render logs for Upstox errors.'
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
            published_ms = item.get("published_time")
            try:
                published = datetime.fromtimestamp(int(published_ms) / 1000, tz=timezone.utc).isoformat()
            except (ValueError, TypeError, OverflowError):
                published = None
            items.append({"title": str(item.get("heading") or ""), "url": url,
                          "source": "Upstox News", "summary": str(item.get("summary") or ""),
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
        return jsonify(status="unavailable", message="Upstox news API unavailable"), 503
    return jsonify(status="success", provider="Upstox", pollSeconds=5,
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
        return jsonify(status="unavailable", message="Upstox news API unavailable", news=[]), 503
    return jsonify(status="success", provider="Upstox", symbol=symbol,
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

@app.route("/api/screener", methods=["GET"])
def screener():
    filter_val, search_val, univ_type = request.args.get("filter", "ALL"), request.args.get("search", "").strip().lower(), request.args.get("universe", "FO").upper()
    stocks = fetch_live_upstox_quotes(univ_type)
    if isinstance(stocks, dict) and "error" in stocks: return jsonify({"status": "error", "message": stocks["error"]})
    top_gainers = [s for s in sorted(stocks, key=lambda x: float(x.get("pricePct", 0)), reverse=True) if float(s.get("pricePct", 0)) > 0][:20]
    top_losers = [s for s in sorted(stocks, key=lambda x: float(x.get("pricePct", 0))) if float(s.get("pricePct", 0)) < 0][:20]
    filtered = list(stocks)
    if filter_val and filter_val != "ALL":
        if filter_val in ["OPEN=LOW", "OPEN=HIGH"]: filtered = [x for x in filtered if x.get("candleTag") == filter_val]
        elif filter_val == "VOL_SHOCKER": filtered = [x for x in filtered if x.get("volMultiplier", 0) >= 1.5]
        else: filtered = [x for x in filtered if x.get("buildup", "").lower() == filter_val.lower()]
    if search_val: filtered = [x for x in filtered if search_val in x["symbol"].lower() or search_val in x["name"].lower()]
    return jsonify({"status": "success", "universe": univ_type, "timestamp": datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%H:%M:%S"), "count": len(filtered), "data": filtered, "topGainers": top_gainers, "topLosers": top_losers})

@app.route("/api/sectors", methods=["GET"])
def get_sectors():
    univ_type = request.args.get("universe", "FO").upper()
    stocks = fetch_live_upstox_quotes(univ_type)
    if isinstance(stocks, dict) and "error" in stocks: return jsonify({"status": "error", "message": stocks["error"]})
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
    return jsonify({"status": "success", "universe": univ_type, "data": summary, "marketBreadth": {"totalVolume": total_vol, "advances": total_adv, "declines": total_dec}})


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
    result = [{'symbol':name,'price':None,'change':None,'percent':None,'chart':chart,'currency':'INR','source':'Upstox','available':False} for name,chart in zip(names,charts)]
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
                'chart':chart,'currency':'INR','source':'Upstox','available':True}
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
                        "symbol": idx["symbol"], "price": f"{ltp:,.2f}",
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
        app.logger.warning('Telegram %s failed: HTTP %s, API code %s', method, r.status_code, j.get('error_code'))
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
    trigger=d.get('trigger')
    if trigger not in ('touch','near','above','below'): return jsonify(message='Invalid trigger'),400
    if trigger in ('above','below'):
        try:
            sym=str(d['symbol']).strip().upper(); target=float(d['price'])
            if sym not in load_all_upstox_instruments() or not math.isfinite(target) or target<=0: raise ValueError()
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
    return jsonify(message='Zone alerts saved' if alert_ready() else 'Saved; WhatsApp API or worker not configured')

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
                        for i in range(0,len(keys),100):
                            batch=list(keys.items())[i:i+100]
                            r=HTTP_SESSION.get('https://api.upstox.com/v2/market-quote/quotes',headers={'Authorization':f'Bearer {UPSTOX_ACCESS_TOKEN}'},params={'instrument_key':','.join(k for _,k in batch)},timeout=8)
                            if not r.ok: continue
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
    for tf in {tf for _,s in prefs for tf in s['tfs']}:
        rows,updated=_stored_zone_snapshot(univ,tf)
        if updated is None or updated.date()!=datetime.utcnow().date():
            _begin_zone_job(univ,tf,items)
            continue
        snapshots[tf]=rows or []
    if not snapshots: return
    quotes=QUOTE_CACHE.get('FO', {})
    if time.time()-quotes.get('last_updated',0)<30 and quotes.get('data'):
        prices={q['symbol']:q['ltp'] for q in quotes['data']}
    else:
        prices={}
        for i in range(0,len(items),100):
            batch=items[i:i+100]
            r=HTTP_SESSION.get('https://api.upstox.com/v2/market-quote/quotes', headers={'Authorization':f'Bearer {UPSTOX_ACCESS_TOKEN}'},params={'instrument_key':','.join(x['isin'] for x in batch)},timeout=8)
            if not r.ok: continue
            data=r.json().get('data',{})
            for x in batch:
                q=data.get(x['isin']) or data.get(x['isin'].replace('|',':')) or data.get('NSE_EQ:'+x['symbol']) or {}
                prices[x['symbol']]=float(q.get('last_price') or 0)
    from types import SimpleNamespace
    for uid,s in prefs:
        nearest={}
        for tf in s['tfs']:
            for z in snapshots.get(tf,[]):
                bias=z.get('bias'); sym=z.get('symbol'); price=prices.get(sym,0)
                tests=int(z.get('testCount',0) or 0)
                if bias not in s['biases'] or tests not in ((0,1) if s['tested'] else (0,)): continue
                prox=float(z['proximal']); dist=float(z['distal'])
                gap=auto_zone_distance(price,prox,dist,bias,s['edge'])
                if gap is None: continue
                rank=auto_zone_distance(price,prox,dist,bias,'proximal')
                key=(sym,bias)
                item=(rank,gap,tf,z,price,prox,dist)
                if key not in nearest or (rank,gap)<nearest[key][:2]: nearest[key]=item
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
MINI_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=3)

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

def _mini_load(key, unit):
    today = datetime.now(PULLBACK_IST).date()
    with MINI_LOCK:
        old = MINI_CACHE.get((key,unit), (0,[],False,''))[1]
        hist_day, history = MINI_HISTORY.get(key,(None,[]))
    errors = []
    try:
        live = _pb_candles(key,1,diagnostic=True)
        if not live: errors.append('No intraday candles; retrying')
    except Exception as exc:
        live=[]; errors.append('Intraday unavailable; retrying'); app.logger.warning('Mini intraday %s: %s',key,str(exc)[:200])
    merged={str(r[0])[:16]:r[:6] for r in old+live if len(r)>=6 and str(r[0])[:10]>=str(today)}
    rows=[merged[k] for k in sorted(merged)]
    with MINI_LOCK:
        MINI_CACHE[(key,unit)] = (time.time(),rows,False,'; '.join(errors))

def _mini_history_load(key, today):
    try:
        url = ('https://api.upstox.com/v3/historical-candle/' + urllib.parse.quote(key,safe='') + '/minutes/1/' + str(today-timedelta(days=1)) + '/' + str(today-timedelta(days=25)))
        with HISTORY_API_SLOTS:
            response = HTTP_SESSION.get(url,headers={'Accept':'application/json','Authorization':'Bearer '+UPSTOX_ACCESS_TOKEN},timeout=(5,20))
        if response.status_code != 200: raise RuntimeError('Historical HTTP '+str(response.status_code))
        rows = [r[:6] for r in response.json().get('data',{}).get('candles',[]) if len(r)>=6 and str(r[0])[:10]<str(today)]
        days = sorted({str(r[0])[:10] for r in rows})[-10:]
        with MINI_LOCK: MINI_HISTORY[key]=(today,[r for r in rows if str(r[0])[:10] in days])
    except Exception as exc:
        app.logger.warning('Mini history %s: %s',key,str(exc)[:200])
    finally:
        with MINI_LOCK:
            MINI_HISTORY_BUSY.discard(key)
            MINI_HISTORY_RETRY[key]=time.time()+30

@app.route('/api/mover-mini-charts')
def mover_mini_charts():
    unit = request.args.get('tf', '1')
    if unit not in ('1','5','15'): return jsonify(error='Invalid timeframe'),400
    unit = int(unit)
    symbols = list(dict.fromkeys(request.args.get('symbols','').upper().split(',')))[:40]
    _, universe = get_active_universe_list(request.args.get("universe","FO"))
    mapping = {str(x['symbol']).upper():x['isin'] for x in universe}
    _mini_stream_ensure([mapping[s] for s in symbols if s in mapping])
    out = {}
    now = time.time()
    today = datetime.now(PULLBACK_IST).date()
    expanded = request.args.get('history') == '1' and len(symbols)==1
    for symbol in symbols:
        key = mapping.get(symbol)
        if not key:
            out[symbol] = {"candles":[],"error":"Instrument mapping unavailable","streaming":False}
            continue
        ck = (key,1)
        with MINI_LOCK:
            stamp, rows, busy, error = MINI_CACHE.get(ck,(0,[],False,''))
            if not busy and now-stamp >= (15 if not rows else 30):
                MINI_CACHE[ck] = (stamp,rows,True,error)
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
        if not expanded: rows = [r for r in rows if str(r[0])[:10]==str(today)]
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
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            jobs={pool.submit(_ms_stock,mapping[s],qmap[s],market,sectors.get(qmap[s]['sector']),now):s for s in chosen if s in mapping}
            for job in concurrent.futures.as_completed(jobs):
                checked+=1; symbol=jobs[job]
                try:
                    row,reason=job.result(); diagnostics[symbol]=reason
                    if row: candidates.append(row)
                except Exception:
                    errors+=1; diagnostics[symbol]='Candle processing error'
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
        with MS_LOCK: MS_STATE.update(rows=[],qualifiedRows=[],warnings=[],updated=time.time(),message='Market data unavailable; shortlist withheld',checked=0,diagnostics={},universeCount=0,quoteCount=0)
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
            MS_STATE.update(busy=True,started=time.time())
            threading.Thread(target=_ms_worker,args=(now,list(MS_STATE['rows'])),daemon=True).start()
        payload=dict(MS_STATE)
        if not payload['updated'] or time.time()-payload['updated']>120:
            payload.update(rows=[],qualifiedRows=[],warnings=[],diagnostics={},message='Refreshing / awaiting verified candle data')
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
        (r'watchlist|wishlist|star', 'Use the star beside a stock to add it to Watchlist. Open Watchlist to review or remove saved stocks. Clear All removes the saved list; changing a scanner filter should not clear it.'),
        (r'logout|sign out', 'Click Logout in the sidebar once. This ends your current device session. If it does not finish, check your connection and retry; do not share your credentials.'),
        (r'zone|demand|supply', 'Open Demand & Supply, choose the universe and timeframe, and use the pattern and Fresh/Tested filters. Demand zones describe areas of prior upward movement; supply zones describe prior downward movement. Compare the zone boundaries and CMP distance. These are informational observations, not guaranteed support or resistance.'),
        (r'\b(buy|sell|target|recommend|signal)\b|konala|ammala', 'I can explain the scanner and its indicators, but I cannot recommend a specific trade, target or guaranteed return. Ask about the meaning of a scanner field or setup.'),
    ]
    for pattern, answer in topics:
        if re.search(pattern,q,re.I): return jsonify(answer=answer,mode='local')
    return jsonify(answer='I do not have a verified answer to that question yet. Please mention the screener page or feature and the issue you see, or contact stockfinderpro2026@gmail.com for help.',mode='local')

if __name__ == "__main__":
    start_smart_orb_background_thread()
    if os.getenv('SFP_PRECOMPUTE', '0') == '1':
        start_zone_precompute()
    port = int(os.environ.get('PORT', 5000))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False, threaded=True)



