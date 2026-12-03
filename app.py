"""
Dynamic QR code generator, built for Vercel (free Hobby plan) + Neon Postgres.

How it works:
  * Each code gets a short ID (e.g. "k3x9ab"). The QR image encodes
    BASE_URL/r/<id>, which never changes.
  * When someone scans it, /r/<id> logs the scan and redirects to the
    destination you've currently set. Change it any time; printed codes keep working.

Environment variables (set in Vercel → Project → Settings → Environment Variables):
  DATABASE_URL    Postgres connection string (added automatically by the Neon integration)
  ADMIN_PASSWORD  password for the admin page
  BASE_URL        your permanent public address, e.g. https://myqr.vercel.app
"""

import io
import os
import secrets
import string
from collections import Counter
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import urlparse

import psycopg
import qrcode
from flask import (Flask, Response, abort, g, redirect, render_template_string,
                   request, send_file, url_for)
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

app = Flask(__name__)


def base_url():
    # Prefer the fixed BASE_URL so QR images never change; fall back to the current host.
    return (os.environ.get("BASE_URL") or request.host_url).rstrip("/")


# ---------- database ----------

SCHEMA = """
CREATE TABLE IF NOT EXISTS codes (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    destination TEXT NOT NULL,
    active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS scans (
    id         BIGSERIAL PRIMARY KEY,
    code_id    TEXT NOT NULL REFERENCES codes(id) ON DELETE CASCADE,
    scanned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    device     TEXT,
    browser    TEXT,
    country    TEXT,
    city       TEXT
);
CREATE INDEX IF NOT EXISTS idx_scans_code ON scans(code_id, scanned_at);
"""

_schema_ready = False


def db():
    global _schema_ready
    if "db" not in g:
        if not DATABASE_URL:
            abort(Response("DATABASE_URL is not set. Connect a Neon database in Vercel "
                           "(see README).", 500))
        g.db = psycopg.connect(DATABASE_URL, row_factory=dict_row, autocommit=True)
        if not _schema_ready:
            g.db.execute(SCHEMA)
            _schema_ready = True
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def new_id(length=6):
    alphabet = string.ascii_lowercase + string.digits
    while True:
        cid = "".join(secrets.choice(alphabet) for _ in range(length))
        if not db().execute("SELECT 1 FROM codes WHERE id=%s", (cid,)).fetchone():
            return cid


def valid_url(url):
    p = urlparse(url)
    return p.scheme in ("http", "https") and bool(p.netloc)


# ---------- scan details (no IP addresses are stored) ----------

def parse_device(ua):
    ua = ua.lower()
    if "ipad" in ua:
        return "iPad"
    if "iphone" in ua:
        return "iPhone"
    if "android" in ua:
        return "Android"
    if "windows" in ua:
        return "Windows"
    if "mac os" in ua or "macintosh" in ua:
        return "Mac"
    if "linux" in ua:
        return "Linux"
    return "Other"


def parse_browser(ua):
    ua = ua.lower()
    for key, name in (("instagram", "Instagram app"), ("fban", "Facebook app"),
                      ("fbav", "Facebook app"), ("whatsapp", "WhatsApp"),
                      ("edg/", "Edge"), ("samsungbrowser", "Samsung Internet"),
                      ("crios", "Chrome"), ("chrome", "Chrome"),
                      ("fxios", "Firefox"), ("firefox", "Firefox"),
                      ("safari", "Safari")):
        if key in ua:
            return name
    return "Other"


def city_name(raw):
    # Vercel URL-encodes the city header.
    from urllib.parse import unquote
    return unquote(raw) if raw else None


# ---------- auth ----------

def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not ADMIN_PASSWORD:
            return Response("ADMIN_PASSWORD is not set (see README).", 500)
        auth = request.authorization
        if not auth or not secrets.compare_digest(auth.password or "", ADMIN_PASSWORD):
            return Response("Login required", 401,
                            {"WWW-Authenticate": 'Basic realm="QR admin"'})
        return f(*args, **kwargs)
    return wrapper


# ---------- public redirect (what the QR code points to) ----------

