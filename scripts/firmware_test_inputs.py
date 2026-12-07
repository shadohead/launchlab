"""What the firmware host suite reads: its fingerprint inputs and, for development,
the suites a change can affect (scripts/firmware_tests.py --fingerprint and --affected).

The fingerprint covers FINGERPRINT_PATHS of scripts/firmware_tests.py, every
repository module a registered Python suite imports (followed through the
modules it imports in turn) and every script its Python names by path, less
FINGERPRINT_EXCLUDE. It is a digest of the path, mode and git blob id of each
input file as it is in the working tree, so it does not depend on what is
committed: a tested tree that is then committed unchanged keeps its pass.

--affected BASE is a development aid only. A C++ suite's inputs are its
compiler dependency file (-MM) plus the repository paths its sources name in
string literals; a Python suite's are its import closure, the repository paths
its code names, and for a harness that compiles sketch code the sketch, the
RPM headers and the fakes. A changed input that no suite claims, a change to
the runner itself, or a suite whose inputs cannot be worked out, runs the full
suite. The release gate and CI always run everything.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess

# Inputs no suite and no build reads, though they sit under an input directory:
# the original firmware and the RPM board's LVGL copy. firmware/tests/test_ci_checkout.py
# checks that no suite names them.
FINGERPRINT_EXCLUDE = ['firmware/legacy', 'firmware/libraries']
# Changing these changes how every suite runs.
RUNNER = ['scripts/firmware_tests.py', 'scripts/firmware_test_inputs.py', 'scripts/host_cc_cache.py',
          'scripts/test-firmware.sh']
# Where a suite's `import name` can come from: its own directory and these.
IMPORT_DIRS = ['scripts', 'firmware/tests', 'firmware/tools', 'firmware/tools/hil']
# A harness that compiles sketch code reads all of these through its include paths.
SKETCH_INPUTS = ['firmware/LaunchLabMini', 'firmware/LaunchLabRpm', 'firmware/tests/fakes']
TOPS = ('firmware', 'scripts', 'docs', '.github')
CPP_PATH = re.compile(r'"((?:firmware|scripts|docs)/[^"\\\n]*)"')
CPP_READS = re.compile(r'\b(?:ifstream|fopen|filesystem)\b')


def covered(path, tops):
    return any(path == top or path.startswith(top.rstrip('/') + '/') for top in tops)


def excluded(path):
    return covered(path, FINGERPRINT_EXCLUDE)


def _git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True).stdout


# ---------------------------------------------------------------- Python reads

# Read with regular expressions, not ast: the fingerprint runs several times per build, and
# walking the trees of ~120 modules took over a second. Comments and docstrings count too,
# which can only add inputs.
STRING = r"""(?:'[^'\\\n]*'|"[^"\\\n]*")"""
STRINGS = re.compile(rf'{STRING}(?:\s*/\s*{STRING})*')
IMPORT = re.compile(r'^[ \t]*(?:import[ \t]+([\w., \t]+)|from[ \t]+(\w[\w.]*)[ \t]+import\b)', re.M)
IMPORT_MODULE = re.compile(r"""import_module\(\s*['"]([\w.]+)['"]""")


def _constant_runs(text):
    """Strings the code names, with `a / 'b' / 'c'` chains joined as 'b/c'."""
    return ['/'.join(part[1:-1].strip('/') for part in re.findall(STRING, match.group(0)))
            for match in STRINGS.finditer(text)]


