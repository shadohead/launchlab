#!/usr/bin/env python3
"""Find the device toolchain for this checkout, offline, and say what was chosen.

  python3 firmware/tools/toolchain.py --firmware DIR [--shell] [cli config libraries m5gfx pm-sdk]

A new git worktree has no firmware/.arduino and no firmware/tools/arduino-cli
(both are ignored). Each item is taken from, in order:
  1. an explicit override: LAUNCHLAB_ARDUINO_CLI, LAUNCHLAB_ARDUINO_CONFIG,
     LAUNCHLAB_M5_LIBRARIES, LAUNCHLAB_M5GFX, LAUNCHLAB_PM_SDK, or
     LAUNCHLAB_ARDUINO_DIR (a firmware/.arduino folder) for the last four;
  2. this checkout's own firmware/tools/arduino-cli and firmware/.arduino
     (links included; a path is kept as this checkout names it, so an image
     built where the links exist is the image it was before);
  3. the main checkout (`git rev-parse --git-common-dir`), whose firmware/.arduino
     the checked-in arduino-cli.yaml names.
Every choice is checked before it is used; a local link that is broken or
points at the wrong thing is an error, never skipped for the next source.
Nothing is written: each worktree keeps its own sketch copy and build folders.
With --shell, prints `export NAME=value` lines for bash; the choices and where
they came from go to stderr.
"""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

ITEMS = ('cli', 'config', 'libraries', 'm5gfx', 'pm-sdk')
VARIABLES = {'cli': 'LAUNCHLAB_ARDUINO_CLI', 'config': 'LAUNCHLAB_ARDUINO_CONFIG', 'libraries': 'LAUNCHLAB_M5_LIBRARIES',
             'm5gfx': 'LAUNCHLAB_M5GFX', 'pm-sdk': 'LAUNCHLAB_PM_SDK'}
SDKCONFIG = 'esp32s3/qio_opi/include/sdkconfig.h'


class ToolchainError(Exception):
    pass


