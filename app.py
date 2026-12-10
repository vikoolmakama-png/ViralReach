from flask import Flask, render_template, request, redirect, url_for, flash, session, abort, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import psycopg2
import cloudinary
import cloudinary.uploader
import os
import secrets
import getpass
from functools import wraps
from decimal import Decimal, InvalidOperation

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "viralreach-change-this-secret")

cloudinary.config(
    cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
    api_key=os.environ.get("CLOUDINARY_API_KEY"),
    api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
    secure=True
)

def get_db():
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        return psycopg2.connect(database_url)

    return psycopg2.connect(
        dbname=os.environ.get("PGDATABASE", "viralreach"),
        user=os.environ.get("PGUSER", getpass.getuser()),
        host=os.environ.get("PGHOST", "127.0.0.1"),
        password=os.environ.get("PGPASSWORD", "")
    )

def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS admin_users (
            id SERIAL PRIMARY KEY,
            email VARCHAR(150) UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "")

    if admin_email and admin_password:
        cur.execute("""
            INSERT INTO admin_users (email, password)
            VALUES (%s, %s)
            ON CONFLICT (email) DO NOTHING
        """, (admin_email, generate_password_hash(admin_password)))

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            fullname VARCHAR(120) NOT NULL,
            username VARCHAR(50) UNIQUE NOT NULL,
            email VARCHAR(150) UNIQUE NOT NULL,
            password TEXT NOT NULL,
            coins BIGINT DEFAULT 0,
            membership VARCHAR(30) DEFAULT 'Starter',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


    # Create core tables before running migrations that alter them.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS deposits (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            amount_kobo BIGINT NOT NULL,
            payment_reference VARCHAR(150),
            sender_name VARCHAR(150),
            status VARCHAR(30) DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            amount_kobo BIGINT NOT NULL,
            wallet_type VARCHAR(20) DEFAULT 'task',
            account_name VARCHAR(150),
            bank_name VARCHAR(100),
            account_number VARCHAR(50),
            status VARCHAR(30) DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id SERIAL PRIMARY KEY,
            title VARCHAR(200) NOT NULL,
            description TEXT,
            reward_kobo BIGINT DEFAULT 0,
            reward_points BIGINT DEFAULT 0,
            task_link TEXT,
            status VARCHAR(20) DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sponsored_tasks (
            id SERIAL PRIMARY KEY,
            title VARCHAR(200) NOT NULL,
            description TEXT,
            reward_kobo BIGINT DEFAULT 0,
            sponsor_name VARCHAR(150),
            task_link TEXT,
            status VARCHAR(20) DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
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

    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS task_balance BIGINT DEFAULT 0
    """)

    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS referral_balance BIGINT DEFAULT 0
    """)

    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS wallet_balance_kobo BIGINT DEFAULT 0
    """)

    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE
    """)
    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS welcome_bonus_paid BOOLEAN DEFAULT FALSE
    """)
    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS last_tap_at TIMESTAMP
    """)

    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS tap_daily_points BIGINT DEFAULT 0
    """)
    cur.execute("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS tap_daily_date DATE
    """)

    cur.execute("""
        ALTER TABLE withdrawals
        ADD COLUMN IF NOT EXISTS wallet_type VARCHAR(20) DEFAULT 'task'
    """)

    conn.commit()
    cur.close()
    conn.close()

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        fullname = request.form.get("fullname", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        entered_referral = request.form.get("referral_code", "").strip().upper()

        if not all([fullname, username, email, password]):
            flash("Please complete all fields.", "error")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return redirect(url_for("register"))

        conn = get_db()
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
            conn.commit()
            flash("Account created successfully. Please login.", "success")
            return redirect(url_for("login"))

        except psycopg2.IntegrityError:
            conn.rollback()
            flash("Username or email already exists.", "error")

        finally:
            cur.close()
            conn.close()

    return render_template("register.html")


@app.route("/upgrade-membership", methods=["POST"])
def upgrade_membership():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT membership, COALESCE(wallet_balance_kobo,0), referred_by
            FROM users WHERE id=%s FOR UPDATE
        """, (session["user_id"],))
        member = cur.fetchone()

        if not member:
            conn.rollback()
            flash("Account not found.", "error")
        elif member[0] == "Premium":
            conn.rollback()
            flash("You are already a Premium member.", "error")
        elif member[1] < 100000:
            conn.rollback()
            flash("You need ₦1,000 in your wallet to upgrade.", "error")
        else:
            cur.execute("""
                UPDATE users
                SET membership='Premium',
                    wallet_balance_kobo=wallet_balance_kobo-100000,
                    task_balance=COALESCE(task_balance,0)+
                        CASE WHEN welcome_bonus_paid=FALSE THEN 100 ELSE 0 END,
                    welcome_bonus_paid=TRUE
                WHERE id=%s
            """, (session["user_id"],))
            cur.execute("""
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

            referred_by = member[2]
            if referred_by:
                cur.execute("""
                    UPDATE users
                    SET referral_balance = COALESCE(referral_balance,0) + 2500
                    WHERE id=%s AND membership='Premium'
                """, (referred_by,))

            conn.commit()
            flash("Premium upgrade successful! 100 welcome coins credited.", "success")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("feature_page", feature="upgrade"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db()
        cur = conn.cursor()

        cur.execute(
            "SELECT id, fullname, password, COALESCE(is_active, TRUE) FROM users WHERE email=%s",
            (email,)
        )
        user = cur.fetchone()

        cur.close()
        conn.close()

        if user and check_password_hash(user[2], password) and not user[3]:
            flash("Your account is currently inactive. Contact support.", "error")
        elif user and check_password_hash(user[2], password):
            session.clear()
            session["user_id"] = user[0]
            session["fullname"] = user[1]
            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "error")

    return render_template("login.html")

@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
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


@app.route("/feature/<feature>", methods=["GET", "POST"])
def feature_page(feature):
    if "user_id" not in session:
        return redirect(url_for("login"))

    allowed = {
        "tasks": "Available Tasks",
        "sponsored": "Sponsored Tasks",
          "marketplace": "Marketplace",
        "deposit": "Deposit",
        "withdrawal": "Withdrawal",
        "referrals": "Refer & Earn",
        "referral-history": "Tap and Earn",
        "task-history": "Highest Earners",
        "transactions": "Transaction History",
        "upgrade": "Upgrade Membership"
    }

    title = allowed.get(feature)

    if not title:
        return redirect(url_for("dashboard"))


    if feature == "task-history":
        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute("""
                SELECT username,
                       COALESCE(task_balance, 0) AS task_earnings,
                       COALESCE(referral_balance, 0) AS referral_earnings,
                       COALESCE(task_balance, 0) +
                       COALESCE(referral_balance, 0) AS total_earnings
                FROM users
                WHERE COALESCE(is_active, TRUE) = TRUE
                ORDER BY total_earnings DESC, id ASC
                LIMIT 50
            """)
            rows = cur.fetchall()

            earners = []
            for rank, row in enumerate(rows, 1):
                earners.append({
                    "rank": rank,
                    "username": row[0],
                    "task": row[1],
                    "referral": row[2],
                    "total": row[3]
                })

            return render_template(
                "highest_earners.html",
                title="Highest Earners",
                earners=earners
            )
        finally:
            cur.close()
            conn.close()

    if feature == "transactions":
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
        return redirect(url_for("marketplace_page"))

    if feature == "referrals":
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT referral_code, membership, COALESCE(referral_balance,0)
            FROM users WHERE id=%s
        """, (session["user_id"],))
        member = cur.fetchone()

        cur.execute("""
            SELECT COUNT(*) FROM users WHERE referred_by=%s
        """, (session["user_id"],))
        referral_count = cur.fetchone()[0]

        cur.close()
        conn.close()

        referral_link = request.url_root.rstrip("/") + url_for(
            "register", ref=member[0]
        )

        return render_template(
            "referrals.html",
            referral_code=member[0],
            referral_link=referral_link,
            membership=member[1],
            referral_balance=member[2],
            referral_count=referral_count
        )

    if feature == "deposit":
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

    points = 0
    csrf = ""

    if feature == "upgrade":
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT membership, COALESCE(wallet_balance_kobo,0)
            FROM users WHERE id=%s
        """, (session["user_id"],))
        member = cur.fetchone()
        cur.close()
        conn.close()
        return render_template(
            "upgrade.html",
            membership=member[0],
            wallet=member[1]
        )

    if feature == "withdrawal":
        return redirect(url_for("withdrawal_page"))

    if feature in ("tasks", "sponsored"):
        conn = get_db()
        cur = conn.cursor()

        cur.execute("""
            CREATE TABLE IF NOT EXISTS task_submissions (
                id SERIAL PRIMARY KEY,
                task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                external_username VARCHAR(120) NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'pending',
                submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TIMESTAMP,
                UNIQUE(task_id, user_id)
            )
        """)

        cur.execute("ALTER TABLE sponsored_tasks ADD COLUMN IF NOT EXISTS task_link TEXT")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS sponsored_task_submissions (
                id SERIAL PRIMARY KEY,
                sponsored_task_id INTEGER NOT NULL REFERENCES sponsored_tasks(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                external_username VARCHAR(120) NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'pending',
                submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TIMESTAMP,
                credited_points BIGINT DEFAULT 0,
                UNIQUE(sponsored_task_id, user_id)
            )
        """)

        if feature == "tasks":
            cur.execute("""
                SELECT t.id, t.title, t.description, t.task_link,
                       COALESCE(t.reward_points,0), s.status, 'regular'::text
                FROM tasks t
                LEFT JOIN task_submissions s
                  ON s.task_id=t.id AND s.user_id=%s
                WHERE t.status='active'
                ORDER BY t.id DESC
            """, (session["user_id"],))
        else:
            cur.execute("""
                SELECT st.id, st.title, st.description, st.task_link,
                       0::bigint, ss.status, 'sponsored'::text
                FROM sponsored_tasks st
                LEFT JOIN sponsored_task_submissions ss
                  ON ss.sponsored_task_id=st.id AND ss.user_id=%s
                WHERE st.status='active'
                ORDER BY st.id DESC
            """, (session["user_id"],))

        member_tasks = cur.fetchall()

        cur.execute("SELECT membership FROM users WHERE id=%s",
                    (session["user_id"],))
        membership_row = cur.fetchone()
        membership = membership_row[0] if membership_row else "Starter"

        conn.commit()
        cur.close()
        conn.close()

        return render_template(
            "tasks.html",
            tasks=member_tasks,
            membership=membership
        )

    if feature == "referral-history":
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT COALESCE(coins,0) FROM users WHERE id=%s",
                    (session["user_id"],))
        row = cur.fetchone()
        points = row[0] if row else 0
        cur.close()
        conn.close()
        session.setdefault("tap_csrf", secrets.token_urlsafe(32))
        csrf = session["tap_csrf"]

    return render_template(
        "feature.html", title=title, tap_points=points,
        tap_csrf=csrf, is_tap_earn=(feature == "referral-history")
    )




def ensure_marketplace_table(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS marketplace_listings (
            id SERIAL PRIMARY KEY,
            seller_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title VARCHAR(150) NOT NULL,
            description TEXT NOT NULL,
            price VARCHAR(60) NOT NULL,
            contact_details VARCHAR(250) NOT NULL,
            image_filename VARCHAR(255),
            status VARCHAR(20) NOT NULL DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        ALTER TABLE marketplace_listings
        ALTER COLUMN image_filename TYPE TEXT
    """)


