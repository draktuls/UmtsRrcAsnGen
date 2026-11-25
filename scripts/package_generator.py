"""Build the UMTS RRC Codec executables, source bundle and portable release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / 'generator'
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / '.build-deps'), str(ROOT / '.deps'), str(ROOT / 'build')]

from generator_pkg import PRODUCT_NAME, VERSION


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def freeze():
    os.environ['PYINSTALLER_CONFIG_DIR'] = str(ROOT / 'build/pyinstaller-cache')
    from PyInstaller.__main__ import run
    run(['--noconfirm', '--clean', '--onefile', '--name', 'generator',
         '--distpath', str(PRODUCT), '--workpath', str(ROOT / 'build/pyinstaller'),
         '--specpath', str(ROOT / 'build'), '--paths', str(ROOT / '.deps'),
         '--paths', str(ROOT / 'build'), '--hidden-import', 'rrc_r19', '--hidden-import', 'rrc_r3_ref',
         '--hidden-import', 'rrc_r11_ref', '--hidden-import', 'rrc_r14_ref', '--collect-submodules', 'pycrate_asn1rt',
         '--add-binary', str(ROOT / 'build/ninja/codec_bridge.dll') + os.pathsep + '.',
         '--exclude-module', 'tkinter', '--exclude-module', 'numpy',
         '--exclude-module', 'matplotlib', str(ROOT / 'src/generator.py')])
    for name in ('bcch_wrapper', 'ccch_wrapper', 'dcch_wrapper', 'ul_dcch_wrapper'):
        shutil.copyfile(PRODUCT / 'generator.exe', PRODUCT / (name + '.exe'))


def sources():
    licenses = PRODUCT / 'licenses'
    licenses.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / '.deps/pycrate-0.8.1.dist-info/licenses/license.txt', licenses / 'PyCrate-LGPL-2.1.txt')
    python_license = Path(sys.base_prefix) / 'LICENSE.txt'
    if python_license.exists():
        shutil.copyfile(python_license, licenses / 'Python.txt')
    pyinstaller_license = ROOT / '.build-deps/pyinstaller-6.22.3.dist-info/licenses/COPYING.txt'
    shutil.copyfile(pyinstaller_license, licenses / 'PyInstaller.txt')
    provenance = json.loads((ROOT / 'build/provenance.json').read_text())
    vendor = Path(provenance['schema']).parents[2]
    compiler_archive = vendor / 'third_party/asn1c/asn1c-0.9.29.tar.gz'
    with tarfile.open(compiler_archive) as archive:
        member = next(m for m in archive.getmembers() if m.name.endswith(('/COPYING', '/LICENSE')))
        (licenses / 'asn1c.txt').write_bytes(archive.extractfile(member).read())
    own = ['README.md', 'CMakeLists.txt', 'requirements.txt', 'requirements-build.txt',
           'src', 'scripts', 'docs', 'debug/comparison.txt', 'debug/scripts', 'debug/tests',
           'debug/results', 'debug/patches',
           'generator/README.md', 'generator/README.txt', 'generator/docs', 'generator/post-setup-examples',
           'generator/hspa-examples', 'generator/examples/fdd/normal/SysInfoType5.asn1',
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
        for name in ['src/asn1/rrcR19.asn1', 'src/asn1/rrcR19.codec.tar.gz',
                     'tools/asn1/codec.py', 'tools/asn1/portability.py',
                     'third_party/asn1c/asn1c-0.9.29.tar.gz']:
            z.write(vendor / name, 'vendor/OpenBTS-UMTS-Reloaded/' + name)
        for name in ('rrc_r19.py', 'schema.sha256', 'rrc_r3_ref.py', 'r3-reference.sha256',
                     'rrc_r11_ref.py', 'r11-reference.sha256', 'rrc_r14_ref.py', 'r14-reference.sha256'):
            z.write(ROOT / 'build' / name, 'build/' + name)


def finalize():
    # Users may keep their own inputs or quick-start output beside the executable.
    contents = ['generator.exe', 'bcch_wrapper.exe', 'ccch_wrapper.exe', 'dcch_wrapper.exe', 'ul_dcch_wrapper.exe',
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
        'files': files}, indent=2) + '\n', encoding='utf-8')
    destination = ROOT / 'umts-rrc-codec-windows-x64.zip'
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        archive = Path(staging) / destination.name
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for name in sorted([*files, 'MANIFEST.json']):
                z.write(PRODUCT / name, 'generator/' + name)
        archive.replace(destination)
    print(json.dumps({'executable': str(PRODUCT / 'generator.exe'),
                      'exe_sha256': sha(PRODUCT / 'generator.exe'), 'archive': str(destination),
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