@app.route("/r/<code_id>")
def follow(code_id):
    row = db().execute("SELECT destination, active FROM codes WHERE id=%s",
                       (code_id,)).fetchone()
    if not row or not row["active"]:
        abort(404)
    ua = request.headers.get("User-Agent", "")
    db().execute(
        "INSERT INTO scans (code_id, device, browser, country, city) VALUES (%s,%s,%s,%s,%s)",
        (code_id, parse_device(ua), parse_browser(ua),
         request.headers.get("X-Vercel-IP-Country"),
         city_name(request.headers.get("X-Vercel-IP-City"))))
    resp = redirect(row["destination"], code=302)
    resp.headers["Cache-Control"] = "no-store"  # never cache, so the code stays dynamic
    return resp


@app.route("/")
def home():
    return redirect(url_for("admin"))


# ---------- QR image ----------

@app.route("/qr/<code_id>.png")
@admin_required
def qr_png(code_id):
    if not db().execute("SELECT 1 FROM codes WHERE id=%s", (code_id,)).fetchone():
        abort(404)
    img = qrcode.make(f"{base_url()}/r/{code_id}", box_size=12, border=4,
                      error_correction=qrcode.constants.ERROR_CORRECT_M)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png",
                     as_attachment=request.args.get("download") == "1",
                     download_name=f"qr-{code_id}.png")


# ---------- admin pages ----------

STYLE = """
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
 body{font-family:system-ui,sans-serif;max-width:920px;margin:2rem auto;padding:0 1rem;color:#222}
 h1{font-size:1.5rem} h2{font-size:1.1rem;margin-top:2rem}
 table{width:100%;border-collapse:collapse;margin-top:1rem}
 td,th{padding:.6rem;border-bottom:1px solid #ddd;text-align:left;vertical-align:middle}
 input[type=text],input[type=url]{padding:.5rem;width:100%;box-sizing:border-box}
 button{padding:.5rem .9rem;cursor:pointer} .muted{color:#777;font-size:.85rem}
 form.inline{display:flex;gap:.4rem} .err{color:#b00}
 .card{background:#f6f6f6;padding:1rem;border-radius:8px}
 img.qr{width:90px;height:90px} a{color:#0b57d0}
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:1rem}
 .bar{background:#0b57d0;height:10px;border-radius:3px}
 .row{display:flex;justify-content:space-between;font-size:.9rem;margin-top:.5rem}
</style>
"""

ADMIN_PAGE = """<!doctype html><html><head><title>Dynamic QR</title>""" + STYLE + """</head><body>
<h1>Dynamic QR codes</h1>
{% if error %}<p class="err">{{ error }}</p>{% endif %}
<div class="card">
 <form method="post" action="{{ url_for('create') }}">
  <p><input type="text" name="name" placeholder="Name (e.g. Shop menu)" required></p>
  <p><input type="url" name="destination" placeholder="https://where-it-should-go.com" required></p>
  <button>Create QR code</button>
 </form>
</div>
<table>
 <tr><th>QR</th><th>Name / destination</th><th>Scans</th><th></th></tr>
 {% for c in codes %}
 <tr>
  <td><a href="{{ url_for('qr_png', code_id=c.id, download=1) }}" title="Download PNG">
      <img class="qr" src="{{ url_for('qr_png', code_id=c.id) }}" alt="QR"></a></td>
  <td><strong>{{ c.name }}</strong> {% if not c.active %}<span class="err">(paused)</span>{% endif %}<br>
      <form class="inline" method="post" action="{{ url_for('update', code_id=c.id) }}">
        <input type="url" name="destination" value="{{ c.destination }}" required>
        <button>Save</button>
      </form>
      <span class="muted">Encodes {{ base }}/r/{{ c.id }}</span></td>
  <td><a href="{{ url_for('stats', code_id=c.id) }}">{{ c.scans }} · stats</a></td>
  <td><form method="post" action="{{ url_for('toggle', code_id=c.id) }}">
      <button>{{ 'Pause' if c.active else 'Resume' }}</button></form></td>
 </tr>
 {% else %}
 <tr><td colspan="4" class="muted">No codes yet. Create your first one above.</td></tr>
 {% endfor %}
</table>
</body></html>"""