@app.route("/marketplace")
def marketplace_page():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    ensure_marketplace_table(cur)

    cur.execute("""
        SELECT l.id, l.title, l.description, l.price,
               l.contact_details, l.image_filename,
               u.username, u.fullname, l.created_at,
               l.seller_id
        FROM marketplace_listings l
        JOIN users u ON u.id = l.seller_id
        WHERE l.status = 'active'
        ORDER BY l.created_at DESC
    """)
    listings = cur.fetchall()

    cur.execute("SELECT COALESCE(task_balance,0) FROM users WHERE id=%s",
                (session["user_id"],))
    row = cur.fetchone()
    points = row[0] if row else 0

    cur.close()
    conn.commit()
    conn.close()

    return render_template(
        "marketplace.html",
        listings=listings,
        points=points,
        user_id=session["user_id"]
    )


@app.route("/marketplace/delete/<int:listing_id>", methods=["POST"])
def delete_marketplace_listing(listing_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()

    try:
        ensure_marketplace_table(cur)
        cur.execute("""
            DELETE FROM marketplace_listings
            WHERE id=%s AND seller_id=%s
        """, (listing_id, session["user_id"]))

        if cur.rowcount == 1:
            flash("Your marketplace listing has been deleted.")
        else:
            flash("Listing not found or you are not its owner.")

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("marketplace_page"))


