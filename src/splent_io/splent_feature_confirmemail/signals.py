"""
Signal handlers for the confirmemail feature.

Connects to auth's user_registered signal to send a confirmation email
when a new user signs up.
"""

from flask import current_app

from splent_io.splent_feature_auth.services import user_registered
from splent_io.splent_feature_confirmemail.services import ConfirmemailService


@user_registered.connect
def on_user_registered(sender, user, **kwargs):
    """Send confirmation email when a new user registers."""
    try:
        sent = ConfirmemailService().send_confirmation_email(user.email)
    except Exception:
        # Registration must not fail because of the mail, but the account
        # cannot be used until this link arrives, so it is never silent.
        current_app.logger.exception(
            "confirmemail: could not send the confirmation to %s", user.email
        )
        return
    if not sent:
        current_app.logger.warning(
            "confirmemail: the confirmation to %s was not sent", user.email
        )
