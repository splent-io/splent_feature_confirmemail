"""Moving an account to another address, through the link mailed to it.

auth's My account asks for the password and keeps the new address pending;
confirmemail mails the new address a link and tells the old one. The link is
a page with a button, and the POST moves the account, confirms the address,
ends every session and tells the old address it happened.
"""

import re

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User

EMAIL = "ada@example.com"
NEW = "countess@example.com"
PASSWORD = "analytical-engine"


class _Mail:
    sent = []

    def send(self, to, subject, body, reply_to=None):
        _Mail.sent.append((to, subject, body))
        return True


@pytest.fixture
def mail(test_client, monkeypatch):
    _Mail.sent = []
    monkeypatch.setitem(test_client.application.splent_services, "MailService", _Mail)
    return _Mail.sent


@pytest.fixture
def browser(test_client, test_app, mail):
    """A browser of its own, signed in. The fixture's client is never used
    for requests: it keeps an app context open, where Flask-Login caches
    whoever it signed in."""
    with test_app.app_context():
        db.session.add(User(email=EMAIL, password=PASSWORD))
        db.session.commit()
    client = test_app.test_client()
    client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    return client


def _ask(browser):
    return browser.post("/account", data={"email": NEW, "current_password": PASSWORD})


def _link(mail):
    [body] = [b for to, _s, b in mail if to == NEW]
    return re.search(r"(/confirm_email_change/\S+)", body).group(1)


def _account(test_app):
    with test_app.app_context():
        return db.session.query(User).one()


def test_asking_mails_the_new_address_and_tells_the_old(browser, test_app, mail):
    _ask(browser)

    assert sorted(to for to, _s, _b in mail) == sorted([NEW, EMAIL])
    [notice] = [b for to, _s, b in mail if to == EMAIL]
    assert NEW in notice
    assert "/confirm_email_change/" not in notice
    user = _account(test_app)
    assert (user.email, user.pending_email) == (EMAIL, NEW)


def test_the_link_shows_a_button_and_moves_nothing_on_its_own(browser, test_app, mail):
    _ask(browser)

    page = browser.get(_link(mail))

    assert page.status_code == 200
    assert b'method="post"' in page.data
    assert page.headers["Referrer-Policy"] == "no-referrer"
    assert _account(test_app).email == EMAIL


def test_the_button_moves_the_account_and_ends_its_sessions(browser, test_app, mail):
    _ask(browser)
    link = _link(mail)
    mail.clear()

    response = browser.post(link)

    assert response.status_code == 302
    user = _account(test_app)
    assert (user.email, user.pending_email) == (NEW, None)
    assert user.email_verified_at is not None
    assert browser.get("/account").status_code == 302
    # The old address hears that it happened.
    assert [to for to, _s, _b in mail] == [EMAIL]
    # The new address signs in; the old one no longer does.
    fresh = test_app.test_client()
    fresh.post("/login", data={"email": EMAIL, "password": PASSWORD})
    assert fresh.get("/account").status_code == 302
    fresh.post("/login", data={"email": NEW, "password": PASSWORD})
    assert fresh.get("/account").status_code == 200


def test_the_link_works_once(browser, test_app, mail):
    _ask(browser)
    link = _link(mail)
    browser.post(link)

    again = test_app.test_client().post(link)

    assert again.status_code == 410
    assert b'data-link-state="used"' in again.data


def test_a_bad_link_is_a_page_not_an_error(test_client, test_app, mail):
    client = test_app.test_client()
    assert client.get("/confirm_email_change/nope").status_code == 410
    assert client.post("/confirm_email_change/nope").status_code == 410


# ── What the page says when the change cannot be made (ID-15) ────────────────


def _another_account_takes(test_app, address):
    with test_app.app_context():
        db.session.add(User(email=address, password=PASSWORD))
        db.session.commit()


def test_an_address_another_account_took_meanwhile_is_said(browser, test_app, mail):
    _ask(browser)
    link = _link(mail)
    _another_account_takes(test_app, NEW)

    response = test_app.test_client().post(link)

    assert response.status_code == 410
    assert b'data-link-state="taken"' in response.data
    with test_app.app_context():
        ada = db.session.query(User).filter_by(email=EMAIL).one()
        assert (ada.email, ada.pending_email) == (EMAIL, None)


def test_the_link_says_so_when_opened_again_too(browser, test_app, mail):
    _ask(browser)
    link = _link(mail)
    _another_account_takes(test_app, NEW)
    test_app.test_client().post(link)

    page = test_app.test_client().get(link)

    assert b'data-link-state="taken"' in page.data


def test_a_change_the_database_refuses_asks_to_try_again(
    browser, test_app, mail, monkeypatch
):
    from sqlalchemy.exc import OperationalError

    from splent_io.splent_feature_auth.services import AuthenticationService

    _ask(browser)
    link = _link(mail)

    def refuse(self, token):
        raise OperationalError("UPDATE user", {}, Exception("server has gone away"))

    monkeypatch.setattr(
        AuthenticationService, "confirm_email_change_with_token", refuse
    )
    reader = test_app.test_client()
    with reader.session_transaction() as session:
        session["locale"] = "en"

    response = reader.post(link)

    assert response.status_code == 503
    assert b"could not be confirmed right now" in response.data
    assert b"gone away" not in response.data
    assert _account(test_app).pending_email == NEW
