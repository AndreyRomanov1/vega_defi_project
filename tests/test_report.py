"""Отчёт ссылается только на числа и файлы, сгенерированные из results/."""
import re

from basisgate.config import ROOT

REPORT = ROOT / "report"


def test_all_number_keys_defined():
    tex = (REPORT / "main.tex").read_text()
    defined = set(re.findall(r"\\csname num@(.+?)\\endcsname", (REPORT / "generated" / "numbers.tex").read_text()))
    used = set(re.findall(r"\\num\{([^}]+)\}", tex))
    assert used, "в отчёте нет ни одного \\num"
    assert not used - defined, f"не определены: {sorted(used - defined)}"


def test_inputs_and_figures_exist():
    tex = (REPORT / "main.tex").read_text()
    for path in re.findall(r"\\(?:input|inputrows)\{([^}]+)\}", tex):
        assert (REPORT / path).exists(), path
    for path in re.findall(r"\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}", tex):
        assert (REPORT / path).exists(), path
