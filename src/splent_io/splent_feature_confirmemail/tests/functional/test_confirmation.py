"""The confirmation link proves the address, once, by a button, and opens
nothing else.

confirmemail called a mail API that mail no longer offers and swallowed the
error, so no link was ever sent. Then the link was an address signed with a
fixed salt: opening it (a mail scanner does) confirmed the account and
signed whoever opened it in, it worked again and again until it expired,
it reopened an account an administrator had switched off, and a bad link
answered 500.

The link now carries one of auth's one-time tokens. The GET is a page with
a button; the POST spends the token, marks the address confirmed and ends
the account's sessions, signs nobody in and switches nothing on. A link
that no longer works lands on a page that offers a new one.
"""

import re
from datetime import timedelta

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import AuthToken, User, utcnow
from splent_io.splent_feature_auth.services import AuthenticationService
from splent_io.splent_feature_auth.signals import user_registered
from splent_io.splent_feature_auth.tokens import EMAIL_CONFIRM, OneTimeTokenService

PASSWORD = "analytical"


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
    # A product with confirmemail keeps unverified accounts out.
    monkeypatch.setitem(
        test_client.application.config, "AUTH_REQUIRE_VERIFIED_EMAIL", None
    )
    return _Mail.sent


def _signed_up(test_client, email):
    """An account opened by a sign-up, and the link it was mailed."""
    with test_client.application.test_request_context():
        user = AuthenticationService().create_user(
            email=email, password=PASSWORD, role="user"
        )
        return user.id


def _link(mail, to):
    [body] = [b for t, _s, b in mail if t == to]
    return re.search(r"(/confirm_user/\S+)", body).group(1)


def _account(test_client, user_id):
    with test_client.application.app_context():
        return db.session.get(User, user_id)


def _signed_in(test_client):
    with test_client.session_transaction() as sess:
        return bool(sess.get("_user_id"))


def test_signing_up_mails_the_link(test_client, mail):
    _signed_up(test_client, "ada@example.com")

    [(to, _subject, body)] = mail
    assert to == "ada@example.com"
    assert "/confirm_user/" in body


def test_an_address_a_provider_vouched_for_gets_no_link(test_client, mail):
    with test_client.application.test_request_context():
        user = AuthenticationService().create_user(
            email="grace@example.com", password=PASSWORD, email_verified=True
        )
        user_registered.send(test_client.application, user=user, email_verified=True)

    assert mail == []


def test_opening_the_link_confirms_nothing(test_client, mail):
    user_id = _signed_up(test_client, "ada@example.com")

    page = test_client.get(_link(mail, "ada@example.com"))

    assert page.status_code == 200
    assert b'method="post"' in page.data
    assert _account(test_client, user_id).email_verified_at is None


def test_the_button_confirms_and_signs_nobody_in(test_client, mail):
    user_id = _signed_up(test_client, "ada@example.com")
    before = _account(test_client, user_id).session_version

    response = test_client.post(_link(mail, "ada@example.com"))

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    account = _account(test_client, user_id)
    assert account.email_verified_at is not None
    assert account.active is True
    assert account.session_version == before + 1
    assert not _signed_in(test_client)


def test_the_link_works_once(test_client, mail):
    _signed_up(test_client, "ada@example.com")
    link = _link(mail, "ada@example.com")
    test_client.post(link)

    again = test_client.post(link)
    page = test_client.get(link)

    assert again.status_code == page.status_code == 410
    assert b'data-link-state="used"' in page.data
    assert b'action="/confirmemail"' in page.data


def test_a_switched_off_account_stays_off(test_client, mail):
    user_id = _signed_up(test_client, "ada@example.com")
    with test_client.application.app_context():
        db.session.get(User, user_id).disable()
        db.session.commit()

    test_client.post(_link(mail, "ada@example.com"))

    account = _account(test_client, user_id)
    assert account.disabled_at is not None
    assert account.active is False


@pytest.mark.parametrize("token", ["not-a-token", "a" * 300, "x.y.z"])
def test_a_bad_link_lands_on_a_page_never_an_error(test_client, mail, token):
    for response in (
        test_client.get(f"/confirm_user/{token}"),
        test_client.post(f"/confirm_user/{token}"),
    ):
        assert response.status_code == 410
        assert b'action="/confirmemail"' in response.data


def test_a_link_of_the_old_kind_lands_on_the_same_page(test_client, mail):
    """Mailed before confirmemail used auth's tokens: a signed address."""
    from itsdangerous import URLSafeTimedSerializer

    _signed_up(test_client, "ada@example.com")
    old = URLSafeTimedSerializer(test_client.application.config["SECRET_KEY"]).dumps(
        "ada@example.com", salt="sample_salt"
    )

    assert test_client.get(f"/confirm_user/{old}").status_code == 410


def test_an_expired_link_says_so(test_client, mail):
    _signed_up(test_client, "ada@example.com")
    with test_client.application.app_context():
        db.session.query(AuthToken).update(
            {"expires_at": utcnow() - timedelta(seconds=1)}
        )
        db.session.commit()

    page = test_client.get(_link(mail, "ada@example.com"))

    assert page.status_code == 410
    assert b'data-link-state="expired"' in page.data


def test_the_page_with_the_token_sends_it_nowhere(test_client, mail):
    _signed_up(test_client, "ada@example.com")

    page = test_client.get(_link(mail, "ada@example.com"))

    assert page.headers["Referrer-Policy"] == "no-referrer"
    assert "no-store" in page.headers["Cache-Control"]
    # No script of another site runs where the token is.
    assert "script-src 'self'" in page.headers.getlist("Content-Security-Policy")[-1]


