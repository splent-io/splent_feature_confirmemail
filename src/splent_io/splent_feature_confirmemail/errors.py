"""What following a link can fail for, besides the link itself (ID-15).

A link that is unknown, used or expired is a state (services.link_state),
and its page says so with a way to a new one. What is left is the database
refusing the change the link stands for, a failure of the moment: it is
logged with what the driver said, and the reader is told, in their
language, to try again, never shown the driver's message or a 500.
"""

from flask_babel import lazy_gettext as _l


class ConfirmationNotSaved(RuntimeError):
    """The database did not take the confirmation. ``str(exc)`` is the
    message for the reader, in the request's language."""

    code = "confirmation_not_saved"
    message = _l(
        "Your address could not be confirmed right now. The link still "
        "works: try again in a few minutes."
    )

    def __init__(self):
        super().__init__(self.code)

    def __str__(self) -> str:
        return str(self.message)
