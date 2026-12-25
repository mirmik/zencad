"""Build the portable Windows x86-64 ZIP with the current Python environment."""

from pathlib import Path
import platform
import shutil
import subprocess
import sys


def main():
    if (sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64")
            or sys.maxsize < 2**32):
        raise SystemExit("Use 64-bit Python on Windows x86-64.")

    root = Path(__file__).resolve().parents[1]
    output = root / "standalone-dist"
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--workpath", "build/standalone", "--distpath", str(output), "__main__.spec",
    ], cwd=root, check=True)
    subprocess.run([sys.executable, "tools/standalone/collect_notices.py"], cwd=root, check=True)

    bundle = output / "ZenCad"
    version = (bundle / "VERSION").read_text().strip()
    archive = shutil.make_archive(
        str(output / f"ZenCad-{version}-windows-x86_64"), "zip",
        root_dir=output, base_dir=bundle.name,
    )
    print(archive)


if __name__ == "__main__":
    main()
