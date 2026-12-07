from pathlib import Path

p = Path("app.py")
s = p.read_text()

old = '@app.route("/feature/<feature>")'
if old not in s:
    raise SystemExit("Feature route not found.")
s = s.replace(old, '@app.route("/feature/<feature>", methods=["GET", "POST"])', 1)

marker = '    points = 0\n    csrf = ""'
logic = '''    if feature == "deposit" and request.method == "POST":
        sender_name = request.form.get("sender_name", "").strip()
        conn = None
        cur = None
        try:
            amount = Decimal(request.form.get("amount", "").strip())
            if not amount.is_finite() or amount < Decimal("1000"):
                raise ValueError()
            amount = amount.quantize(Decimal("0.01"))
            amount_kobo = int(amount * 100)

            if not sender_name or len(sender_name) > 150:
                raise ValueError()

            conn = get_db()
            cur = conn.cursor()
            cur.execute("""
                ALTER TABLE deposits
                ADD COLUMN IF NOT EXISTS sender_name VARCHAR(150)
            """)
            reference = "MANUAL-" + secrets.token_hex(6).upper()
            cur.execute("""
                INSERT INTO deposits
                    (user_id, amount_kobo, payment_reference, status, sender_name)
                VALUES (%s, %s, %s, 'pending', %s)
            """, (session["user_id"], amount_kobo, reference, sender_name))
            conn.commit()
            flash("Deposit request submitted. Admin will verify your transfer.")
        except (InvalidOperation, ValueError):
            flash("Enter a valid amount of at least ₦1,000 and your sender name.")
        except Exception:
            if conn:
                conn.rollback()
            flash("Could not submit deposit request. Please try again.")
        finally:
            if cur:
                cur.close()
            if conn:
                conn.close()

        return redirect(url_for("feature_page", feature="deposit"))

''' + marker

if marker not in s:
    raise SystemExit("Feature code marker not found.")
s = s.replace(marker, logic, 1)

old_query = '''    cur.execute("""
        SELECT d.id, u.username, d.amount_kobo,
               d.payment_reference, d.status, d.created_at
        FROM deposits d JOIN users u ON u.id=d.user_id
'''
new_query = '''    cur.execute("""
        ALTER TABLE deposits
        ADD COLUMN IF NOT EXISTS sender_name VARCHAR(150)
    """)
    cur.execute("""
        SELECT d.id, u.username, d.amount_kobo,
               d.payment_reference, d.sender_name, d.status, d.created_at
        FROM deposits d JOIN users u ON u.id=d.user_id
'''
if old_query not in s:
    raise SystemExit("Admin deposit query not found.")
s = s.replace(old_query, new_query, 1)
p.write_text(s)

p = Path("templates/feature.html")
t = p.read_text()
start = t.find('{% elif title == "Deposit" %}')
if start == -1:
    raise SystemExit("Deposit section not found. The payment details may not have been added.")
end = t.find('{% else %}', start)
if end == -1:
    raise SystemExit("Deposit section ending not found.")

html = '''{% elif title == "Deposit" %}
<div class="tap-sub">Transfer funds to the account below.</div>
<div style="margin:22px 0;padding:18px;background:#071629;border:1px solid #00bcd4;border-radius:16px;text-align:left">
<p style="color:#9dbbd0">BANK</p>
<h2 style="color:#00eaff">Flutterwave MFB</h2>
<p style="color:#9dbbd0">ACCOUNT NUMBER</p>
<h2 style="color:white">9606192934</h2>
<p style="color:#9dbbd0">ACCOUNT NAME</p>
<h3 style="color:#20e6a0">CELESTINA OPEYEMI</h3>
<p style="color:#ffcf70">Minimum deposit: ₦1,000</p>
</div>
{% with messages = get_flashed_messages() %}
{% for message in messages %}
<p style="color:#20e6a0">{{ message }}</p>
{% endfor %}
{% endwith %}
<form method="POST" action="{{ url_for('feature_page', feature='deposit') }}" style="text-align:left">
<label style="display:block;color:white;margin:12px 0 6px">Amount to deposit (₦)</label>
<input type="number" name="amount" min="1000" step="0.01" required placeholder="Enter amount" style="width:100%;padding:14px;border-radius:10px;background:#061326;color:white;border:1px solid #164d70">
<label style="display:block;color:white;margin:16px 0 6px">Sender's name</label>
<input type="text" name="sender_name" maxlength="150" required placeholder="Enter sender's name" style="width:100%;padding:14px;border-radius:10px;background:#061326;color:white;border:1px solid #164d70">
<button type="submit" style="width:100%;margin-top:18px;padding:15px;border:0;border-radius:12px;background:#087eaa;color:white;font-weight:bold">I HAVE MADE PAYMENT</button>
</form>
<p style="color:#ffcf70;font-size:12px;margin-top:14px">Your wallet is credited only after Admin verifies your transfer.</p>

'''
t = t[:start] + html + t[end:]
p.write_text(t)

p = Path("templates/admin_dashboard.html")
t = p.read_text()
t = t.replace(
    '<th>Reference</th><th>Status</th><th>Action</th>',
    '<th>Reference</th><th>Sender Name</th><th>Status</th><th>Action</th>',
    1
)
t = t.replace(
    '''            <td>{{ d[3] or '-' }}</td>
            <td>{{ d[4] }}</td>
            <td>
            {% if d[4]=='pending' %}''',
    '''            <td>{{ d[3] or '-' }}</td>
            <td>{{ d[4] or '-' }}</td>
            <td>{{ d[5] }}</td>
            <td>
            {% if d[5]=='pending' %}''',
    1
)
t = t.replace(
    '<tr><td colspan="6" class="empty">No deposit requests yet.</td></tr>',
    '<tr><td colspan="7" class="empty">No deposit requests yet.</td></tr>',
    1
)
p.write_text(t)

print("Deposit form and Admin sender-name display patched.")
