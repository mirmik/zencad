"""Validate the release version without importing the native CAD dependencies."""

import argparse
import ast
from pathlib import Path
import re
import tomllib


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Require a matching stable release tag")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    with (root / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
    module = ast.parse((root / "zencad/version.py").read_text(encoding="utf-8"))
    versions = [
        ast.literal_eval(node.value) for node in module.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)
    ]
    if versions != [version]:
        raise SystemExit(f"zencad/version.py must define __version__ = {version!r}")
    if not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}", version, re.ASCII):
        raise SystemExit(f"Expected a stable X.Y.Z version, got {version!r}")
    if args.tag is not None and args.tag != f"v{version}":
        raise SystemExit(f"Expected tag v{version}, got {args.tag!r}")
    print(version)


if __name__ == "__main__":
    main()
