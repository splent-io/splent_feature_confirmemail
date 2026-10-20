"""The confirmation link reaches the person and opens the account.

confirmemail called a mail API that mail no longer offers and swallowed the
error, so no link was ever sent and every local account stayed inactive.
Opening a link twice crashed, and a bad link sent the person to a page that
does not exist.
"""

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_auth.services import user_registered
from splent_io.splent_feature_confirmemail.services import ConfirmemailService


class _Mail:
    """Stands in for mail's MailService and keeps what it is asked to send."""

    sent = []

    def send(self, to, subject, body, reply_to=None):
        _Mail.sent.append((to, subject, body))
        return True


@pytest.fixture
def mail(test_client, monkeypatch):
    _Mail.sent = []
    monkeypatch.setitem(test_client.application.splent_services, "MailService", _Mail)
    return _Mail.sent


def _account(test_client, email, active):
    with test_client.application.app_context():
        user = UserRepository().create(
            email=email, password="analytical", active=active
        )
        return user.id


def _token(test_client, email):
    with test_client.application.test_request_context():
        return ConfirmemailService().get_token_from_email(email)


def _is_active(test_client, user_id):
    with test_client.application.app_context():
        return db.session.get(User, user_id).active


def test_registering_mails_the_link(test_client, mail):
    with test_client.application.test_request_context():
        user = UserRepository().create(
            email="ada@example.com", password="analytical", active=False
        )
        user_registered.send(test_client.application, user=user)

    [(to, subject, body)] = mail
    assert to == "ada@example.com"
    assert "/confirm_user/" in body


def test_the_link_opens_the_account(test_client, mail):
    user_id = _account(test_client, "grace@example.com", active=False)

    response = test_client.get(
        f"/confirm_user/{_token(test_client, 'grace@example.com')}"
    )

    assert response.status_code == 302
    assert _is_active(test_client, user_id) is True


def test_opening_the_link_twice_is_not_an_error(test_client, mail):
    _account(test_client, "linus@example.com", active=False)
    link = f"/confirm_user/{_token(test_client, 'linus@example.com')}"

    test_client.get(link)
    test_client.get("/logout")
    response = test_client.get(link)

    assert response.status_code == 302


def test_a_bad_link_goes_to_the_login_page(test_client, mail):
    response = test_client.get("/confirm_user/not-a-token")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
