"""Tests for the milestone query command."""

from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch

import pytest
from rich.console import Console
from rich.text import Text
from shapely.geometry import Point
from typer.testing import CliRunner

from commands import app
from commands.query.presentation import MetadataSections, QueryMetadataCard
from commands.style import AROW_THEME
from core.geo.reference_data import RailwayBundleError

runner = CliRunner()


def _railway() -> SimpleNamespace:
    return SimpleNamespace(
        id="47186fe6-6665-11e3-afff-01f464e0362d",
        code="001000",
        troncon=1,
        label="Ligne de Paris-Est à Mulhouse-Ville",
        type="Ligne proprement dite",
    )


def _milestone(line: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(
        id="001000:1:1000",
        label="001+000",
        km=1,
        type="Kilometer",
        geometry=Point(2.363530409238113, 48.88533318609319),
        line=line,
    )


def _render_card(card, *, width: int) -> str:
    output = StringIO()
    Console(
        file=output,
        width=width,
        color_system=None,
        theme=AROW_THEME,
    ).print(card)
    return output.getvalue()


def _milestone_card(
    milestone: SimpleNamespace, *, terminal_width: int
) -> QueryMetadataCard:
    line = milestone.line
    sections: MetadataSections = (
        (
            "Milestone",
            (
                ("Label", milestone.label),
                ("Kilometer", str(milestone.km)),
                ("Type", milestone.type),
                ("Latitude", f"{milestone.geometry.y:.6f}"),
                ("Longitude", f"{milestone.geometry.x:.6f}"),
            ),
        ),
        (
            "Railway",
            (
                ("Gaïa ID", line.id),
                ("Code", line.code),
                ("Section", str(line.troncon)),
                ("Label", line.label),
                ("Type", line.type),
            ),
        ),
    )
    return QueryMetadataCard(
        title="Milestone target",
        subtitle=f"PK {milestone.label} · line {line.code} · section {line.troncon}",
        sections=sections,
        primary_key=milestone.id,
        terminal_width=terminal_width,
    )


def test_milestone_qr_encodes_canonical_primary_key() -> None:
    """The QR payload is the standard milestone ID rendered in compact form."""
    milestone = _milestone(_railway())
    qr_code = Mock(name="qr_code")

    def write_terminal(*, out: StringIO, compact: bool) -> None:
        assert compact is True
        out.write("██\n▀▀\n")

    qr_code.terminal.side_effect = write_terminal
    with patch("commands.query.presentation.segno.make", return_value=qr_code) as make:
        rendered = _milestone_card(milestone, terminal_width=80).qr_code

    make.assert_called_once_with("001000:1:1000", micro=False)
    qr_code.terminal.assert_called_once()
    assert qr_code.terminal.call_args.kwargs["compact"] is True
    assert rendered.plain == "██\n██"
    assert rendered.no_wrap is True
    assert str(rendered.style) == "#ffffff on #000000"


@pytest.mark.parametrize(
    ("terminal_width", "side_by_side"),
    [(95, False), (96, True)],
)
def test_milestone_card_uses_responsive_qr_layout(
    terminal_width: int,
    *,
    side_by_side: bool,
) -> None:
    """The QR stacks below metadata until the wide-card breakpoint."""
    milestone = _milestone(_railway())

    with patch.object(
        QueryMetadataCard,
        "qr_code",
        new_callable=PropertyMock,
        return_value=Text("QR-CODE", no_wrap=True),
    ):
        output = _render_card(
            _milestone_card(milestone, terminal_width=terminal_width).panel,
            width=terminal_width,
        )

    assert "Milestone key" not in output
    assert "QR-CODE" in output
    metadata_shares_qr_row = any(
        "Milestone" in line and "QR-CODE" in line for line in output.splitlines()
    )
    assert metadata_shares_qr_row is side_by_side
    assert max(len(line) for line in output.splitlines()) <= terminal_width


def test_wide_qr_does_not_style_table_spacing() -> None:
    """The QR background ends with the symbol instead of covering right padding."""
    milestone = _milestone(_railway())
    qr_row = "█" * 29
    qr_code = Text(qr_row, style="#ffffff on #000000", no_wrap=True)
    console = Console(width=120, theme=AROW_THEME)

    with patch.object(
        QueryMetadataCard,
        "qr_code",
        new_callable=PropertyMock,
        return_value=qr_code,
    ):
        card = _milestone_card(milestone, terminal_width=120).panel
        segments = list(console.render(card, console.options))

    background_segments = [
        segment.text
        for segment in segments
        if segment.style is not None and segment.style.bgcolor is not None
    ]
    assert background_segments == [qr_row]


@pytest.mark.parametrize(
    ("code", "pk"),
    [("893000", "499+752"), ("893000", "509+000"), ("008000", "000+000")],
)
def test_exact_pk_outputs_recorded_label(code: str, *, pk: str) -> None:
    """Protect metre precision and the canonical ID in human-readable CLI results."""
    result = runner.invoke(app, ["query", "milestone", code, "1", pk])
    assert result.exit_code == 0
    assert pk in result.output
    position_m = int(pk.replace("+", ""))
    assert f"{code}:1:{position_m}" in result.output
    assert "Latitude" in result.output
    assert "Longitude" in result.output


def test_absent_pk_and_unavailable_bundle_are_distinct() -> None:
    """Give operators a way to distinguish a missing PK from a broken installation."""
    args = ["query", "milestone", "893000", "1", "500+752"]
    result = runner.invoke(app, args)
    assert result.exit_code == 1
    assert "not recorded" in result.output
    with patch(
        "commands.query.milestone.find_milestone",
        side_effect=RailwayBundleError("invalid bundle"),
    ):
        result = runner.invoke(app, args)
    assert result.exit_code == 1
    assert "invalid bundle" in result.output
    assert "not recorded" not in result.output


@pytest.mark.parametrize("pk", ["509", "509+00", "9007199254740+992"])
def test_malformed_pk_exits_as_usage_error(pk: str) -> None:
    """Reject invalid labels before attempting any lookup in the reference bundle."""
    result = runner.invoke(app, ["query", "milestone", "893000", "1", pk])
    assert result.exit_code == 2
    assert "KM+MMM" in result.output


def test_cli_qr_uses_exact_position() -> None:
    """Keep scanned milestones tied to the exact metre advertised by the CLI."""
    with patch("commands.query.presentation.segno.make") as qr:
        result = runner.invoke(app, ["query", "milestone", "893000", "1", "499+752"])
    assert result.exit_code == 0
    qr.assert_called_once_with("893000:1:499752", micro=False)
