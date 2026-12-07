from pathlib import Path

app = Path("app.py")
s = app.read_text()

def replace_once(old, new, label):
    global s
    if old not in s:
        raise SystemExit("Could not find " + label + ". No changes saved.")
    s = s.replace(old, new, 1)

# Add sponsored tasks to the member task list.
replace_once(
'''        cur.execute("""
            SELECT t.id, t.title, t.description, t.task_link,
                   COALESCE(t.reward_points,0), s.status
            FROM tasks t
            LEFT JOIN task_submissions s
              ON s.task_id=t.id AND s.user_id=%s
            WHERE t.status='active'
            ORDER BY t.id DESC
        """, (session["user_id"],))
        member_tasks = cur.fetchall()
        cur.close()
        conn.close()
        return render_template("tasks.html", tasks=member_tasks)''',
'''        cur.execute("""
            ALTER TABLE sponsored_tasks ADD COLUMN IF NOT EXISTS task_link TEXT
        """)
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
            SELECT t.id, t.title, t.description, t.task_link,
                   COALESCE(t.reward_points,0), s.status, 'regular'
            FROM tasks t
            LEFT JOIN task_submissions s
              ON s.task_id=t.id AND s.user_id=%s
            WHERE t.status='active'
            UNION ALL
            SELECT t.id, t.title, t.description, t.task_link,
                   0, s.status, 'sponsored'
            FROM sponsored_tasks t
            LEFT JOIN sponsored_task_submissions s
              ON s.sponsored_task_id=t.id AND s.user_id=%s
            WHERE t.status='active'
            ORDER BY 2
        """, (session["user_id"], session["user_id"]))
        member_tasks = cur.fetchall()
        cur.close()
        conn.close()
        return render_template("tasks.html", tasks=member_tasks)''',
"member task list"
)

# Add task link support to sponsored task creation.
replace_once(
'''    sponsor = request.form.get("sponsor_name", "").strip()

    try:
        reward = naira_to_kobo(request.form.get("reward", "0"))
        if not title:
            raise ValueError()
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO sponsored_tasks
                (title, description, reward_kobo, sponsor_name)
            VALUES (%s, %s, %s, %s)
        """, (title, description, reward, sponsor))''',
'''    sponsor = request.form.get("sponsor_name", "").strip()
    task_link = request.form.get("task_link", "").strip()

    try:
        reward = naira_to_kobo(request.form.get("reward", "0"))
        if not title or not task_link:
            raise ValueError()
        conn = get_db()
        cur = conn.cursor()
        cur.execute("ALTER TABLE sponsored_tasks ADD COLUMN IF NOT EXISTS task_link TEXT")
        cur.execute("""
            INSERT INTO sponsored_tasks
                (title, description, reward_kobo, sponsor_name, task_link)
            VALUES (%s, %s, %s, %s, %s)
        """, (title, description, reward, sponsor, task_link))''',
"sponsored task creation"
)

# Add a separate member submission route.
anchor = '''@app.route("/tap-earn/tap", methods=["POST"])'''

route = '''@app.route("/sponsored-tasks/<int:task_id>/submit", methods=["POST"])
def submit_sponsored_task(task_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    external_username = request.form.get("external_username", "").strip()
    if not external_username or len(external_username) > 120:
        flash("Enter a valid username from the task website.")
        return redirect(url_for("feature_page", feature="tasks"))

    conn = get_db()
    cur = conn.cursor()
    try:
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
            SELECT id FROM sponsored_tasks
            WHERE id=%s AND status='active'
        """, (task_id,))
        if not cur.fetchone():
            conn.rollback()
            flash("This sponsored task is no longer available.")
            return redirect(url_for("feature_page", feature="tasks"))

        cur.execute("""
            INSERT INTO sponsored_task_submissions
                (sponsored_task_id, user_id, external_username)
            VALUES (%s, %s, %s)
            ON CONFLICT (sponsored_task_id, user_id) DO UPDATE
            SET external_username=EXCLUDED.external_username,
                status='pending', submitted_at=CURRENT_TIMESTAMP,
                reviewed_at=NULL, credited_points=0
            WHERE sponsored_task_submissions.status='rejected'
            RETURNING id
        """, (task_id, session["user_id"], external_username))
        result = cur.fetchone()
        conn.commit()
        flash("Sponsored task submitted for Admin approval." if result else
              "You already have a pending or approved submission.")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("feature_page", feature="tasks"))


@app.route("/admin/sponsored-submissions/<int:submission_id>/review", methods=["POST"])
@admin_required
def review_sponsored_submission(submission_id):
    verify_admin_csrf()
    action = request.form.get("action", "").strip().lower()
    if action not in ("approve", "reject"):
        abort(400)

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT s.user_id, s.status, u.membership
            FROM sponsored_task_submissions s
            JOIN users u ON u.id=s.user_id
            WHERE s.id=%s
            FOR UPDATE OF s, u
        """, (submission_id,))
        row = cur.fetchone()

        if not row or row[1] != "pending":
            conn.rollback()
            flash("Sponsored submission already reviewed or not found.", "error")
        else:
            user_id, status, membership = row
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
            flash("Sponsored task approved and coins credited." if action == "approve"
                  else "Sponsored task submission rejected.", "success")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("admin_dashboard") + "#sponsored")


@app.route("/tap-earn/tap", methods=["POST"])'''

replace_once(anchor, route, "sponsored submission routes")

# Load sponsored submissions for the Admin dashboard.
anchor = '''    sponsored = cur.fetchall()

    cur.close()'''

replacement = '''    sponsored = cur.fetchall()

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
        SELECT s.id, u.username, t.title, s.external_username,
               s.submitted_at, s.status
        FROM sponsored_task_submissions s
        JOIN users u ON u.id=s.user_id
        JOIN sponsored_tasks t ON t.id=s.sponsored_task_id
        ORDER BY s.id DESC LIMIT 200
    """)
    sponsored_submissions = cur.fetchall()

    cur.close()'''

replace_once(anchor, replacement, "Admin sponsored submissions query")

replace_once(
'''        sponsored=sponsored,
        csrf_token=admin_csrf()''',
'''        sponsored=sponsored,
        sponsored_submissions=sponsored_submissions,
        csrf_token=admin_csrf()''',
"Admin dashboard template variables"
)

app.write_text(s)
print("Sponsored task backend updated.")
