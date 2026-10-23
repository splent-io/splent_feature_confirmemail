"""
Signal handlers for the confirmemail feature.

Connects to auth's user_registered signal to send a confirmation email
when a new account's address is not confirmed yet.
"""

from flask import current_app

from splent_io.splent_feature_auth.signals import user_registered
from splent_io.splent_feature_confirmemail.services import ConfirmemailService


@user_registered.connect
def on_user_registered(sender, user, **kwargs):
    """Send the confirmation link to a new account whose address nobody has
    confirmed. A provider that vouched for the address (identities passes
    email_verified=True), or an account opened verified, gets none."""
    if kwargs.get("email_verified") is True or getattr(user, "email_verified_at", None):
        return
    try:
        sent = ConfirmemailService().send_confirmation(user)
    except Exception:
        # Registration must not fail because of the mail, but the account
        # cannot be used until this link arrives, so it is never silent.
        current_app.logger.exception(
            "confirmemail: could not send the confirmation to account %s", user.id
        )
        return
    if not sent:
        current_app.logger.warning(
            "confirmemail: the confirmation to account %s was not sent", user.id
        )
