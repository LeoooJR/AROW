"""Integration tests for canonical section metadata in the CLI."""

from unittest.mock import patch

from typer.testing import CliRunner

from commands import app


def test_railway_query_uses_canonical_section_identity() -> None:
    """Keep the section QR stable even when presentation metadata is shown beside it."""
    with patch("commands.query.presentation.segno.make") as qr:
        result = CliRunner().invoke(app, ["query", "railway", "001000", "1"])
    assert result.exit_code == 0
    assert "001000" in result.output
    assert "Gaïa ID" in result.output
    qr.assert_called_once_with("001000:1", micro=False)


def test_railway_query_accepts_geometry_less_section() -> None:
    """Allow section lookup when the packaged reference has only identity metadata."""
    result = CliRunner().invoke(app, ["query", "railway", "008000", "1"])
    assert result.exit_code == 0
    assert "008000" in result.output
    assert "Gaïa ID" not in result.output


def test_railway_query_rejects_unknown_section() -> None:
    """Report an unknown canonical section as a failed command rather than an empty success."""
    result = CliRunner().invoke(app, ["query", "railway", "999999", "99"])
    assert result.exit_code == 1
    assert "Unknown railway section" in result.output
