from datetime import timedelta

from flask import current_app
from flask_babel import gettext as _
from sqlalchemy.exc import SQLAlchemyError

from splent_framework.services.BaseService import BaseService
from splent_framework.services.service_locator import get_all_services, service_proxy
from splent_framework.urls import external_url_for

from splent_io.splent_feature_auth.models import utcnow
from splent_io.splent_feature_auth.tokens import (
    EMAIL_CHANGE,
    EMAIL_CONFIRM,
    OneTimeTokenService,
)
from splent_io.splent_feature_confirmemail.config import (
    DEFAULT_RESEND_SECONDS,
    DEFAULT_TOKEN_MAX_AGE,
)
from splent_io.splent_feature_confirmemail.errors import ConfirmationNotSaved

#: What a link can be when it is opened.
VALID, USED, EXPIRED, UNKNOWN = "valid", "used", "expired", "unknown"
#: An address change link whose address another account took meanwhile.
TAKEN = "taken"

# Through the locator, so a feature that refines AuthenticationService is
# the one that changes the account.
authentication_service = service_proxy("AuthenticationService")


class ConfirmemailService(BaseService):
    """The links that prove an address belongs to its account.

    A link carries one of auth's one-time tokens (auth 1.22): 32 random
    bytes, of which auth keeps the digest, the account, the address the link
    went to and its expiry. Following it is a page with a button, and the
    POST spends the token in the transaction that marks the address
    confirmed (AuthenticationService.confirm_email_with_token), so a mail
    scanner that opens the link confirms nothing and a link works once.

    Confirming never signs anyone in and never switches on an account an
    administrator switched off. auth registers this service's name
    (EMAIL_CONFIRMATION_SERVICE) as the sign that addresses are confirmed,
    and calls send_confirmation and send_email_change.
    """

    def __init__(self):
        # No repository: the feature keeps no table, and every row it
        # touches is auth's (the account, its one-time tokens).
        super().__init__(None)

    @staticmethod
    def max_age() -> int:
        return int(
            current_app.config.get("CONFIRM_EMAIL_TOKEN_MAX_AGE")
            or DEFAULT_TOKEN_MAX_AGE
        )

    @staticmethod
    def resend_seconds() -> int:
        return int(
            current_app.config.get("CONFIRM_EMAIL_RESEND_SECONDS")
            or DEFAULT_RESEND_SECONDS
        )

    @staticmethod
    def _hours() -> int:
        return max(ConfirmemailService.max_age() // 3600, 1)

    # ── Confirming the address an account was opened with ─────────────────

    def send_confirmation(self, user, *, wait: bool = False) -> bool:
        """Mail ``user`` a link that confirms its address. Returns whether a
        mail went.

        Nothing for an account whose address is confirmed already, one
        without an address, or one switched off. With ``wait``, nothing
        either when the account was sent one less than
        CONFIRM_EMAIL_RESEND_SECONDS ago, so asking again and again sends
        one mail.

        An account carried over from an older site (auth's
        User.is_legacy_unconfirmed) did not just sign up, so its mail says
        why it is asked: auth mails it at its first sign-in here, and the
        page that holds back what needs a confirmed address mails it again
        on request.
        """
        if user is None or not user.email or user.is_email_verified or user.is_disabled:
            return False
        tokens = OneTimeTokenService()
        if wait and self._sent_lately(tokens, user, EMAIL_CONFIRM):
            return False
        token = tokens.issue(user, EMAIL_CONFIRM, self.max_age(), target=user.email)
        url = external_url_for("confirmemail.confirm_user", token=token)
        if getattr(user, "is_legacy_unconfirmed", False):
            body = _(
                "Your account came with you from the previous version of this "
                "site, which never confirmed email addresses. Please confirm "
                "that this address is yours by opening this link and pressing "
                "the button on the page:\n\n%(link)s\n\n"
                "The link works once, for %(hours)s hours. Until you follow "
                "it, you can sign in and use the site, but changing your "
                "address, connecting other accounts, creating tokens that can "
                "write and publishing wait. If you never had an account here, "
                "ignore this message.",
                link=url,
                hours=self._hours(),
            )
        else:
            body = _(
                "Please confirm your email address by opening this link and "
                "pressing the button on the page:\n\n%(link)s\n\n"
                "The link works once, for %(hours)s hours. If you did not "
                "create an account, ignore this message.",
                link=url,
                hours=self._hours(),
            )
        return self._mail(user.email, _("Please confirm your email"), body)

    def send_confirmation_email(self, user_email) -> bool:
        """Deprecated: send_confirmation(user). Kept one minor for the code
        that passed an address."""
        return self.send_confirmation(authentication_service.find_by_email(user_email))

    def resend(self, email: str) -> None:
        """A new link for the account with ``email``, when it waits for one.

        Answers nothing either way, so the page that asks tells nobody
        whether an address has an account.
        """
        try:
            self.send_confirmation(
                authentication_service.find_by_email(email), wait=True
            )
        except Exception:
            current_app.logger.exception("confirmemail: could not send a new link")

    def confirm(self, token: str):
        """Confirm the address the link went to. The account, or None when
        the link cannot be used any more. ConfirmationNotSaved when the
        database refused it: the link is still good."""
        try:
            return authentication_service.confirm_email_with_token(token)
        except SQLAlchemyError as exc:
            current_app.logger.exception("confirmemail: could not save a confirmation")
            raise ConfirmationNotSaved() from exc

    # ── Moving an account to another address ──────────────────────────────

    def send_email_change(self, user, old_email: str | None = None) -> bool:
        """Mail the link that moves ``user`` to ``user.pending_email``, and
        tell the address it has that someone asked to move it.

        auth calls this once My account has stored the new address as
        pending. The account keeps signing in with its address until the
        link is followed.
        """
        new = user.pending_email
        if not new:
            return False
        token = OneTimeTokenService().issue(
            user, EMAIL_CHANGE, self.max_age(), target=new
        )
        url = external_url_for("confirmemail.confirm_email_change", token=token)
        sent = self._mail(
            new,
            _("Confirm your new email address"),
            _(
                "Someone signed in to an account and asked to move it to this "
                "address. If it was you, open this link and press the button "
                "on the page to confirm it:\n\n%(link)s\n\n"
                "The link works once, for %(hours)s hours. If it was not you, "
                "ignore this message: nothing changes without it.",
                link=url,
                hours=self._hours(),
            ),
        )
        old = old_email or user.email
        if old and old != new:
            self._mail(
                old,
                _("Your account's email address is being changed"),
                _(
                    "Someone signed in to your account and asked to move it to "
                    "%(new)s. Nothing changes until that address confirms it. "
                    "If it was not you, sign in, change your password at once "
                    "and contact the site's team.",
                    new=new,
                ),
            )
        return sent

    def confirm_email_change(self, token: str):
        """Move the account to the address the link went to, and tell the
        address it had. The account, or None when the link cannot be used
        any more (followed, expired, replaced by a newer change, or the
        address was taken meanwhile)."""
        try:
            result = authentication_service.confirm_email_change_with_token(token)
        except SQLAlchemyError as exc:
            current_app.logger.exception(
                "confirmemail: could not save an address change"
            )
            raise ConfirmationNotSaved() from exc
        if result is None:
            return None
        user, old = result
        if old:
            self._mail(
                old,
                _("Your account's email address was changed"),
                _(
                    "Your account now signs in with %(new)s instead of this "
                    "address, and every session that was open was closed. If "
                    "it was not you, contact the site's team at once.",
                    new=user.email,
                ),
            )
        return user

    # ── What a link is ────────────────────────────────────────────────────

    @staticmethod
    def link_state(token: str, purpose: str = EMAIL_CONFIRM) -> str:
        stored = OneTimeTokenService().lookup(token, purpose)
        if stored is None:
            return UNKNOWN
        if stored.is_used:
            return USED
        if stored.is_expired():
            return EXPIRED
        return VALID

    @staticmethod
    def address_taken(token: str) -> bool:
        """Whether the address an address change link went to belongs to
        another account now: the change was dropped, and the account kept
        the address it had (auth's confirm_email_change_with_token)."""
        stored = OneTimeTokenService().lookup(token, EMAIL_CHANGE)
        if stored is None or not stored.target:
            return False
        owner = authentication_service.find_by_email(stored.target)
        return owner is not None and owner.id != stored.user_id

    # ── Mail ──────────────────────────────────────────────────────────────

    def _sent_lately(self, tokens, user, purpose) -> bool:
        last = tokens.last_issued_at(user.id, purpose)
        return last is not None and utcnow() - last < timedelta(
            seconds=self.resend_seconds()
        )

    @staticmethod
    def _mail(to: str, subject: str, body: str) -> bool:
        if "MailService" not in get_all_services(current_app):
            current_app.logger.warning(
                "confirmemail: no MailService, so the mail to %s was not sent", to
            )
            return False
        return bool(service_proxy("MailService").send(to, subject, body))
