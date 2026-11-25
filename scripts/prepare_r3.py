"""Compile a pinned historical RRC schema in an isolated namespace."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / '.deps')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', choices=['r3', 'r11', 'r14'], default='r3')
    release = parser.parse_args().release
    text = (ROOT / f'src/asn1/reference/rrc-{release}.asn1').read_text(encoding='utf-8')
    meta = json.loads((ROOT / f'src/asn1/reference/{release}-provenance.json').read_text())
    digest = hashlib.sha256(text.encode()).hexdigest()
    if digest != meta['asn1_lf_sha256']:
        raise ValueError(f'{release} reference schema hash mismatch')
    stamp = ROOT / f'build/{release}-reference.sha256'
    output = ROOT / f'build/rrc_{release}_ref.py'
    if output.exists() and stamp.exists() and stamp.read_text().strip() == digest:
        print(f'Verified {release} reference schema')
        return
    for name in meta['modules']:
        text = re.sub(r'(?<![A-Za-z0-9-])' + re.escape(name) + r'(?![A-Za-z0-9-])', release.upper() + 'Ref-' + name, text)
    from pycrate_asn1c.asnproc import compile_text, generate_modules, PycrateGenerator
    compile_text(text)
    generate_modules(PycrateGenerator, str(output))
    stamp.write_text(digest + '\n')
    print(f'Compiled {release} reference schema')


if __name__ == '__main__':
    main()
