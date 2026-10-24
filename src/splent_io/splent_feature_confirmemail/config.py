"""
confirmemail feature configuration.

Injects environment variables into Flask app.config.

[tool.splent.config_schema] in pyproject.toml declares each one's type and
range. A framework that reads it (1.22.0 and later) resolves them itself
right after inject_config, so a value that is not a positive whole number
stops the start there instead of keeping the default below. An older one
leaves them to this module.
"""

import os

#: How long a confirmation link works unless the product says otherwise.
DEFAULT_TOKEN_MAX_AGE = 24 * 60 * 60
#: How long a new link waits after the last one, for the same account.
DEFAULT_RESEND_SECONDS = 5 * 60


def inject_config(app):
    app.config.update(
        {
            # Seconds a confirmation link (and an address change link) works.
            "CONFIRM_EMAIL_TOKEN_MAX_AGE": _seconds(
                os.getenv("CONFIRM_EMAIL_TOKEN_MAX_AGE"), DEFAULT_TOKEN_MAX_AGE
            ),
            # Seconds between two links sent to the same account, however
            # often they are asked for.
            "CONFIRM_EMAIL_RESEND_SECONDS": _seconds(
                os.getenv("CONFIRM_EMAIL_RESEND_SECONDS"), DEFAULT_RESEND_SECONDS
            ),
        }
    )


def _seconds(value, default: int) -> int:
    """A positive whole number from the environment, or the default: a typo
    in a .env never makes a link last for ever."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default
