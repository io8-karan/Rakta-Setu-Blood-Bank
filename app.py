import io
import os
import urllib.request
import urllib.error
from urllib.parse import quote
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, send_file
from flask_cors import CORS
import pymysql
import pymysql.cursors
import datetime
import json
import hashlib
from functools import wraps
from certificate import build_certificate_pdf, certificate_no
from blood_banks import SEED_BANKS, haversine_km
from chatbot import make_chatbot

app = Flask(__name__)
CORS(app)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'change-this-before-deploying')

# ─── MySQL Configuration ───────────────────────────────────────────────────────
GOOGLE_MAPS_API_KEY = os.environ.get('GOOGLE_MAPS_API_KEY', '').strip()

DB_CONFIG = {
    'host': os.environ.get('DB_HOST', 'localhost'),
    'port': int(os.environ.get('DB_PORT', '3306')),
    'user': os.environ.get('DB_USER', 'root'),
    'password': os.environ.get('DB_PASSWORD', ''),
    'database': os.environ.get('DB_NAME', 'blood_bank_db'),
    'cursorclass': pymysql.cursors.DictCursor
}

if os.environ.get('DB_SSL', 'false').lower() == 'true':
    DB_CONFIG['ssl'] = {
        'ca': os.path.join(os.path.dirname(__file__), 'isrgrootx1.pem')
    }

def db():
    return pymysql.connect(**DB_CONFIG)

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

# ─── Donor Eligibility Rules (RaktaSetu synopsis §3.2 / §6.2) ──────────────────
MALE_GAP_DAYS     = 90     # NBTC: minimum days between whole blood donations
FEMALE_GAP_DAYS   = 120
MIN_DONOR_AGE     = 18
MAX_DONOR_AGE     = 65
MIN_DONOR_WEIGHT  = 45     # kg

BLOOD_SHELF_LIFE_DAYS = 35  # whole blood shelf life used for batch expiry
EXPIRY_WARN_DAYS      = 7   # "expiring soon" window
LOW_STOCK_UNITS       = 10  # below this = low stock
CRITICAL_STOCK_UNITS  = 5   # below this = critical stock

@app.template_filter('mask_phone')
def mask_phone(phone):
    phone = str(phone or '')
    return phone[:2] + '******' + phone[-2:] if len(phone) >= 6 else '******'

def _to_date(value):
    if not value:
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value)[:10])

def check_eligibility(donor, on_date=None):
    """Return dict: eligible (bool), reason (str), next_eligible_date (iso|None), days_left (int)."""
    on_date = _to_date(on_date) or datetime.date.today()
    age, weight = donor.get('age'), donor.get('weight')
    last = _to_date(donor.get('last_donation'))

    if age is not None and not (MIN_DONOR_AGE <= int(age) <= MAX_DONOR_AGE):
        return {'eligible': False, 'reason': f'Age must be {MIN_DONOR_AGE}-{MAX_DONOR_AGE}',
                'next_eligible_date': None, 'days_left': 0}
    if weight is not None and float(weight) < MIN_DONOR_WEIGHT:
        return {'eligible': False, 'reason': f'Weight below {MIN_DONOR_WEIGHT} kg',
                'next_eligible_date': None, 'days_left': 0}
    if last:
        # unknown / other gender gets the longer (safer) gap
        gap = MALE_GAP_DAYS if str(donor.get('gender') or '').lower() == 'male' else FEMALE_GAP_DAYS
        next_date = last + datetime.timedelta(days=gap)
        if on_date < next_date:
            return {'eligible': False, 'reason': f'Donated recently ({gap}-day rule)',
                    'next_eligible_date': next_date.isoformat(),
                    'days_left': (next_date - on_date).days}
    return {'eligible': True, 'reason': 'Eligible to donate',
            'next_eligible_date': None, 'days_left': 0}

app.register_blueprint(make_chatbot(db, check_eligibility))

# ─── Login Required Decorator ─────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