@app.route("/marketplace/post")
def marketplace_post_page():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT COALESCE(task_balance,0) FROM users WHERE id=%s",
        (session["user_id"],)
    )
    row = cur.fetchone()
    points = row[0] if row else 0
    cur.close()
    conn.close()

    return render_template("marketplace_post.html", points=points)


@app.route("/marketplace/create", methods=["POST"])
def marketplace_create():
    if "user_id" not in session:
        return redirect(url_for("login"))

    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    price = request.form.get("price", "").strip()
    contact = request.form.get("contact_details", "").strip()
    image = request.files.get("image")
    filename = None

    if not title or not description or not price or not contact:
        flash("Please fill in all required marketplace fields.")
        return redirect(url_for("marketplace_page"))

    if len(title) > 150 or len(price) > 60 or len(contact) > 250:
        flash("One of your fields is too long.")
        return redirect(url_for("marketplace_page"))

    if image and image.filename:
        original = secure_filename(image.filename)
        extension = os.path.splitext(original)[1].lower()

        if extension not in (".jpg", ".jpeg", ".png", ".webp"):
            flash("Image must be JPG, JPEG, PNG or WEBP.")
            return redirect(url_for("marketplace_page"))

        try:
            result = cloudinary.uploader.upload(
                image,
                folder="viralreach/marketplace",
                resource_type="image"
            )
            filename = result["secure_url"]
        except Exception:
            app.logger.exception("Cloudinary marketplace upload failed")
            flash("Image upload failed. Please try again.")
            return redirect(url_for("marketplace_page"))

    conn = get_db()
    cur = conn.cursor()

    try:
        ensure_marketplace_table(cur)

        cur.execute("""
            SELECT COALESCE(task_balance,0)
            FROM users
            WHERE id=%s
            FOR UPDATE
        """, (session["user_id"],))
        member = cur.fetchone()

        if not member or member[0] < 1000:
            conn.rollback()
            flash("You need at least 1,000 points to publish a listing.")
            return redirect(url_for("marketplace_page"))

        cur.execute("""
            UPDATE users
            SET task_balance = task_balance - 1000
            WHERE id=%s AND COALESCE(task_balance,0) >= 1000
        """, (session["user_id"],))

        if cur.rowcount != 1:
            conn.rollback()
            flash("Insufficient points. You need 1,000 points.")
            return redirect(url_for("marketplace_page"))

        cur.execute("""
            INSERT INTO marketplace_listings
                (seller_id, title, description, price,
                 contact_details, image_filename)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            session["user_id"], title, description,
            price, contact, filename
        ))

        conn.commit()
        flash("Your listing has been published! 1,000 points deducted.")

    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("marketplace_page"))


@app.route("/tasks/<int:task_id>/submit", methods=["POST"])
def submit_task(task_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    external_username = request.form.get("external_username", "").strip()
    if not external_username or len(external_username) > 120:
        flash("Enter a valid username from the task website.")
        return redirect(url_for("feature_page", feature="tasks"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS task_submissions (
            id SERIAL PRIMARY KEY,
            task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            external_username VARCHAR(120) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP,
            UNIQUE(task_id, user_id)
        )
    """)
    cur.execute("SELECT id FROM tasks WHERE id=%s AND status='active'", (task_id,))
    task = cur.fetchone()
    if not task:
        conn.rollback()
        cur.close()
        conn.close()
        flash("This task is no longer available.")
        return redirect(url_for("feature_page", feature="tasks"))

    cur.execute("""
        INSERT INTO task_submissions
            (task_id, user_id, external_username, status, submitted_at, reviewed_at)
        VALUES (%s, %s, %s, 'pending', CURRENT_TIMESTAMP, NULL)
        ON CONFLICT (task_id, user_id) DO UPDATE
        SET external_username=EXCLUDED.external_username,
            status='pending',
            submitted_at=CURRENT_TIMESTAMP,
            reviewed_at=NULL
        WHERE task_submissions.status='rejected'
        RETURNING id
    """, (task_id, session["user_id"], external_username))
    result = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()

    if result:
        flash("Your task submission has been sent for approval.")
    else:
        flash("You already have a pending or approved submission for this task.")
    return redirect(url_for("feature_page", feature="tasks"))


