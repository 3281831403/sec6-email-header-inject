"""Public contract tests for email header fields."""

from __future__ import annotations

import pytest

from hdrmail import (
    check_field_name,
    check_field_value,
    format_field,
    split_address_list,
    unfold,
)


def test_field_names_reject_colons_and_empty_names() -> None:
    assert check_field_name("X-Report-Abuse") == "X-Report-Abuse"
    with pytest.raises(ValueError):
        check_field_name("X-Trace:Bcc")
    with pytest.raises(ValueError):
        check_field_name("")


def test_field_values_reject_line_breaks_and_nul() -> None:
    assert check_field_value("  incident 42 \t") == "incident 42"
    with pytest.raises(ValueError):
        check_field_value("hello\rX-Injected: yes")
    with pytest.raises(ValueError):
        check_field_value("hello\x00")


def test_folding_stays_within_the_limit() -> None:
    assert format_field("N", "aa bb cc dd ee ff gg", limit=20) == (
        "N: aa bb cc dd ee ff\r\n gg"
    )
    long_value = " ".join("token%02d" % index for index in range(20))
    folded = format_field("X-Long", long_value)
    lines = folded.split("\r\n")
    assert len(lines) > 1
    for line in lines:
        assert len(line) <= 78
    assert lines[0].startswith("X-Long: ")


def test_unfold_collapses_only_folded_breaks() -> None:
    assert unfold("A: b\r\n c\r\nD: e") == "A: b c\r\nD: e"
    assert unfold("X: a\r\n\tb") == "X: a b"
    with pytest.raises(ValueError):
        unfold("A: b\n c")


def test_address_list_splits_outside_quotes() -> None:
    items = split_address_list('"Doe, John" <j@example.com>, ops@example.com')
    assert items == ['"Doe, John" <j@example.com>', "ops@example.com"]