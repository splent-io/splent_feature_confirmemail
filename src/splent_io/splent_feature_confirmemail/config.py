"""
confirmemail feature configuration.

[tool.splent.config_schema] in pyproject.toml declares every key this
feature reads, and the framework resolves each one into app.config, typed,
right after inject_config: the default, the product's [tool.splent.config],
then the environment. A value that is not a positive whole number stops
the start, naming the key.
"""


def inject_config(app):
    """Nothing to derive: the framework resolves every declared key."""
