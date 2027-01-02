"""Check test ownership without importing project code."""

import ast
from pathlib import Path


def test_module(name: str) -> bool:
    return name.startswith("test_") or name.endswith("_test")


def imports(node: ast.AST, path: Path, root: Path) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    module = node.module or ""
    base = path.parents[node.level - 1] if node.level else root.parent
    package = base.joinpath(*module.split("."))
    # An imported symbol can be a function. Only treat it as a module if its file exists.
    return [module, *(a.name for a in node.names if (package / f"{a.name}.py").is_file())]


def explicit_name(call: ast.Call) -> str | None:
    for arg in call.keywords:
        if arg.arg == "name" and isinstance(arg.value, ast.Constant):
            return str(arg.value.value)
    return None


def fixture_name(node: ast.AST) -> str | None:
    if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return None
    for decorator in node.decorator_list:
        call = decorator if isinstance(decorator, ast.Call) else None
        target = call.func if call else decorator
        if ast.unparse(target) in {"fixture", "pytest.fixture"}:
            return (explicit_name(call) if call else None) or node.name
    return None


def imports_test(node: ast.AST, path: Path, root: Path) -> bool:
    return any(test_module(part) for name in imports(node, path, root) for part in name.split("."))


def check(root: Path) -> list[str]:
    errors = []
    fixtures = {}
    for path in sorted(root.rglob("*.py")):
        if path.parent == root and test_module(path.stem):
            errors.append(f"{path}: move this test into tests/<feature>/")
        for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
            if imports_test(node, path, root):
                errors.append(f"{path}:{node.lineno}: move shared test code to tests/support/")
            name = fixture_name(node)
            if name in fixtures:
                errors.append(
                    f"{path}:{node.lineno}: duplicate fixture {name} first defined at {fixtures[name]}. "
                    "Rename one fixture or share a single definition in the nearest common conftest.py."
                )
            elif name:
                fixtures[name] = f"{path}:{node.lineno}"
    return errors


if __name__ == "__main__" and (errors := check(Path("tests"))):
    raise SystemExit("\n".join(errors))
