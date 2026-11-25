"""Publish a per-field historical-schema and conditional-presence R3 audit."""
import csv
import json
from pathlib import Path

from asn1_value import ROOT, encode_value, parse_value
from generator_pkg.r3 import STANDARD

PRODUCT = ROOT / 'generator'

SECTIONS = {'RRCConnectionSetup': '10.2.40', 'RRCConnectionSetup-r3-IEs': '10.2.40',
 'InitialUE-Identity': '10.3.3.15', 'RRC-TransactionIdentifier': '10.3.3.36',
 'U-RNTI': '10.3.3.47', 'C-RNTI': '10.3.3.8', 'RRC-StateIndicator': '10.3.3.35a',
 'UTRAN-DRX-CycleLengthCoefficient': '10.3.3.49', 'SRB-InformationSetup': '10.3.4.24',
 'SRB-InformationSetupList2': '10.3.4.24', 'RLC-Info': '10.3.4.23',
 'RB-MappingInfo': '10.3.4.21', 'TransportFormatSet': '10.3.5.23',
 'UL-CommonTransChInfo': '10.3.5.24', 'DL-CommonTransChInfo': '10.3.5.6',
 'UL-DPCH-Info': '10.3.6.88', 'UL-DPCH-PowerControlInfo': '10.3.6.91',
 'DL-CommonInformation': '10.3.6.24', 'DL-DPCH-InfoCommon': '10.3.6.18',
 'DL-DPCH-InfoPerRL': '10.3.6.21', 'DL-DPCH-PowerControlInfo': '10.3.6.23',
 'DL-InformationPerRL': '10.3.6.27', 'DefaultDPCH-OffsetValueFDD': '10.3.6.16',
 'DefaultDPCH-OffsetValueTDD': '10.3.6.16'}


