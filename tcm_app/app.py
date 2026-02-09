
import os, sqlite3
from datetime import datetime, timedelta
from flask import Flask, g, render_template, request, redirect, url_for, session, abort

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
# Default database filename; can be overridden by setting the TCM_DB_FILE env var
DB_FILENAME = os.environ.get('TCM_DB_FILE', 'tcm_v5.db')
DB_PATH = os.path.join(BASE_DIR, '..', 'data', DB_FILENAME)

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('FLASK_SECRET_KEY', 'dev-secret-change-me')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'admin')
DEFAULT_TOKEN_DAYS = int(os.environ.get('TOKEN_TTL_DAYS', '7'))

# ---------------- DB helpers ----------------

def get_db():
    db = getattr(g, '_db', None)
    if db is None:
        db = g._db = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON;')
        try: db.execute('PRAGMA case_sensitive_like=OFF;')
        except Exception: pass
    return db

@app.teardown_appcontext
def close_db(exception):
    db = getattr(g, '_db', None)
    if db is not None:
        db.close()

# -------------- Access control --------------

def require_token(view):
    def wrapped(*args, **kwargs):
        if session.get('admin_ok'):
            return view(*args, **kwargs)
        token = session.get('token')
        exp = session.get('token_exp')
        if token and exp:
            try:
                if datetime.fromisoformat(exp) > datetime.utcnow():
                    return view(*args, **kwargs)
            except Exception:
                pass
        tok = request.args.get('token')
        if tok:
            db = get_db()
            row = db.execute('SELECT token, expires_at FROM access_tokens WHERE token = ?', (tok,)).fetchone()
            if row and datetime.fromisoformat(row['expires_at']) > datetime.utcnow():
                session['token'] = tok
                session['token_exp'] = row['expires_at']
                return redirect(request.path)
        return redirect(url_for('access'))
    wrapped.__name__ = view.__name__
    return wrapped

# ---------------- FTS5 (prefix search) ----------------

def _ensure_fts():
    db = get_db()
    have = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='fts_symptome'").fetchone()
    if have:
        return
    db.executescript('''
    CREATE VIRTUAL TABLE IF NOT EXISTS fts_symptome USING fts5(SymptomID UNINDEXED, Name, Einordnung, tokenize = "unicode61 remove_diacritics 2");
    CREATE VIRTUAL TABLE IF NOT EXISTS fts_vitalpilze USING fts5(VitalpilzeID UNINDEXED, Name, DtBezeichnung, tokenize = "unicode61 remove_diacritics 2");
    CREATE VIRTUAL TABLE IF NOT EXISTS fts_meridianpunkte USING fts5(MeridianPunktID UNINDEXED, Code, NameDeutsch, tokenize = "unicode61 remove_diacritics 2");
    CREATE VIRTUAL TABLE IF NOT EXISTS fts_qigong USING fts5(QigongID UNINDEXED, Name, tokenize = "unicode61 remove_diacritics 2");
    INSERT INTO fts_symptome (SymptomID, Name, Einordnung)
      SELECT SymptomID, ifnull(Name,''), ifnull(Einordnung,'') FROM Symptome;
    INSERT INTO fts_vitalpilze (VitalpilzeID, Name, DtBezeichnung)
      SELECT VitalpilzeID, ifnull(Name,''), ifnull(DtBezeichnung,'') FROM Vitalpilze;
    INSERT INTO fts_meridianpunkte (MeridianPunktID, Code, NameDeutsch)
      SELECT MeridianPunktID, ifnull(Code,''), ifnull(NameDeutsch,'') FROM Meridianpunkte;
    INSERT INTO fts_qigong (QigongID, Name)
      SELECT QigongID, ifnull(Name,'') FROM Qigong;
    ''')
    db.commit()

# Prefix MATCH query helper

def _fts_query_string(q: str) -> str:
    terms = [t for t in q.strip().split() if t]
    if not terms:
        return ''
    esc = [t.replace('"','').replace("'",'') for t in terms]
    return ' '.join([f'"{t}"*' for t in esc])

# ---------------- Levenshtein (pure Python) ----------------

def _levenshtein(a: str, b: str) -> int:
    a = (a or '').lower().strip(); b = (b or '').lower().strip()
    if a == b: return 0
    la, lb = len(a), len(b)
    if la == 0: return lb
    if lb == 0: return la
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        ca = a[i-1]
        cur = [i]
        for j in range(1, lb + 1):
            cb = b[j-1]
            ins = prev[j] + 1
            dele = cur[j-1] + 1
            sub = prev[j-1] + (0 if ca == cb else 1)
            cur.append(min(ins, dele, sub))
        prev = cur
    return prev[-1]