def main_checkout(firmware):
    """The firmware folder of the main checkout this worktree belongs to, or None."""
    try:
        common = subprocess.run(['git', '-C', str(firmware), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                                capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    main = Path(common).parent / 'firmware'
    return main if main.is_dir() and main.resolve() != Path(firmware).resolve() else None


def check_cli(path):
    if not (path.is_file() and os.access(path, os.X_OK)):
        return 'not an executable file'
    return None


def check_libraries(path):
    missing = [name for name in ('M5Unified', 'M5GFX') if not (path / name / 'src').is_dir()]
    return f'no {" or ".join(missing)} library in it (firmware/setup-m5.sh clones them)' if missing else None


def check_m5gfx(path):
    return None if (path / 'src/lgfx').is_dir() else 'not an M5GFX checkout (no src/lgfx)'


def check_pm_sdk(path):
    config = path / SDKCONFIG
    if not config.is_file():
        return f'no {SDKCONFIG}'
    text = config.read_text(errors='replace')
    missing = [name for name in ('CONFIG_PM_ENABLE', 'CONFIG_PM_PROFILING') if f'#define {name} 1\n' not in text]
    return f'not the power-managed SDK ({", ".join(missing)} unset)' if missing else None


def config_data(path):
    """The data directory an arduino-cli.yaml names."""
    match = re.search(r'^\s+data:\s*(\S+)\s*$', path.read_text(errors='replace'), re.M)
    return Path(match.group(1)) if match else None


def check_config(path):
    if not path.is_file():
        return 'no such file'
    data = config_data(path)
    if data is None:
        return 'it names no directories.data'
    if not (data / 'packages/esp32/hardware/esp32').is_dir():
        return f'its data directory {data} holds no ESP32 core (firmware/setup-m5.sh installs it)'
    return None


CHECKS = {'cli': check_cli, 'config': check_config, 'libraries': check_libraries, 'm5gfx': check_m5gfx,
          'pm-sdk': check_pm_sdk}


def exists_or_link(path):
    return path.exists() or path.is_symlink()


def candidates(item, firmware, environ):
    """([(path, source)], explicit): the override if set, else this checkout's (none for the config:
    it is tracked, and names its data directory itself)."""
    if environ.get(VARIABLES[item]):
        return [(Path(environ[VARIABLES[item]]), f'${VARIABLES[item]}')], True
    if item == 'config':
        return [(firmware / 'arduino-cli.yaml', 'this checkout')], True
    if item == 'cli':
        return [(firmware / 'tools/arduino-cli', 'this checkout')], False
    if environ.get('LAUNCHLAB_ARDUINO_DIR'):
        root, source, explicit = Path(environ['LAUNCHLAB_ARDUINO_DIR']), '$LAUNCHLAB_ARDUINO_DIR', True
    else:
        root, source, explicit = firmware / '.arduino', 'this checkout', False
        if root.is_symlink() and not root.exists():
            raise ToolchainError(f'{item}: {root} is a broken link (to {os.readlink(root)}): remove it or fix it')
    if item == 'libraries':
        return [(root / 'm5-libraries', source)], explicit
    if item == 'm5gfx':
        return [(root / 'm5-libraries/M5GFX', source)], explicit
    sdks = sorted(path for path in root.glob('pm-sdk*') if path.is_dir()) if root.is_dir() else []
    return [(path, source) for path in sdks] or [(root / 'pm-sdk', source)], explicit


def resolve(item, firmware, environ=os.environ, main=None):
    """(path, source) of one item, checked; ToolchainError when there is none."""
    firmware = Path(firmware)
    found, explicit = candidates(item, firmware, environ)
    check = CHECKS[item]
    if item == 'pm-sdk' and len([p for p, _ in found if exists_or_link(p)]) > 1:
        valid = [(p, s) for p, s in found if not check(p)]
        if len(valid) != 1:
            raise ToolchainError(f'pm-sdk: {len(valid)} power-managed SDKs in {found[0][0].parent}; '
                                 'set LAUNCHLAB_PM_SDK to the one to build with')
        found = valid
    present = [(path, source) for path, source in found if exists_or_link(path)]
    if explicit and not present:
        path, source = found[0]
        raise ToolchainError(f'{item}: {path} (from {source}) does not exist')
    for path, source in present:
        problem = check(path)
        if problem:
            raise ToolchainError(f'{item}: {path} (from {source}) is unusable: {problem}')
        # The SDK's path is compiled into the image: an override exactly as given, else the real
        # path (the one the release runbook gives), not this checkout's link to it.
        return (Path(os.path.realpath(path)) if item == 'pm-sdk' and not explicit else path), source
    if explicit:
        raise ToolchainError(f'{item}: nothing found')
    main = main_checkout(firmware) if main is None else main
    if main:
        sub = {'environ': {}, 'main': False}
        try:
            path, _ = resolve(item, main, **sub)
        except ToolchainError as error:
            raise ToolchainError(f'{error} (in the main checkout {main.parent})') from None
        return path, f'the main checkout {main.parent}'
    where = found[0][0] if found else firmware
    raise ToolchainError(f'{item}: none at {where}, and no main checkout to take it from: run firmware/setup-m5.sh '
                         f'or set {VARIABLES[item]}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--firmware', type=Path, default=Path(__file__).resolve().parents[1],
                        help='this checkout\'s firmware folder, as the caller names it (default: this file\'s)')
    parser.add_argument('--shell', action='store_true', help='print export lines for bash')
    parser.add_argument('items', nargs='*', metavar='ITEM', help=f'any of {" ".join(ITEMS)} (default: all)')
    args = parser.parse_args(argv)
    unknown = [item for item in args.items if item not in ITEMS]
    if unknown:
        parser.error(f'unknown item {unknown[0]}: choose from {" ".join(ITEMS)}')
    items = args.items or list(ITEMS)
    try:
        chosen = [(item, *resolve(item, args.firmware)) for item in items]
    except ToolchainError as error:
        print(f'Toolchain: {error}', file=sys.stderr)
        return 1
    for item, path, source in chosen:
        print(f'Toolchain: {item} {path} (from {source})', file=sys.stderr)
        print(f'export {VARIABLES[item]}={shlex.quote(str(path))}' if args.shell else path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
