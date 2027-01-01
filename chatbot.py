"""Rakta Setu chatbot (Google Gemini). Sirf aggregate data bheja jata hai, donor ka naam/phone nahi."""
import os, json, datetime, urllib.request, urllib.error
from flask import Blueprint, request, jsonify, session

_env = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
if os.path.exists(_env):
    with open(_env, encoding='utf-8-sig') as fh:
        for line in fh:
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip())

# ── Website ki jaankari: naya feature add karo to yahan bhi likho ──
GUIDE = """
You are the help assistant of Rakta Setu, a blood bank management website.
Reply in the same language AND script as the user's latest message (English, Hindi, Punjabi,
or Roman-script Hinglish). Keep answers short and simple, plain text without markdown.

WEBSITE PAGES (left sidebar):
- Dashboard: counts, plus alerts for low stock (below 10 units), critical (below 5) and expired or expiring blood.
- Donors: add, edit, delete, search and filter donors; see eligibility; mark availability; eye icon shows phone.
- WhatsApp: green icon in a donor's Actions opens WhatsApp with a ready message; staff must press Send.
  Messages and reminders are NOT sent automatically yet.
- Donations: record a donation (updates stock). Certificate: click the certificate icon in that
  donation's Actions column and a PDF downloads.
- Donation Camps: create camps (admin/doctor), register eligible donors, complete or cancel.
- Requests: create blood requests with a tracking ID, find matching donors, mark as matched.
- Blood Stock: units per blood group, batches with expiry (35 days), discard expired.
- Blood Bank Locator: blood banks on a map.
- Users: admin only, add or remove staff accounts.

DONOR RULES: age 18-65, weight at least 45 kg, gap of 90 days (men) or 120 days (women).
A doctor or blood bank decides final medical fitness.

WHY DONATE: blood cannot be manufactured; it is needed for accidents, surgery, childbirth, cancer and
thalassaemia patients; it has a short shelf life so regular donors are needed. One donation can be
separated into components and may help more than one patient. Donors get a basic health screening.
Do not claim unproven health benefits.

RULES: For current numbers use only LIVE DATA below; if it is not there, say you do not know and name
the page to check. Stock is only for this blood bank, not other banks. Never invent features.
You cannot change data or send messages.
"""

def live_data(db, check_eligibility):
    conn = db()
    try:
        c = conn.cursor()
        c.execute("SELECT blood_group, units_available FROM blood_stock")
        stock = {r['blood_group']: r['units_available'] for r in c.fetchall()}
        c.execute("SELECT * FROM donors")
        total, ready = {}, {}
        for d in c.fetchall():
            g = d['blood_group']
            total[g] = total.get(g, 0) + 1
            if d.get('available', 1) and check_eligibility(d)['eligible']:
                ready[g] = ready.get(g, 0) + 1
        c.execute("SELECT title, camp_date, venue FROM blood_camps WHERE status='Upcoming' AND camp_date >= CURDATE() ORDER BY camp_date LIMIT 5")
        camps = c.fetchall()
        c.execute("SELECT name, city, address, phone FROM blood_banks LIMIT 30")
        banks = c.fetchall()
    finally:
        conn.close()
    return json.dumps({'today': datetime.date.today(), 'stock_units': stock, 'donors_registered': total,
                       'donors_eligible_and_available': ready, 'upcoming_camps': camps,
                       'blood_banks': banks}, default=str, ensure_ascii=False)

def make_chatbot(db, check_eligibility):
    bp = Blueprint('chatbot', __name__)

    @bp.route('/api/chat', methods=['POST'])
    def chat():
        def fail(msg):
            return jsonify({'reply': msg, 'ok': False})
        if 'user_id' not in session:
            return fail('Please log in again.'), 401
        key = os.environ.get('GEMINI_API_KEY', '').strip()
        if not key:
            return fail('Chatbot abhi set up nahi hai: .env file mein GEMINI_API_KEY daalein aur app restart karein.')
        turns = (request.get_json(silent=True) or {}).get('messages') or []
        contents = [{'role': 'model' if t.get('role') == 'bot' else 'user',
                     'parts': [{'text': str(t.get('text', ''))[:1000]}]} for t in turns[-9:]]
        if not contents:
            return fail('Sawaal likhiye.')
        try:
            body = {'system_instruction': {'parts': [{'text': GUIDE + '\nLIVE DATA: ' + live_data(db, check_eligibility)}]},
                    'contents': contents}
            model = os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')
            req = urllib.request.Request(
                f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                data=json.dumps(body).encode(), headers={'Content-Type': 'application/json', 'x-goog-api-key': key})
            with urllib.request.urlopen(req, timeout=40) as res:
                out = json.load(res)
            parts = out['candidates'][0]['content']['parts']
            reply = ''.join(p.get('text', '') for p in parts if not p.get('thought')).strip()
            return jsonify({'reply': reply, 'ok': True}) if reply else fail('Jawab nahi mila, dobara poochiye.')
        except urllib.error.HTTPError as e:
            print('Gemini error', e.code, e.read().decode(errors='replace'))
            return fail(f'AI service error {e.code}. Thodi der baad try karein; details app ki window mein hain.')
        except Exception as e:
            print('Chatbot error', repr(e))
            return fail('Chatbot se connect nahi ho paya. Internet check karke dobara try karein.')
    return bp
