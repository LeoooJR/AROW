"""Command for querying a railway from the bundled referentials."""

import sqlite3
from typing import Annotated

import typer
from arow_contract.domain import RailwaySectionId
from rich.text import Text

from commands.query.presentation import MetadataSections, QueryMetadataCard
from commands.query.validators import validate_railway_code, validate_section
from commands.style import create_console
from core.geo.reference_data import find_section


def railway(
    railway_code: Annotated[
        str,
        typer.Argument(
            help="Six-digit railway code.",
            callback=validate_railway_code,
            metavar="RAILWAY_CODE",
        ),
    ],
    section: Annotated[
        int,
        typer.Argument(
            help="Positive railway section number.",
            callback=validate_section,
            metavar="SECTION",
        ),
    ],
) -> None:
    """Find and display one railway."""
    identity = RailwaySectionId(railway_code, section)
    try:
        resolved = find_section(identity)
        if resolved is None:
            raise ValueError(f"Unknown railway section {identity.value}")
    except (ValueError, sqlite3.Error) as error:
        message = Text.assemble(("Railway lookup failed: ", "arow.error"), str(error))
        create_console(stderr=True).print(message)
        raise typer.Exit(1) from error

    metadata: tuple[tuple[str, str], ...] = (
        ("Code", identity.line_code),
        ("Section", str(identity.section_rank)),
        ("Label", resolved.name),
    )
    if resolved.gaia_id is not None:
        metadata += (("Gaïa ID", resolved.gaia_id),)
    if resolved.railway_type is not None:
        metadata += (("Type", resolved.railway_type),)
    sections: MetadataSections = (("Railway", metadata),)
    subtitle = f"line {identity.line_code} · section {identity.section_rank}"
    console = create_console()
    console.print(
        QueryMetadataCard(
            title="Railway target",
            subtitle=subtitle,
            sections=sections,
            primary_key=identity.value,
            terminal_width=console.width,
        )
    )


__all__ = ["railway"]
