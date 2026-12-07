from pathlib import Path

p = Path("app.py")
s = p.read_text()

old = '''    if feature == "tasks":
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
        cur.execute("""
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
        return render_template("tasks.html", tasks=member_tasks)
'''

new = '''    if feature == "tasks":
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
        cur.execute("""
            SELECT t.id, t.title, t.description, t.task_link,
                   COALESCE(t.reward_points,0), s.status, 'regular'::text
            FROM tasks t
            LEFT JOIN task_submissions s
              ON s.task_id=t.id AND s.user_id=%s
            WHERE t.status='active'

            UNION ALL

            SELECT st.id, st.title, st.description, st.task_link,
                   0::bigint, ss.status, 'sponsored'::text
            FROM sponsored_tasks st
            LEFT JOIN sponsored_task_submissions ss
              ON ss.sponsored_task_id=st.id AND ss.user_id=%s
            WHERE st.status='active'

            ORDER BY 2
        """, (session["user_id"], session["user_id"]))
        member_tasks = cur.fetchall()
        cur.execute("SELECT membership FROM users WHERE id=%s",
                    (session["user_id"],))
        membership_row = cur.fetchone()
        membership = membership_row[0] if membership_row else "Starter"
        conn.commit()
        cur.close()
        conn.close()
        return render_template(
            "tasks.html", tasks=member_tasks, membership=membership
        )
'''

if old not in s:
    raise SystemExit("Could not find Available Tasks block. No app.py changes saved.")
s = s.replace(old, new, 1)

old = '''def admin_create_sponsored():
    verify_admin_csrf()
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    sponsor = request.form.get("sponsor_name", "").strip()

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
        """, (title, description, reward, sponsor))
        conn.commit()
        cur.close()
        conn.close()
        flash("Sponsored task created successfully.", "success")
    except (ValueError, InvalidOperation):
        flash("Enter a valid title and positive reward.", "error")

    return redirect(url_for("admin_dashboard") + "#sponsored")
'''

new = '''def admin_create_sponsored():
    verify_admin_csrf()
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    sponsor = request.form.get("sponsor_name", "").strip()
    task_link = request.form.get("task_link", "").strip()

    try:
        reward = naira_to_kobo(request.form.get("reward", "0"))
        if not title or not task_link or reward <= 0:
            raise ValueError()

        conn = get_db()
        cur = conn.cursor()
        cur.execute("ALTER TABLE sponsored_tasks ADD COLUMN IF NOT EXISTS task_link TEXT")
        cur.execute("""
            INSERT INTO sponsored_tasks
            (title, description, reward_kobo, sponsor_name, task_link)
            VALUES (%s, %s, %s, %s, %s)
        """, (title, description, reward, sponsor, task_link))
        conn.commit()
        cur.close()
        conn.close()
        flash("Sponsored task created successfully.", "success")
    except (ValueError, InvalidOperation):
        flash("Enter a valid title, task link and positive reward.", "error")

    return redirect(url_for("admin_dashboard") + "#sponsored")
'''

if old not in s:
    raise SystemExit("Could not find sponsored creation route. No app.py changes saved.")
s = s.replace(old, new, 1)

anchor = '''@app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
'''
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
        return redirect(url_for("feature_page", feature="tasks"))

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


'''

if anchor not in s:
    raise SystemExit("Could not find Admin user-toggle route. No app.py changes saved.")
if "def submit_sponsored_task(" not in s:
    s = s.replace(anchor, route + anchor, 1)

old = '''    sponsored = cur.fetchall()

    cur.close()
'''
new = '''    sponsored = cur.fetchall()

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
'''
if old not in s:
    raise SystemExit("Could not find sponsored dashboard query. No app.py changes saved.")
s = s.replace(old, new, 1)

old = '''        sponsored=sponsored,
        csrf_token=admin_csrf()
'''
new = '''        sponsored=sponsored,
        sponsored_submissions=sponsored_submissions,
        csrf_token=admin_csrf()
'''
if old not in s:
    raise SystemExit("Could not find Admin template arguments. No app.py changes saved.")
s = s.replace(old, new, 1)

p.write_text(s)
print("Sponsored task backend updated.")