@app.route("/tap-earn/tap", methods=["POST"])
def tap_earn():
    if "user_id" not in session:
        return jsonify({"success": False, "message": "Please log in again."}), 401

    if not secrets.compare_digest(
        request.form.get("csrf_token", ""),
        session.get("tap_csrf", "")
    ):
        return jsonify({"success": False, "message": "Security check failed."}), 400

    try:
        count = int(request.form.get("count", "1"))
    except (TypeError, ValueError):
        count = 1

    count = max(1, min(count, 20))

    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute("""
            UPDATE users
            SET tap_daily_points = CASE
                    WHEN tap_daily_date IS DISTINCT FROM
                         (NOW() AT TIME ZONE 'Africa/Lagos')::date
                    THEN 0
                    ELSE COALESCE(tap_daily_points, 0)
                END,
                tap_daily_date = (NOW() AT TIME ZONE 'Africa/Lagos')::date
            WHERE id = %s
        """, (session["user_id"],))

        cur.execute("""
            SELECT COALESCE(tap_daily_points, 0), task_balance
            FROM users
            WHERE id = %s
            FOR UPDATE
        """, (session["user_id"],))

        row = cur.fetchone()

        if not row:
            conn.rollback()
            return jsonify({"success": False, "message": "Account not found."}), 404

        daily_points, current_balance = row
        remaining = max(0, 2000 - daily_points)

        if remaining == 0:
            conn.commit()
            return jsonify({
                "success": False,
                "limit_reached": True,
                "daily_points": daily_points,
                "remaining": 0,
                "message": "You have reached your 2,000-point daily limit. Come back tomorrow!"
            }), 429

        awarded = min(count * 50, remaining)
        actual_taps = awarded // 50

        cur.execute("""
            UPDATE users
            SET task_balance = COALESCE(task_balance, 0) + %s,
                tap_daily_points = tap_daily_points + %s,
                last_tap_at = NOW()
            WHERE id = %s
            RETURNING task_balance, tap_daily_points
        """, (awarded, awarded, session["user_id"]))

        result = cur.fetchone()
        conn.commit()

        reached_limit = result[1] >= 2000

        return jsonify({
            "success": True,
            "points": result[0],
            "taps": actual_taps,
            "awarded": awarded,
            "daily_points": result[1],
            "remaining": 2000 - result[1],
            "limit_reached": reached_limit,
            "message": (
                "Daily limit reached! Come back tomorrow."
                if reached_limit else "Points added successfully!"
            )
        })

    except Exception:
        conn.rollback()
        app.logger.exception("Tap and Earn failed")
        return jsonify({"success": False, "message": "Tap failed. Try again."}), 500
    finally:
        cur.close()
        conn.close()


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))