def _repository_paths(root):
    """Every file git knows or would add under TOPS, and their directories (a set, so lookups need no disk)."""
    try:
        names = _git(root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', *TOPS).decode().split('\0')
    except (OSError, subprocess.CalledProcessError):
        names = [p.relative_to(root).as_posix() for top in TOPS if (root / top).is_dir() for p in (root / top).rglob('*')]
    paths = set()
    for name in filter(None, names):
        paths.add(name)
        while '/' in name:
            name = name.rsplit('/', 1)[0]
            if name in paths:
                break
            paths.add(name)
    return paths


def _named_paths(known, rel, runs):
    """Repository paths among `runs`, from the root or from one of the file's directories."""
    found = set()
    bases = [Path(rel).parents[i].as_posix() for i in range(len(Path(rel).parents) - 1)]
    for run in set(runs):
        for word in re.findall(r'[\w.@+-]+(?:/[\w.@+-]+)*', run):
            if word.strip('.') == '' or any(part in ('.', '..') for part in word.split('/')):
                continue
            for candidate in [word] + [f'{base}/{word}' for base in bases]:
                if candidate in known and candidate not in TOPS:
                    found.add(candidate)
                    break
    return found


def _imports(text):
    names = set(IMPORT_MODULE.findall(text))
    for plain, source in IMPORT.findall(text):
        if source:
            names.add(source.split('.')[0])
        for item in plain.split(','):
            if item.strip():
                names.add(item.split()[0].split('.')[0])
    return {name.split('.')[0] for name in names}


def _module(root, rel, name):
    for directory in [Path(rel).parent.as_posix(), *IMPORT_DIRS]:
        for candidate in (f'{directory}/{name}.py', f'{directory}/{name}/__init__.py'):
            if (root / candidate).is_file():
                return candidate
    return None


def python_reads(root, entries):
    """(modules: the import closure of `entries`, named: repository paths their code names)."""
    modules, named, todo = set(), set(), [e for e in entries if (root / e).is_file()]
    known = _repository_paths(root)
    while todo:
        rel = todo.pop()
        if rel in modules:
            continue
        modules.add(rel)
        text = (root / rel).read_text(errors='replace')
        for name in _imports(text):
            module = _module(root, rel, name)
            if module:
                todo.append(module)
        for path in _named_paths(known, rel, _constant_runs(text)):
            named.add(path)
            if path.endswith('.py') and path.startswith('scripts/') and (root / path).is_file():
                todo.append(path)  # a script loaded by path (importlib) or run
    return modules, named


# ---------------------------------------------------------------- fingerprint

def _suite_entries(suites):
    """The Python files the registered suites run."""
    return sorted({arg for suite in suites for step in suite.steps if isinstance(step, list)
                   for arg in step if isinstance(arg, str) and arg.endswith('.py')})


def input_paths(root, fixed, suites):
    """The fingerprint's paths: `fixed` and every script outside it the Python suites import or name."""
    modules, named = python_reads(root, _suite_entries(suites))
    extra = {path for path in modules | named if path.startswith('scripts/') and (root / path).is_file()}
    return sorted(set(fixed) | {path for path in extra if not covered(path, fixed)})


def _blob(path):
    if path.is_symlink():
        data, mode = os.readlink(path).encode(), '120000'
    else:
        data, mode = path.read_bytes(), '100755' if os.access(path, os.X_OK) else '100644'
    return mode, hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def tree_entries(root, paths):
    """{path: (mode, blob id)} of every input file as it is in the working tree."""
    root = Path(root)
    try:
        entries = {}
        for line in _git(root, 'ls-tree', '-r', '-z', '--full-tree', 'HEAD', '--', *paths).split(b'\0'):
            if line:
                meta, name = line.split(b'\t', 1)
                mode, kind, blob = meta.decode().split()
                if kind == 'blob':
                    entries[name.decode()] = (mode, blob)
        # Files that differ from HEAD (sparse-checkout entries that are not on disk do not)
        # and untracked ones: their content as it is now.
        raw = _git(root, 'diff', 'HEAD', '--raw', '-z', '--no-renames', '--no-ext-diff', '--no-textconv', '--', *paths)
        fields = raw.split(b'\0')
        changed = [fields[i + 1].decode() for i in range(0, len(fields) - 1, 2) if fields[i].startswith(b':')]
        changed += [name for name in _git(root, 'ls-files', '-z', '--others', '--exclude-standard', '--', *paths)
                    .decode().split('\0') if name]
    except (OSError, subprocess.CalledProcessError):
        # Not a git checkout: every non-build file.
        entries, changed = {}, [path.relative_to(root).as_posix() for top in paths
                                for path in (sorted((root / top).rglob('*')) if (root / top).is_dir() else [root / top])
                                if not any(part.startswith(('build', '.')) for part in path.relative_to(root).parts)]
    for name in changed:
        path = root / name
        entries.pop(name, None)
        if path.is_symlink() or path.is_file():
            entries[name] = _blob(path)
    return {name: value for name, value in entries.items() if not excluded(name)}


def digest(entries):
    data = hashlib.sha256()
    for name in sorted(entries):
        mode, blob = entries[name]
        data.update(f'{name}\0{mode}\0{blob}\n'.encode())
    return data.hexdigest()[:32]


# ---------------------------------------------------------------- --affected

def _cpp_compiles(suite):
    """(command, source) of each C++ compile a suite runs itself."""
    commands = []
    for step in suite.steps:
        command = step.command if hasattr(step, 'command') else step
        sources = [arg for arg in command if isinstance(arg, str) and arg.endswith('.cpp')]
        if sources and '-o' in command:
            commands.append((command, sources[0]))
    return commands


def _depfile(root, real, command, cache):
    """Repository files one compile reads (its -MM dependency file), cached on their contents."""
    args, skip = [], False
    for arg in command[1:]:
        if skip:
            skip = False
        elif arg == '-o':
            skip = True
        elif arg != '-c':
            args.append(arg)
    key = hashlib.sha256(json.dumps([real, args]).encode()).hexdigest()[:24]
    entry = cache / f'{key}.json'
    if entry.is_file():
        try:
            saved = json.loads(entry.read_text())
            if all((root / name).is_file() and hashlib.sha256((root / name).read_bytes()).hexdigest() == value
                   for name, value in saved.items()):
                return set(saved)
        except (OSError, ValueError):
            pass
    done = subprocess.run(real + args + ['-MM'], cwd=root, capture_output=True, text=True)
    if done.returncode != 0:
        return None
    words = shlex.split(done.stdout.replace('\\\n', ' '))[1:]
    deps = set()
    for word in words:
        path = (root / word).resolve()
        try:
            deps.add(path.relative_to(root.resolve()).as_posix())
        except ValueError:
            continue  # outside the repository: the compiler and libraries
    cache.mkdir(parents=True, exist_ok=True)
    entry.write_text(json.dumps({name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in sorted(deps)}))
    return deps


def _cpp_named(root, files):
    """Repository paths the C++ sources name in string literals, and whether one reads a file without one."""
    named, unknown = set(), False
    for name in files:
        if not name.startswith('firmware/tests/') or not (root / name).is_file():
            continue
        text = (root / name).read_text(errors='replace')
        found = {literal.rstrip('/') for literal in CPP_PATH.findall(text)}
        named |= {path for path in found if (root / path).exists() or (root / path).parent.is_dir()}
        unknown |= bool(CPP_READS.search(text)) and not found
    return named, unknown


def suite_inputs(root, suites, real, cache, jobs=8):
    """{suite name: set of input paths (files or directories), or None when they cannot be worked out}."""
    root = Path(root)
    compiles = {suite.name: _cpp_compiles(suite) for suite in suites}
    unique = {tuple(command): None for commands in compiles.values() for command, _ in commands}
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        for command, deps in zip(unique, pool.map(lambda c: _depfile(root, real, list(c), cache), unique)):
            unique[command] = deps
    result = {}
    for suite in suites:
        inputs, known = {f'firmware/tests/{source}' for source in suite.sources}, True
        for command, _ in compiles[suite.name]:
            deps = unique[tuple(command)]
            if deps is None:
                known = False
                break
            inputs |= deps
            named, unknown = _cpp_named(root, deps)
            inputs |= named
            known &= not unknown
        entries = _suite_entries([suite])
        if entries:
            modules, named = python_reads(root, entries)
            inputs |= modules | named
            text = '\n'.join((root / module).read_text(errors='replace') for module in modules)
            # A harness that compiles extracted sketch code with the fakes.
            if re.search(r"c\+\+|\bCXX\b|\.cpp\b", text):
                inputs |= set(SKETCH_INPUTS)
                named, unknown = _cpp_named(root, [f'firmware/tests/{s}' for s in suite.sources if s.endswith('.cpp')])
                inputs |= named
                known &= not unknown
        result[suite.name] = {path for path in inputs if (root / path).exists()} if known else None
    return result


def changed_since(root, base, paths):
    """Input files that differ between `base` and the working tree (committed, staged, unstaged or untracked)."""
    names = _git(root, 'diff', '--name-only', '-z', '--no-renames', base, '--', *paths).decode().split('\0')
    names += _git(root, 'ls-files', '-z', '--others', '--exclude-standard', '--', *paths).decode().split('\0')
    return sorted({name for name in names if name and not excluded(name)})


def affected(changed, inputs):
    """(suite names to run, or None for all of them, reason)."""
    if not changed:
        return [], 'no input changed'
    runner = [name for name in changed if name in RUNNER]
    if runner:
        return None, f'the runner changed ({", ".join(runner)})'
    unknown = sorted(name for name, paths in inputs.items() if paths is None)
    selected, unclaimed = set(unknown), []
    for name in changed:
        claimants = {suite for suite, paths in inputs.items() if paths is not None and covered(name, paths)}
        if not claimants:
            unclaimed.append(name)
        selected |= claimants
    if unclaimed:
        return None, f'no suite is known to read {", ".join(unclaimed[:5])}{" ..." * (len(unclaimed) > 5)}'
    reason = f'{len(changed)} changed input{"s" * (len(changed) != 1)}'
    if unknown:
        reason += f'; {len(unknown)} suite{"s" * (len(unknown) != 1)} with unknown inputs always run'
    return sorted(selected), reason
