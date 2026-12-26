"""初回Flash入口のProvision必須・引数伝達・失敗伝播を、実機なしの代替スクリプトで検証する。"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


POWERSHELL = shutil.which('powershell')
ENTRY = Path(__file__).resolve().parents[1] / 'Script/initial_flash.ps1'
STUB = r'''
param([string]$Configuration, [switch]$Provision, [switch]$Rebuild,
      [string]$Serial, [string]$ProgrammerPath, [string]$ConnectionMode, [switch]$NoReset)
@{configuration=$Configuration; provision=[bool]$Provision; rebuild=[bool]$Rebuild;
  serial=$Serial; serial_bound=$PSBoundParameters.ContainsKey('Serial'); programmer=$ProgrammerPath; mode=$ConnectionMode; no_reset=[bool]$NoReset} | ConvertTo-Json -Compress
$global:LASTEXITCODE = 0
'''


@unittest.skipUnless(POWERSHELL, 'Windows PowerShell is required')
class InitialFlashTests(unittest.TestCase):
    def invoke(self, args=(), stub=STUB):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(ENTRY, root / ENTRY.name)
            (root / 'build_and_flash.ps1').write_text(stub, encoding='utf8')
            return subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                   '-File', str(root / ENTRY.name), *args],
                                  cwd=root.parent, capture_output=True, text=True, timeout=15)

    def test_default_always_provisions_release(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        params = json.loads(result.stdout)
        self.assertEqual(params['configuration'], 'Release')
        self.assertTrue(params['provision'])
        self.assertEqual(params['mode'], 'NORMAL')
        self.assertEqual(params['serial'], '')
        self.assertFalse(params['serial_bound'])

    def test_forwards_target_and_options(self):
        result = self.invoke(['-Configuration', 'Debug', '-Serial', 'ABC123',
                              '-ProgrammerPath', 'C:/Program Files/Test/cli.exe',
                              '-ConnectionMode', 'HOTPLUG', '-Rebuild', '-NoReset'])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), dict(configuration='Debug', provision=True,
                         serial='ABC123', serial_bound=True, programmer='C:/Program Files/Test/cli.exe',
                         mode='HOTPLUG', rebuild=True, no_reset=True))

    def test_failure_is_not_reported_as_success(self):
        result = self.invoke(stub='exit 4')
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