# ================= ADMIN SYSTEM =================

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "admin_id" not in session:
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_csrf():
    if "admin_csrf" not in session:
        session["admin_csrf"] = secrets.token_urlsafe(32)
    return session["admin_csrf"]


def verify_admin_csrf():
    if not secrets.compare_digest(
        request.form.get("csrf_token", ""),
        session.get("admin_csrf", "")
    ):
        abort(400)


def naira_to_kobo(value):
    amount = Decimal(value)
    if not amount.is_finite() or amount <= 0:
        raise ValueError()
    return int(amount * 100)


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if "admin_id" in session:
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "SELECT id, email, password FROM admin_users WHERE email=%s",
            (email,)
        )
        admin = cur.fetchone()
        cur.close()
        conn.close()

        if admin and check_password_hash(admin[2], password):
            session.clear()
            session["admin_id"] = admin[0]
            session["admin_email"] = admin[1]
            session["admin_csrf"] = secrets.token_urlsafe(32)
            return redirect(url_for("admin_dashboard"))

        flash("Invalid administrator email or password.", "error")

    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT COUNT(*),
               COUNT(*) FILTER (WHERE is_active=TRUE)
        FROM users
    """)
    total_users, active_users = cur.fetchone()

    cur.execute("SELECT COUNT(*) FROM deposits WHERE status='pending'")
    pending_deposits = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM withdrawals WHERE status='pending'")
    pending_withdrawals = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM tasks WHERE status='active'")
    active_tasks = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM sponsored_tasks WHERE status='active'")
    active_sponsored = cur.fetchone()[0]

    cur.execute("""
        SELECT id, fullname, username, email, is_active, created_at
        FROM users ORDER BY id DESC LIMIT 100
    """)
    users = cur.fetchall()

    cur.execute("""
        ALTER TABLE deposits
        ADD COLUMN IF NOT EXISTS sender_name VARCHAR(150)
    """)
    cur.execute("""
        SELECT d.id, u.username, d.amount_kobo,
               d.payment_reference, d.sender_name, d.status, d.created_at
        FROM deposits d JOIN users u ON u.id=d.user_id
        ORDER BY d.id DESC LIMIT 50
    """)
    deposits = cur.fetchall()

    cur.execute("""
        SELECT w.id, u.username, w.amount_kobo,
               w.account_name, w.bank_name, w.account_number,
               w.status, w.created_at
        FROM withdrawals w JOIN users u ON u.id=w.user_id
        ORDER BY w.id DESC LIMIT 50
    """)
    withdrawals = cur.fetchall()

    cur.execute("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS task_link TEXT")
    cur.execute("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS reward_points BIGINT DEFAULT 0")

    cur.execute("""
        SELECT id, title, description, reward_points, status
        FROM tasks ORDER BY id DESC LIMIT 100
    """)
    tasks = cur.fetchall()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS task_submissions (
            id SERIAL PRIMARY KEY,
            task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            external_username VARCHAR(120) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP,
            UNIQUE(task_id, user_id)
        )
    """)
    cur.execute("""
        SELECT s.id, u.username, t.title, s.external_username,
               s.submitted_at, s.status
        FROM task_submissions s
        JOIN users u ON u.id=s.user_id
        JOIN tasks t ON t.id=s.task_id
        ORDER BY s.id DESC LIMIT 200
    """)
    task_submissions = cur.fetchall()

    cur.execute("""
        SELECT id, title, description, reward_kobo,
               sponsor_name, status
        FROM sponsored_tasks ORDER BY id DESC LIMIT 100
    """)
    sponsored = cur.fetchall()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sponsored_task_submissions (
            id SERIAL PRIMARY KEY,
            sponsored_task_id INTEGER NOT NULL REFERENCES sponsored_tasks(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            external_username VARCHAR(120) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP,
            credited_points BIGINT DEFAULT 0,
            UNIQUE(sponsored_task_id, user_id)
        )
    """)
    cur.execute("""
        SELECT ss.id, u.username, st.title, ss.external_username,
               ss.submitted_at, ss.status
        FROM sponsored_task_submissions ss
        JOIN users u ON u.id=ss.user_id
        JOIN sponsored_tasks st ON st.id=ss.sponsored_task_id
        ORDER BY ss.id DESC LIMIT 200
    """)
    sponsored_submissions = cur.fetchall()

    cur.close()
    conn.close()

    return render_template(
        "admin_dashboard.html",
        total_users=total_users,
        active_users=active_users,
        pending_deposits=pending_deposits,
        pending_withdrawals=pending_withdrawals,
        active_tasks=active_tasks,
        active_sponsored=active_sponsored,
        users=users,
        deposits=deposits,
        withdrawals=withdrawals,
        tasks=tasks,
        task_submissions=task_submissions,
        sponsored=sponsored,
        sponsored_submissions=sponsored_submissions,
        csrf_token=admin_csrf()
    )



@app.route("/admin/task-submissions/<int:submission_id>/review", methods=["POST"])
@admin_required
def review_task_submission(submission_id):
    verify_admin_csrf()
    action = request.form.get("action", "").strip().lower()
    if action not in ("approve", "reject"):
        abort(400)

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT s.user_id, s.status, u.membership
        FROM task_submissions s
        JOIN tasks t ON t.id=s.task_id
        JOIN users u ON u.id=s.user_id
        WHERE s.id=%s
        FOR UPDATE OF s, u
    """, (submission_id,))
    submission = cur.fetchone()

    if not submission or submission[1] != "pending":
        conn.rollback()
        cur.close()
        conn.close()
        flash("Submission was already reviewed or could not be found.")
        return redirect(url_for("admin_dashboard"))

    user_id, status, membership = submission
    if action == "approve":
        reward = 500 if membership == "Premium" else 250
        cur.execute("""
            UPDATE users SET task_balance=COALESCE(task_balance,0)+%s
            WHERE id=%s
        """, (reward, user_id))
        new_status = "approved"
    else:
        new_status = "rejected"

    cur.execute("""
        ALTER TABLE task_submissions
        ADD COLUMN IF NOT EXISTS credited_points BIGINT DEFAULT 0
    """)
    cur.execute("""
        UPDATE task_submissions
        SET status=%s, credited_points=%s, reviewed_at=CURRENT_TIMESTAMP
        WHERE id=%s
    """, (new_status, reward if action == "approve" else 0, submission_id))
    conn.commit()
    cur.close()
    conn.close()

    flash("Submission approved and points credited." if action == "approve"
          else "Submission rejected.")
    return redirect(url_for("admin_dashboard"))


