from pathlib import Path

p = Path("app.py")
s = p.read_text()

start = s.find('    if feature == "deposit" and request.method == "POST":')
end = s.find('    points = 0\n    csrf = ""', start)

if start == -1 or end == -1:
    raise SystemExit("Could not locate deposit route. No changes made.")

logic = '''    if feature == "deposit":
        if request.method == "POST":
            step = request.form.get("step", "")

            if step == "amount":
                try:
                    amount = Decimal(request.form.get("amount", "").strip())
                    if not amount.is_finite() or amount < Decimal("1000"):
                        raise ValueError()
                    amount = amount.quantize(Decimal("0.01"))
                    session["deposit_amount_kobo"] = int(amount * 100)
                    return redirect(url_for("feature_page", feature="deposit"))
                except (InvalidOperation, ValueError):
                    flash("Minimum deposit is ₦1,000. Please enter a valid amount.")

            elif step == "payment":
                sender_name = request.form.get("sender_name", "").strip()
                amount_kobo = session.get("deposit_amount_kobo")

                if not amount_kobo or not sender_name or len(sender_name) > 150:
                    flash("Please enter your sender name and select a valid deposit amount.")
                else:
                    conn = None
                    cur = None
                    try:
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
                        """, (
                            session["user_id"], amount_kobo,
                            reference, sender_name
                        ))
                        conn.commit()
                        session.pop("deposit_amount_kobo", None)
                        flash("Deposit request submitted. Admin will verify your transfer.")
                        return redirect(url_for("feature_page", feature="deposit"))
                    except Exception:
                        if conn:
                            conn.rollback()
                        flash("Could not submit your deposit request. Please try again.")
                    finally:
                        if cur:
                            cur.close()
                        if conn:
                            conn.close()

        if not session.get("deposit_amount_kobo"):
            session.pop("deposit_amount_kobo", None)

'''

s = s[:start] + logic + s[end:]
p.write_text(s)

p = Path("templates/feature.html")
t = p.read_text()

start = t.find('{% elif title == "Deposit" %}')
end = t.find('{% else %}', start)

if start == -1 or end == -1:
    raise SystemExit("Could not locate Deposit template section. No changes made.")

html = '''{% elif title == "Deposit" %}
{% with messages = get_flashed_messages() %}
{% for message in messages %}
<p style="color:#ffcf70;font-size:14px">{{ message }}</p>
{% endfor %}
{% endwith %}

{% if session.get('deposit_amount_kobo') %}
<div style="margin:20px 0;padding:22px 16px;background:linear-gradient(145deg,#123e60,#071629);border:1px solid #00d9ff;border-radius:20px;text-align:center;box-shadow:0 8px 25px #0006">
    <div style="font-size:12px;letter-spacing:2px;color:#8ecde5">YOUR DEPOSIT AMOUNT</div>
    <div style="font-size:32px;font-weight:900;color:#20e6a0;margin:8px 0">
        ₦{{ '{:,.2f}'.format(session.get('deposit_amount_kobo',0)/100) }}
    </div>
    <div style="height:1px;background:#ffffff22;margin:18px 0"></div>
    <div style="color:#9dbbd0;font-size:12px;letter-spacing:2px">BANK NAME</div>
    <h2 style="color:#00eaff;margin:7px 0 18px">Flutterwave MFB</h2>
    <div style="color:#9dbbd0;font-size:12px;letter-spacing:2px">ACCOUNT NUMBER</div>
    <div id="depositAccount" style="font-size:29px;font-weight:900;letter-spacing:2px;color:white;margin:10px 0">9606192934</div>
    <button type="button" id="copyAccount" style="width:100%;padding:15px;border:0;border-radius:12px;background:linear-gradient(90deg,#00c6e8,#087eaa);color:white;font-size:15px;font-weight:900;cursor:pointer">
        📋 COPY ACCOUNT NUMBER
    </button>
    <div id="copyMessage" style="color:#20e6a0;font-size:13px;margin-top:9px" aria-live="polite"></div>
    <div style="color:#9dbbd0;font-size:12px;letter-spacing:2px;margin-top:20px">ACCOUNT NAME</div>
    <h3 style="color:#20e6a0;margin:7px 0">CELESTINA OPEYEMI</h3>
</div>

<p style="color:#ffcf70;font-size:13px">
    Transfer exactly the amount shown above. After transferring, enter the name on the sending account below.
</p>

<form method="POST" action="{{ url_for('feature_page', feature='deposit') }}" style="text-align:left">
    <input type="hidden" name="step" value="payment">
    <label style="display:block;color:white;margin:16px 0 6px">Sender's name</label>
    <input type="text" name="sender_name" maxlength="150" required placeholder="Name on sending account" style="width:100%;padding:14px;border-radius:10px;background:#061326;color:white;border:1px solid #164d70;font-size:16px">
    <button type="submit" style="width:100%;margin-top:18px;padding:15px;border:0;border-radius:12px;background:#087eaa;color:white;font-weight:bold;font-size:16px">
        I HAVE MADE PAYMENT
    </button>
</form>

<form method="GET" action="{{ url_for('feature_page', feature='deposit') }}">
    <button type="submit" style="width:100%;margin-top:10px;padding:12px;border:1px solid #164d70;border-radius:10px;background:transparent;color:#9dbbd0">
        CHANGE AMOUNT
    </button>
</form>

<script>
document.getElementById("copyAccount").addEventListener("click", async function () {
    const number = document.getElementById("depositAccount").textContent.trim();
    const message = document.getElementById("copyMessage");
    try {
        await navigator.clipboard.writeText(number);
        message.textContent = "✓ Account number copied!";
    } catch (e) {
        const field = document.createElement("textarea");
        field.value = number;
        document.body.appendChild(field);
        field.select();
        const copied = document.execCommand("copy");
        field.remove();
        message.textContent = copied ? "✓ Account number copied!" : "Please copy the number manually.";
    }
});
</script>

{% else %}
<div class="tap-sub">Enter the amount you want to deposit.</div>
<div style="margin:22px 0;padding:20px;background:#102c4b;border:1px solid #164d70;border-radius:18px">
    <div style="color:#9dbbd0;font-size:13px">MINIMUM DEPOSIT</div>
    <div style="font-size:30px;font-weight:900;color:#20e6a0">₦1,000</div>
</div>
<form method="POST" action="{{ url_for('feature_page', feature='deposit') }}" style="text-align:left">
    <input type="hidden" name="step" value="amount">
    <label style="display:block;color:white;margin:12px 0 6px">Amount to deposit (₦)</label>
    <input type="number" name="amount" min="1000" step="0.01" required placeholder="Enter amount (minimum ₦1,000)" style="width:100%;padding:15px;border-radius:10px;background:#061326;color:white;border:1px solid #164d70;font-size:17px">
    <button type="submit" style="width:100%;margin-top:18px;padding:15px;border:0;border-radius:12px;background:#087eaa;color:white;font-size:16px;font-weight:bold">
        CONTINUE TO PAYMENT →
    </button>
</form>
{% endif %}

'''

t = t[:start] + html + t[end:]
p.write_text(t)

print("Two-step deposit page updated successfully.")