def main():
    catalog = json.loads((PRODUCT / 'catalog.json').read_text())
    examples, fields = [], []
    def visit(node, value, path, file, section='10.2.40'):
        called = node._typeref.called if node._typeref else None
        type_name = called[1] if called else node._name
        section = SECTIONS.get(type_name, section)
        presence = 'OPTIONAL' if node._opt else 'DEFAULT' if node._def is not None else 'required in selected ASN.1 structure'
        display = '' if node.TYPE in ('SEQUENCE', 'SET', 'SEQUENCE OF', 'SET OF', 'CHOICE') else repr(value)
        fields.append({'example': file, 'path': path, 'type': type_name, 'asn1_kind': node.TYPE,
                       'asn1_presence': presence, 'r99_group_section': section, 'value': display})
        if node.TYPE in ('SEQUENCE', 'SET'):
            for name, item in value.items():visit(node._cont[name], item, path+'.'+name, file, section)
        elif node.TYPE == 'CHOICE':visit(node._cont[value[0]], value[1], path+':'+value[0], file, section)
        elif node.TYPE in ('SEQUENCE OF', 'SET OF'):
            for i, item in enumerate(value):visit(node._cont,item,f'{path}[{i}]',file,section)
    for row in catalog['examples']:
        if row['type'] not in ('RRCConnectionSetup', 'DL-CCCH-Message'):continue
        path = PRODUCT / row['path']
        data, meta = encode_value(path.read_text(), engine='compare')
        assert meta['rrc_release_audit']['reference_uper_match']
        assert data.hex() == row['hex']
        _, obj = parse_value(path.read_text())
        visit(obj, obj.get_val(), obj._name, row['path'])
        examples.append({'path': row['path'], 'bits':meta['bits'], 'hex':data.hex(),
                         'r19_pycrate_asn1c_match':meta['match'], **meta['rrc_release_audit'],
                         'transport_config_audit':meta['transport_config_audit']})
    rules = [
     {'group':'Initial UE identity / transaction / New U-RNTI / state / basic DRX coefficient', 'need':'MP', 'action':'explicit R3 values; IMSI and transaction/RNTIs configurable', 'section':'10.2.40'},
     {'group':'New C-RNTI', 'need':'OP in table; UE context dependent', 'action':'explicit 1 in every authored initial setup; avoid relying on a previously stored identity', 'section':'8.1.3.7; 10.2.40'},
     {'group':'Activation time', 'need':'MD (default now)', 'action':'omitted for immediate initial setup; no arbitrary future CFN', 'section':'10.2.40'},
     {'group':'Capability update requirement', 'need':'MD', 'action':'omitted; standard default applies rather than inventing UE capability requests', 'section':'10.3.3.2; 10.2.40'},
     {'group':'SRBs and UL/DL transport list', 'need':'MP', 'action':'three or four explicit SRBs, matched IDs/mappings, complete TFS and TFCS', 'section':'10.2.40; 10.3.4.24'},
     {'group':'UL RB RLC size list versus transport logical channel list', 'need':'cross-field procedure rule', 'action':'configured RB size lists paired with allSizes TFS logical lists; invalid all/all and configured/configured combinations rejected', 'section':'8.6.4.8; 8.6.5.1'},
     {'group':'DL rate matching restriction', 'need':'ASN.1 OPTIONAL but forbidden by R99 UE action', 'action':'absent and rejected on input', 'section':'8.6.6.28'},
     {'group':'DL spreading factor / pilot choice', 'need':'MP / conditional choice', 'action':'SF32 and matching sf32 OVSF code; no SF128/SF256 pilot choice mismatch', 'section':'10.3.6.18'},
     {'group':'Timing and default DPCH offset', 'need':'initial CELL_DCH timing condition', 'action':'explicit zero DOFF and matching first RL offset; proper 512/256-chip units', 'section':'8.6.6.14; 8.5.15'},
     {'group':'DL power control', 'need':'OP group, MP mode if included', 'action':'explicit FDD singleTPC', 'section':'10.3.6.23'},
     {'group':'UL power control TPC step', 'need':'CV-algo', 'action':'algorithm1 with one-dB step represented by ASN.1 index 0', 'section':'10.3.6.91'},
     {'group':'Transmit diversity / closed-loop timing / compressed mode / SSDT', 'need':'feature and deployment dependent', 'action':'noDiversity; no unrelated compressed-mode, SSDT, secondary CPICH or closed-loop timing groups', 'section':'10.3.6.18; 10.3.6.21; 10.3.6.24'},
     {'group':'Per-radio-link cell identity', 'need':'not a base R3 setup field', 'action':'no v4b0 extension; cell identity must come from the broadcast serving-cell context', 'section':'R3 ASN.1 DL-InformationPerRL'},
     {'group':'Enhanced DTX/DRX, HSPA/CPC, R4+ setup extensions', 'need':'not R3', 'action':'absent; later setup branches/extensions rejected by generation', 'section':'original R99 schema'},
     {'group':'Setup integrity protection', 'need':'shall not be performed', 'action':'outer integrityCheckInfo absent', 'section':'RRCConnectionSetup-r3-IEs tabular instruction'}]
    report = {'standard':STANDARD,'source':json.loads((ROOT/'src/asn1/reference/r3-provenance.json').read_text()),
      'setup_payloads':sum(r['type']=='RRCConnectionSetup' for r in catalog['examples']),
      'setup_and_ccch_examples_checked':len(examples), 'transmitted_nodes_reviewed':len(fields),
      'all_three_encodings_match':True, 'examples':examples, 'presence_rules':rules,
      'limits':['ASN.1 OPTIONAL is not a full procedure presence rule.',
                'RF parameters must match the actual NodeB and UE capabilities.',
                'The logged R7 getter warnings alone do not establish that R7 IEs were received.',
                'No final rejection/failure is shown in the latest log excerpt.']}
    (PRODUCT/'docs/R3-AUDIT.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    with (PRODUCT/'docs/R3-FIELDS.csv').open('w',newline='',encoding='utf-8') as file:
        writer=csv.DictWriter(file,fieldnames=list(fields[0]));writer.writeheader();writer.writerows(fields)
    print(f'PASS: {len(examples)} R3 setup/CCCH examples; {len(fields)} transmitted nodes; original R99, R19 PyCrate and C UPER agree')


if __name__ == '__main__':main()
