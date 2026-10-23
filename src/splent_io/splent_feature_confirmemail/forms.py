from flask_wtf import FlaskForm


class ConfirmForm(FlaskForm):
    """Nothing but the CSRF token, for a button that changes something."""
