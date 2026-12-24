import ast

from shengying.paths import PACKAGE
from shengying.presentation.i18n import LOCALES, catalog, ui_text


def test_catalogs_match_calls(monkeypatch):
    used = set()
    for path in (PACKAGE / "presentation").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "ui_text":
                used.add(ast.literal_eval(node.args[0]))
    for locale in LOCALES:
        labels = catalog(locale)
        assert used == set(labels)
        assert all(value.strip() for value in labels.values())
    monkeypatch.setenv("SHENGYING_LOCALE", "en_US")
    assert ui_text("action.export") == "Export"
    monkeypatch.setenv("SHENGYING_LOCALE", "missing")
    assert ui_text("action.export") == "导出"
