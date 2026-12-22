"""Shared Typer callbacks for data query commands."""

import typer
from arow_contract.domain import (
    is_canonical_railway_line_code,
    is_railway_section_rank,
    parse_milestone_label,
)


def validate_railway_code(value: str) -> str:
    """Keep leading zeros and reject malformed codes at the command boundary."""
    if not is_canonical_railway_line_code(value):
        raise typer.BadParameter("must contain exactly six digits")
    return value


def validate_section(value: int) -> int:
    """Reject ranks that cannot be represented consistently by the railway contract."""
    if not is_railway_section_rank(value):
        raise typer.BadParameter("section must be a positive safe integer")
    return value


def validate_milestone_code(value: str) -> str:
    """Give the CLI a usage error when a label cannot address an exact recorded metre."""
    if parse_milestone_label(value) is None:
        raise typer.BadParameter(
            "must be an exact PK in KM+MMM format, such as 509+000"
        )
    return value