def _sim_ratio(a: str, b: str) -> float:
    a = (a or '').strip().lower(); b = (b or '').strip().lower()
    if not a and not b: return 1.0
    m = max(len(a), len(b)) or 1
    return 1.0 - (_levenshtein(a,b) / m)

# ---------------- Routes ----------------

@app.route('/access', methods=['GET','POST'])
def access():
    if request.method == 'POST':
        token = request.form.get('token')
        password = request.form.get('password')
        if password and password == ADMIN_PASSWORD:
            session['admin_ok'] = True
            return redirect(url_for('home'))
        if token:
            db = get_db()
            row = db.execute('SELECT token, expires_at FROM access_tokens WHERE token = ?', (token,)).fetchone()
            if row and datetime.fromisoformat(row['expires_at']) > datetime.utcnow():
                session['token'] = token
                session['token_exp'] = row['expires_at']
                return redirect(url_for('home'))
        return render_template('access.html', error='Ungültiges Token oder abgelaufen. Bitte erneut versuchen.')
    return render_template('access.html')

@app.route('/admin/create_token', methods=['GET','POST'])
@require_token
def admin_create_token():
    if not session.get('admin_ok'):
        return redirect(url_for('access'))
    link = None
    if request.method == 'POST':
        days = request.form.get('days', type=int) or DEFAULT_TOKEN_DAYS
        tok = os.urandom(16).hex()
        exp = datetime.utcnow() + timedelta(days=days)
        db = get_db()
        db.execute('INSERT OR REPLACE INTO access_tokens (token, expires_at) VALUES (?, ?)', (tok, exp.isoformat()))
        db.commit()
        link = url_for('home', token=tok, _external=False)
    return render_template('admin_create_token.html', link=link)

@app.route('/')
@require_token
def home():
    q = request.args.get('q','').strip()
    db = get_db(); _ensure_fts()
    symptoms = []
    if q:
        qstr = _fts_query_string(q)
        if qstr:
            try:
                raw = db.execute('SELECT s.SymptomID, s.Name, s.Einordnung, bm25(fts_symptome) as rank\n                                   FROM fts_symptome JOIN Symptome s USING(SymptomID)\n                                   WHERE fts_symptome MATCH ? ORDER BY rank LIMIT 100', (qstr,)).fetchall()
                buf = []
                for r in raw:
                    sim = max(_sim_ratio(q, r['Name'] or ''), _sim_ratio(q, r['Einordnung'] or ''))
                    buf.append({'SymptomID': r['SymptomID'], 'Name': r['Name'], 'lev': sim})
                symptoms = sorted(buf, key=lambda x: (-x['lev'], x['Name']))
            except Exception:
                like = f"%{q}%"
                symptoms = db.execute('SELECT SymptomID, Name FROM Symptome WHERE Name LIKE ? ORDER BY Name COLLATE NOCASE LIMIT 100', (like,)).fetchall()
    else:
        symptoms = db.execute('SELECT SymptomID, Name FROM Symptome ORDER BY Name COLLATE NOCASE LIMIT 100').fetchall()
    return render_template('home.html', symptoms=symptoms, q=q)

@app.route('/symptom/<int:sid>')
@require_token
def symptom_detail(sid):
    db = get_db()
    sym = db.execute('SELECT * FROM Symptome WHERE SymptomID = ?', (sid,)).fetchone()
    if not sym: abort(404)
    vps = db.execute('''SELECT v.VitalpilzeID, v.Name
                         FROM Vitalpilze v JOIN Symptom_VP sv ON sv.VitalpilzeID = v.VitalpilzeID
                        WHERE sv.SymptomID = ? ORDER BY v.Name''', (sid,)).fetchall()
    mps = db.execute('''SELECT mp.MeridianPunktID, mp.Code, mp.NameDeutsch
                          FROM Meridianpunkte mp JOIN Symptom_MeridPkt sm ON sm.MeridianPunktID = mp.MeridianPunktID
                         WHERE sm.SymptomID = ? ORDER BY mp.Code''', (sid,)).fetchall()
    qgs = db.execute('''SELECT q.QigongID, q.Name
                          FROM Qigong q JOIN Symptom_QG sq ON sq.QigongID = q.QigongID
                         WHERE sq.SymptomID = ? ORDER BY q.Name''', (sid,)).fetchall()
    teas = db.execute('''SELECT t.Name FROM TeaHerb t JOIN Symptom_TeaHerb st ON st.TeaHerbID = t.TeaHerbID
                         WHERE st.SymptomID = ? ORDER BY t.Name''', (sid,)).fetchall()
    foods = db.execute('''SELECT n.Name FROM Nahrung n JOIN Symptom_Nahrung sn ON sn.SymptomID = n.NahrungID
                          WHERE sn.SymptomID = ? ORDER BY n.Name''', (sid,)).fetchall()
    meas = db.execute('''SELECT m.Name FROM WeitereMassnahme m JOIN Symptom_WeitereMassnahme sm ON sm.MassnahmeID = m.MassnahmeID
                         WHERE sm.SymptomID = ? ORDER BY m.Name''', (sid,)).fetchall()
    return render_template('symptom.html', sym=sym, vps=vps, mps=mps, qgs=qgs, teas=teas, foods=foods, meas=meas)

