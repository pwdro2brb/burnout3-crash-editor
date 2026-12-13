"""Launch the current-event companion; importing this module opens nothing."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

if not getattr(sys, 'frozen', False):
    # Support both `python scripts/editor/run_editor.py` and package imports.
    SCRIPTS = str(Path(__file__).resolve().parents[1])
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)

from editor.app_paths import frozen, home  # noqa: E402


TITLE = 'Burnout 3 Crash Editor'


def port_number(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError('The port must be a whole number.') from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError('The port must be between 1 and 65535.')
    return port


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description='Experimental editor for the current Burnout 3 USA event in PCSX2.')
    result.add_argument('--port', type=port_number, default=28011,
                        help="PCSX2's local PINE port (default: 28011).")
    result.add_argument('--journal-dir', type=Path,
                        default=home() / 'outputs' / 'editor',
                        help='Local folder for operation logs.')
    return result


def keep_log(folder: Path) -> Path:
    """The release has no console: write messages and tracebacks to ``editor.log`` in
    ``folder``, and show the user any error the editor did not catch."""
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / 'editor.log'
    stream = open(log, 'a', encoding='utf-8', buffering=1)
    sys.stdout = sys.stderr = stream
    import tkinter
    import traceback
    from tkinter import messagebox

    def report(root, kind, value, trace):
        traceback.print_exception(kind, value, trace)
        messagebox.showerror(TITLE, f'Something went wrong: {value}\n\nThe details are in {log}.', parent=root)

    tkinter.Tk.report_callback_exception = report
    return log


def fail(*lines: str) -> int:
    """Say why the editor cannot open (in a dialog too in the release) and return 2."""
    message = '\n'.join(lines)
    if sys.stderr is not None:
        print(message, file=sys.stderr)
    if frozen():
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror(TITLE, message, parent=root)
        root.destroy()
    return 2


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if frozen() and sys.stderr is None:
        try:
            keep_log(args.journal_dir)
        except OSError:
            pass   # a folder without write access: the editor still opens, without a log
    try:
        from editor.controller import EditorController
        from editor.gui import main as show_editor
    except ImportError as exc:
        return fail(f'Could not open the editor: {exc}',
                    'Use the complete package and Python 3.10 or later with Tcl/Tk.')
    try:
        show_editor(EditorController(port=args.port, journal_dir=args.journal_dir))
    except OSError as exc:
        return fail(f'Could not open the editor: {exc}')
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