# ─── Initialize Database ───────────────────────────────────────────────────────
def init_db():
    conn = db()
    c = conn.cursor() 

    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        username VARCHAR(50) UNIQUE NOT NULL,
        password VARCHAR(256) NOT NULL,
        role VARCHAR(20) DEFAULT 'staff',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS blood_stock (
        blood_group VARCHAR(5) PRIMARY KEY,
        units_available INT DEFAULT 0
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS donors (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        age INT, blood_group VARCHAR(5),
        gender VARCHAR(10), phone VARCHAR(15),
        email VARCHAR(100), address TEXT,
        last_donation DATE,
        total_donations INT DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS donations (
        id INT AUTO_INCREMENT PRIMARY KEY,
        donor_id INT, donor_name VARCHAR(100),
        blood_group VARCHAR(5),
        units INT DEFAULT 1,
        donation_date DATE, notes TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS blood_requests (
        id INT AUTO_INCREMENT PRIMARY KEY,
        patient_name VARCHAR(100) NOT NULL,
        blood_group VARCHAR(5),
        units_required INT,
        hospital_name VARCHAR(150),
        contact_number VARCHAR(15),
        urgency VARCHAR(20) DEFAULT 'Normal',
        status VARCHAR(20) DEFAULT 'Pending',
        request_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    for bg in ['A+','A-','B+','B-','AB+','AB-','O+','O-']:
        c.execute("INSERT IGNORE INTO blood_stock VALUES (%s, 0)", (bg,))

    c.execute("SELECT COUNT(*) as cnt FROM users")
    if c.fetchone()['cnt'] == 0:
        c.execute("INSERT INTO users (name, username, password, role) VALUES (%s,%s,%s,%s)",
                  ('Administrator', 'admin', hash_password('admin123'), 'admin'))
        c.execute("INSERT INTO users (name, username, password, role) VALUES (%s,%s,%s,%s)",
                  ('Dr. Rajesh Kumar', 'doctor', hash_password('doctor123'), 'doctor'))
        c.execute("INSERT INTO users (name, username, password, role) VALUES (%s,%s,%s,%s)",
                  ('Staff Member', 'staff', hash_password('staff123'), 'staff'))

    c.execute("SELECT COUNT(*) as cnt FROM donors")
    if c.fetchone()['cnt'] == 0:
        c.executemany("""INSERT INTO donors (name,age,blood_group,gender,phone,email,address,last_donation,total_donations)
                         VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", [
            ('Arjun Sharma',28,'A+','Male','9876543210','arjun@email.com','Sector 17, Chandigarh','2024-01-15',3),
            ('Priya Patel',24,'B+','Female','9876543211','priya@email.com','Sector 22, Chandigarh','2024-02-10',2),
            ('Rahul Singh',32,'O+','Male','9876543212','rahul@email.com','Sector 35, Chandigarh','2024-01-20',5),
            ('Sneha Gupta',27,'AB+','Female','9876543213','sneha@email.com','Sector 8, Chandigarh','2024-03-05',1),
            ('Vikram Mehta',35,'O-','Male','9876543214','vikram@email.com','Sector 44, Chandigarh','2023-12-15',7),
        ])
        for bg,u in [('A+',15),('A-',8),('B+',20),('B-',5),('AB+',12),('AB-',3),('O+',25),('O-',10)]:
            c.execute("UPDATE blood_stock SET units_available=%s WHERE blood_group=%s",(u,bg))
        c.executemany("""INSERT INTO blood_requests (patient_name,blood_group,units_required,hospital_name,contact_number,urgency,status)
                         VALUES (%s,%s,%s,%s,%s,%s,%s)""",[
            ('Raj Kumar','A+',2,'PGI Chandigarh','9876500001','Urgent','Pending'),
            ('Meena Devi','O-',1,'Fortis Hospital','9876500002','Critical','Approved'),
            ('Suresh Yadav','B+',3,'GMCH Chandigarh','9876500003','Normal','Fulfilled'),
        ])
        c.executemany("""INSERT INTO donations (donor_id,donor_name,blood_group,units,donation_date,notes)
                         VALUES (%s,%s,%s,%s,%s,%s)""",[
            (1,'Arjun Sharma','A+',1,'2024-01-15',''),
            (2,'Priya Patel','B+',1,'2024-02-10',''),
            (3,'Rahul Singh','O+',2,'2024-01-20','Double donation'),
        ])
    c.execute('''CREATE TABLE IF NOT EXISTS blood_batches (
        id INT AUTO_INCREMENT PRIMARY KEY,
        batch_no VARCHAR(30),
        blood_group VARCHAR(5) NOT NULL,
        units INT DEFAULT 1,
        collection_date DATE, expiry_date DATE,
        source VARCHAR(20) DEFAULT 'Donation',
        donation_id INT NULL,
        status VARCHAR(15) DEFAULT 'Active'
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS blood_camps (
        id INT AUTO_INCREMENT PRIMARY KEY,
        title VARCHAR(150) NOT NULL,
        camp_date DATE NOT NULL,
        venue VARCHAR(200), organizer VARCHAR(100), contact VARCHAR(15),
        target_units INT DEFAULT 0,
        units_collected INT DEFAULT 0,
        status VARCHAR(15) DEFAULT 'Upcoming',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS camp_registrations (
        id INT AUTO_INCREMENT PRIMARY KEY,
        camp_id INT NOT NULL, donor_id INT NOT NULL,
        donor_name VARCHAR(100), blood_group VARCHAR(5),
        registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    def _has_col(table, col):
        c.execute("""SELECT COUNT(*) AS cnt FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA='blood_bank_db' AND TABLE_NAME=%s AND COLUMN_NAME=%s""", (table, col))
        return c.fetchone()['cnt'] > 0

    if not _has_col('donors', 'available'):
        c.execute("ALTER TABLE donors ADD COLUMN available TINYINT(1) NOT NULL DEFAULT 1")
    if not _has_col('blood_requests', 'tracking_id'):
        c.execute("ALTER TABLE blood_requests ADD COLUMN tracking_id VARCHAR(20) NULL")
    c.execute("""UPDATE blood_requests
                 SET tracking_id = CONCAT('RS-', DATE_FORMAT(request_date,'%y%m%d'), '-', LPAD(id,4,'0'))
                 WHERE tracking_id IS NULL OR tracking_id = ''""")

    # ── Migration: add weight column to existing databases ───────────────────
    c.execute("""SELECT COUNT(*) AS cnt FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA='blood_bank_db' AND TABLE_NAME='donors' AND COLUMN_NAME='weight'""")
    if c.fetchone()['cnt'] == 0:
        c.execute("ALTER TABLE donors ADD COLUMN weight DECIMAL(5,1) NULL AFTER age")

    # ── Blood bank directory (locator + map) ─────────────────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS blood_banks (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(150) NOT NULL,
        city VARCHAR(60), address VARCHAR(200), phone VARCHAR(20),
        latitude DECIMAL(9,6) NOT NULL,
        longitude DECIMAL(9,6) NOT NULL,
        source VARCHAR(10) DEFAULT 'manual',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute("SELECT COUNT(*) AS cnt FROM blood_banks")
    if c.fetchone()['cnt'] == 0:
        c.executemany("""INSERT INTO blood_banks (name,city,address,phone,latitude,longitude,source)
                         VALUES (%s,%s,%s,%s,%s,%s,'seed')""", SEED_BANKS)

    conn.commit()
    conn.close()

init_db()

def serialize(obj):
    if isinstance(obj, (datetime.date, datetime.datetime)):
        return obj.isoformat()
    raise TypeError(f"Type {type(obj)} not serializable")

# ═══════════════════════════════════════════════════════════════════════════════
#  AUTH ROUTES
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/login')
def login():
    if 'user_id' in session:
        return redirect(url_for('index'))
    return render_template('login.html')

@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json()
    try:
        conn = db()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username=%s AND password=%s",
                  (data['username'], hash_password(data['password'])))
        user = c.fetchone()
        conn.close()
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['name'] = user['name']
            session['role'] = user['role']
            return jsonify({'success': True, 'message': 'Login successful!'})
        return jsonify({'success': False, 'message': 'Invalid username or password!'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# Users Management
@app.route('/users')
@login_required
def users_page():
    if session.get('role') != 'admin':
        return redirect(url_for('index'))
    conn = db()
    c = conn.cursor()
    c.execute("SELECT id, name, username, role, created_at FROM users ORDER BY id")
    users_list = c.fetchall()
    conn.close()
    return render_template('users.html', users=users_list)

@app.route('/api/users', methods=['POST'])
@login_required
def api_add_user():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Access denied!'}), 403
    data = request.get_json()
    try:
        conn = db()
        c = conn.cursor()
        c.execute("INSERT INTO users (name, username, password, role) VALUES (%s,%s,%s,%s)",
                  (data['name'], data['username'], hash_password(data['password']), data['role']))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'User added!'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/users/<int:user_id>', methods=['DELETE'])
@login_required
def api_delete_user(user_id):
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Access denied!'}), 403
    conn = db()
    c = conn.cursor()
    c.execute("DELETE FROM users WHERE id=%s AND username != 'admin'", (user_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'User deleted!'})

# ═══════════════════════════════════════════════════════════════════════════════
#  PAGES
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/')
@login_required
def index():
    conn = db()
    c = conn.cursor()

    c.execute("SELECT COUNT(*) as cnt FROM donors")
    donors_count = c.fetchone()['cnt']

    c.execute("SELECT SUM(units_available) as total FROM blood_stock")
    total_units = c.fetchone()['total'] or 0

    c.execute("SELECT COUNT(*) as cnt FROM blood_requests WHERE status='Pending'")
    pending_requests = c.fetchone()['cnt']

    c.execute("SELECT COUNT(*) as cnt FROM donations")
    monthly_donations = c.fetchone()['cnt']

    c.execute("SELECT * FROM blood_stock ORDER BY blood_group")
    stock = c.fetchall()

    c.execute("SELECT * FROM blood_requests ORDER BY request_date DESC LIMIT 5")
    recent_requests = c.fetchall()

    c.execute("SELECT * FROM donations ORDER BY donation_date DESC LIMIT 5")
    recent_donations = c.fetchall()

    # ── Chart data: request status counts ─────────────────────────────────────
    c.execute("SELECT COUNT(*) as cnt FROM blood_requests WHERE status='Pending'")
    r_pending = c.fetchone()['cnt']
    c.execute("SELECT COUNT(*) as cnt FROM blood_requests WHERE status='Approved'")
    r_approved = c.fetchone()['cnt']
    c.execute("SELECT COUNT(*) as cnt FROM blood_requests WHERE status='Fulfilled'")
    r_fulfilled = c.fetchone()['cnt']
    c.execute("SELECT COUNT(*) as cnt FROM blood_requests WHERE status='Rejected'")
    r_rejected = c.fetchone()['cnt']

    request_stats = {
        'pending': r_pending,
        'approved': r_approved,
        'fulfilled': r_fulfilled,
        'rejected': r_rejected
    }

    alerts = build_alerts(c)
    conn.close()
    return render_template('index.html', alerts=alerts,
        donors_count=donors_count, total_units=total_units,
        pending_requests=pending_requests, monthly_donations=monthly_donations,
        stock=stock, recent_requests=recent_requests, recent_donations=recent_donations,
        request_stats=request_stats)

@app.route('/donors')
@login_required
def donors():
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM donors ORDER BY id DESC")
    donors_list = c.fetchall()
    conn.close()
    for d in donors_list:
        d['elig'] = check_eligibility(d)
    return render_template('donors.html', donors=donors_list)

@app.route('/donors/<int:donor_id>/whatsapp')
@login_required
def donor_whatsapp(donor_id):
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM donors WHERE id=%s", (donor_id,))
    donor = c.fetchone()
    conn.close()
    if not donor:
        return 'Donor not found', 404
    phone = ''.join(ch for ch in str(donor['phone'] or '') if ch.isdigit()).lstrip('0')
    if len(phone) == 10:
        phone = '91' + phone
    if not (len(phone) == 12 and phone.startswith('91')):
        return 'Is donor ka phone number sahi nahi hai. Edit karke 10 digit number daalein.', 400
    elig = check_eligibility(donor)
    msg = f"Namaste {donor['name']}, Rakta Setu Blood Bank se. "
    if elig['eligible'] and donor.get('available', 1):
        msg += 'Aap ab dobara blood donate kar sakte hain. Kya aap aa sakenge?'
    elif elig['next_eligible_date']:
        next_date = _to_date(elig['next_eligible_date'])
        msg += f"Donation ke liye dhanyavaad. Aap {next_date:%d-%m-%Y} se dobara donate kar sakte hain."
    else:
        msg += 'Aapse sampark karna tha.'
    return redirect(f'https://wa.me/{phone}?text={quote(msg)}')

@app.route('/requests')
@login_required
def requests_page():
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM blood_requests ORDER BY request_date DESC")
    requests_list = c.fetchall()
    conn.close()
    return render_template('requests.html', requests=requests_list)

@app.route('/donations')
@login_required
def donations_page():
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM donations ORDER BY donation_date DESC")
    donations_list = c.fetchall()
    c.execute("SELECT id, name, blood_group, age, weight, last_donation FROM donors ORDER BY name")
    donors_list = c.fetchall()
    conn.close()
    for d in donors_list:
        d['elig'] = check_eligibility(d)
    return render_template('donations.html', donations=donations_list, donors=donors_list)

@app.route('/stock')
@login_required
def stock_page():
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM blood_stock ORDER BY blood_group")
    stock = c.fetchall()
    c.execute("SELECT * FROM blood_batches WHERE status='Active' ORDER BY expiry_date")
    batches = c.fetchall()
    conn.close()
    today = datetime.date.today()
    for b in batches:
        b['days_left'] = (_to_date(b['expiry_date']) - today).days
        b['state'] = 'expired' if b['days_left'] < 0 else ('expiring' if b['days_left'] <= EXPIRY_WARN_DAYS else 'ok')
    expired_units = sum(b['units'] for b in batches if b['state'] == 'expired')
    return render_template('stock.html', stock=stock, batches=batches, expired_units=expired_units)

def record_donation(c, donor_id, donor_name, blood_group, units, donation_date, notes='', source='Donation'):
    """Single place that records a donation: donation row + stock + donor stats + expiry batch."""
    c.execute("""INSERT INTO donations (donor_id,donor_name,blood_group,units,donation_date,notes)
                 VALUES (%s,%s,%s,%s,%s,%s)""",
              (donor_id or None, donor_name, blood_group, units, donation_date, notes))
    don_id = c.lastrowid
    c.execute("UPDATE blood_stock SET units_available=units_available+%s WHERE blood_group=%s",
              (units, blood_group))
    if donor_id:
        c.execute("UPDATE donors SET last_donation=%s,total_donations=total_donations+1 WHERE id=%s",
                  (donation_date, donor_id))
    d = _to_date(donation_date)
    expiry = d + datetime.timedelta(days=BLOOD_SHELF_LIFE_DAYS)
    c.execute("""INSERT INTO blood_batches (batch_no,blood_group,units,collection_date,expiry_date,source,donation_id)
                 VALUES ('',%s,%s,%s,%s,%s,%s)""", (blood_group, units, d, expiry, source, don_id))
    bid = c.lastrowid
    batch_no = f"BT-{d:%y%m%d}-{bid:04d}"
    c.execute("UPDATE blood_batches SET batch_no=%s WHERE id=%s", (batch_no, bid))
    return don_id, batch_no

def build_alerts(c):
    """Dashboard alerts: low/critical stock and expired / soon-to-expire batches."""
    alerts = []
    c.execute("SELECT blood_group, units_available FROM blood_stock WHERE units_available < %s ORDER BY units_available",
              (LOW_STOCK_UNITS,))
    rows = c.fetchall()
    crit = [f"{r['blood_group']} ({r['units_available']})" for r in rows if r['units_available'] < CRITICAL_STOCK_UNITS]
    low  = [f"{r['blood_group']} ({r['units_available']})" for r in rows if r['units_available'] >= CRITICAL_STOCK_UNITS]
    if crit:
        alerts.append({'level': 'critical', 'icon': 'fa-exclamation-triangle',
                       'text': 'Critical stock: ' + ', '.join(crit), 'link': 'stock_page'})
    if low:
        alerts.append({'level': 'warning', 'icon': 'fa-exclamation-circle',
                       'text': 'Low stock: ' + ', '.join(low), 'link': 'stock_page'})
    today = datetime.date.today()
    c.execute("SELECT COALESCE(SUM(units),0) AS u FROM blood_batches WHERE status='Active' AND expiry_date < %s", (today,))
    expired = int(c.fetchone()['u'])
    if expired:
        alerts.append({'level': 'critical', 'icon': 'fa-skull-crossbones',
                       'text': f'{expired} unit(s) of blood have EXPIRED and must be discarded', 'link': 'stock_page'})
    c.execute("""SELECT COALESCE(SUM(units),0) AS u FROM blood_batches
                 WHERE status='Active' AND expiry_date >= %s AND expiry_date <= %s""",
              (today, today + datetime.timedelta(days=EXPIRY_WARN_DAYS)))
    soon = int(c.fetchone()['u'])
    if soon:
        alerts.append({'level': 'warning', 'icon': 'fa-hourglass-half',
                       'text': f'{soon} unit(s) will expire within {EXPIRY_WARN_DAYS} days - use them first', 'link': 'stock_page'})
    return alerts

def validate_donor(data):
    """Registration rules: age 18-65 and weight >= 45 kg (weight optional for old records)."""
    try:
        age = int(data.get('age'))
    except (TypeError, ValueError):
        return 'Valid age is required.'
    if not (MIN_DONOR_AGE <= age <= MAX_DONOR_AGE):
        return f'Donor age must be between {MIN_DONOR_AGE} and {MAX_DONOR_AGE}.'
    if data.get('weight') not in (None, ''):
        try:
            w = float(data['weight'])
        except (TypeError, ValueError):
            return 'Weight must be a number.'
        if w < MIN_DONOR_WEIGHT:
            return f'Donor must weigh at least {MIN_DONOR_WEIGHT} kg.'
    return None

# ═══════════════════════════════════════════════════════════════════════════════
#  API – DONORS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/donors', methods=['GET'])
@login_required
def api_get_donors():
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM donors ORDER BY id DESC")
    data = c.fetchall()
    conn.close()
    for d in data:
        d['eligibility'] = check_eligibility(d)
    return json.dumps(data, default=serialize), 200, {'Content-Type': 'application/json'}

@app.route('/api/donors', methods=['POST'])
@login_required
def api_add_donor():
    data = request.get_json()
    err = validate_donor(data)
    if err:
        return jsonify({'success': False, 'message': err}), 400
    try:
        conn = db()
        c = conn.cursor()
        c.execute("""INSERT INTO donors (name,age,weight,blood_group,gender,phone,email,address,last_donation,total_donations)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (data['name'],data['age'],data.get('weight') or None,data['blood_group'],data['gender'],
             data['phone'],data.get('email',''),data.get('address',''),
             data.get('last_donation') or None,data.get('total_donations',0)))
        conn.commit()
        conn.close()
        return jsonify({'success':True,'message':'Donor added!'})
    except Exception as e:
        return jsonify({'success':False,'message':str(e)}),500

@app.route('/api/donors/<int:donor_id>', methods=['GET'])
@login_required
def api_get_donor(donor_id):
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM donors WHERE id=%s",(donor_id,))
    row = c.fetchone()
    conn.close()
    if row:
        return json.dumps(row, default=serialize), 200, {'Content-Type': 'application/json'}
    return jsonify({'error':'Not found'}),404

@app.route('/api/donors/<int:donor_id>', methods=['PUT'])
@login_required
def api_update_donor(donor_id):
    data = request.get_json()
    err = validate_donor(data)
    if err:
        return jsonify({'success': False, 'message': err}), 400
    try:
        conn = db()
        c = conn.cursor()
        c.execute("""UPDATE donors SET name=%s,age=%s,weight=%s,blood_group=%s,gender=%s,
                     phone=%s,email=%s,address=%s,last_donation=%s,total_donations=%s WHERE id=%s""",
            (data['name'],data['age'],data.get('weight') or None,data['blood_group'],data['gender'],
             data['phone'],data.get('email',''),data.get('address',''),
             data.get('last_donation') or None,data.get('total_donations',0),donor_id))
        conn.commit()
        conn.close()
        return jsonify({'success':True,'message':'Donor updated!'})
    except Exception as e:
        return jsonify({'success':False,'message':str(e)}),500

@app.route('/api/donors/<int:donor_id>', methods=['DELETE'])
@login_required
def api_delete_donor(donor_id):
    conn = db()
    c = conn.cursor()
    c.execute("DELETE FROM donors WHERE id=%s",(donor_id,))
    conn.commit()
    conn.close()
    return jsonify({'success':True,'message':'Donor deleted!'})

# ═══════════════════════════════════════════════════════════════════════════════
#  API – REQUESTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/requests', methods=['POST'])
@login_required
def api_add_request():
    data = request.get_json()
    try:
        conn = db()
        c = conn.cursor()
        c.execute("""INSERT INTO blood_requests (patient_name,blood_group,units_required,
                     hospital_name,contact_number,urgency) VALUES (%s,%s,%s,%s,%s,%s)""",
            (data['patient_name'],data['blood_group'],data['units_required'],
             data['hospital_name'],data['contact_number'],data.get('urgency','Normal')))
        rid = c.lastrowid
        tracking_id = f"RS-{datetime.date.today():%y%m%d}-{rid:04d}"
        c.execute("UPDATE blood_requests SET tracking_id=%s WHERE id=%s", (tracking_id, rid))
        conn.commit()
        conn.close()
        return jsonify({'success':True,'message':f'Request submitted! Tracking ID: {tracking_id}','tracking_id':tracking_id})
    except Exception as e:
        return jsonify({'success':False,'message':str(e)}),500

@app.route('/api/requests/<int:req_id>/status', methods=['PUT'])
@login_required
def api_update_status(req_id):
    data = request.get_json()
    conn = db()
    c = conn.cursor()
    c.execute("UPDATE blood_requests SET status=%s WHERE id=%s",(data['status'],req_id))
    conn.commit()
    conn.close()
    return jsonify({'success':True,'message':'Status updated!'})

@app.route('/api/requests/<int:req_id>', methods=['DELETE'])
@login_required
def api_delete_request(req_id):
    conn = db()
    c = conn.cursor()
    c.execute("DELETE FROM blood_requests WHERE id=%s",(req_id,))
    conn.commit()
    conn.close()
    return jsonify({'success':True,'message':'Request deleted!'})

# ═══════════════════════════════════════════════════════════════════════════════
#  API – DONATIONS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/donations', methods=['POST'])
@login_required
def api_add_donation():
    data = request.get_json()
    try:
        conn = db()
        c = conn.cursor()
        if data.get('donor_id'):
            c.execute("SELECT * FROM donors WHERE id=%s", (data['donor_id'],))
            donor = c.fetchone()
            if donor:
                elig = check_eligibility(donor, on_date=data['donation_date'])
                if not elig['eligible']:
                    conn.close()
                    msg = f"{donor['name']} is not eligible: {elig['reason']}."
                    if elig['next_eligible_date']:
                        msg += f" Eligible again on {elig['next_eligible_date']}."
                    return jsonify({'success': False, 'message': msg}), 400
        don_id, batch_no = record_donation(c, data.get('donor_id'), data['donor_name'], data['blood_group'],
                                           data.get('units', 1), data['donation_date'], data.get('notes', ''))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'donation_id': don_id,
                        'message': f'Donation recorded! Batch {batch_no} created.'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/donations/<int:don_id>', methods=['DELETE'])
@login_required
def api_delete_donation(don_id):
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM donations WHERE id=%s",(don_id,))
    row = c.fetchone()
    if row:
        c.execute("UPDATE blood_stock SET units_available=GREATEST(0,units_available-%s) WHERE blood_group=%s",
                  (row['units'],row['blood_group']))
    c.execute("DELETE FROM blood_batches WHERE donation_id=%s AND status='Active'",(don_id,))
    c.execute("DELETE FROM donations WHERE id=%s",(don_id,))
    conn.commit()
    conn.close()
    return jsonify({'success':True,'message':'Donation deleted!'})

# ═══════════════════════════════════════════════════════════════════════════════
#  API – STOCK
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/stock/<blood_group>', methods=['PUT'])
@login_required
def api_update_stock(blood_group):
    data = request.get_json()
    conn = db()
    c = conn.cursor()
    c.execute("UPDATE blood_stock SET units_available=%s WHERE blood_group=%s",
              (data['units'],blood_group))
    conn.commit()
    conn.close()
    return jsonify({'success':True,'message':'Stock updated!'})

# ═══════════════════════════════════════════════════════════════════════════════
#  API – DONOR AVAILABILITY
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/donors/<int:donor_id>/availability', methods=['PUT'])
@login_required
def api_donor_availability(donor_id):
    data = request.get_json()
    conn = db()
    c = conn.cursor()
    c.execute("UPDATE donors SET available=%s WHERE id=%s", (1 if data.get('available') else 0, donor_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Donor marked ' + ('available' if data.get('available') else 'unavailable')})

# ═══════════════════════════════════════════════════════════════════════════════
#  API – REQUEST → DONOR MATCHING
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/requests/<int:req_id>/matches')
@login_required
def api_request_matches(req_id):
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM blood_requests WHERE id=%s", (req_id,))
    req = c.fetchone()
    if not req:
        conn.close()
        return jsonify({'error': 'Not found'}), 404
    c.execute("SELECT units_available FROM blood_stock WHERE blood_group=%s", (req['blood_group'],))
    row = c.fetchone()
    stock_units = row['units_available'] if row else 0
    c.execute("SELECT * FROM donors WHERE blood_group=%s AND available=1", (req['blood_group'],))
    donors_ = [d for d in c.fetchall() if check_eligibility(d)['eligible']]
    conn.close()
    # donors who have rested the longest (or never donated) come first; top 10 as per synopsis
    donors_.sort(key=lambda d: _to_date(d['last_donation']) or datetime.date.min)
    out = [{'id': d['id'], 'name': d['name'], 'phone': d['phone'], 'blood_group': d['blood_group'],
            'last_donation': d['last_donation'], 'total_donations': d['total_donations']} for d in donors_[:10]]
    payload = {'stock_units': stock_units, 'units_required': req['units_required'],
               'stock_sufficient': stock_units >= (req['units_required'] or 0), 'donors': out}
    return json.dumps(payload, default=serialize), 200, {'Content-Type': 'application/json'}

# ═══════════════════════════════════════════════════════════════════════════════
#  API – BLOOD BATCHES (expiry tracking)
# ═══════════════════════════════════════════════════════════════════════════════

def _discard_batch(c, batch):
    c.execute("UPDATE blood_batches SET status='Discarded' WHERE id=%s", (batch['id'],))
    c.execute("UPDATE blood_stock SET units_available=GREATEST(0,units_available-%s) WHERE blood_group=%s",
              (batch['units'], batch['blood_group']))

@app.route('/api/batches/<int:batch_id>/discard', methods=['POST'])
@login_required
def api_discard_batch(batch_id):
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM blood_batches WHERE id=%s AND status='Active'", (batch_id,))
    b = c.fetchone()
    if not b:
        conn.close()
        return jsonify({'success': False, 'message': 'Batch not found or already discarded.'}), 404
    _discard_batch(c, b)
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': f"Batch {b['batch_no']} discarded; {b['units']} unit(s) removed from stock."})

@app.route('/api/batches/discard-expired', methods=['POST'])
@login_required
def api_discard_expired():
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM blood_batches WHERE status='Active' AND expiry_date < %s", (datetime.date.today(),))
    rows = c.fetchall()
    for b in rows:
        _discard_batch(c, b)
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': f'{len(rows)} expired batch(es) discarded.'})

# ═══════════════════════════════════════════════════════════════════════════════
#  DONATION CAMPS
# ═══════════════════════════════════════════════════════════════════════════════

def can_manage_camps():
    return session.get('role') in ('admin', 'doctor')

@app.route('/camps')
@login_required
def camps_page():
    conn = db()
    c = conn.cursor()
    c.execute("""SELECT k.*, (SELECT COUNT(*) FROM camp_registrations r WHERE r.camp_id=k.id) AS registered
                 FROM blood_camps k ORDER BY (k.status='Upcoming') DESC, k.camp_date""")
    camps = c.fetchall()
    c.execute("SELECT id, name, blood_group FROM donors WHERE available=1 ORDER BY name")
    donors_list = c.fetchall()
    conn.close()
    return render_template('camps.html', camps=camps, donors=donors_list,
                           can_manage=can_manage_camps(), today=datetime.date.today().isoformat())

@app.route('/api/camps', methods=['POST'])
@login_required
def api_add_camp():
    if not can_manage_camps():
        return jsonify({'success': False, 'message': 'Only admin or doctor can create camps.'}), 403
    data = request.get_json()
    if not data.get('title') or not data.get('camp_date') or not data.get('venue'):
        return jsonify({'success': False, 'message': 'Title, date and venue are required.'}), 400
    if _to_date(data['camp_date']) < datetime.date.today():
        return jsonify({'success': False, 'message': 'Camp date cannot be in the past.'}), 400
    conn = db()
    c = conn.cursor()
    c.execute("""INSERT INTO blood_camps (title,camp_date,venue,organizer,contact,target_units)
                 VALUES (%s,%s,%s,%s,%s,%s)""",
              (data['title'], data['camp_date'], data['venue'], data.get('organizer', ''),
               data.get('contact', ''), int(data.get('target_units') or 0)))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Camp created!'})

@app.route('/api/camps/<int:camp_id>/register', methods=['POST'])
@login_required
def api_camp_register(camp_id):
    data = request.get_json()
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM blood_camps WHERE id=%s", (camp_id,))
    camp = c.fetchone()
    c.execute("SELECT * FROM donors WHERE id=%s", (data.get('donor_id'),))
    donor = c.fetchone()
    if not camp or not donor:
        conn.close()
        return jsonify({'success': False, 'message': 'Camp or donor not found.'}), 404
    if camp['status'] != 'Upcoming':
        conn.close()
        return jsonify({'success': False, 'message': f"Camp is {camp['status'].lower()}; registration closed."}), 400
    c.execute("SELECT COUNT(*) AS cnt FROM camp_registrations WHERE camp_id=%s AND donor_id=%s", (camp_id, donor['id']))
    if c.fetchone()['cnt']:
        conn.close()
        return jsonify({'success': False, 'message': f"{donor['name']} is already registered for this camp."}), 400
    elig = check_eligibility(donor, on_date=camp['camp_date'])
    if not elig['eligible']:
        conn.close()
        msg = f"{donor['name']} will not be eligible on the camp date: {elig['reason']}."
        if elig['next_eligible_date']:
            msg += f" Eligible from {elig['next_eligible_date']}."
        return jsonify({'success': False, 'message': msg}), 400
    c.execute("INSERT INTO camp_registrations (camp_id,donor_id,donor_name,blood_group) VALUES (%s,%s,%s,%s)",
              (camp_id, donor['id'], donor['name'], donor['blood_group']))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': f"{donor['name']} registered for the camp!"})

@app.route('/api/camps/<int:camp_id>/registrations')
@login_required
def api_camp_registrations(camp_id):
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM camp_registrations WHERE camp_id=%s ORDER BY id", (camp_id,))
    rows = c.fetchall()
    conn.close()
    return json.dumps(rows, default=serialize), 200, {'Content-Type': 'application/json'}

@app.route('/api/camps/<int:camp_id>/complete', methods=['POST'])
@login_required
def api_camp_complete(camp_id):
    if not can_manage_camps():
        return jsonify({'success': False, 'message': 'Only admin or doctor can complete camps.'}), 403
    data = request.get_json()
    attended = [int(x) for x in data.get('attended', [])]
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM blood_camps WHERE id=%s", (camp_id,))
    camp = c.fetchone()
    if not camp or camp['status'] != 'Upcoming':
        conn.close()
        return jsonify({'success': False, 'message': 'Camp not found or already closed.'}), 400
    c.execute("SELECT * FROM camp_registrations WHERE camp_id=%s", (camp_id,))
    count = 0
    for reg in c.fetchall():
        if reg['id'] in attended:
            record_donation(c, reg['donor_id'], reg['donor_name'], reg['blood_group'], 1,
                            camp['camp_date'], f"Camp: {camp['title']}", source='Camp')
            count += 1
    c.execute("UPDATE blood_camps SET status='Completed', units_collected=%s WHERE id=%s", (count, camp_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': f'Camp completed! {count} unit(s) added to stock.'})

@app.route('/api/camps/<int:camp_id>/cancel', methods=['PUT'])
@login_required
def api_camp_cancel(camp_id):
    if not can_manage_camps():
        return jsonify({'success': False, 'message': 'Access denied!'}), 403
    conn = db()
    c = conn.cursor()
    c.execute("UPDATE blood_camps SET status='Cancelled' WHERE id=%s AND status='Upcoming'", (camp_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Camp cancelled.'})

@app.route('/api/camps/<int:camp_id>', methods=['DELETE'])
@login_required
def api_camp_delete(camp_id):
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Only admin can delete camps.'}), 403
    conn = db()
    c = conn.cursor()
    c.execute("DELETE FROM camp_registrations WHERE camp_id=%s", (camp_id,))
    c.execute("DELETE FROM blood_camps WHERE id=%s", (camp_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Camp deleted.'})

# ═══════════════════════════════════════════════════════════════════════════════
#  DONOR CERTIFICATE (PDF)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/donations/<int:don_id>/certificate')
@login_required
def donation_certificate(don_id):
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM donations WHERE id=%s", (don_id,))
    don = c.fetchone()
    total = None
    if don and don.get('donor_id'):
        c.execute("SELECT total_donations FROM donors WHERE id=%s", (don['donor_id'],))
        row = c.fetchone()
        total = row['total_donations'] if row else None
    conn.close()
    if not don:
        return 'Donation record not found.', 404
    pdf = build_certificate_pdf(don, total)
    return send_file(io.BytesIO(pdf), mimetype='application/pdf', as_attachment=True,
                     download_name=f"RaktaSetu_Certificate_{certificate_no(don_id)}.pdf")

# ═══════════════════════════════════════════════════════════════════════════════
#  BLOOD BANK LOCATOR + MAP
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/locator')
@login_required
def locator_page():
    return render_template('locator.html', can_manage=can_manage_camps(), google_enabled=bool(GOOGLE_MAPS_API_KEY))

def _bank_json(row, lat=None, lng=None):
    d = {'id': row['id'], 'name': row['name'], 'city': row['city'], 'address': row['address'],
         'phone': row['phone'], 'latitude': float(row['latitude']), 'longitude': float(row['longitude']),
         'source': row['source']}
    if lat is not None and lng is not None:
        d['distance_km'] = round(haversine_km(lat, lng, row['latitude'], row['longitude']), 1)
    return d

def _parse_bank(data):
    name = (data.get('name') or '').strip()
    if not name:
        return None, 'Blood bank name is required.'
    try:
        lat, lng = float(data.get('latitude')), float(data.get('longitude'))
    except (TypeError, ValueError):
        return None, 'Valid latitude and longitude are required (click on the map).'
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None, 'Latitude/longitude out of range.'
    return (name, (data.get('city') or '').strip(), (data.get('address') or '').strip(),
            (data.get('phone') or '').strip(), lat, lng), None

@app.route('/api/google-nearby')
@login_required
def api_google_nearby():
    """Nearby blood banks from Google Places (optional - needs GOOGLE_MAPS_API_KEY env var)."""
    if not GOOGLE_MAPS_API_KEY:
        return jsonify({'success': False, 'message': 'Google Maps API key is not configured.'}), 503
    lat = request.args.get('lat', type=float)
    lng = request.args.get('lng', type=float)
    if lat is None or lng is None:
        return jsonify({'success': False, 'message': 'lat and lng are required.'}), 400
    body = json.dumps({
        'textQuery': 'blood bank',
        'maxResultCount': 10,
        'locationBias': {'circle': {'center': {'latitude': lat, 'longitude': lng}, 'radius': 15000.0}}
    }).encode()
    req = urllib.request.Request(
        'https://places.googleapis.com/v1/places:searchText', data=body, method='POST',
        headers={'Content-Type': 'application/json', 'X-Goog-Api-Key': GOOGLE_MAPS_API_KEY,
                 'X-Goog-FieldMask': 'places.displayName,places.formattedAddress,places.location,places.nationalPhoneNumber'})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return jsonify({'success': False, 'message': f'Google API error ({e.code}). Check key / billing / Places API (New) enabled.'}), 502
    except Exception:
        return jsonify({'success': False, 'message': 'Could not reach Google. Check internet connection.'}), 502
    out = []
    for pl in data.get('places', []):
        loc = pl.get('location') or {}
        if 'latitude' not in loc:
            continue
        out.append({'name': (pl.get('displayName') or {}).get('text', 'Blood bank'),
                    'address': pl.get('formattedAddress', ''), 'phone': pl.get('nationalPhoneNumber', ''),
                    'latitude': loc['latitude'], 'longitude': loc['longitude'],
                    'distance_km': round(haversine_km(lat, lng, loc['latitude'], loc['longitude']), 1)})
    out.sort(key=lambda b: b['distance_km'])
    return jsonify({'success': True, 'places': out})

@app.route('/api/blood-banks', methods=['GET'])
@login_required
def api_blood_banks():
    """All banks; if ?lat=&lng= is given they are sorted nearest-first with distance_km."""
    lat = request.args.get('lat', type=float)
    lng = request.args.get('lng', type=float)
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM blood_banks ORDER BY city, name")
    rows = c.fetchall()
    conn.close()
    banks = [_bank_json(r, lat, lng) for r in rows]
    if lat is not None and lng is not None:
        banks.sort(key=lambda b: b['distance_km'])
    return jsonify(banks)

@app.route('/api/blood-banks', methods=['POST'])
@login_required
def api_add_blood_bank():
    if not can_manage_camps():
        return jsonify({'success': False, 'message': 'Only admin or doctor can add blood banks.'}), 403
    vals, err = _parse_bank(request.get_json() or {})
    if err:
        return jsonify({'success': False, 'message': err}), 400
    conn = db()
    c = conn.cursor()
    c.execute("""INSERT INTO blood_banks (name,city,address,phone,latitude,longitude,source)
                 VALUES (%s,%s,%s,%s,%s,%s,'manual')""", vals)
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Blood bank added!'})

@app.route('/api/blood-banks/<int:bank_id>', methods=['PUT'])
@login_required
def api_update_blood_bank(bank_id):
    if not can_manage_camps():
        return jsonify({'success': False, 'message': 'Only admin or doctor can edit blood banks.'}), 403
    vals, err = _parse_bank(request.get_json() or {})
    if err:
        return jsonify({'success': False, 'message': err}), 400
    conn = db()
    c = conn.cursor()
    # editing a sample row marks it as manually verified
    c.execute("""UPDATE blood_banks SET name=%s,city=%s,address=%s,phone=%s,latitude=%s,longitude=%s,
                 source='manual' WHERE id=%s""", vals + (bank_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Blood bank updated!'})

@app.route('/api/blood-banks/<int:bank_id>', methods=['DELETE'])
@login_required
def api_delete_blood_bank(bank_id):
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Only admin can delete blood banks.'}), 403
    conn = db()
    c = conn.cursor()
    c.execute("DELETE FROM blood_banks WHERE id=%s", (bank_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Blood bank deleted.'})

if __name__ == '__main__':
    app.run(debug=True, port=5000)
