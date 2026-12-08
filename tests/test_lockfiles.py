import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def declared(requirements) -> set[str]:
    return {norm(re.split(r"[\[<>=!~;\s]", r, maxsplit=1)[0]) for r in requirements}


def pinned(path: Path) -> set[str]:
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z0-9_.\-]+)==\S+", line)
        if match:
            names.add(norm(match.group(1)))
    return names


def project() -> dict:
    with (ROOT / "pyproject.toml").open("rb") as f:
        return tomllib.load(f)["project"]


def test_runtime_lock_pins_every_declared_dependency():
    missing = declared(project()["dependencies"]) - pinned(ROOT / "requirements.txt")
    assert not missing, f"recompile requirements.txt, missing: {sorted(missing)}"


def test_dev_lock_pins_runtime_and_dev_dependencies():
    wanted = declared(project()["dependencies"]) | declared(
        project()["optional-dependencies"]["dev"]
    )
    missing = wanted - pinned(ROOT / "requirements-dev.txt")
    assert not missing, f"recompile requirements-dev.txt, missing: {sorted(missing)}"


def test_deploy_and_ci_use_the_locks():
    assert "requirements.txt" in (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "requirements-dev.txt" in (ROOT / ".github/workflows/ci.yml").read_text(
        encoding="utf-8"
    )
    assert "requirements.txt" in (ROOT / ".github/workflows/daily.yml").read_text(
        encoding="utf-8"
    )