@app.route('/vitalpilz/<int:vid>')
@require_token
def vitalpilz_detail(vid):
    db = get_db()
    vp = db.execute('SELECT * FROM Vitalpilze WHERE VitalpilzeID = ?', (vid,)).fetchone()
    if not vp: abort(404)
    symptoms = db.execute('''SELECT s.SymptomID, s.Name
                               FROM Symptome s JOIN Symptom_VP sv ON sv.SymptomID = s.SymptomID
                              WHERE sv.VitalpilzeID = ? ORDER BY s.Name''', (vid,)).fetchall()
    return render_template('vitalpilz.html', vp=vp, symptoms=symptoms)

@app.route('/meridianpunkt/<int:mpid>')
@require_token
def meridianpunkt_detail(mpid):
    db = get_db()
    mp = db.execute('SELECT * FROM Meridianpunkte WHERE MeridianPunktID = ?', (mpid,)).fetchone()
    if not mp: abort(404)
    mer = db.execute('SELECT MeridianID, Name FROM Meridiane WHERE MeridianID = ?', (mp['MeridianID'],)).fetchone()
    symptoms = db.execute('''SELECT s.SymptomID, s.Name
                               FROM Symptome s JOIN Symptom_MeridPkt sm ON sm.SymptomID = s.SymptomID
                              WHERE sm.MeridianPunktID = ? ORDER BY s.Name''', (mpid,)).fetchall()
    return render_template('meridianpunkt.html', mp=mp, mer=mer, symptoms=symptoms)

@app.route('/meridian/<int:mid>')
@require_token
def meridian_detail(mid):
    db = get_db()
    mer = db.execute('SELECT * FROM Meridiane WHERE MeridianID = ?', (mid,)).fetchone()
    if not mer: abort(404)
    punkte = db.execute('SELECT MeridianPunktID, Code, NameDeutsch FROM Meridianpunkte WHERE MeridianID = ? ORDER BY Code', (mid,)).fetchall()
    # Verknüpfte Symptome über alle Punkte dieses Meridians
    symptoms = db.execute('''
        SELECT DISTINCT s.SymptomID, s.Name
        FROM Symptome s
        JOIN Symptom_MeridPkt sm ON sm.SymptomID = s.SymptomID
        JOIN Meridianpunkte mp ON mp.MeridianPunktID = sm.MeridianPunktID
        WHERE mp.MeridianID = ?
        ORDER BY s.Name
    ''', (mid,)).fetchall()
    return render_template('meridian.html', mer=mer, punkte=punkte, symptoms=symptoms)

@app.route('/qigong/<int:qid>')
@require_token
def qigong_detail(qid):
    db = get_db()
    qg = db.execute('SELECT * FROM Qigong WHERE QigongID = ?', (qid,)).fetchone()
    if not qg: abort(404)
    symptoms = db.execute('''SELECT s.SymptomID, s.Name
                               FROM Symptome s JOIN Symptom_QG sq ON sq.SymptomID = s.SymptomID
                              WHERE sq.QigongID = ? ORDER BY s.Name''', (qid,)).fetchall()
    return render_template('qigong_detail.html', qg=qg, symptoms=symptoms)

