"""A collision-checked MIB -> scheduling blocks -> SIB acquisition example."""
import math

from asn1_value import resolve_type
from generator_pkg.profiles import Builder

PERIOD = 1024
LEGACY = {'SysInfoType8', 'SysInfoType9', 'SysInfoType10'}
TDD_ONLY = {'SysInfoType5bis', 'SysInfoType14', 'SysInfoType17'}


def segments(bits, second=False):
    return 1 if bits <= (236 if second else 226) else math.ceil(bits / (232 if second else 222))


def schedule(slots, second=False):
    value = {'segCount': len(slots), 'sib-Pos': ('rep1024', slots[0] // 2)}
    if len(slots) > 1:
        value['sib-PosOffsetInfo'] = ([{'sibOFF': f'so{b-a}'} for a, b in zip(slots, slots[1:])]
                                     if second else [f'so{b-a}' for a, b in zip(slots, slots[1:])])
    return ('scheduling', value) if second else {'scheduling': value}


def tag(name, type_name='SIBSb-TypeAndTag', value=None):
    schema = resolve_type(type_name)[1]
    key = name[0].lower() + name[1:]
    return key, Builder('minimal').value(schema._cont[key]) if value is None else value


def wire_bits(name, value):
    obj = resolve_type(name)[1]
    obj.set_val(value)
    obj.to_uper()
    return obj._to_per_ws().get_bl()


def make_plan(duplex, normal_examples, value_tags=None, mib_value_tag=1):
    value_tags = value_tags or {}
    available = {r['type']: r for r in normal_examples if r['type'].startswith('SysInfoType')
                 and not r['type'].startswith('SysInfoTypeSB')}
    excluded = LEGACY | (TDD_ONLY if duplex == 'fdd' else set())
    names = [n for n in available if n not in excluded]
    base_choices = resolve_type('SIBSb-TypeAndTag')[1]._cont
    base = [n for n in names if n[0].lower() + n[1:] in base_choices]
    direct, sb1_names, sb2_names, sb3_names = base[:6], base[6:14], base[14:22], base[22:]
    ext = [n for n in names if n not in base]
    guesses = {'MasterInformationBlock': 2, 'SysInfoTypeSB1': 2, 'SysInfoTypeSB2': 3,
               'SysInfoTypeSB3': 1}
    for iteration in range(10):
        mib_reserved = set(range(0, 2 * guesses['MasterInformationBlock'], 2))
        if max(mib_reserved) >= 8:
            raise ValueError('Catalog MIB exceeds the fixed eight-frame repetition')
        used = {1: set(), 2: set()}
        allocated = {}
        sb3_fixed = [4 + 2*i for i in range(guesses['SysInfoTypeSB3'])]
        if sb3_names:
            used[2].update(s for start in range(0, PERIOD, 64) for s in [start+x for x in sb3_fixed])
            allocated['SysInfoTypeSB3'] = (2, sb3_fixed)

        def allocate(name, count, channel=1, earliest=0):
            if count > 16:
                raise ValueError(f'{name} requires {count} segments; ASN.1 allows at most 16')
            slots = []
            for sfn in range(earliest, PERIOD, 2):
                if sfn in used[channel] or (channel == 1 and sfn % 8 in mib_reserved):
                    continue
                slots.append(sfn)
                if len(slots) == count:
                    break
            if len(slots) != count:
                raise ValueError('Increase the catalog schedule period')
            used[channel].update(slots)
            allocated[name] = (channel, slots)

        for sb in ('SysInfoTypeSB1', 'SysInfoTypeSB2'):
            allocate(sb, guesses[sb])
        for name in names:
            ch = 2 if name in sb3_names else 1
            allocate(name, segments(available[name]['bits'], second=ch == 2), ch,
                     earliest=4 + 2 * guesses['SysInfoTypeSB3'] if ch == 2 else 0)

        def reference(name, second=False):
            _, slots = allocated[name]
            return {'sib-Type' if second else 'sibSb-Type': tag(name, 'SIB-TypeAndTag2' if second else 'SIBSb-TypeAndTag', value_tags.get(name)),
                    'scheduling': schedule(slots, second)}

        sb1 = {'sib-ReferenceList': [
            {'sib-Type': tag(n, 'SIB-TypeAndTag', value_tags.get(n)), 'scheduling': schedule(allocated[n][1])} for n in sb1_names]}
        sb2 = {'sib-ReferenceList': [
            {'sib-Type': tag(n, 'SIB-TypeAndTag', value_tags.get(n)), 'scheduling': schedule(allocated[n][1])} for n in sb2_names]}
        groups = {1: [], 2: [], 3: []}
        for name in ext:
            key = 'systemInfoType' + name[len('SysInfoType'):]
            for index in groups:
                schema = resolve_type('SIB-TypeExt' + (str(index) if index > 1 else ''))[1]
                if key in schema._cont:
                    groups[index].append({
                        'extensionSIB-Type' + (str(index) if index > 1 else ''): (key, 0),
                        'schedulingInfo': schedule(allocated[name][1], second=index == 3),
                        'valueTagInfo': ('cellValueTag', 1)})
                    break
            else:
                raise ValueError(f'No scheduling reference for {name}')
        if groups[1]:
            sb1['v6b0NonCriticalExtensions'] = {
                'sysInfoTypeSB1-v6b0ext': {'extSIBTypeInfoSchedulingInfo-List': groups[1]}}
        if groups[2] or groups[3]:
            node = {'sysInfoTypeSB2-v6b0ext': {}}
            node['v860NonCriticalExtensions'] = {
                'sysInfoTypeSB2-v860ext': {'extSIBTypeInfoSchedulingInfo-List': groups[2]}}
            if groups[3]:
                node['v860NonCriticalExtensions']['vc50NonCriticalExtensions'] = {
                    'sysInfoTypeSB2-vc50ext': {'extSIBTypeInfoSchedulingInfo-List': groups[3]}}
            sb2['v6b0NonCriticalExtensions'] = node
        mib = {'mib-ValueTag': mib_value_tag, 'plmn-Type': ('gsm-MAP', {
            'plmn-Identity': {'mcc': [0, 0, 1], 'mnc': [0, 1]}}),
            'sibSb-ReferenceList': [reference(n) for n in direct + ['SysInfoTypeSB1', 'SysInfoTypeSB2']]}
        objects = {'MasterInformationBlock': mib, 'SysInfoTypeSB1': sb1, 'SysInfoTypeSB2': sb2}
        if sb3_names:
            sb3 = {'sb3-ValueTag': 1, 'sib-ReferenceList': [reference(n, True) for n in sb3_names]}
            objects['SysInfoTypeSB3'] = sb3
            mib['v690NonCriticalExtensions'] = {
                'masterInformationBlock-v690ext': {}, 'v6b0NonCriticalExtensions': {
                    'masterInformationBlock-v6b0ext': {}, 'v860NonCriticalExtensions': {
                        'masterInformationBlock-v860ext': {}, 'vc50NonCriticalExtensions': {
                            'masterInformationBlock-vc50ext': {'sb3-Information': {
                                'sb3-SegCount': guesses['SysInfoTypeSB3'], 'sb3-Sib-Rep': 'frame-64',
                                'second-BCH-Channelizationcode': 16}}}}}}
        updated = {name: segments(wire_bits(name, value), second=name == 'SysInfoTypeSB3')
                   for name, value in objects.items()}
        if all(guesses[name] == count for name, count in updated.items()):
            break
        guesses.update(updated)
    else:
        raise ValueError('Scheduling block sizes did not converge')
    rows = [{'type': 'MasterInformationBlock', 'bch': 1, 'period_frames': 8,
             'segment_sfn': list(range(0, guesses['MasterInformationBlock'] * 2, 2))}]
    for name, (ch, slots) in allocated.items():
        rows.append({'type': name, 'bch': ch,
                     'period_frames': 64 if name == 'SysInfoTypeSB3' else PERIOD,
                     'segment_sfn': slots,
                     'source': available[name]['path'] if name in available else name + '.asn1'})
    for row in rows:
        row.update(seg_count=len(row['segment_sfn']), first_sfn=row['segment_sfn'][0],
                   first_start_ms=row['segment_sfn'][0] * 10,
                   complete_at_ms=(row['segment_sfn'][-1] + 2) * 10,
                   positions=row['segment_sfn'])
    return objects, {'duplex': duplex, 'period_frames': PERIOD, 'frame_ms': 10,
                     'mib_value_tag': mib_value_tag, 'explicit_example_value_tags': value_tags,
                     'formula': 'SFN mod SIB_REP = SIB_POS(i)', 'rows': rows,
                     'excluded': sorted(excluded),
                     'note': 'Catalog acquisition schedule, not an RF-verified cell configuration. '
                             'MIB/SBs and referenced payload sizes are matched. Fixed BCH segments use '
                             '222 data bits (232 on the second BCH), with final padding as specified by 12.1. '
                             'BCH wrappers are not generated. Completion times include a 20 ms BCH TTI '
                             'and exclude UE processing latency.'}
