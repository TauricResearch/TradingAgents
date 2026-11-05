"""The code graph script: it maps every module and symbol, with their imports and lines."""

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("codegraph", Path(__file__).parent.parent / "scripts" / "codegraph.py")
codegraph = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(codegraph)


@pytest.mark.unit
def test_the_graph_maps_modules_their_imports_and_their_symbols():
    modules, symbols = codegraph.build()
    guard = next(line for line in modules.splitlines() if line.startswith("| `guard.py`"))
    assert "The risk guard: hard limits every order passes" in guard and "| rank |" in guard   # lazy imports count
    assert "daily" in guard.split("|")[-2] and "paper" in guard.split("|")[-2]                 # used by
    assert "## tradingagents/guard.py" in symbols and "`def check(proposals, account, limits, config, sector)`" in symbols
    line = int(next(s for s in symbols.splitlines() if "`def check(" in s).split()[1][1:])
    assert "def check(" in (Path(codegraph.ROOT) / "tradingagents" / "guard.py").read_text().splitlines()[line - 1]


@pytest.mark.unit
def test_a_first_sentence_is_kept_short():
    assert codegraph._first_sentence("One thing. Then more.") == "One thing."
    assert codegraph._first_sentence(None) == "" and len(codegraph._first_sentence("x" * 300)) == codegraph._DOC_CHARS
