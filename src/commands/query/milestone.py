"""Query an exact recorded PK from the bundled railway reference."""

import sqlite3
from typing import Annotated

import typer
from arow_contract.domain import MilestoneId, RailwaySectionId, parse_milestone_label
from rich.text import Text

from commands.query.presentation import MetadataSections, QueryMetadataCard
from commands.query.validators import (
    validate_milestone_code,
    validate_railway_code,
    validate_section,
)
from commands.style import create_console
from core.geo.reference_data import find_milestone, find_section


def milestone(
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
    pk: Annotated[
        str,
        typer.Argument(
            help="Exact recorded PK in KM+MMM format.",
            callback=validate_milestone_code,
            metavar="PK",
        ),
    ],
) -> None:
    """Find and display one exact railway milestone."""
    parsed = parse_milestone_label(pk)
    if parsed is None:
        raise typer.BadParameter("must be an exact PK in KM+MMM format")
    section_id = RailwaySectionId(railway_code, section)
    identity = MilestoneId(section_id, int(parsed.position_meters))
    try:
        point = find_milestone(identity)
        if point is None:
            raise ValueError(f"PK {pk} is not recorded on section {section_id.value}")
        line = find_section(section_id)
    except (ValueError, sqlite3.Error) as error:
        create_console(stderr=True).print(
            Text.assemble(("Milestone lookup failed: ", "arow.error"), str(error))
        )
        raise typer.Exit(1) from error

    railway_metadata: tuple[tuple[str, str], ...] = (
        ("Code", railway_code),
        ("Section", str(section)),
    )
    if line is not None:
        railway_metadata += (("Label", line.name),)
        if line.gaia_id is not None:
            railway_metadata += (("Gaïa ID", line.gaia_id),)
        if line.railway_type is not None:
            railway_metadata += (("Type", line.railway_type),)

    metadata: MetadataSections = (
        (
            "Milestone",
            (
                ("ID", point.id.value),
                ("Label", point.label),
                ("Position (m)", str(point.position_meters)),
                ("Latitude", f"{point.coordinates.latitude:.6f}"),
                ("Longitude", f"{point.coordinates.longitude:.6f}"),
            ),
        ),
        ("Railway", railway_metadata),
    )
    console = create_console()
    console.print(
        QueryMetadataCard(
            title="Milestone target",
            subtitle=f"PK {point.label} · line {railway_code} · section {section}",
            sections=metadata,
            primary_key=point.id.value,
            terminal_width=console.width,
        )
    )


__all__ = ["milestone"]
