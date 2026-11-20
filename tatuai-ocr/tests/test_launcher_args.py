"""`TatuaiOCR.exe --modo visual|auditivo` pula a tela de seleção (atalhos e teste no Windows Sandbox)."""

import pytest

from tatuai_launcher import requested_mode


@pytest.mark.parametrize("argv, expected", [
    ([], None),
    (["--modo", "visual"], "visual"),
    (["--modo", "auditivo"], "hearing"),
    (["--modo=Visual"], "visual"),
    (["--modo", "outro"], None),
    (["--modo"], None),
])
def test_requested_mode(argv, expected):
    assert requested_mode(argv) == expected
