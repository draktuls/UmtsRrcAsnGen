"""Build the UMTS RRC Codec executables, source bundle and portable release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / 'generator'
machine = platform.machine().lower()
ARCH = {'amd64': 'x64', 'x86_64': 'x64', 'aarch64': 'arm64'}.get(machine, machine)
RELEASE_PLATFORM = f'{"windows" if sys.platform == "win32" else sys.platform}-{ARCH}'
BUILD_DEPS = ROOT / '.build-deps' / RELEASE_PLATFORM
sys.path[:0] = [str(ROOT / 'src'), str(BUILD_DEPS), str(ROOT / '.deps'), str(ROOT / 'build')]

from generator_pkg import PRODUCT_NAME, VERSION
from generator_pkg.bridge import EXE_SUFFIX, NATIVE, bridge_filename
from generator import WRAPPER_COMMANDS

EXECUTABLES = [name + EXE_SUFFIX for name in ('generator', *WRAPPER_COMMANDS)]


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def freeze():
    os.environ['PYINSTALLER_CONFIG_DIR'] = str(NATIVE / 'pyinstaller-cache')
    from PyInstaller.__main__ import run
    run(['--noconfirm', '--clean', '--onefile', '--name', 'generator',
         '--distpath', str(PRODUCT), '--workpath', str(NATIVE / 'pyinstaller'),
         '--specpath', str(NATIVE), '--paths', str(ROOT / '.deps'),
         '--paths', str(ROOT / 'build'), '--hidden-import', 'rrc_r19', '--hidden-import', 'rrc_r3_ref',
         '--hidden-import', 'rrc_r11_ref', '--hidden-import', 'rrc_r14_ref', '--collect-submodules', 'pycrate_asn1rt',
         '--add-binary', str(NATIVE / bridge_filename()) + os.pathsep + '.',
         '--exclude-module', 'tkinter', '--exclude-module', 'numpy',
         '--exclude-module', 'matplotlib', str(ROOT / 'src/generator.py')])
    generator, *wrappers = EXECUTABLES
    for name in wrappers:
        shutil.copy2(PRODUCT / generator, PRODUCT / name)


def sources():
    licenses = PRODUCT / 'licenses'
    licenses.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / '.deps/pycrate-0.8.1.dist-info/licenses/license.txt', licenses / 'PyCrate-LGPL-2.1.txt')
    for python_license in (Path(sys.base_prefix) / 'LICENSE.txt',
                           Path(f'/usr/share/doc/python{sys.version_info.major}.{sys.version_info.minor}/copyright')):
        if python_license.is_file():
            shutil.copyfile(python_license, licenses / 'Python.txt')
            break
    pyinstaller_license = BUILD_DEPS / 'pyinstaller-6.22.3.dist-info/licenses/COPYING.txt'
    shutil.copyfile(pyinstaller_license, licenses / 'PyInstaller.txt')
    own = ['README.md', 'CHANGELOG.md', 'CMakeLists.txt', 'requirements.txt', 'requirements-build.txt',
           'src', 'scripts', 'docs', 'debug/comparison.txt', 'debug/scripts', 'debug/tests',
           'debug/results', 'debug/patches',
           'generator/README.md', 'generator/README.txt', 'generator/docs', 'generator/post-setup-examples',
           'generator/hspa-examples', 'generator/licenses/asn1c.txt', 'generator/examples/fdd/normal/SysInfoType5.asn1',
           '.deps/pycrate_asn1dir/__init__.py', '.deps/pycrate_asn1dir/RRC3G.py']
    with zipfile.ZipFile(PRODUCT / 'source.zip', 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in own:
            p = ROOT / name
            if not p.exists():
                raise FileNotFoundError(p)
            for file in p.rglob('*') if p.is_dir() else [p]:
                if file.is_file() and '__pycache__' not in file.parts:
                    z.write(file, file.relative_to(ROOT).as_posix())
        for pkg in ('pycrate_core', 'pycrate_asn1rt', 'pycrate_asn1c', 'pycrate-0.8.1.dist-info'):
            for file in (ROOT / '.deps' / pkg).rglob('*'):
                if file.is_file() and '__pycache__' not in file.parts:
                    z.write(file, file.relative_to(ROOT).as_posix())
        for name in ('rrc_r19.py', 'schema.sha256', 'rrc_r3_ref.py', 'r3-reference.sha256',
                     'rrc_r11_ref.py', 'r11-reference.sha256', 'rrc_r14_ref.py', 'r14-reference.sha256'):
            z.write(ROOT / 'build' / name, 'build/' + name)


def finalize():
    # Users may keep their own inputs or quick-start output beside the executable.
    contents = [*EXECUTABLES,
                'catalog.json', 'README.md', 'README.txt', 'source.zip', 'docs', 'licenses',
                'examples', 'schedules', 'coverage', 'bcch-examples', 'downlink-examples', 'post-setup-examples',
                'hspa-examples']
    files = {}
    for name in contents:
        entry = PRODUCT / name
        for path in sorted(entry.rglob('*')) if entry.is_dir() else [entry]:
            if not path.is_dir() and '__pycache__' not in path.parts:
                files[path.relative_to(PRODUCT).as_posix()] = sha(path)
    (PRODUCT / 'MANIFEST.json').write_text(json.dumps({'product': PRODUCT_NAME, 'version': VERSION,
        'platform': RELEASE_PLATFORM, 'files': files}, indent=2) + '\n', encoding='utf-8')
    destination = ROOT / f'umts-rrc-codec-{RELEASE_PLATFORM}.zip'
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        archive = Path(staging) / destination.name
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for name in sorted([*files, 'MANIFEST.json']):
                z.write(PRODUCT / name, 'generator/' + name)
        archive.replace(destination)
    executable = PRODUCT / EXECUTABLES[0]
    print(json.dumps({'executable': str(executable),
                      'exe_sha256': sha(executable), 'archive': str(destination),
                      'archive_sha256': sha(destination), 'files': len(files) + 1}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--finalize', action='store_true')
    args = parser.parse_args()
    if args.finalize:
        sources()
        finalize()
    else:
        freeze()
