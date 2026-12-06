"""Prove the frozen executable works outside the checkout without Python on PATH."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

from generator_pkg import PRODUCT_NAME, VERSION
from generator_pkg.bridge import EXE_SUFFIX, NATIVE
from package_generator import RELEASE_PLATFORM

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT / 'generator'


def main():
    from generator_pkg.formats import render
    from generator_pkg.bcch import pack_bits, render_packets, wrap_block
    format_folder = ROOT / 'debug/format-check'
    format_folder.mkdir(exist_ok=True)
    (format_folder / 'u8.h').write_text(render(bytes(range(256)), 2048, 'u8')['c'])
    (format_folder / 'chars.h').write_text(render(bytes(range(256)), 2048, 'chars')['char'])
    packets, _ = wrap_block(pack_bits(1, 445), 445, 'SysInfoType5')
    (format_folder / 'multi_u8.h').write_text(render_packets(packets, 'multi_u8')['c'])
    (format_folder / 'multi_chars.h').write_text(render_packets(packets, 'multi_chars')['char'])
    (format_folder / 'expected.bin').write_bytes(b''.join(p['data'] for p in packets))
    (format_folder / 'check.c').write_text('''#include "u8.h"
#include "chars.h"
#include "multi_u8.h"
#include "multi_chars.h"
#include <stdio.h>
#include <string.h>
int main(void) {
    size_t i;
    unsigned char expected[3][31];
    FILE *f = fopen("debug/format-check/expected.bin", "rb");
    if(!f || fread(expected, 1, sizeof(expected), f) != sizeof(expected)) return 3;
    fclose(f);
    if(memcmp(multi_u8, expected, sizeof(expected)) || memcmp(multi_chars, expected, sizeof(expected))) return 4;
    if(multi_u8_count != 3 || multi_chars_count != 3 || multi_u8_bits != 246 || multi_chars_sfn[2] != 4) return 5;
    for(i = 0; i < 256; ++i) if(u8[i] != i || chars[i] != i) return 1;
    if(u8_len != 256 || chars_len != 256 || u8_bits != 2048 || chars_bits != 2048) return 2;
    puts("PASS: C uint8_t and unsigned char outputs compile and preserve all 256 byte values");
    return 0;
}
''')
    if sys.platform == 'win32':
        subprocess.run(['cmd.exe', '/d', '/c', r'debug\scripts\build_format_smoke.cmd'], cwd=ROOT, check=True, timeout=60)
    else:
        check = format_folder / 'check'
        cc = shlex.split(os.environ.get('CC', 'cc'))
        subprocess.run([*cc, '-std=c11', str(format_folder / 'check.c'), '-o', str(check)],
                       cwd=ROOT, check=True, timeout=60)
        subprocess.run([str(check)], cwd=ROOT, check=True, timeout=60)
    executable = PRODUCT / ('generator' + EXE_SUFFIX)
    env = dict(os.environ)
    for name in ('PYTHONPATH', 'PYTHONHOME', 'SIB5_PYTHON'):
        env.pop(name, None)
    with tempfile.TemporaryDirectory(prefix='generator standalone ') as tmp:
        directory = Path(tmp).resolve()
        env['PATH'] = str(directory)
        isolated = directory / executable.name
        shutil.copy2(executable, isolated)
        wrappers = {name: directory / (name + '_wrapper' + EXE_SUFFIX)
                    for name in ('bcch', 'ccch', 'dcch', 'ul_dcch')}
        for wrapper in wrappers.values():
            shutil.copy2(PRODUCT / wrapper.name, wrapper)
            help_text = subprocess.run([str(wrapper), '--help'], cwd=directory, env=env,
                                       capture_output=True, text=True, check=True, timeout=60).stdout
            assert help_text.startswith(f'usage: {wrapper.name} ')
        hspa = PRODUCT / 'hspa-examples'
        for folder, channel, message, container, flags in (
            (hspa, 'ccch', 'RRCConnectionSetup', 'DL-CCCH-Message', ['--rrc-release', 'r19']),
            (hspa, 'dcch', 'RadioBearerSetup', 'DL-DCCH-Message', []),
            (hspa / 'cs-tm', 'dcch', 'RadioBearerSetup', 'DL-DCCH-Message', []),
            (hspa, 'ccch', 'RRCConnectionSetup', 'DL-CCCH-Message', ['--rrc-release', 'r14']),
            (hspa / 'r14', 'dcch', 'RadioBearerSetup', 'DL-DCCH-Message', ['--rrc-release', 'r14']),
            (hspa / 'r14/cs-tm', 'dcch', 'RadioBearerSetup', 'DL-DCCH-Message', ['--rrc-release', 'r14']),
            (hspa / 'r11', 'ccch', 'RRCConnectionSetup', 'DL-CCCH-Message', ['--rrc-release', 'r11']),
            (hspa / 'r11', 'dcch', 'RadioBearerSetup', 'DL-DCCH-Message', ['--rrc-release', 'r11']),
            (hspa / 'r11/cs-tm', 'dcch', 'RadioBearerSetup', 'DL-DCCH-Message', ['--rrc-release', 'r11']),
        ):
            out = directory / (container + '.uper')
            subprocess.run([str(isolated), channel, str(folder / (message + '.asn1')),
                            *flags, '-o', str(out), '--format', 'raw'],
                           cwd=directory, env=env, check=True, timeout=60)
            assert out.read_bytes() == (folder / out.name).read_bytes()
        uplink_wrapper = wrappers['ul_dcch']
        uplink = PRODUCT / 'post-setup-examples/RRCConnectionSetupComplete'
        pdu = directory / 'uplink.uper'
        subprocess.run([str(uplink_wrapper), str(uplink / 'RRCConnectionSetupComplete.asn1'),
                        '-o', str(pdu), '--format', 'raw'], cwd=directory, env=env, check=True, timeout=60)
        assert pdu.read_bytes() == (uplink / 'UL-DCCH-Message.uper').read_bytes()
        recovered_ul = directory / 'setup-complete.uper'
        subprocess.run([str(isolated), 'unwrap', str(pdu), '--channel', 'ul-dcch',
                        '-o', str(recovered_ul), '--format', 'raw'], cwd=directory, env=env, check=True, timeout=60)
        assert recovered_ul.read_bytes() == (uplink / 'RRCConnectionSetupComplete.uper').read_bytes()
        source = directory / 'message value.asn1'
        source.write_text('blocks NumberOfTransportBlocks ::= large : 512\n')
        output = directory / 'all output formats'
        run = subprocess.run([str(isolated), 'encode', str(source), '--out-dir', str(output)],
                             cwd=directory, env=env, capture_output=True, text=True, check=True, timeout=60)
        assert '"match": true' in run.stdout
        assert (output / 'message value.bin').read_bytes() == b'\xfd\xc0'
        for suffix in ('.list.py', '.bytes.py'):
            namespace = {}
            exec((output / ('message value' + suffix)).read_text(), namespace)
            assert bytes(namespace['message']) == b'\xfd\xc0'
            assert namespace['message_bits'] == 11
        decoded = subprocess.run([str(isolated), 'decode', str(output / 'message value.bin'),
                                  '--type', 'NumberOfTransportBlocks'], cwd=directory, env=env,
                                 capture_output=True, text=True, check=True, timeout=60)
        assert 'large : 512' in decoded.stdout
        parent = wrappers['bcch']
        sib = directory / 'information block.asn1'
        sib.write_text((PRODUCT / 'examples/fdd/normal/SysInfoType5.asn1').read_text())
        bcch_folder = directory / 'BCCH buffers'
        wrapped = subprocess.run([str(parent), str(sib), '--start-sfn', '100', '--out-dir', str(bcch_folder)],
                                 cwd=directory, env=env, capture_output=True, text=True, check=True, timeout=60)
        bcch_manifest = json.loads((bcch_folder / 'messages.json').read_text())
        assert bcch_manifest['segment_count'] == 2 and bcch_manifest['source_bits'] == 398
        assert all((bcch_folder / r['file']).stat().st_size == 31 for r in bcch_manifest['messages'])
        recovered = directory / 'recovered SIB5.uper'
        subprocess.run([str(isolated), 'bcch-reassemble', str(bcch_folder / 'messages.json'), '-o', str(recovered)],
                       cwd=directory, env=env, capture_output=True, text=True, check=True, timeout=60)
        assert recovered.read_bytes() == (PRODUCT / 'examples/fdd/normal/SysInfoType5.uper').read_bytes()
        rejected_folder = directory / 'must not exist'
        oversized = subprocess.run([str(parent), str(PRODUCT / 'examples/fdd/extreme/SysInfoType5.asn1'),
                                    '--out-dir', str(rejected_folder)], cwd=directory, env=env,
                                   capture_output=True, text=True, timeout=60)
        assert oversized.returncode != 0 and 'only 16' in oversized.stderr and not rejected_folder.exists()
        for channel, relative, payload_type in (
                ('ccch', 'examples/fdd/normal/RRCConnectionSetup.asn1', 'RRCConnectionSetup'),
                ('dcch', 'examples/tutorial/RadioBearerSetup-RB5-tdd.asn1', 'RadioBearerSetup')):
            wrapper = wrappers[channel]
            original = PRODUCT / relative
            local_source = directory / (payload_type + ' value.asn1')
            local_source.write_bytes(original.read_bytes())
            out = directory / (channel + ' arrays')
            subprocess.run([str(wrapper), str(local_source), '--out-dir', str(out)],
                           cwd=directory, env=env, capture_output=True, text=True, check=True, timeout=60)
            stem = 'DL-' + channel.upper() + '-Message'
            meta = json.loads((out / (stem + '.json')).read_text())
            assert meta['match'] and meta['payload_round_trip'] and meta['payload_type'] == payload_type
            recovered = directory / (channel + ' recovered.uper')
            subprocess.run([str(isolated), 'downlink-unwrap', str(out / (stem + '.bin')),
                            '--channel', channel, '-o', str(recovered), '--format', 'hex'],
                           cwd=directory, env=env, capture_output=True, text=True, check=True, timeout=60)
            assert recovered.read_bytes() == original.with_suffix('.uper').read_bytes()
            # A raw input must produce exactly the same complete downlink PDU.
            raw_run = subprocess.run([str(wrapper), str(recovered), '--type', payload_type, '--format', 'raw'],
                                    cwd=directory, env=env, capture_output=True, check=True, timeout=60)
            assert raw_run.stdout == (out / (stem + '.bin')).read_bytes()
            for suffix in ('.list.py', '.bytes.py'):
                namespace = {}
                exec((out / (stem + suffix)).read_text(), namespace)
                assert bytes(namespace['message']) == raw_run.stdout
                assert namespace['message_bits'] == meta['bits']
            bad_out = directory / (channel + ' wrong channel')
            wrong_source = PRODUCT / ('examples/tutorial/RadioBearerSetup-RB5-fdd.asn1' if channel == 'ccch'
                                      else 'examples/fdd/normal/RRCConnectionSetup.asn1')
            rejected = subprocess.run([str(wrapper), str(wrong_source), '--out-dir', str(bad_out)],
                                      cwd=directory, env=env, capture_output=True, text=True, timeout=60)
            assert rejected.returncode != 0 and 'not a payload' in rejected.stderr and not bad_out.exists()
            help_run = subprocess.run([str(wrapper), '--help'], cwd=directory, env=env,
                                       capture_output=True, text=True, check=True, timeout=60)
            assert 'usage: ' + wrapper.name in help_run.stdout
        # Verify the CLI edits actual encoded identity digits, including zeros,
        # through the frozen encoder and CCCH executable, outside the checkout.
        requested_imsi = '001010123456789'
        setup_source = directory / 'RRCConnectionSetup value.asn1'
        imsi_raw = directory / 'IMSI raw setup'
        imsi_ccch = directory / 'IMSI CCCH setup'
        subprocess.run([str(isolated), 'encode', str(setup_source), '--imsi', requested_imsi,
                        '--out-dir', str(imsi_raw), '--format', 'hex'], cwd=directory, env=env,
                       capture_output=True, text=True, check=True, timeout=60)
        subprocess.run([str(wrappers['ccch']), str(setup_source), '--imsi', requested_imsi,
                        '--out-dir', str(imsi_ccch), '--format', 'hex'], cwd=directory, env=env,
                       capture_output=True, text=True, check=True, timeout=60)
        imsi_meta = json.loads((imsi_ccch / 'DL-CCCH-Message.json').read_text())
        assert imsi_meta['imsi'] == requested_imsi and imsi_meta['match'] and imsi_meta['imsi_overridden']
        from asn1_value import parse_value, resolve_type
        from generator_pkg.bridge import Bridge
        encoded_ccch = (imsi_ccch / 'DL-CCCH-Message.bin').read_bytes()
        der, _ = Bridge().decode('DL-CCCH-Message', encoded_ccch)
        _, checked = resolve_type('DL-CCCH-Message')
        checked.from_ber(der)
        identity = checked.get_val()['message'][1][1]['rrcConnectionSetup-r3']['initialUE-Identity']
        assert identity == ('imsi', list(map(int, requested_imsi)))
        imsi_recovered = directory / 'IMSI recovered setup.uper'
        subprocess.run([str(isolated), 'downlink-unwrap', str(imsi_ccch / 'DL-CCCH-Message.bin'),
                        '--channel', 'ccch', '-o', str(imsi_recovered), '--format', 'hex'],
                       cwd=directory, env=env, capture_output=True, text=True, check=True, timeout=60)
        assert imsi_recovered.read_bytes() == (imsi_raw / 'RRCConnectionSetup value.bin').read_bytes()
        raw_short = directory / 'six digit identity.uper'
        subprocess.run([str(isolated), 'encode', str(setup_source), '--imsi', '000001',
                        '-o', str(raw_short), '--format', 'hex'], cwd=directory, env=env,
                       capture_output=True, text=True, check=True, timeout=60)
        raw_override = subprocess.run([str(wrappers['ccch']), str(raw_short),
                                      '--type', 'RRCConnectionSetup', '--imsi', requested_imsi, '--format', 'raw'],
                                     cwd=directory, env=env, capture_output=True, check=True, timeout=60)
        assert raw_override.stdout == encoded_ccch
        direct_ccch = subprocess.run([str(isolated), 'encode', str(directory / 'ccch arrays/DL-CCCH-Message.asn1'),
                                      '--imsi', requested_imsi, '--format', 'hex'], cwd=directory, env=env,
                                     capture_output=True, text=True, check=True, timeout=60)
        assert bytes.fromhex(direct_ccch.stdout) == encoded_ccch
        edited_setup = directory / 'four SRBs with IMSI.asn1'
        subprocess.run([str(isolated), 'add-srb', str(setup_source), '--id', '4', '--imsi', requested_imsi,
                        '-o', str(edited_setup)], cwd=directory, env=env, capture_output=True, text=True,
                       check=True, timeout=60)
        _, edited_obj = parse_value(edited_setup.read_text())
        edited_body = edited_obj.get_val()[1]['rrcConnectionSetup-r3']
        assert edited_body['initialUE-Identity'] == ('imsi', list(map(int, requested_imsi)))
        assert len(edited_body['srb-InformationSetupList']) == 4
        for command in ('encode', 'ccch'):
            rejected_dir = directory / (command + ' invalid IMSI')
            rejected = subprocess.run([str(isolated), command, str(setup_source), '--imsi', '00101a123456789',
                                      '--out-dir', str(rejected_dir)], cwd=directory, env=env,
                                     capture_output=True, text=True, timeout=60)
            assert rejected.returncode != 0 and 'ASCII decimal digits' in rejected.stderr and not rejected_dir.exists()
        assert setup_source.read_bytes() == (PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1').read_bytes()
        radio_args = ['--srnc-identity', '1', '--s-rnti', '1', '--c-rnti', '1', '--transaction-id', '0']
        radio_out = directory / 'SRNC and RNTI override'
        subprocess.run([str(wrappers['ccch']), str(setup_source), '--imsi', requested_imsi,
                        *radio_args, '--out-dir', str(radio_out), '--format', 'hex'], cwd=directory, env=env,
                       capture_output=True, text=True, check=True, timeout=60)
        radio_bytes = (radio_out / 'DL-CCCH-Message.bin').read_bytes()
        radio_meta = json.loads((radio_out / 'DL-CCCH-Message.json').read_text())
        assert radio_meta['rnti_values'] == {'srnc_identity': 1, 's_rnti': 1, 'u_rnti': 0x00100001, 'c_rnti': 1}
        assert radio_meta['transaction_id'] == 0 and radio_meta['match']
        der, consumed = Bridge().decode('DL-CCCH-Message', radio_bytes)
        _, checked = resolve_type('DL-CCCH-Message')
        checked.from_ber(der)
        body = checked.get_val()['message'][1][1]['rrcConnectionSetup-r3']
        assert body['new-U-RNTI'] == {'srnc-Identity': (1, 12), 's-RNTI': (1, 20)}
        assert body['new-c-RNTI'] == (1, 16) and body['rrc-TransactionIdentifier'] == 0
        assert consumed == radio_meta['bits']
        radio_raw = directory / 'SRNC setup.uper'
        subprocess.run([str(isolated), 'encode', str(setup_source), '--imsi', requested_imsi,
                        *radio_args, '-o', str(radio_raw), '--format', 'hex'], cwd=directory, env=env,
                       capture_output=True, text=True, check=True, timeout=60)
        radio_recovered = directory / 'SRNC recovered.uper'
        subprocess.run([str(isolated), 'downlink-unwrap', str(radio_out / 'DL-CCCH-Message.bin'), '--channel', 'ccch',
                        '-o', str(radio_recovered), '--format', 'hex'], cwd=directory, env=env,
                       capture_output=True, text=True, check=True, timeout=60)
        assert radio_recovered.read_bytes() == radio_raw.read_bytes()
        combined = subprocess.run([str(wrappers['ccch']), str(imsi_raw / 'RRCConnectionSetup value.bin'),
                                   '--type', 'RRCConnectionSetup', '--u-rnti', '0x00100001', '--c-rnti', '1',
                                   '--transaction-id', '0', '--format', 'raw'], cwd=directory, env=env,
                                  capture_output=True, check=True, timeout=60)
        assert combined.stdout == radio_bytes
        for command in ('encode', 'ccch'):
            bad_radio_out = directory / (command + ' invalid RNTI')
            rejected = subprocess.run([str(isolated), command, str(setup_source), '--srnc-identity', '4096',
                                      '--out-dir', str(bad_radio_out)], cwd=directory, env=env,
                                     capture_output=True, text=True, timeout=60)
            assert rejected.returncode != 0 and '12-bit' in rejected.stderr and not bad_radio_out.exists()
        # Recreate a pre-1.5 setup to test the reported missing-DOFF problem.
        from generator_pkg.setup import release_body
        from generator_pkg.downlink import assignment
        _, old_obj = parse_value(setup_source.read_text())
        import copy
        old_value = copy.deepcopy(old_obj.get_val())
        release_body(old_value)[1]['dl-CommonInformation']['modeSpecificInfo'][1].pop('defaultDPCH-OffsetValue')
        old_setup = directory / 'old setup missing DOFF.asn1'
        old_setup.write_text(assignment('RRCConnectionSetup', old_value))
        fixed_folder = directory / 'explicit DPCH timing'
        subprocess.run([str(wrappers['ccch']), str(old_setup), '--dpch-offset-chips', '0',
                        *radio_args, '--out-dir', str(fixed_folder), '--format', 'hex'], cwd=directory, env=env,
                       capture_output=True, text=True, check=True, timeout=60)
        timing_meta = json.loads((fixed_folder / 'DL-CCCH-Message.json').read_text())
        assert timing_meta['rrc_setup_timing']['status'] == 'pass'
        fixed_data = (fixed_folder / 'DL-CCCH-Message.bin').read_bytes()
        der, _ = Bridge().decode('DL-CCCH-Message', fixed_data)
        _, checked = resolve_type('DL-CCCH-Message')
        checked.from_ber(der)
        _, fixed_body = release_body(checked.get_val()['message'][1])
        assert fixed_body['dl-CommonInformation']['modeSpecificInfo'][1]['defaultDPCH-OffsetValue'] == 0
        assert fixed_body['dl-InformationPerRL-List'][0]['dl-DPCH-InfoPerRL'][1]['dpch-FrameOffset'] == 0
        r3_folder = directory / 'R3 timing and release audit'
        subprocess.run([str(wrappers['ccch']), str(setup_source), '--rrc-release', 'r3',
                        '--dpch-offset-chips', '512', *radio_args,
                        '--out-dir', str(r3_folder), '--format', 'hex'], cwd=directory, env=env,
                       capture_output=True, text=True, check=True, timeout=60)
        r3_data = (r3_folder / 'DL-CCCH-Message.bin').read_bytes()
        r3_meta = json.loads((r3_folder / 'DL-CCCH-Message.json').read_text())
        assert r3_meta['rrc_release_audit']['reference_uper_match']
        der, _ = Bridge().decode('DL-CCCH-Message', r3_data)
        _, checked = resolve_type('DL-CCCH-Message')
        checked.from_ber(der)
        selected = checked.get_val()['message'][1]
        version, r3_body = release_body(selected)
        assert version == 'r3' and r3_body['rrc-TransactionIdentifier'] == 0
        assert set(selected[1]) == {'rrcConnectionSetup-r3'}
        assert len(r3_body['srb-InformationSetupList']) == 3
        assert r3_body['dl-CommonInformation']['modeSpecificInfo'][1]['defaultDPCH-OffsetValue'] == 1
        assert r3_body['dl-InformationPerRL-List'][0]['dl-DPCH-InfoPerRL'][1]['dpch-FrameOffset'] == 2
        for invalid_flags in (['--rrc-release', 'r5'], ['--cell-identity', '0x0012345']):
            bad = directory / 'forbidden release options'
            rejected = subprocess.run([str(wrappers['ccch']), str(setup_source), *invalid_flags,
                                      '--out-dir', str(bad)], cwd=directory, env=env,
                                     capture_output=True, text=True, timeout=60)
            assert rejected.returncode != 0 and not bad.exists()
        from generator_pkg.profiles import Builder
        for release in ('r5', 'r12'):
            body = Builder('minimal').build('RRCConnectionSetup-' + release + '-IEs')[2]
            critical = (release, {'rrcConnectionSetup-' + release: body})
            for _ in range(int(release[1:]) - 4):
                critical = ('criticalExtensions', critical)
            later = ('later-than-r3', {'initialUE-Identity': ('imsi', list(map(int, requested_imsi))),
                                     'rrc-TransactionIdentifier': 0, 'criticalExtensions': critical})
            later_file = directory / (release + ' negative test.asn1')
            later_file.write_text(assignment('RRCConnectionSetup', later))
            bad = directory / (release + ' rejected setup')
            rejected = subprocess.run([str(wrappers['ccch']), str(later_file), '--out-dir', str(bad)],
                                     cwd=directory, env=env, capture_output=True, text=True, timeout=60)
            assert rejected.returncode != 0 and 'Release 3 only' in rejected.stderr and not bad.exists()
        # Reproduce the exact two 1.6 LC-list mistakes through the frozen CLI.
        # Bad wire encodings are made only inside this verification fixture.
        from asn1_value import encode_value
        rejected_transport_cases = 0
        for kind in ('RRCConnectionSetup', 'SysInfoType5'):
            original = PRODUCT / f'examples/fdd/normal/{kind}.asn1'
            _, obj = parse_value(original.read_text())
            value = copy.deepcopy(obj.get_val())
            if kind == 'RRCConnectionSetup':
                for rb in value[1]['rrcConnectionSetup-r3']['srb-InformationSetupList']:
                    rb['rb-MappingInfo'][0]['ul-LogicalChannelMappings'][1]['rlc-SizeList'] = ('allSizes', 0)
                wrapper = wrappers['ccch']
            else:
                value['prach-SystemInformationList'][0]['rach-TransportFormatSet'][1]['tti'][1][0]['logicalChannelList'] = ('allSizes', 0)
                wrapper = wrappers['bcch']
            text = assignment(kind, value)
            old, oldmeta = encode_value(text, engine='compare', _transport_validation=False)
            bad_asn = directory / (kind + ' invalid LC.asn1')
            bad_asn.write_text(text)
            for engine in ('pycrate', 'asn1c', 'compare'):
                bad_out = directory / 'invalid transport encode'
                rejected = subprocess.run([str(isolated), 'encode', str(bad_asn), '--engine', engine,
                                           '--out-dir', str(bad_out)], cwd=directory, env=env,
                                          capture_output=True, text=True, timeout=60)
                assert rejected.returncode != 0 and 'Transport configuration invalid' in rejected.stderr and not bad_out.exists()
                rejected_transport_cases += 1
            for suffix, contents in (('.asn1', text.encode()), ('.bin', old), ('.hex', old.hex().encode())):
                bad_input = directory / (kind + ' invalid transport' + suffix)
                bad_input.write_bytes(contents)
                bad_input.with_suffix('.json').write_text(json.dumps({'type': kind, 'bits': oldmeta['bits']}))
                bad_out = directory / 'invalid transport wrapper'
                rejected = subprocess.run([str(wrapper), str(bad_input), '--type', kind, '--bits', str(oldmeta['bits']),
                                           '--out-dir', str(bad_out)], cwd=directory, env=env,
                                          capture_output=True, text=True, timeout=60)
                assert rejected.returncode != 0 and 'Transport configuration invalid' in rejected.stderr and not bad_out.exists()
                rejected_transport_cases += 1
        all_examples = subprocess.run([str(executable), 'validate', '--all'], cwd=directory, env=env,
                                      capture_output=True, text=True, check=True, timeout=180)
        print(all_examples.stdout.strip(), flush=True)
    findings_file = NATIVE / 'ASN1C-DER-FINDINGS.json'
    findings = json.loads(findings_file.read_text())
    catalog = json.loads((PRODUCT / 'catalog.json').read_text())
    bcch_report = json.loads((PRODUCT / 'docs/BCCH-VALIDATION.json').read_text())
    downlink_report = json.loads((PRODUCT / 'docs/DOWNLINK-VALIDATION.json').read_text())
    r3_report = json.loads((PRODUCT / 'docs/R3-AUDIT.json').read_text())
    transport_report = json.loads((PRODUCT / 'docs/TRANSPORT-AUDIT.json').read_text())
    assert r3_report['setup_and_ccch_examples_checked'] == 24 and r3_report['all_three_encodings_match']
    report = {'product': f'{PRODUCT_NAME} {VERSION}',
              f'standalone_{RELEASE_PLATFORM.replace("-", "_")}': True,
              'tested_without_python_on_path': True, 'tested_outside_checkout': True,
              'all_output_formats_preserve_bytes': True,
              'c_array_outputs_compiled_and_executed': True,
              'catalog_examples': len(catalog['examples']), 'sib_payload_types': 41,
              'frozen_encoder_comparison': all_examples.stdout.strip(),
              'corrected_reference_cross_decodes': findings['corrected_passes'],
              'baseline_unsigned_der_export_findings': len(findings['baseline_der_findings']),
              'standalone_bcch_wrapper_and_reassembly': True, 'oversized_bcch_rejected_before_writing': True,
              'bcch_scheduled_blocks': bcch_report['normal_scheduled_blocks'],
              'bcch_messages': bcch_report['bcch_messages'], 'bcch_c_arrays_compiled': True,
              'standalone_ccch_and_dcch_wrappers_and_extraction': True,
              'standalone_ul_dcch_wrapper_and_extraction': True,
              'downlink_wrong_channel_rejected_before_writing': True,
              'downlink_active_choices': downlink_report['active_ccch_choices'] + downlink_report['active_dcch_choices'],
              'downlink_ready_made_bundles': downlink_report['ccch_example_count'] + downlink_report['dcch_example_count'],
              'standalone_imsi_override': True, 'imsi_leading_zeros_preserved_and_c_decoded': True,
              'imsi_raw_and_wrapped_encoding_agree': True, 'imsi_raw_input_length_change_verified': True,
              'imsi_in_existing_ccch_and_add_srb_verified': True, 'invalid_imsi_rejected_before_writing': True,
              'standalone_rnti_overrides_and_transaction_zero_c_decoded': True,
              'combined_urnti_matches_separate_srnc_srnti': True,
              'rnti_raw_setup_and_ccch_extraction_match': True,
              'invalid_srnc_identity_rejected_before_writing': True,
              'missing_doff_repaired_and_c_decoded': True,
              'strict_r3_and_original_r99_reference_match': True,
              'r3_setup_and_ccch_examples_checked': r3_report['setup_and_ccch_examples_checked'],
              'r3_transmitted_nodes_checked': r3_report['transmitted_nodes_reviewed'],
              'r3_reference_standard': r3_report['standard'],
              'default_r3_profile_rejects_later_critical_extensions_and_r4_cell_identity': True,
              'r19_hspa_setup_and_traffic_bearer_pdus_match_frozen_cli': True,
              'r14_hspa_setup_and_both_bearer_pdus_match_frozen_cli': True,
              'r11_hspa_setup_and_both_bearer_pdus_match_frozen_cli': True,
              'transport_rule_examples_checked': transport_report['examples_checked'],
              'invalid_lc_pairings_frozen_cli_cases_rejected': rejected_transport_cases,
              'sib5_raw_hex_metadata_and_explicit_bits_cannot_bypass_validation': True,
              'normal_fdd_mib_and_sib5_value_tags': 2,
              'tests': ['format round trips through actual Python syntax', 'all example profiles/types',
                        'reference cross-decode', 'list caps', 'broadcast schedule collisions',
                        'SRB add/replace and DCH references', 'AM/UM/TM data bearer recipes',
                        'isolated frozen executable encode/decode', 'frozen all-example comparison',
                        'frozen IMSI override, leading zeros, C decode, raw/wrapped inputs and invalid input',
                        'frozen SRNC/S-RNTI/U-RNTI/C-RNTI overrides and transaction ID zero',
                        'Strict R3 profile, original R99 reference, 512/256 chip units and later-branch rejection',
                        'R19 single-cell HSPA connection setup and UM/AM/TM radio bearer setup',
                        'LC/TFS cross-field validation in encode, CCCH and BCCH with raw/hex/ASN.1 inputs']}
    shutil.copyfile(findings_file, PRODUCT / 'docs/ASN1C-DER-FINDINGS.json')
    (PRODUCT / 'docs/VALIDATION.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