# ── A new link ───────────────────────────────────────────────────────────────


def test_a_new_link_is_mailed_on_request_and_the_answer_says_nothing(test_client, mail):
    _signed_up(test_client, "ada@example.com")
    with test_client.application.app_context():
        db.session.query(AuthToken).update(
            {"created_at": utcnow() - timedelta(hours=1)}
        )
        db.session.commit()
    mail.clear()

    waiting = test_client.post("/confirmemail", data={"email": "ADA@example.com"})
    unknown = test_client.post("/confirmemail", data={"email": "nobody@example.com"})

    assert waiting.status_code == unknown.status_code == 302
    assert [to for to, _s, _b in mail] == ["ada@example.com"]


def test_asking_again_and_again_sends_one_link(test_client, mail):
    _signed_up(test_client, "ada@example.com")
    mail.clear()

    for _ in range(3):
        test_client.post("/confirmemail", data={"email": "ada@example.com"})

    # The sign-up's link went a moment ago.
    assert mail == []


def test_a_confirmed_account_gets_no_new_link(test_client, mail):
    _signed_up(test_client, "ada@example.com")
    test_client.post(_link(mail, "ada@example.com"))
    with test_client.application.app_context():
        db.session.query(AuthToken).update(
            {"created_at": utcnow() - timedelta(hours=1)}
        )
        db.session.commit()
    mail.clear()

    test_client.post("/confirmemail", data={"email": "ada@example.com"})

    assert mail == []


def test_the_right_password_on_a_waiting_account_mails_a_new_link(test_client, mail):
    _signed_up(test_client, "ada@example.com")
    with test_client.application.app_context():
        db.session.query(AuthToken).update(
            {"created_at": utcnow() - timedelta(hours=1)}
        )
        db.session.commit()
    mail.clear()

    wrong = test_client.post(
        "/login", data={"email": "ada@example.com", "password": "nope"}
    )
    assert mail == []
    right = test_client.post(
        "/login", data={"email": "ada@example.com", "password": PASSWORD}
    )

    assert b'data-reason="inactive"' in right.data
    assert b'data-reason="credentials"' in wrong.data
    assert [to for to, _s, _b in mail] == ["ada@example.com"]
    assert not _signed_in(test_client)


def test_the_new_link_works_and_the_old_one_dies_with_it(test_client, mail):
    _signed_up(test_client, "ada@example.com")
    first = _link(mail, "ada@example.com")
    with test_client.application.test_request_context():
        user = AuthenticationService().find_by_email("ada@example.com")
        second = OneTimeTokenService().issue(
            user, EMAIL_CONFIRM, 3600, target=user.email
        )

    assert test_client.post(f"/confirm_user/{second}").status_code == 302
    assert test_client.get(first).status_code == 410


# ── An account carried over from an older site ───────────────────────────────
#
# It signs in with its address unconfirmed (auth's legacy_v2), and auth asks
# this feature for the link at its first sign-in. The mail says why it is
# asked, since the person did not just sign up.


def _carried_over(test_client, email):
    with test_client.application.app_context():
        user = User(
            email=email,
            password=PASSWORD,
            account_origin="legacy_v2",
            email_verified_at=None,
        )
        db.session.add(user)
        db.session.commit()
        return user.id


def test_a_carried_over_account_is_mailed_why_at_its_first_sign_in(test_client, mail):
    _carried_over(test_client, "old@example.com")

    response = test_client.post(
        "/login", data={"email": "old@example.com", "password": PASSWORD}
    )

    assert response.status_code == 302
    assert _signed_in(test_client)
    [(to, _subject, body)] = mail
    assert to == "old@example.com"
    assert "previous version of this site" in body
    assert "/confirm_user/" in body


def test_the_button_confirms_a_carried_over_account(test_client, mail):
    user_id = _carried_over(test_client, "old@example.com")
    test_client.post("/login", data={"email": "old@example.com", "password": PASSWORD})

    response = test_client.post(_link(mail, "old@example.com"))

    assert response.status_code == 302
    account = _account(test_client, user_id)
    assert account.email_verified_via == "confirmemail"
    assert account.may_act_sensitively() is True
    # Whoever was signed in had not proved the address: every session ends.
    assert test_client.get("/account").status_code == 302


def test_an_account_opened_here_keeps_the_sign_up_wording(test_client, mail):
    _signed_up(test_client, "ada@example.com")

    [(_to, _subject, body)] = mail
    assert "previous version" not in body
    assert "If you did not create an account" in body


def test_a_confirmation_the_database_refuses_asks_to_try_again(
    test_client, mail, monkeypatch
):
    """The driver's message goes to the log; the reader is told the link
    still works (ID-15)."""
    from sqlalchemy.exc import OperationalError

    user_id = _signed_up(test_client, "ada@example.com")
    link = _link(mail, "ada@example.com")

    def refuse(self, token):
        raise OperationalError("UPDATE user", {}, Exception("server has gone away"))

    monkeypatch.setattr(AuthenticationService, "confirm_email_with_token", refuse)
    with test_client.session_transaction() as session:
        session["locale"] = "en"

    response = test_client.post(link)

    assert response.status_code == 503
    assert b"could not be confirmed right now" in response.data
    assert b"gone away" not in response.data
    assert _account(test_client, user_id).email_verified_at is None
