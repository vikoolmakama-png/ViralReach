from pathlib import Path

p = Path("app.py")
s = p.read_text()

if "import secrets" not in s:
    s = s.replace("import os", "import os\nimport secrets")

# Add referral columns to existing users table
old = '''    conn.commit()
    cur.close()
    conn.close()

@app.route("/")'''

new = '''    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS referral_code VARCHAR(20) UNIQUE
    """)

    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS referred_by INTEGER REFERENCES users(id)
    """)

    cur.execute("SELECT id FROM users WHERE referral_code IS NULL")
    for row in cur.fetchall():
        code = secrets.token_hex(4).upper()
        cur.execute(
            "UPDATE users SET referral_code=%s WHERE id=%s",
            (code, row[0])
        )

    conn.commit()
    cur.close()
    conn.close()

@app.route("/")'''

if old not in s:
    raise SystemExit("Could not find database initialization section. No changes saved.")

s = s.replace(old, new, 1)

# Update registration logic
old = '''        password = request.form.get("password", "")

        if not all([fullname, username, email, password]):'''

new = '''        password = request.form.get("password", "")
        entered_referral = request.form.get("referral_code", "").strip().upper()

        if not all([fullname, username, email, password]):'''

if old not in s:
    raise SystemExit("Could not find registration fields. No changes saved.")

s = s.replace(old, new, 1)

old = '''        conn = get_db()
        cur = conn.cursor()

        try:
            cur.execute("""
                INSERT INTO users (fullname, username, email, password)
                VALUES (%s, %s, %s, %s)
            """, (
                fullname,
                username,
                email,
                generate_password_hash(password)
            ))
            conn.commit()'''

new = '''        conn = get_db()
        cur = conn.cursor()

        try:
            referred_by = None

            if entered_referral:
                cur.execute(
                    "SELECT id FROM users WHERE referral_code=%s",
                    (entered_referral,)
                )
                referrer = cur.fetchone()

                if not referrer:
                    flash("Invalid referral code. Please check and try again.", "error")
                    return redirect(url_for("register"))

                referred_by = referrer[0]

            while True:
                new_code = secrets.token_hex(4).upper()
                cur.execute(
                    "SELECT 1 FROM users WHERE referral_code=%s",
                    (new_code,)
                )
                if not cur.fetchone():
                    break

            cur.execute("""
                INSERT INTO users
                (fullname, username, email, password, referral_code, referred_by)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                fullname,
                username,
                email,
                generate_password_hash(password),
                new_code,
                referred_by
            ))
            conn.commit()'''

if old not in s:
    raise SystemExit("Could not find registration database insertion. No changes saved.")

s = s.replace(old, new, 1)

p.write_text(s)
print("Referral database and registration logic updated successfully!")
