from __future__ import annotations

from flask import Blueprint, render_template, request
from flask_login import login_required

from app.content.lead.expense_calendar_service import build_expense_calendar_view
from app.utils.main_scripts import get_userid, get_username

_expense_calendar = Blueprint("expense_calendar", __name__)


@_expense_calendar.route("/calendar/mockup")
@login_required
def expense_calendar_mockup():
    """Renders the expense calendar mockup in one of the supported layouts."""
    user_id = get_userid()
    page = build_expense_calendar_view(
        layout=request.args.get("layout"),
        user_id=user_id,
    )

    return render_template(
        "expense_calendar.html",
        username=get_username(),
        userID=user_id,
        page=page,
    )
