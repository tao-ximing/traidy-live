def test_nontext_column_rejected_before_grid_write(monkeypatch):
    import hard_tools as tools
    import pytest

    writes = []
    monkeypatch.setattr(tools, "cells", lambda sh, data: writes.append(data))
    monkeypatch.setattr(tools, "read", lambda sh: [["Label"], ["2025-01-01"], [0.5]])
    for command in ("trim", "iso"):
        with pytest.raises(ValueError, match="requires text"):
            tools.transform({"Sheet": None}, f"{command} Sheet Label")
    assert not writes
    monkeypatch.setattr(tools, "read", lambda sh: [["Label"], [" a "]])
    tools.transform({"Sheet": None}, "trim Sheet Label")
    assert writes == [[["Label"], ["a"]]]
