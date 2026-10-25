"""
End-to-end tests for splent_feature_confirmemail.

E2E tests drive a real browser via Selenium against the running
application.  They are slow by design and should only verify
critical user flows that cannot be covered by functional tests.

Run with:  splent feature:test splent_feature_confirmemail --e2e
"""

import pytest
from splent_framework.environment.host import get_host_for_selenium_testing
from splent_framework.selenium.common import initialize_driver, close_driver


@pytest.fixture()
def browser():
    driver = initialize_driver()
    yield driver
    close_driver(driver)


def test_the_page_that_sends_a_new_link_asks_for_the_address(browser):
    host = get_host_for_selenium_testing()
    browser.get(f"{host}/confirmemail")
    assert 'name="email"' in browser.page_source
