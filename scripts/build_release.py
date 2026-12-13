"""Build the Windows release of the editor: a folder with Burnout3CrashEditor.exe, and its zip.

Players run the release without installing Python. Build it on 64-bit Windows with
Python 3.10 or later (with Tcl/Tk) and PyInstaller, in a separate environment:

    python -m venv build-env
    build-env\\Scripts\\python -m pip install pyinstaller==6.22.3
    build-env\\Scripts\\python scripts\\build_release.py --version 1.0.0

The result goes to outputs/release (ignored by Git): the program folder in dist/,
Burnout3CrashEditor-v1.0.0-windows-x64.zip and the zip's SHA-256.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import sys
from typing import Callable
import zipfile


NAME = 'Burnout3CrashEditor'
REPOSITORY = Path(__file__).resolve().parents[1]
SCRIPTS = REPOSITORY / 'scripts'
ENTRY = SCRIPTS / 'editor' / 'run_editor.py'
PROJECT = 'https://github.com/pwdro2brb/burnout3-crash-editor'
PYTHON_LICENSE = Path(sys.base_prefix) / 'LICENSE.txt'
VERSION = re.compile(r'\d+\.\d+\.\d+')

READ_ME = """\
Burnout 3 Crash Editor {version}

Editor for the Crash Mode levels of Burnout 3: Takedown (PlayStation 2, USA,
SLUS-21050). Experimental: keep your original ISO and your saves safe.
{project}

Play levels that others made (.b3patch files):
1. Open Burnout3CrashEditor.exe. Windows may say that the publisher is unknown
   (the program is not signed): choose "More info", then "Run anyway".
2. Click "Waves & models (disc)...", then "Level patches..." and
   "Build an ISO from patches...".
3. Choose the .b3patch files, then your unmodified ISO of the game, then a name
   for the new ISO.
4. Boot the new ISO in PCSX2 and start the levels from the game's Crash menu.
   A save state made with another ISO brings back the old levels.

To make your own levels, read "Make a new version of a Crash event" in the
guide at the address above.

The editor keeps its files in the "outputs" folder next to this program: unzip
it to a folder you can write to, such as your Desktop or Documents. No game
files are included. This unofficial fan project is not affiliated with or
endorsed by Electronic Arts or Criterion Games.

Licenses: LICENSE.txt (this editor, MIT) and LICENSE-Python.txt (the Python
runtime and the libraries included with it, such as Tcl/Tk).
"""


def pyinstaller_arguments(output: Path) -> list[str]:
    """One folder (it starts faster than one file and antivirus programs flag it less),
    no console window, and the editor's packages found through ``scripts``."""
    work = output / 'build'
    return [str(ENTRY), '--name', NAME, '--onedir', '--windowed', '--noconfirm', '--clean',
            '--paths', str(SCRIPTS), '--distpath', str(output / 'dist'),
            '--workpath', str(work), '--specpath', str(work)]


def add_documents(folder: Path, version: str) -> None:
    """The read-me for players and the licenses of the editor and of the Python runtime."""
    if not PYTHON_LICENSE.is_file():
        raise FileNotFoundError(f"{PYTHON_LICENSE} is missing: the release must carry the license of "
                                "the Python it includes (use the python.org installer).")
    (folder / 'README.txt').write_text(READ_ME.format(version=version, project=PROJECT),
                                       encoding='utf-8', newline='\r\n')
    shutil.copyfile(REPOSITORY / 'LICENSE', folder / 'LICENSE.txt')
    shutil.copyfile(PYTHON_LICENSE, folder / 'LICENSE-Python.txt')


def make_zip(folder: Path, destination: Path) -> str:
    """Zip ``folder`` with its name as the top folder inside; return the zip's SHA-256."""
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(folder.rglob('*')):
            if path.is_file():
                archive.write(path, f'{folder.name}/{path.relative_to(folder).as_posix()}')
    return hashlib.sha256(destination.read_bytes()).hexdigest()


def build(version: str, output: Path, run: Callable[[list[str]], object]) -> Path:
    """Run PyInstaller (``run``), add the documents and zip the program folder."""
    if not VERSION.fullmatch(version):
        raise ValueError(f'{version!r} is not a version such as 1.0.0.')
    archive = output / f'{NAME}-v{version}-windows-x64.zip'
    if archive.exists():
        raise FileExistsError(f'{archive} already exists: use another version or remove it.')
    output.mkdir(parents=True, exist_ok=True)
    run(pyinstaller_arguments(output))
    folder = output / 'dist' / NAME
    if not (folder / f'{NAME}.exe').is_file():
        raise RuntimeError(f'PyInstaller wrote no {NAME}.exe in {folder}.')
    add_documents(folder, version)
    digest = make_zip(folder, archive)
    archive.with_name(archive.name + '.sha256').write_text(f'{digest} *{archive.name}\n', encoding='ascii')
    return archive


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Build the Windows release of the editor with PyInstaller.')
    parser.add_argument('--version', required=True, help='Release version, such as 1.0.0.')
    parser.add_argument('--output', type=Path, default=REPOSITORY / 'outputs' / 'release',
                        help='Folder for the build, the program folder and the zip (default: outputs/release).')
    args = parser.parse_args(argv)
    if sys.platform != 'win32' or sys.maxsize <= 2 ** 32:
        print('Build the release with 64-bit Python on Windows.', file=sys.stderr)
        return 2
    try:
        import tkinter  # noqa: F401  (the editor needs it, so the build does too)
    except ImportError:
        print('This Python has no Tcl/Tk: use the python.org installer with "tcl/tk and IDLE".', file=sys.stderr)
        return 2
    try:
        import PyInstaller.__main__ as pyinstaller
    except ImportError:
        print('PyInstaller is not installed. In a separate environment: python -m pip install pyinstaller',
              file=sys.stderr)
        return 2
    try:
        archive = build(args.version, args.output.resolve(), pyinstaller.run)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'Could not build the release: {exc}', file=sys.stderr)
        return 1
    print(f'Release: {archive}')
    print(f'SHA-256: {archive.with_name(archive.name + ".sha256").read_text(encoding="ascii").split()[0]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
