"""The launcher and the editor's folders, in the Windows release (frozen by PyInstaller)
and from the sources."""
from pathlib import Path
import sys
import tempfile
import tkinter
import types
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_editor  # noqa: E402
from editor import app_paths  # noqa: E402


def editor_modules():
    return {'editor.controller': types.SimpleNamespace(EditorController=mock.Mock()),
            'editor.gui': types.SimpleNamespace(main=mock.Mock())}


class HomeTests(unittest.TestCase):
    def test_sources_keep_outputs_in_the_repository(self):
        with mock.patch.object(sys, 'frozen', False, create=True):
            self.assertFalse(app_paths.frozen())
            self.assertEqual(app_paths.home(), Path(__file__).resolve().parents[2])

    def test_release_keeps_outputs_next_to_the_program(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / 'Burnout3CrashEditor.exe'
            with mock.patch.object(sys, 'frozen', True, create=True), \
                    mock.patch.object(sys, 'executable', str(program)):
                self.assertTrue(app_paths.frozen())
                self.assertEqual(app_paths.home(), Path(folder).resolve())
                self.assertEqual(run_editor.parser().parse_args([]).journal_dir,
                                 Path(folder).resolve() / 'outputs' / 'editor')

    def test_editor_windows_keep_their_files_under_home(self):
        from editor import gui, native_events_ui
        home = app_paths.home()
        self.assertEqual(gui.EXPORT_DIRECTORY, home / 'outputs' / 'events')
        self.assertEqual(gui.PROJECT_DIRECTORY, home / 'outputs' / 'projects')
        self.assertEqual(native_events_ui.OPENED_ISOS, home / 'outputs' / 'opened ISOs')

    def test_only_app_paths_finds_files_from_its_own_location(self):
        """In the release the modules sit in ``_internal``: a folder found from
        ``__file__`` would put the user's files there."""
        for source in sorted(Path(app_paths.__file__).resolve().parent.glob('*.py')):
            if source.name.startswith('test_') or source.name in {'app_paths.py', 'run_editor.py'}:
                continue
            with self.subTest(source.name):
                self.assertNotIn('__file__', source.read_text(encoding='utf-8'))


class ReleaseLogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / 'outputs' / 'editor'
        for name in ('stdout', 'stderr'):
            self.addCleanup(setattr, sys, name, getattr(sys, name))
        self.addCleanup(setattr, tkinter.Tk, 'report_callback_exception', tkinter.Tk.report_callback_exception)

    def test_messages_and_uncaught_errors_go_to_the_log_and_a_dialog(self):
        log = run_editor.keep_log(self.folder)
        self.addCleanup(sys.stdout.close)
        print('started')
        with mock.patch('tkinter.messagebox.showerror') as dialog:
            try:
                raise ValueError('broken file')
            except ValueError as exc:
                tkinter.Tk.report_callback_exception(None, type(exc), exc, exc.__traceback__)
        text = log.read_text(encoding='utf-8')
        self.assertIn('started', text)
        self.assertIn('ValueError: broken file', text)
        title, message = dialog.call_args.args
        self.assertEqual(title, run_editor.TITLE)
        self.assertIn('broken file', message)
        self.assertIn(str(log), message)

    def test_release_without_console_keeps_a_log_in_the_journal_folder(self):
        with mock.patch.object(sys, 'frozen', True, create=True), mock.patch.object(sys, 'stderr', None), \
                mock.patch.object(run_editor, 'keep_log') as keep, mock.patch.dict('sys.modules', editor_modules()):
            self.assertEqual(run_editor.main(['--journal-dir', 'journal']), 0)
            keep.assert_called_once_with(Path('journal'))
            keep.side_effect = PermissionError('read-only folder')
            self.assertEqual(run_editor.main(['--journal-dir', 'journal']), 0)

    def test_sources_keep_the_console(self):
        with mock.patch.object(sys, 'frozen', False, create=True), \
                mock.patch.object(run_editor, 'keep_log') as keep, mock.patch.dict('sys.modules', editor_modules()):
            self.assertEqual(run_editor.main(['--journal-dir', 'journal']), 0)
        keep.assert_not_called()

    def test_release_shows_why_the_editor_cannot_open(self):
        with mock.patch.object(sys, 'frozen', True, create=True), mock.patch('tkinter.Tk') as root, \
                mock.patch('tkinter.messagebox.showerror') as dialog, mock.patch.object(sys, 'stderr', None):
            self.assertEqual(run_editor.fail('Could not open the editor: no display'), 2)
        self.assertIn('no display', dialog.call_args.args[1])
        root.return_value.destroy.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
