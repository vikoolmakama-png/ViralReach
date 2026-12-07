from pathlib import Path

p = Path("app.py")
s = p.read_text()

if 'ADD COLUMN IF NOT EXISTS task_balance' not in s:
    marker = '''    conn.commit()
    cur.close()
    conn.close()

@app.route("/")'''

    replacement = '''    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS task_balance BIGINT DEFAULT 0
    """)

    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS referral_balance BIGINT DEFAULT 0
    """)

    conn.commit()
    cur.close()
    conn.close()

@app.route("/")'''

    if marker not in s:
        raise SystemExit("Could not find database initialization section.")

    s = s.replace(marker, replacement, 1)

old = '''    cur.execute(
        "SELECT fullname, username, email, coins, membership FROM users WHERE id=%s",
        (session["user_id"],)
    )
    user = cur.fetchone()
    cur.close()
    conn.close()

    if not user:
        session.clear()
        return redirect(url_for("login"))

    return render_template("dashboard.html", user=user)
'''

new = '''    cur.execute("""
        SELECT fullname, username, email, coins, membership,
               referral_code, task_balance, referral_balance
        FROM users WHERE id=%s
    """, (session["user_id"],))

    user = cur.fetchone()

    cur.execute("""
        SELECT u.username, u.created_at
        FROM users u
        WHERE u.referred_by=%s
        ORDER BY u.created_at DESC
        LIMIT 10
    """, (session["user_id"],))

    referrals = cur.fetchall()

    cur.close()
    conn.close()

    if not user:
        session.clear()
        return redirect(url_for("login"))

    return render_template(
        "dashboard.html",
        user=user,
        referrals=referrals
    )
'''

if old in s:
    s = s.replace(old, new, 1)
elif 'referrals=referrals' not in s:
    raise SystemExit("Could not find dashboard route. No changes saved.")

if '@app.route("/feature/<feature>")' not in s:
    marker = '@app.route("/logout")'

    feature_route = '''
@app.route("/feature/<feature>")
def feature_page(feature):
    if "user_id" not in session:
        return redirect(url_for("login"))

    allowed = {
        "tasks": "Available Tasks",
        "sponsored": "Sponsored Tasks",
        "deposit": "Deposit",
        "withdrawal": "Withdrawal",
        "referrals": "Refer & Earn",
        "referral-history": "Referral History",
        "task-history": "Task History",
        "transactions": "Transaction History",
        "upgrade": "Upgrade Membership"
    }

    title = allowed.get(feature)

    if not title:
        return redirect(url_for("dashboard"))

    return render_template("feature.html", title=title)


'''

    if marker not in s:
        raise SystemExit("Could not find logout route.")

    s = s.replace(marker, feature_route + marker, 1)

p.write_text(s)
print("Dashboard database and routes updated successfully!")