@app.route('/symptome/by/meridianpunkt/<int:mpid>')
@require_token
def symptome_by_meridianpunkt(mpid):
    db = get_db()
    mp = db.execute('SELECT MeridianPunktID, MeridianID, Code, NameDeutsch FROM Meridianpunkte WHERE MeridianPunktID = ?', (mpid,)).fetchone()
    if not mp:
        abort(404)
    mer = db.execute('SELECT MeridianID, Name FROM Meridiane WHERE MeridianID = ?', (mp['MeridianID'],)).fetchone()
    rows = db.execute(
        'SELECT s.SymptomID as id, s.Name as name FROM Symptome s JOIN Symptom_MeridPkt sm ON sm.SymptomID = s.SymptomID WHERE sm.MeridianPunktID = ? ORDER BY s.Name COLLATE NOCASE',
        (mpid,)
    ).fetchall()
    title = 'Symptome zu Punkt ' + (mp['Code'] or '') + ((' - ' + (mp['NameDeutsch'] or '')) if mp['NameDeutsch'] else '')
    return render_template('browse.html', what=title, rows=rows, q='', mp=mp, mer=mer)

@app.route('/browse/<string:what>')
@require_token
def browse(what):
    db = get_db()
    q = request.args.get('q','').strip()
    like = f"%{q}%"
    if what == 'vitalpilze':
        rows = db.execute('SELECT VitalpilzeID as id, Name as name FROM Vitalpilze WHERE Name LIKE ? ORDER BY Name COLLATE NOCASE', (like,)).fetchall()
    elif what == 'meridianpunkte':
        rows = db.execute('SELECT MeridianPunktID as id, MeridianID as mid, Code as code, ifnull(NameDeutsch, "") as named FROM Meridianpunkte WHERE (Code LIKE ? OR ifnull(NameDeutsch,"") LIKE ?) ORDER BY Code', (like, like)).fetchall()
    elif what == 'qigong':
        rows = db.execute('SELECT QigongID as id, Name as name FROM Qigong WHERE Name LIKE ? ORDER BY Name COLLATE NOCASE', (like,)).fetchall()
    elif what == 'symptome':
        rows = db.execute('SELECT SymptomID as id, Name as name FROM Symptome WHERE Name LIKE ? ORDER BY Name COLLATE NOCASE', (like,)).fetchall()
    else:
        abort(404)
    return render_template('browse.html', what=what, rows=rows, q=q)

