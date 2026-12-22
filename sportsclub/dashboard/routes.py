"""Admin Dashboard: key numbers, member and trainer lists, simple reports."""
from datetime import date, datetime, timedelta

from flask import render_template

from ..db import get_db
from . import bp

LIST_LENGTH = 5
ENDING_SOON_DAYS = 14


@bp.get("/")
def index():
    db = get_db()
    today = date.today().isoformat()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    totals = db.execute(
        """SELECT
               (SELECT COUNT(*) FROM members) AS members,
               (SELECT COUNT(*) FROM memberships WHERE end_date >= :today) AS active,
               (SELECT COUNT(*) FROM memberships WHERE end_date < :today) AS expired,
               (SELECT COUNT(*) FROM trainers) AS trainers,
               (SELECT COUNT(*) FROM training_sessions
                 WHERE status = 'Scheduled'
                   AND session_date || ' ' || end_time > :now) AS upcoming""",
        {"today": today, "now": now},
    ).fetchone()

    members = db.execute(
        """SELECT m.id, m.full_name, m.joined_on, ms.end_date
           FROM members m LEFT JOIN memberships ms ON ms.member_id = m.id
           ORDER BY m.id DESC LIMIT ?""",
        (LIST_LENGTH,),
    ).fetchall()
    trainers = db.execute(
        "SELECT id, full_name, specialty FROM trainers ORDER BY id DESC LIMIT ?", (LIST_LENGTH,)
    ).fetchall()
    next_sessions = db.execute(
        """SELECT s.*, t.full_name AS trainer_name
           FROM training_sessions s LEFT JOIN trainers t ON t.id = s.trainer_id
           WHERE s.status = 'Scheduled' AND s.session_date || ' ' || s.end_time > ?
           ORDER BY s.session_date, s.start_time LIMIT ?""",
        (now, LIST_LENGTH),
    ).fetchall()

    plan_report = db.execute(
        """SELECT p.name,
                  COUNT(CASE WHEN ms.end_date >= :today THEN 1 END) AS active,
                  COUNT(CASE WHEN ms.end_date < :today THEN 1 END) AS expired
           FROM membership_plans p LEFT JOIN memberships ms ON ms.plan_id = p.id
           GROUP BY p.id ORDER BY p.duration_days, p.name COLLATE NOCASE""",
        {"today": today},
    ).fetchall()
    session_report = db.execute(
        """SELECT COALESCE(t.full_name, 'No trainer assigned') AS name,
                  COUNT(CASE WHEN s.status = 'Scheduled' THEN 1 END) AS scheduled,
                  COUNT(CASE WHEN s.status = 'Cancelled' THEN 1 END) AS cancelled
           FROM training_sessions s LEFT JOIN trainers t ON t.id = s.trainer_id
           GROUP BY s.trainer_id ORDER BY s.trainer_id IS NULL, name COLLATE NOCASE"""
    ).fetchall()
    ending_soon = db.execute(
        """SELECT ms.id, ms.end_date, m.full_name
           FROM memberships ms JOIN members m ON m.id = ms.member_id
           WHERE ms.end_date BETWEEN ? AND ? ORDER BY ms.end_date""",
        (today, (date.today() + timedelta(days=ENDING_SOON_DAYS)).isoformat()),
    ).fetchall()

    return render_template(
        "dashboard/index.html",
        totals=totals, members=members, trainers=trainers, next_sessions=next_sessions,
        plan_report=plan_report, session_report=session_report,
        ending_soon=ending_soon, ending_soon_days=ENDING_SOON_DAYS,
    )
