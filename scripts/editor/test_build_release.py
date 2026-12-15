"""The Windows release build (scripts/build_release.py), with PyInstaller replaced by a fake."""
import hashlib
import io
from contextlib import redirect_stderr
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_release  # noqa: E402


NAME = build_release.NAME


class BuildTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name) / 'release'
        python_license = Path(folder.name) / 'PythonLicense.txt'
        python_license.write_text('PSF license', encoding='utf-8')
        patcher = mock.patch.object(build_release, 'PYTHON_LICENSE', python_license)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls = []

    def fake_pyinstaller(self, arguments):
        self.calls.append(arguments)
        program = self.output / 'dist' / NAME
        (program / '_internal').mkdir(parents=True)
        (program / f'{NAME}.exe').write_bytes(b'MZ')
        (program / '_internal' / 'python310.dll').write_bytes(b'dll')

    def test_zip_holds_the_program_its_read_me_and_the_licenses(self):
        archive = build_release.build('1.2.3', self.output, self.fake_pyinstaller)
        self.assertEqual(archive, self.output / f'{NAME}-v1.2.3-windows-x64.zip')
        arguments = self.calls[0]
        self.assertEqual(arguments[0], str(build_release.ENTRY))
        for flag in ('--onedir', '--windowed', '--noconfirm', '--clean'):
            self.assertIn(flag, arguments)
        self.assertEqual(arguments[arguments.index('--name') + 1], NAME)
        self.assertEqual(arguments[arguments.index('--paths') + 1], str(build_release.SCRIPTS))
        self.assertEqual(arguments[arguments.index('--distpath') + 1], str(self.output / 'dist'))
        with zipfile.ZipFile(archive) as files:
            self.assertEqual(set(files.namelist()), {
                f'{NAME}/{NAME}.exe', f'{NAME}/_internal/python310.dll', f'{NAME}/README.txt',
                f'{NAME}/LICENSE.txt', f'{NAME}/LICENSE-Python.txt'})
            read_me = files.read(f'{NAME}/README.txt').decode('utf-8')
            self.assertEqual(files.read(f'{NAME}/LICENSE-Python.txt'), b'PSF license')
            self.assertIn(b'MIT License', files.read(f'{NAME}/LICENSE.txt'))
        self.assertIn('Burnout 3 Crash Editor 1.2.3', read_me)
        self.assertIn('Build an ISO from patches', read_me)
        self.assertIn('click "Help"', read_me)
        self.assertIn(build_release.PROJECT, read_me)
        self.assertIn('\r\n', read_me)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual(archive.with_name(archive.name + '.sha256').read_text(encoding='ascii'),
                         f'{digest} *{archive.name}\n')

    def test_refuses_a_bad_version_or_an_existing_zip_before_building(self):
        for version in ('1.0', 'v1.0.0', '1.0.0-beta'):
            with self.subTest(version), self.assertRaises(ValueError):
                build_release.build(version, self.output, self.fake_pyinstaller)
        self.output.mkdir(parents=True)
        (self.output / f'{NAME}-v1.0.0-windows-x64.zip').write_bytes(b'old')
        with self.assertRaises(FileExistsError):
            build_release.build('1.0.0', self.output, self.fake_pyinstaller)
        self.assertEqual(self.calls, [])

    def test_refuses_when_pyinstaller_writes_no_program(self):
        with self.assertRaises(RuntimeError):
            build_release.build('1.0.0', self.output, self.calls.append)
        self.assertFalse((self.output / f'{NAME}-v1.0.0-windows-x64.zip').exists())

    def test_refuses_without_the_python_license(self):
        with mock.patch.object(build_release, 'PYTHON_LICENSE', self.output / 'missing.txt'), \
                self.assertRaises(FileNotFoundError):
            build_release.build('1.0.0', self.output, self.fake_pyinstaller)

    def test_says_how_to_install_pyinstaller(self):
        with mock.patch.object(sys, 'platform', 'win32'), mock.patch.object(sys, 'maxsize', 2 ** 63 - 1), \
                mock.patch.dict('sys.modules', {'PyInstaller': None, 'PyInstaller.__main__': None}), \
                redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(build_release.main(['--version', '1.0.0', '--output', str(self.output)]), 2)
        self.assertIn('pip install pyinstaller', errors.getvalue())
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