STATS_PAGE = """<!doctype html><html><head><title>Stats · {{ code.name }}</title>""" + STYLE + """</head><body>
<p><a href="{{ url_for('admin') }}">← All codes</a></p>
<h1>{{ code.name }}</h1>
<p class="muted">Goes to {{ code.destination }}</p>
<p><strong>{{ total }}</strong> total scans · last 30 days: <strong>{{ last30 }}</strong></p>

<h2>Scans per day (last 30 days)</h2>
{% if daily %}
 {% for day, n in daily %}
  <div class="row"><span>{{ day }}</span><span>{{ n }}</span></div>
  <div class="bar" style="width:{{ (n / daily_max * 100)|round }}%"></div>
 {% endfor %}
{% else %}<p class="muted">No scans yet.</p>{% endif %}

<div class="grid">
{% for title, items in breakdowns %}
 <div><h2>{{ title }}</h2>
 {% for label, n in items %}
  <div class="row"><span>{{ label }}</span><span>{{ n }} ({{ (n / div * 100)|round|int }}%)</span></div>
  <div class="bar" style="width:{{ (n / div * 100)|round }}%"></div>
 {% else %}<p class="muted">No data yet.</p>{% endfor %}
 </div>
{% endfor %}
</div>

<h2>Recent scans</h2>
<table><tr><th>Time (UTC)</th><th>Device</th><th>Browser</th><th>Location</th></tr>
{% for s in recent %}
 <tr><td>{{ s.scanned_at.strftime('%Y-%m-%d %H:%M') }}</td><td>{{ s.device }}</td>
     <td>{{ s.browser }}</td><td>{{ s.city or '' }}{% if s.city and s.country %}, {% endif %}{{ s.country or '' }}</td></tr>
{% else %}<tr><td colspan="4" class="muted">No scans yet.</td></tr>{% endfor %}
</table>
</body></html>"""


def render_admin(error=None):
    codes = db().execute("""
        SELECT c.*, COUNT(s.id) AS scans
        FROM codes c LEFT JOIN scans s ON s.code_id = c.id
        GROUP BY c.id ORDER BY c.created_at DESC
    """).fetchall()
    return render_template_string(ADMIN_PAGE, codes=codes, base=base_url(), error=error)


@app.route("/admin")
@admin_required
def admin():
    return render_admin()


@app.route("/stats/<code_id>")
@admin_required
def stats(code_id):
    code = db().execute("SELECT * FROM codes WHERE id=%s", (code_id,)).fetchone()
    if not code:
        abort(404)
    scans = db().execute(
        "SELECT * FROM scans WHERE code_id=%s ORDER BY scanned_at DESC", (code_id,)).fetchall()
    total = len(scans)
    now = datetime.now(timezone.utc)
    recent30 = [s for s in scans if (now - s["scanned_at"]).days < 30]
    daily = sorted(Counter(s["scanned_at"].strftime("%Y-%m-%d") for s in recent30).items())

    def top(field, n=8):
        return Counter(s[field] or "Unknown" for s in scans).most_common(n)

    return render_template_string(
        STATS_PAGE, code=code, total=total, div=total or 1,
        last30=len(recent30), daily=daily,
        daily_max=max((n for _, n in daily), default=1),
        breakdowns=[("Devices", top("device")), ("Browsers", top("browser")),
                    ("Countries", top("country")), ("Cities", top("city"))],
        recent=scans[:25])


@app.route("/create", methods=["POST"])
@admin_required
def create():
    name = request.form.get("name", "").strip()
    dest = request.form.get("destination", "").strip()
    if not name or not valid_url(dest):
        return render_admin("Enter a name and a full URL starting with http:// or https://"), 400
    db().execute("INSERT INTO codes (id, name, destination) VALUES (%s,%s,%s)",
                 (new_id(), name, dest))
    return redirect(url_for("admin"))


@app.route("/update/<code_id>", methods=["POST"])
@admin_required
def update(code_id):
    dest = request.form.get("destination", "").strip()
    if not valid_url(dest):
        return render_admin("Destination must be a full http(s) URL"), 400
    db().execute("UPDATE codes SET destination=%s WHERE id=%s", (dest, code_id))
    return redirect(url_for("admin"))


@app.route("/toggle/<code_id>", methods=["POST"])
@admin_required
def toggle(code_id):
    db().execute("UPDATE codes SET active = NOT active WHERE id=%s", (code_id,))
    return redirect(url_for("admin"))


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)), debug=True)
