from flask import abort, flash, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user

from splent_io.splent_feature_auth.tokens import (
    EMAIL_CHANGE,
    EMAIL_CONFIRM,
    keep_token_private,
)
from splent_io.splent_feature_confirmemail import confirmemail_bp
from splent_io.splent_feature_confirmemail.forms import ConfirmForm
from splent_io.splent_feature_confirmemail.errors import ConfirmationNotSaved
from splent_io.splent_feature_confirmemail.services import (
    TAKEN,
    VALID,
    ConfirmemailService,
)

confirmemail_service = ConfirmemailService()


def N_(message: str) -> str:
    """Mark a message for the catalog (pybabel reads N_). It is translated
    where it is shown, so the constant stays the English text."""
    return message


# The same answer whether or not the address has an account waiting, so the
# page tells nobody which addresses are registered.
RESENT = N_(
    "If that address has an account waiting for its confirmation, a new link "
    "is on its way."
)
CONFIRMED = N_("Your address is confirmed. You can log in now.")
MOVED = N_(
    "Your account now uses its new address. Every session that was open was "
    "closed, so log in again with it."
)


def _back() -> str:
    return url_for("auth.login")


def _link_no_longer_works(state: str, change: bool = False, token: str = ""):
    """The page a stale link lands on: why, and how to get a new one. Never
    a 404 or a 500, for the links mailed before confirmemail used auth's
    tokens too. An address change dropped because another account took the
    address says so (TAKEN)."""
    if change and token and confirmemail_service.address_taken(token):
        state = TAKEN
    return (
        render_template("confirmemail/link_invalid.html", state=state, change=change),
        410,
    )


def _try_again(template_args: dict, error: ConfirmationNotSaved):
    """The page with the button again, saying the database did not take it
    and the link still works: 503, never the driver's message."""
    flash(str(error), "danger")
    return render_template("confirmemail/confirm.html", **template_args), 503


@confirmemail_bp.after_request
def _keep_the_link_to_this_page(response):
    """A page whose address carries a token sends it nowhere else: no
    Referer to what it loads, no copy in a cache, and no script of another
    site to read it (auth's keep_token_private)."""
    if request.endpoint in (
        "confirmemail.confirm_user",
        "confirmemail.confirm_email_change",
    ):
        keep_token_private(response)
    return response


@confirmemail_bp.route("/confirmemail", methods=["GET", "POST"])
def index():
    """Ask for a new confirmation link."""
    if request.method == "POST":
        if not ConfirmForm().validate_on_submit():
            abort(400)
        confirmemail_service.resend(request.form.get("email", ""))
        flash(_(RESENT), "info")
        return redirect(_back())
    return render_template("confirmemail/resend.html", form=ConfirmForm())


@confirmemail_bp.route("/confirm_user/<token>", methods=["GET", "POST"])
def confirm_user(token):
    """The link in the confirmation mail.

    The GET only shows a button, so a mail scanner that opens every link
    confirms nothing. The POST spends the link and marks the address
    confirmed. Nobody is signed in by it, and an account an administrator
    switched off stays off.
    """
    state = confirmemail_service.link_state(token, EMAIL_CONFIRM)
    if state != VALID:
        return _link_no_longer_works(state)
    form = ConfirmForm()
    page = dict(
        form=form,
        heading=_("Confirm your email address"),
        text=_("Press the button to confirm that this address is yours."),
        button=_("Confirm my address"),
    )
    if request.method == "POST":
        if not form.validate_on_submit():
            abort(400)
        try:
            confirmed = confirmemail_service.confirm(token)
        except ConfirmationNotSaved as error:
            return _try_again(page, error)
        if confirmed is None:
            return _link_no_longer_works(
                confirmemail_service.link_state(token, EMAIL_CONFIRM)
            )
        flash(_(CONFIRMED), "success")
        return redirect(_back())
    return render_template("confirmemail/confirm.html", **page)


@confirmemail_bp.route("/confirm_email_change/<token>", methods=["GET", "POST"])
def confirm_email_change(token):
    """The link mailed to the new address of an account that asked to move.

    The same page with a button. The POST moves the account to the address
    the link went to, marks it confirmed, ends every session of the account
    and tells the address it had.
    """
    state = confirmemail_service.link_state(token, EMAIL_CHANGE)
    if state != VALID:
        return _link_no_longer_works(state, change=True, token=token)
    form = ConfirmForm()
    page = dict(
        form=form,
        heading=_("Confirm your new email address"),
        text=_("Press the button to move your account to this address."),
        button=_("Use this address"),
    )
    if request.method == "POST":
        if not form.validate_on_submit():
            abort(400)
        try:
            moved = confirmemail_service.confirm_email_change(token)
        except ConfirmationNotSaved as error:
            return _try_again(page, error)
        if moved is None:
            return _link_no_longer_works(
                confirmemail_service.link_state(token, EMAIL_CHANGE),
                change=True,
                token=token,
            )
        flash(_(MOVED), "success")
        if current_user.is_authenticated:
            # Its session carried the old version, so it is over too.
            from splent_io.splent_feature_auth.routes import end_session

            end_session()
        return redirect(_back())
    return render_template("confirmemail/confirm.html", **page)
