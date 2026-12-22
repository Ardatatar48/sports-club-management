"""Membership Management: plans, giving a membership, and renewal."""
import math
import sqlite3
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from .. import validation
from ..db import get_db
from . import bp
from .rules import PERIOD_DAYS, first_end_date, renewed_end_date


def get_plans():
    return get_db().execute(
        "SELECT * FROM membership_plans ORDER BY duration_days, name COLLATE NOCASE"
    ).fetchall()


def chosen_plan(errors):
    plan = get_db().execute(
        "SELECT * FROM membership_plans WHERE id = ?", (request.form.get("plan_id", type=int),)
    ).fetchone()
    if plan is None:
        errors["plan_id"] = "Choose a plan from the list."
    return plan


@bp.get("/")
def index():
    memberships = get_db().execute(
        """SELECT ms.*, m.full_name, p.name AS plan_name
           FROM memberships ms
           JOIN members m ON m.id = ms.member_id
           JOIN membership_plans p ON p.id = ms.plan_id
           ORDER BY ms.end_date, m.full_name COLLATE NOCASE"""
    ).fetchall()
    return render_template("memberships/index.html", memberships=memberships, plans=get_plans())


@bp.route("/plans/create", methods=("GET", "POST"))
def create_plan():
    values, errors = {}, {}
    if request.method == "POST":
        values = {
            "name": validation.text(request.form, "name", "Plan name", errors),
            "period": request.form.get("period", ""),
            "price": request.form.get("price", "").strip(),
        }
        if values["period"] not in PERIOD_DAYS:
            errors["period"] = "Choose Monthly, 3-Month or Yearly."
        try:
            price = float(values["price"])
        except ValueError:
            price = -1
        if not (math.isfinite(price) and price >= 0):
            errors["price"] = "Enter a price of 0 or more."
        if not errors:
            db = get_db()
            try:
                db.execute(
                    """INSERT INTO membership_plans (name, period, duration_days, price)
                       VALUES (?, ?, ?, ?)""",
                    (values["name"], values["period"], PERIOD_DAYS[values["period"]], price),
                )
                db.commit()
            except sqlite3.IntegrityError:
                errors["name"] = "There is already a plan with this name."
            else:
                flash(f"{values['name']} plan is created.", "success")
                return redirect(url_for("memberships.index"))
    return render_template(
        "memberships/plan_form.html", values=values, errors=errors, periods=PERIOD_DAYS
    )


@bp.route("/give", methods=("GET", "POST"))
def give():
    db = get_db()
    today = date.today().isoformat()
    errors = {}
    values = {"member_id": request.args.get("member_id", type=int), "start_date": today}
    if request.method == "POST":
        values = {
            "member_id": request.form.get("member_id", type=int),
            "plan_id": request.form.get("plan_id", type=int),
            "start_date": validation.iso_date(request.form, "start_date", "Start date", errors),
        }
        member = db.execute(
            "SELECT * FROM members WHERE id = ?", (values["member_id"],)
        ).fetchone()
        if member is None:
            errors["member_id"] = "Choose a member from the list."
        plan = chosen_plan(errors)
        if values["start_date"] and values["start_date"] > today:
            errors["start_date"] = "Start date cannot be in the future."
        if not errors:
            end_date = first_end_date(values["start_date"], plan["duration_days"])
            try:
                db.execute(
                    """INSERT INTO memberships (member_id, plan_id, start_date, end_date)
                       VALUES (?, ?, ?, ?)""",
                    (member["id"], plan["id"], values["start_date"], end_date),
                )
                db.commit()
            except sqlite3.IntegrityError:
                errors["member_id"] = "This member already has a membership. Renew it instead."
            else:
                flash(f"{member['full_name']} now has the {plan['name']} plan.", "success")
                return redirect(url_for("members.view", member_id=member["id"]))

    members = db.execute(
        """SELECT id, full_name, email FROM members
           WHERE id NOT IN (SELECT member_id FROM memberships)
           ORDER BY full_name COLLATE NOCASE"""
    ).fetchall()
    return render_template(
        "memberships/give.html",
        members=members, plans=get_plans(), values=values, errors=errors, today=today,
    )


@bp.route("/<int:membership_id>/renew", methods=("GET", "POST"))
def renew(membership_id):
    db = get_db()
    membership = db.execute(
        """SELECT ms.*, m.full_name, p.name AS plan_name
           FROM memberships ms
           JOIN members m ON m.id = ms.member_id
           JOIN membership_plans p ON p.id = ms.plan_id
           WHERE ms.id = ?""",
        (membership_id,),
    ).fetchone()
    if membership is None:
        abort(404)

    errors = {}
    if request.method == "POST":
        plan = chosen_plan(errors)
        if not errors:
            end_date = renewed_end_date(membership["end_date"], plan["duration_days"])
            db.execute(
                "UPDATE memberships SET plan_id = ?, end_date = ? WHERE id = ?",
                (plan["id"], end_date, membership_id),
            )
            db.commit()
            flash(f"{membership['full_name']}'s membership is renewed.", "success")
            return redirect(url_for("members.view", member_id=membership["member_id"]))

    options = [
        (plan, renewed_end_date(membership["end_date"], plan["duration_days"]))
        for plan in get_plans()
    ]
    return render_template(
        "memberships/renew.html", membership=membership, options=options, errors=errors
    )
