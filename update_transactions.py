from pathlib import Path

p = Path("app.py")
s = p.read_text()

old = '''    cur.execute("""
        UPDATE task_submissions
        SET status=%s, reviewed_at=CURRENT_TIMESTAMP
        WHERE id=%s
    """, (new_status, submission_id))'''

new = '''    cur.execute("""
        ALTER TABLE task_submissions
        ADD COLUMN IF NOT EXISTS credited_points BIGINT DEFAULT 0
    """)
    cur.execute("""
        UPDATE task_submissions
        SET status=%s, credited_points=%s, reviewed_at=CURRENT_TIMESTAMP
        WHERE id=%s
    """, (new_status, reward if action == "approve" else 0, submission_id))'''

if old not in s:
    raise SystemExit("Task approval section not found; app.py was not changed.")
s = s.replace(old, new, 1)

anchor = '''            conn.commit()
            flash("Premium upgrade successful! 100 welcome coins credited.", "success")'''

replacement = '''            cur.execute("""
                CREATE TABLE IF NOT EXISTS membership_transactions (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    amount_kobo BIGINT NOT NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'completed',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cur.execute("""
                INSERT INTO membership_transactions (user_id, amount_kobo, status)
                VALUES (%s, 100000, 'completed')
            """, (session["user_id"],))
            conn.commit()
            flash("Premium upgrade successful! 100 welcome coins credited.", "success")'''

if anchor not in s:
    raise SystemExit("Premium upgrade section not found; app.py was not changed.")
s = s.replace(anchor, replacement, 1)

anchor = '''    if feature == "marketplace":
        return redirect(url_for("marketplace_page"))'''

replacement = '''    if feature == "transactions":
        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute("ALTER TABLE deposits ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            cur.execute("ALTER TABLE withdrawals ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMP")
            cur.execute("ALTER TABLE task_submissions ADD COLUMN IF NOT EXISTS credited_points BIGINT DEFAULT 0")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS membership_transactions (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    amount_kobo BIGINT NOT NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'completed',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()

            history = []

            cur.execute("""
                SELECT amount_kobo, payment_reference, status, created_at
                FROM deposits WHERE user_id=%s ORDER BY created_at DESC
            """, (session["user_id"],))
            for amount, reference, status, created in cur.fetchall():
                history.append({"date": created, "type": "Deposit",
                    "description": reference or "Manual deposit",
                    "amount": amount, "unit": "naira", "status": status})

            cur.execute("""
                SELECT amount_kobo, wallet_type, status, created_at
                FROM withdrawals WHERE user_id=%s ORDER BY created_at DESC
            """, (session["user_id"],))
            for amount, wallet, status, created in cur.fetchall():
                history.append({"date": created, "type": "Withdrawal",
                    "description": (wallet or "task").title() + " wallet withdrawal",
                    "amount": amount, "unit": "naira", "status": status})

            cur.execute("""
                SELECT t.title, s.status, COALESCE(s.credited_points,0),
                       s.submitted_at, s.reviewed_at
                FROM task_submissions s
                JOIN tasks t ON t.id=s.task_id
                WHERE s.user_id=%s ORDER BY s.submitted_at DESC
            """, (session["user_id"],))
            for title, status, points, submitted, reviewed in cur.fetchall():
                history.append({"date": reviewed or submitted, "type": "Task",
                    "description": title, "amount": points, "unit": "coins",
                    "status": status})

            cur.execute("""
                SELECT amount_kobo, status, created_at
                FROM membership_transactions
                WHERE user_id=%s ORDER BY created_at DESC
            """, (session["user_id"],))
            for amount, status, created in cur.fetchall():
                history.append({"date": created, "type": "Premium Upgrade",
                    "description": "Premium membership fee", "amount": amount,
                    "unit": "naira", "status": status})

            history.sort(key=lambda x: x["date"] or __import__("datetime").datetime.min,
                         reverse=True)
            return render_template("transactions.html", history=history)
        finally:
            cur.close()
            conn.close()

    if feature == "marketplace":
        return redirect(url_for("marketplace_page"))'''

if anchor not in s:
    raise SystemExit("Feature route insertion point not found; app.py was not changed.")
s = s.replace(anchor, replacement, 1)

p.write_text(s)
print("Transaction history backend updated successfully.")
