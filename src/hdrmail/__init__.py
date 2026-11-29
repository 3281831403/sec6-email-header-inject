"""Public interface for the sec6-email-header-inject exercise."""

from .fields import (
    check_field_name,
    check_field_value,
    format_field,
    unfold,
    encode_display,
    split_address_list,
)

__all__ = [
    "check_field_name",
    "check_field_value",
    "format_field",
    "unfold",
    "encode_display",
    "split_address_list",
]