@app.route('/search')
@require_token
def search():
    db = get_db(); _ensure_fts()
    q = request.args.get('q','').strip()
    results = {'symptome':[], 'vitalpilze':[], 'meridianpunkte':[], 'qigong':[]}
    if not q:
        return render_template('search.html', q=q, results=results)
    qstr = _fts_query_string(q)
    if not qstr:
        return render_template('search.html', q=q, results=results)

    # Symptome
    try:
        raw = db.execute('SELECT s.SymptomID, s.Name, s.Einordnung, bm25(fts_symptome) as rank\n                          FROM fts_symptome JOIN Symptome s USING(SymptomID)\n                          WHERE fts_symptome MATCH ? ORDER BY rank LIMIT 100', (qstr,)).fetchall()
        buf = []
        for r in raw:
            sim = max(_sim_ratio(q, r['Name'] or ''), _sim_ratio(q, r['Einordnung'] or ''))
            buf.append({'SymptomID': r['SymptomID'], 'Name': r['Name'], 'Einordnung': r['Einordnung'], 'lev': sim})
        results['symptome'] = sorted(buf, key=lambda x: (-x['lev'], x['Name']))[:30]
    except Exception:
        like = f"%{q}%"; raw = db.execute('SELECT SymptomID, Name, Einordnung FROM Symptome WHERE Name LIKE ? OR ifnull(Einordnung,"") LIKE ? ORDER BY Name LIMIT 100', (like, like)).fetchall()
        buf = []
        for r in raw:
            sim = max(_sim_ratio(q, r['Name'] or ''), _sim_ratio(q, r['Einordnung'] or ''))
            buf.append({'SymptomID': r['SymptomID'], 'Name': r['Name'], 'Einordnung': r['Einordnung'], 'lev': sim})
        results['symptome'] = sorted(buf, key=lambda x: (-x['lev'], x['Name']))[:30]

    # Vitalpilze
    try:
        raw = db.execute('SELECT v.VitalpilzeID, v.Name, v.DtBezeichnung, bm25(fts_vitalpilze) as rank\n                          FROM fts_vitalpilze JOIN Vitalpilze v USING(VitalpilzeID)\n                          WHERE fts_vitalpilze MATCH ? ORDER BY rank LIMIT 100', (qstr,)).fetchall()
        buf = []
        for r in raw:
            sim = max(_sim_ratio(q, r['Name'] or ''), _sim_ratio(q, r['DtBezeichnung'] or ''))
            buf.append({'VitalpilzeID': r['VitalpilzeID'], 'Name': r['Name'], 'DtBezeichnung': r['DtBezeichnung'], 'lev': sim})
        results['vitalpilze'] = sorted(buf, key=lambda x: (-x['lev'], x['Name']))[:30]
    except Exception:
        like = f"%{q}%"; raw = db.execute('SELECT VitalpilzeID, Name, DtBezeichnung FROM Vitalpilze WHERE Name LIKE ? OR ifnull(DtBezeichnung,"") LIKE ? ORDER BY Name LIMIT 100', (like, like)).fetchall()
        buf = []
        for r in raw:
            sim = max(_sim_ratio(q, r['Name'] or ''), _sim_ratio(q, r['DtBezeichnung'] or ''))
            buf.append({'VitalpilzeID': r['VitalpilzeID'], 'Name': r['Name'], 'DtBezeichnung': r['DtBezeichnung'], 'lev': sim})
        results['vitalpilze'] = sorted(buf, key=lambda x: (-x['lev'], x['Name']))[:30]

    # Meridianpunkte
    try:
        raw = db.execute('SELECT mp.MeridianPunktID, mp.Code, mp.NameDeutsch, bm25(fts_meridianpunkte) as rank\n                          FROM fts_meridianpunkte JOIN Meridianpunkte mp USING(MeridianPunktID)\n                          WHERE fts_meridianpunkte MATCH ? ORDER BY rank LIMIT 100', (qstr,)).fetchall()
        buf = []
        for r in raw:
            code_norm = (r['Code'] or '').replace(' ','').lower()
            sim = max(_sim_ratio(q, r['Code'] or ''), _sim_ratio(q.replace(' ','').lower(), code_norm), _sim_ratio(q, r['NameDeutsch'] or ''))
            buf.append({'MeridianPunktID': r['MeridianPunktID'], 'Code': r['Code'], 'NameDeutsch': r['NameDeutsch'], 'lev': sim})
        results['meridianpunkte'] = sorted(buf, key=lambda x: (-x['lev'], x['Code'] or ''))[:30]
    except Exception:
        like = f"%{q}%"; raw = db.execute('SELECT MeridianPunktID, Code, NameDeutsch FROM Meridianpunkte WHERE Code LIKE ? OR ifnull(NameDeutsch,"") LIKE ? ORDER BY Code LIMIT 100', (like, like)).fetchall()
        buf = []
        for r in raw:
            code_norm = (r['Code'] or '').replace(' ','').lower()
            sim = max(_sim_ratio(q, r['Code'] or ''), _sim_ratio(q.replace(' ','').lower(), code_norm), _sim_ratio(q, r['NameDeutsch'] or ''))
            buf.append({'MeridianPunktID': r['MeridianPunktID'], 'Code': r['Code'], 'NameDeutsch': r['NameDeutsch'], 'lev': sim})
        results['meridianpunkte'] = sorted(buf, key=lambda x: (-x['lev'], x['Code'] or ''))[:30]

    # Qigong
    try:
        raw = db.execute('SELECT q.QigongID, q.Name, bm25(fts_qigong) as rank\n                          FROM fts_qigong JOIN Qigong q USING(QigongID)\n                          WHERE fts_qigong MATCH ? ORDER BY rank LIMIT 100', (qstr,)).fetchall()
        buf = []
        for r in raw:
            sim = _sim_ratio(q, r['Name'] or '')
            buf.append({'QigongID': r['QigongID'], 'Name': r['Name'], 'lev': sim})
        results['qigong'] = sorted(buf, key=lambda x: (-x['lev'], x['Name']))[:30]
    except Exception:
        like = f"%{q}%"; raw = db.execute('SELECT QigongID, Name FROM Qigong WHERE Name LIKE ? ORDER BY Name LIMIT 100', (like,)).fetchall()
        buf = []
        for r in raw:
            sim = _sim_ratio(q, r['Name'] or '')
            buf.append({'QigongID': r['QigongID'], 'Name': r['Name'], 'lev': sim})
        results['qigong'] = sorted(buf, key=lambda x: (-x['lev'], x['Name']))[:30]

    return render_template('search.html', q=q, results=results)

@app.route('/check')
@require_token
def check():
    db = get_db()
    counts = {}
    for table in ['Symptome','Vitalpilze','Meridiane','Meridianpunkte','Qigong']:
        c = db.execute(f'SELECT COUNT(1) as c FROM {table}').fetchone()['c']
        samples = db.execute(f'SELECT * FROM {table} LIMIT 5').fetchall()
        counts[table] = {'count': c, 'samples': samples}
    return render_template('check.html', counts=counts)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
