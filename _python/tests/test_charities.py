"""Offline tests for the charities fetcher's website clean-up.

Run from the repository root:
    .venv/bin/python -m pytest _python/tests
"""
import pytest

import charities


@pytest.mark.parametrize("raw, expected", [
    ("www.example.org.uk", "http://www.example.org.uk"),
    ("http://www.example.org.uk", "http://www.example.org.uk"),
    ("HTTPS://www.example.org.uk/about", "HTTPS://www.example.org.uk/about"),
    # The register sometimes has a scheme with one slash missing.
    ("http:/gloucestershire.example.org.uk", "http://gloucestershire.example.org.uk"),
    ("https:/www.example.org.uk", "https://www.example.org.uk"),
    ("  ", None),
    (None, None),
])
def test_website(raw, expected):
    assert charities.website(raw) == expected


def register_row(**changes):
    return {
        "charity_registration_status": "Registered",
        "linked_charity_number": "0",
        "charity_contact_postcode": "GL50 1AA",
        "registered_charity_number": "1000001",
        **changes,
    }


def test_a_registered_cheltenham_charity_is_listed():
    assert charities.is_listed(register_row())


@pytest.mark.parametrize("changes", [
    {"charity_registration_status": "Removed"},
    {"linked_charity_number": "1"},
    {"charity_contact_postcode": "SW1A 1AA"},
    {"charity_contact_postcode": None},
    # The Isbourne Foundation: closed, but still on the register.
    {"registered_charity_number": "1051622"},
])
def test_other_charities_are_not_listed(changes):
    assert not charities.is_listed(register_row(**changes))