@app.route("/sponsored-tasks/<int:task_id>/submit", methods=["POST"])
def submit_sponsored_task(task_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    external_username = request.form.get("external_username", "").strip()
    if not external_username or len(external_username) > 120:
        flash("Enter a valid username from the task website.")
        return redirect(url_for("feature_page", feature="sponsored"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("ALTER TABLE sponsored_tasks ADD COLUMN IF NOT EXISTS task_link TEXT")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS sponsored_task_submissions (
            id SERIAL PRIMARY KEY,
            sponsored_task_id INTEGER NOT NULL REFERENCES sponsored_tasks(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            external_username VARCHAR(120) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP,
            credited_points BIGINT DEFAULT 0,
            UNIQUE(sponsored_task_id, user_id)
        )
    """)
    cur.execute(
        "SELECT id FROM sponsored_tasks WHERE id=%s AND status='active'",
        (task_id,)
    )
    if not cur.fetchone():
        conn.rollback()
        cur.close()
        conn.close()
        flash("This sponsored task is no longer available.")
        return redirect(url_for("feature_page", feature="sponsored"))

    cur.execute("""
        INSERT INTO sponsored_task_submissions
            (sponsored_task_id, user_id, external_username)
        VALUES (%s, %s, %s)
        ON CONFLICT (sponsored_task_id, user_id) DO UPDATE
        SET external_username=EXCLUDED.external_username,
            status='pending',
            submitted_at=CURRENT_TIMESTAMP,
            reviewed_at=NULL,
            credited_points=0
        WHERE sponsored_task_submissions.status='rejected'
        RETURNING id
    """, (task_id, session["user_id"], external_username))
    result = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()

    flash("Sponsored task submitted for approval." if result
          else "You already have a pending or approved submission.")
    return redirect(url_for("feature_page", feature="sponsored"))


@app.route("/admin/sponsored-submissions/<int:submission_id>/review", methods=["POST"])
@admin_required
def review_sponsored_submission(submission_id):
    verify_admin_csrf()
    action = request.form.get("action", "").strip().lower()
    if action not in ("approve", "reject"):
        abort(400)

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT s.user_id, s.status, u.membership
        FROM sponsored_task_submissions s
        JOIN sponsored_tasks st ON st.id=s.sponsored_task_id
        JOIN users u ON u.id=s.user_id
        WHERE s.id=%s
        FOR UPDATE OF s, u
    """, (submission_id,))
    submission = cur.fetchone()

    if not submission or submission[1] != "pending":
        conn.rollback()
        cur.close()
        conn.close()
        flash("Submission was already reviewed or could not be found.")
        return redirect(url_for("admin_dashboard") + "#sponsored-submissions")

    user_id, status, membership = submission
    reward = 500 if membership == "Premium" else 250

    if action == "approve":
        cur.execute("""
            UPDATE users
            SET task_balance=COALESCE(task_balance,0)+%s
            WHERE id=%s
        """, (reward, user_id))
        new_status = "approved"
        credited = reward
    else:
        new_status = "rejected"
        credited = 0

    cur.execute("""
        UPDATE sponsored_task_submissions
        SET status=%s, credited_points=%s, reviewed_at=CURRENT_TIMESTAMP
        WHERE id=%s
    """, (new_status, credited, submission_id))
    conn.commit()
    cur.close()
    conn.close()

    flash("Sponsored task approved and coins credited." if action == "approve"
          else "Sponsored task submission rejected.")
    return redirect(url_for("admin_dashboard") + "#sponsored-submissions")


@app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
@admin_required
def admin_toggle_user(user_id):
    verify_admin_csrf()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        UPDATE users SET is_active = NOT is_active
        WHERE id=%s RETURNING is_active
    """, (user_id,))
    result = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()

    flash("User status updated." if result else "User not found.", "success")
    return redirect(url_for("admin_dashboard") + "#users")


@app.route("/admin/deposits/<int:deposit_id>/review", methods=["POST"])
@admin_required
def admin_review_deposit(deposit_id):
    verify_admin_csrf()
    decision = request.form.get("decision")

    if decision not in ("approved", "rejected"):
        abort(400)

    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute("""
            UPDATE deposits
            SET status=%s, reviewed_at=CURRENT_TIMESTAMP
            WHERE id=%s AND status='pending'
            RETURNING user_id, amount_kobo
        """, (decision, deposit_id))

        deposit = cur.fetchone()

        if not deposit:
            conn.rollback()
            flash("Deposit not found or already reviewed.", "error")
        else:
            if decision == "approved":
                cur.execute("""
                    UPDATE users
                    SET wallet_balance_kobo = wallet_balance_kobo + %s
                    WHERE id=%s
                """, (deposit[1], deposit[0]))

            conn.commit()
            flash("Deposit " + decision + ".", "success")

    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("admin_dashboard") + "#deposits")



@app.route("/withdraw", methods=["GET", "POST"])
def withdrawal_page():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT membership,
                   COALESCE(task_balance,0),
                   COALESCE(referral_balance,0)
            FROM users WHERE id=%s
        """, (session["user_id"],))
        user = cur.fetchone()

        if not user:
            session.clear()
            return redirect(url_for("login"))

        membership, task_balance, referral_balance = user

        if request.method == "POST":
            wallet_type = request.form.get("wallet_type", "").strip()
            amount_text = request.form.get("amount", "").strip()
            account_number = request.form.get("account_number", "").strip()
            account_name = request.form.get("account_name", "").strip()
            bank_name = request.form.get("bank_name", "").strip()

            if wallet_type not in ("task", "referral"):
                flash("Please select a valid earnings wallet.", "error")
            elif not amount_text.isdigit() or not account_number or not account_name or not bank_name:
                flash("Enter a valid amount and complete all bank details.", "error")
            else:
                coins = int(amount_text)
                minimum = 1200 if membership == "Starter" else 2000

                if wallet_type == "referral":
                    if coins < 6000:
                        flash("Minimum referral withdrawal is 6,000 coins (₦600).", "error")
                    elif coins > referral_balance:
                        flash("Insufficient referral earnings balance.", "error")
                    else:
                        cur.execute("""
                            INSERT INTO withdrawals
                                (user_id, amount_kobo, wallet_type, account_name,
                                 bank_name, account_number, status)
                            VALUES (%s,%s,'referral',%s,%s,%s,'pending')
                        """, (session["user_id"], coins * 10, account_name,
                              bank_name, account_number))
                        conn.commit()
                        flash("Referral withdrawal request submitted for admin approval.", "success")
                        return redirect(url_for("withdrawal_page"))

                elif coins < minimum:
                    flash(
                        f"Minimum task withdrawal is {minimum:,} coins "
                        f"(₦{minimum // 10}).", "error"
                    )
                elif coins > task_balance:
                    flash("Insufficient task earnings balance.", "error")
                else:
                    cur.execute("""
                        INSERT INTO withdrawals
                            (user_id, amount_kobo, wallet_type, account_name,
                             bank_name, account_number, status)
                        VALUES (%s,%s,'task',%s,%s,%s,'pending')
                    """, (session["user_id"], coins * 10, account_name,
                          bank_name, account_number))
                    conn.commit()
                    flash("Task withdrawal request submitted for admin approval.", "success")
                    return redirect(url_for("withdrawal_page"))

        cur.execute("""
            SELECT amount_kobo, wallet_type, account_name, bank_name,
                   account_number, status, created_at
            FROM withdrawals
            WHERE user_id=%s
            ORDER BY created_at DESC
            LIMIT 20
        """, (session["user_id"],))
        history = cur.fetchall()

        return render_template(
            "withdrawal.html",
            membership=membership,
            task_balance=task_balance,
            referral_balance=referral_balance,
            history=history
        )
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


@app.route("/admin/withdrawals/<int:withdrawal_id>/review", methods=["POST"])
@admin_required
def admin_review_withdrawal(withdrawal_id):
    verify_admin_csrf()
    decision = request.form.get("decision")

    if decision not in ("approved", "rejected"):
        abort(400)

    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT user_id, amount_kobo, wallet_type FROM withdrawals
            WHERE id=%s AND status='pending' FOR UPDATE
        """, (withdrawal_id,))
        withdrawal = cur.fetchone()

        if not withdrawal:
            conn.rollback()
            flash("Withdrawal not found or already reviewed.", "error")
        elif decision == "approved":
            if withdrawal[2] == "referral":
                balance_column = "referral_balance"
            else:
                balance_column = "task_balance"

            coins_to_deduct = withdrawal[1] // 10
            cur.execute(f"""
                UPDATE users
                SET {balance_column} = {balance_column} - %s
                WHERE id=%s AND COALESCE({balance_column},0) >= %s
                RETURNING id
            """, (coins_to_deduct, withdrawal[0], coins_to_deduct))

            if not cur.fetchone():
                conn.rollback()
                flash("Insufficient earnings balance. Withdrawal not approved.", "error")
            else:
                cur.execute("""
                    UPDATE withdrawals
                    SET status='approved', reviewed_at=CURRENT_TIMESTAMP
                    WHERE id=%s AND status='pending'
                """, (withdrawal_id,))
                conn.commit()
                flash("Withdrawal approved. Remember to send the bank payment.", "success")
        else:
            cur.execute("""
                UPDATE withdrawals
                SET status='rejected', reviewed_at=CURRENT_TIMESTAMP
                WHERE id=%s AND status='pending'
            """, (withdrawal_id,))
            conn.commit()
            flash("Withdrawal rejected.", "success")

    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("admin_dashboard") + "#withdrawals")


@app.route("/admin/tasks/create", methods=["POST"])
@admin_required
def admin_create_task():
    verify_admin_csrf()
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    task_link = request.form.get("task_link", "").strip()

    if not title or not task_link:
        flash("Enter a task title and task link.", "error")
        return redirect(url_for("admin_dashboard") + "#tasks")

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS task_link TEXT")
        cur.execute("""
            INSERT INTO tasks (title, description, reward_kobo, task_link)
            VALUES (%s, %s, 0, %s)
        """, (title, description, task_link))
        conn.commit()
        flash("Task created successfully. Member rewards are automatic.", "success")
    except Exception:
        conn.rollback()
        flash("Could not create task. Please try again.", "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("admin_dashboard") + "#tasks")


@app.route("/admin/sponsored/create", methods=["POST"])
@admin_required
def admin_create_sponsored():
    verify_admin_csrf()
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    sponsor = request.form.get("sponsor_name", "").strip()
    task_link = request.form.get("task_link", "").strip()

    if not title or not task_link:
        flash("Enter a campaign title and task link.", "error")
        return redirect(url_for("admin_dashboard") + "#sponsored")

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("ALTER TABLE sponsored_tasks ADD COLUMN IF NOT EXISTS task_link TEXT")
        cur.execute("""
            INSERT INTO sponsored_tasks
                (title, description, sponsor_name, task_link, status)
            VALUES (%s, %s, %s, %s, 'active')
        """, (title, description, sponsor, task_link))
        conn.commit()
        flash("Sponsored task created successfully.", "success")
    except Exception:
        conn.rollback()
        flash("Could not create sponsored task. Please try again.", "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("admin_dashboard") + "#sponsored")

@app.route("/admin/<kind>/<int:item_id>/status", methods=["POST"])
@admin_required
def admin_change_item_status(kind, item_id):
    verify_admin_csrf()

    tables = {
        "tasks": "tasks",
        "sponsored": "sponsored_tasks"
    }
    table = tables.get(kind)
    if not table:
        abort(404)

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        f"UPDATE {table} SET status = CASE WHEN status='active' "
        "THEN 'inactive' ELSE 'active' END WHERE id=%s",
        (item_id,)
    )
    conn.commit()
    cur.close()
    conn.close()

    flash("Item status updated.", "success")
    return redirect(url_for("admin_dashboard") + "#" + kind)


@app.route("/admin/<kind>/<int:item_id>/delete", methods=["POST"])
@admin_required
def admin_delete_item(kind, item_id):
    verify_admin_csrf()

    tables = {
        "tasks": "tasks",
        "sponsored": "sponsored_tasks"
    }
    table = tables.get(kind)
    if not table:
        abort(404)

    conn = get_db()
    cur = conn.cursor()
    cur.execute(f"DELETE FROM {table} WHERE id=%s", (item_id,))
    conn.commit()
    cur.close()
    conn.close()

    flash("Item deleted.", "success")
    return redirect(url_for("admin_dashboard") + "#" + kind)


# Run database initialization when Gunicorn imports this application.
init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
