"""Build the codecs or a standalone UMTS RRC Codec release for this host."""
import argparse
import os
import subprocess
import sys

from package_generator import BUILD_DEPS, NATIVE, ROOT


def install(requirements, target, distribution):
    if not (target / distribution).is_dir():
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--upgrade',
                        '--target', str(target), '-r', requirements], cwd=ROOT, check=True)


def build_codecs(env):
    if sys.platform == 'win32':
        subprocess.run(['cmd.exe', '/d', '/c', r'scripts\build.cmd', sys.executable],
                       cwd=ROOT, env=env, check=True)
        return
    subprocess.run(['cmake', '-S', '.', '-B', str(NATIVE), '-G', 'Ninja',
                    '-DCMAKE_BUILD_TYPE=Release', f'-DPython3_EXECUTABLE={sys.executable}'],
                   cwd=ROOT, env=env, check=True)
    subprocess.run(['cmake', '--build', str(NATIVE)],
                   cwd=ROOT, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codecs-only', action='store_true',
                        help='Prepare the schemas and compile the C codecs')
    args = parser.parse_args()
    if sys.platform not in ('win32', 'linux'):
        parser.error('The build supports Windows and Linux.')

    env = dict(os.environ, PYTHONPATH=os.pathsep.join(str(ROOT / folder) for folder in ('src', 'scripts')))
    env.setdefault('CMAKE_BUILD_PARALLEL_LEVEL', '8')

    install('requirements.txt', ROOT / '.deps', 'pycrate-0.8.1.dist-info')
    subprocess.run([sys.executable, 'scripts/prepare.py'], cwd=ROOT, env=env, check=True)
    build_codecs(env)
    if args.codecs_only:
        return

    install('requirements-build.txt', BUILD_DEPS, 'pyinstaller-6.22.3.dist-info')
    for script in ('scripts/build_generator_examples.py', 'scripts/build_bcch_examples.py',
                   'scripts/build_downlink_examples.py', 'scripts/build_post_setup_examples.py',
                   'debug/scripts/build_r3_audit.py', 'debug/scripts/build_transport_audit.py'):
        subprocess.run([sys.executable, '-u', script], cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-v', '-s', 'debug/tests'],
                   cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, '-S', 'scripts/package_generator.py'], cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, 'debug/scripts/verify_generator_release.py'],
                   cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, '-S', 'scripts/package_generator.py', '--finalize'],
                   cwd=ROOT, env=env, check=True)


if __name__ == '__main__':
    main()
