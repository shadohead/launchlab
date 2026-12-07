"""firmware/tools/toolchain.py finds the device toolchain for a checkout, offline.

A new git worktree has no firmware/.arduino or firmware/tools/arduino-cli: it
takes the main checkout's. Overrides win and are used exactly as given; this
checkout's own links are kept as named, so an image built where they exist is
unchanged; a broken one is an error, never skipped. All on stand-ins in a
temporary repository: nothing here touches the real toolchain or its links.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'firmware/tools'))
import toolchain  # noqa: E402

SCRIPT = ROOT / 'firmware/tools/toolchain.py'


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false',
                           *args], check=True, capture_output=True, text=True).stdout


def make_arduino(root, sdks=('pm-sdk-a',), pm=True):
    """A stand-in firmware/.arduino: the ESP32 core, both M5 libraries and power-managed SDKs."""
    (root / 'data/packages/esp32/hardware/esp32').mkdir(parents=True)
    for library in ('M5Unified', 'M5GFX'):
        (root / 'm5-libraries' / library / 'src').mkdir(parents=True)
    (root / 'm5-libraries/M5GFX/src/lgfx').mkdir()
    for sdk in sdks:
        config = root / sdk / toolchain.SDKCONFIG
        config.parent.mkdir(parents=True)
        config.write_text('#define CONFIG_PM_ENABLE 1\n' + ('#define CONFIG_PM_PROFILING 1\n' if pm else ''))
    return root


def make_cli(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('#!/bin/sh\n')
    path.chmod(0o755)
    return path


class Repository(unittest.TestCase):
    """A main checkout with its toolchain, and a fresh worktree of it with none."""

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix='launchlab-toolchain-')).resolve()
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.main = self.temp / 'main'
        (self.main / 'firmware').mkdir(parents=True)
        self.arduino = make_arduino(self.main / 'firmware/.arduino')
        make_cli(self.main / 'firmware/tools/arduino-cli')
        (self.main / 'firmware/.gitignore').write_text('.arduino/\ntools/arduino-cli\n')
        self.write_config(self.main / 'firmware/arduino-cli.yaml', self.arduino / 'data')
        git(self.main, 'init', '-q')
        git(self.main, 'add', '-A')
        git(self.main, 'commit', '-q', '-m', 'one')
        self.worktree = self.temp / 'worktree'
        git(self.main, 'worktree', 'add', '-q', '--detach', str(self.worktree))
        self.firmware = self.worktree / 'firmware'

    @staticmethod
    def write_config(path, data):
        path.write_text(f'board_manager:\n  additional_urls: []\ndirectories:\n  data: {data}\n  user: {data.parent}/user\n')

    def resolve(self, item, environ=None, firmware=None):
        return toolchain.resolve(item, firmware or self.firmware, environ or {})

    def refused(self, item, message, environ=None):
        with self.assertRaises(toolchain.ToolchainError) as caught:
            self.resolve(item, environ)
        self.assertIn(message, str(caught.exception))


class NewWorktree(Repository):
    def test_takes_the_main_checkouts_toolchain(self):
        self.assertFalse((self.firmware / '.arduino').exists())
        for item, expected in (('cli', self.main / 'firmware/tools/arduino-cli'),
                               ('libraries', self.arduino / 'm5-libraries'),
                               ('m5gfx', self.arduino / 'm5-libraries/M5GFX'),
                               ('pm-sdk', self.arduino / 'pm-sdk-a')):
            path, source = self.resolve(item)
            self.assertEqual(path, expected, item)
            self.assertIn('main checkout', source)
        # The tracked configuration is the worktree's own; it names the main checkout's data.
        self.assertEqual(self.resolve('config'), (self.firmware / 'arduino-cli.yaml', 'this checkout'))

    def test_prints_shell_lines_and_what_it_chose(self):
        out = subprocess.run([sys.executable, str(SCRIPT), '--firmware', str(self.firmware), '--shell'],
                             capture_output=True, text=True, env={k: v for k, v in os.environ.items()
                                                                  if not k.startswith('LAUNCHLAB_')})
        self.assertEqual(out.returncode, 0, out.stderr)
        shell = subprocess.run(['bash', '-c', out.stdout + 'echo "$LAUNCHLAB_ARDUINO_CLI|$LAUNCHLAB_PM_SDK"'],
                               capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(shell, f'{self.main}/firmware/tools/arduino-cli|{self.arduino}/pm-sdk-a')
        self.assertEqual(out.stderr.count('Toolchain: '), len(toolchain.ITEMS))
        self.assertIn('(from the main checkout', out.stderr)

    def test_the_main_checkout_resolves_itself(self):
        path, source = self.resolve('libraries', firmware=self.main / 'firmware')
        self.assertEqual((path, source), (self.arduino / 'm5-libraries', 'this checkout'))

    def test_a_missing_sdk_is_refused(self):
        shutil.rmtree(self.arduino / 'pm-sdk-a')
        self.refused('pm-sdk', 'pm-sdk: none at')

    def test_two_sdks_need_a_choice(self):
        make_arduino(self.temp / 'other', sdks=('pm-sdk-b',))
        shutil.copytree(self.temp / 'other/pm-sdk-b', self.arduino / 'pm-sdk-b')
        self.refused('pm-sdk', '2 power-managed SDKs')
        chosen = self.arduino / 'pm-sdk-b'
        self.assertEqual(self.resolve('pm-sdk', {'LAUNCHLAB_PM_SDK': str(chosen)})[0], chosen)

    def test_an_sdk_without_power_management_is_refused(self):
        (self.arduino / 'pm-sdk-a' / toolchain.SDKCONFIG).write_text('#define CONFIG_PM_ENABLE 1\n')
        self.refused('pm-sdk', 'CONFIG_PM_PROFILING unset')

    def test_a_configuration_without_the_core_is_refused(self):
        shutil.rmtree(self.arduino / 'data/packages')
        self.refused('config', 'holds no ESP32 core')


class LocalLinks(Repository):
    """The links the runbook used to ask for: kept exactly as this checkout names them."""

    def test_links_are_used_as_named(self):
        os.symlink(self.arduino, self.firmware / '.arduino')
        (self.firmware / 'tools').mkdir()
        os.symlink(self.main / 'firmware/tools/arduino-cli', self.firmware / 'tools/arduino-cli')
        self.assertEqual(self.resolve('libraries'), (self.firmware / '.arduino/m5-libraries', 'this checkout'))
        self.assertEqual(self.resolve('cli'), (self.firmware / 'tools/arduino-cli', 'this checkout'))
        # The SDK's path is compiled into the image: the real one, as the release runbook gives it.
        self.assertEqual(self.resolve('pm-sdk')[0], self.arduino / 'pm-sdk-a')

    def test_a_broken_link_is_an_error_not_a_fallback(self):
        os.symlink(self.temp / 'gone', self.firmware / '.arduino')
        self.refused('libraries', 'broken link')
        (self.firmware / 'tools').mkdir()
        os.symlink(self.temp / 'gone-cli', self.firmware / 'tools/arduino-cli')
        self.refused('cli', 'not an executable file')

    def test_a_link_to_the_wrong_folder_is_an_error(self):
        wrong = self.temp / 'wrong'
        (wrong / 'm5-libraries/M5Unified/src').mkdir(parents=True)
        os.symlink(wrong, self.firmware / '.arduino')
        self.refused('libraries', 'no M5GFX library')


class Overrides(Repository):
    def test_overrides_win_and_are_used_as_given(self):
        other = make_arduino(self.temp / 'ci-toolchain', sdks=('pm-sdk',))
        linked = self.temp / 'sdk-link'
        os.symlink(other / 'pm-sdk', linked)
        cli = make_cli(self.temp / 'ci-bin/arduino-cli')
        config = self.temp / 'ci.yaml'
        self.write_config(config, other / 'data')
        environ = {'LAUNCHLAB_ARDUINO_CLI': str(cli), 'LAUNCHLAB_ARDUINO_CONFIG': str(config),
                   'LAUNCHLAB_M5_LIBRARIES': str(other / 'm5-libraries'), 'LAUNCHLAB_PM_SDK': str(linked)}
        for item, expected in (('cli', cli), ('config', config), ('libraries', other / 'm5-libraries'), ('pm-sdk', linked)):
            path, source = self.resolve(item, environ)
            self.assertEqual(path, expected, item)
            self.assertTrue(source.startswith('$LAUNCHLAB_'), source)

    def test_an_arduino_folder_override(self):
        other = make_arduino(self.temp / 'elsewhere')
        environ = {'LAUNCHLAB_ARDUINO_DIR': str(other)}
        self.assertEqual(self.resolve('m5gfx', environ)[0], other / 'm5-libraries/M5GFX')

    def test_a_bad_override_is_refused_not_skipped(self):
        self.refused('cli', 'does not exist', {'LAUNCHLAB_ARDUINO_CLI': str(self.temp / 'nothing')})
        self.refused('m5gfx', 'not an M5GFX checkout', {'LAUNCHLAB_M5GFX': str(self.temp)})
        self.refused('libraries', 'does not exist', {'LAUNCHLAB_ARDUINO_DIR': str(self.temp / 'nothing')})


class NoMainCheckout(unittest.TestCase):
    def test_a_folder_outside_git_says_what_to_do(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(toolchain.ToolchainError) as caught:
                toolchain.resolve('libraries', Path(temp), {})
        self.assertIn('setup-m5.sh', str(caught.exception))


class BuildScripts(unittest.TestCase):
    """The build scripts and the renderers take the toolchain from the resolver only."""

    def test_no_script_names_the_toolchain_links_directly(self):
        for name in ('firmware/build-m5.sh', 'firmware/build-m5-pm.sh', 'firmware/tools/ui_render/build.sh',
                     'firmware/tools/fx/render_fx.sh', 'firmware/tools/render_best_effects.sh'):
            if not (ROOT / name).exists() and (ROOT / 'firmware/SYNC.json').is_file():
                continue  # the public copy has only the renderers
            text = (ROOT / name).read_text()
            self.assertIn('toolchain.py', text, name)
            self.assertNotIn('.arduino/m5-libraries', text, name)
            self.assertNotIn('tools/arduino-cli ', text, name)


if __name__ == '__main__':
    unittest.main(verbosity=1, argv=[sys.argv[0]])
