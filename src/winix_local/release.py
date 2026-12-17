"""Prepare release files after validation; GitHub publishing stays in the workflow."""

import argparse
import hashlib
import json
from pathlib import Path
import re

from .build import ARCHIVE_NAME, BuildError, build_archive


NATIVE_ASSETS = (
    "winix-local-linux-x86_64",
    "winix-local-linux-arm64",
    "winix-local-macos-x86_64",
    "winix-local-macos-arm64",
    "winix-local-windows-x86_64.exe",
)


def prepare_release(
    project_root: Path, tag: str, *, with_standalone: bool = False
) -> tuple[Path, ...]:
    """Require matching versions and release notes before preparing any upload."""
    project_root = Path(project_root)
    manifest = json.loads((project_root / "manifest.json").read_text())
    version = manifest["version"]
    if tag != "v" + version:
        raise BuildError("Release tag must match the manifest and Python version")

    changelog = (project_root / "CHANGELOG.md").read_text()
    section = re.search(
        rf"(?ms)^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## |\Z)", changelog
    )
    if section is None or not section.group(1).strip():
        raise BuildError("Add release notes for this version to CHANGELOG.md")

    output = project_root / "dist"
    # Wheel and sdist filenames use the normalized Python beta suffix.
    package_version = re.sub(r"-beta[.](\d+)$", r"b\1", version)

    artifacts: tuple[Path, ...] = (
        output / ARCHIVE_NAME,
        output / f"winix_local-{package_version}-py3-none-any.whl",
        output / f"winix_local-{package_version}.tar.gz",
    )
    for path in artifacts[1:]:
        if path.is_symlink() or not path.is_file():
            raise BuildError("Build the wheel and source distribution before release")
    if with_standalone:
        native_files = tuple(
            output / name
            for asset in NATIVE_ASSETS
            for name in (asset, asset + "-licenses.txt")
        )
        if any(path.is_symlink() or not path.is_file() for path in native_files):
            raise BuildError(
                "Build all native executables and their license notices first"
            )
        launchers = tuple(output / name for name in ("setup.sh", "setup.ps1"))
        for destination in launchers:
            if destination.is_symlink():
                raise BuildError("Launcher output must not be a symlink")
            source = project_root / "src/launchers" / destination.name
            template = source.read_text(encoding="utf-8")
            if template.count("__RELEASE_TAG__") != 1:
                raise BuildError("Launcher template needs exactly one release tag")
            destination.write_text(
                template.replace("__RELEASE_TAG__", tag), encoding="utf-8"
            )
        artifacts += (*native_files, *launchers)

    for name in ("release-notes.md", "SHA256SUMS"):
        if (output / name).is_symlink():
            raise BuildError("Release output must not be a symlink")

    # The ZIP builder checks all project versions and the HACS metadata as well.
    build_archive(project_root)
    (output / "release-notes.md").write_text(
        section.group(1).strip() + "\n", encoding="utf-8"
    )
    checksums = "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in artifacts
    )
    checksum_path = output / "SHA256SUMS"
    checksum_path.write_text(checksums, encoding="ascii")
    return (*artifacts, checksum_path)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--tag", required=True)
    parser.add_argument("--with-standalone", action="store_true")
    args = parser.parse_args(argv)

    try:
        artifacts = prepare_release(
            args.project_root, args.tag, with_standalone=args.with_standalone
        )
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Release preparation failed: {error}\n")

    for path in artifacts:
        print(path.name)


if __name__ == "__main__":
    main()
