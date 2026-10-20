from flask import current_app, url_for
from itsdangerous import (
    BadTimeSignature,
    SignatureExpired,
    URLSafeTimedSerializer,
)

from splent_framework.services.BaseService import BaseService
from splent_framework.services.service_locator import service_proxy

from splent_io.splent_feature_confirmemail.repositories import ConfirmemailRepository


class ConfirmemailService(BaseService):
    def __init__(self):
        super().__init__(ConfirmemailRepository())
        self.repository = ConfirmemailRepository()

    def get_serializer(self):
        return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])

    def get_token_from_email(self, email):
        s = self.get_serializer()
        return s.dumps(email, salt=current_app.config["CONFIRM_EMAIL_SALT"])

    def send_confirmation_email(self, user_email):
        """Mail the confirmation link. Returns whether the mail went out."""
        token = self.get_token_from_email(user_email)
        url = url_for("confirmemail.confirm_user", token=token, _external=True)
        body = (
            "Please confirm your email address by opening this link:\n\n"
            f"{url}\n\n"
            "If you did not create an account, ignore this message."
        )
        return service_proxy("MailService").send(
            user_email, "Please confirm your email", body
        )

    def confirm_user_with_token(self, token):
        s = self.get_serializer()
        try:
            email = s.loads(
                token,
                salt=current_app.config["CONFIRM_EMAIL_SALT"],
                max_age=current_app.config["CONFIRM_EMAIL_TOKEN_MAX_AGE"],
            )
        except SignatureExpired:
            raise Exception("The confirmation link has expired.")
        except BadTimeSignature:
            raise Exception("The confirmation link has been tampered with.")

        # Import AuthenticationService inside the method to avoid circular imports
        from splent_io.splent_feature_auth.services import AuthenticationService

        auth = AuthenticationService()
        user = auth.get_by_email(email, active=False) or auth.get_by_email(
            email, active=True
        )
        if user is None:
            raise Exception("The confirmation link is not valid.")
        # Opening the link twice is not an error: the account stays active.
        if not user.active:
            user.active = True
            self.repository.session.commit()
        return user
