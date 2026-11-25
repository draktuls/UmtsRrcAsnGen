"""Locally decidable R99 logical-channel/TFS rules (25.331 8.6.4.8, 8.6.5.1).

ASN.1 accepts each CHOICE independently. These procedure rules constrain their
combinations. Stored TFSs are outside this standalone generator's UE context.
"""


def walk(value, path=''):
    if isinstance(value, dict):
        for name, item in value.items():
            current = path + '.' + name if path else name
            yield current, name, item
            yield from walk(item, current)
    elif isinstance(value, tuple) and len(value) == 2 and isinstance(value[0], str):
        yield from walk(value[1], path + ':' + value[0])
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from walk(item, f'{path}[{index}]')


def logical_lists(tfs, path=''):
    return [(current, item) for current, name, item in walk(tfs, path)
            if name == 'logicalChannelList']


def broadcast_tfs(value):
    """Include common-channel TFSs in nested SIB5/6 extension groups too."""
    for path, name, item in walk(value):
        if name.startswith('rach-TransportFormatSet'):
            yield 'rach', path, item
        elif name.startswith('fach-PCH-InformationList') and isinstance(item, list):
            for index, channel in enumerate(item):
                for field, tfs in channel.items():
                    if field.startswith('transportFormatSet'):
                        yield 'downlink', f'{path}[{index}].{field}', tfs


def configure_broadcast_lists(value):
    """Author correct examples; never called to silently repair user input."""
    changes = []
    for role, path, tfs in broadcast_tfs(value):
        required = 'configured' if role == 'rach' else 'allSizes'
        for current, name, item in walk(tfs, path):
            if name == 'logicalChannelList' and item[0] != required:
                changes.append({'path': current, 'old': item[0], 'chosen': required,
                                'reason': '25.331 8.6.5.1 broadcast TFS rule'})
        def apply(item):
            if isinstance(item, dict):
                if 'logicalChannelList' in item:
                    item['logicalChannelList'] = (required, 0)
                for child in item.values():
                    apply(child)
            elif isinstance(item, (tuple, list)):
                for child in item:
                    apply(child)
        apply(tfs)
    return changes


def fail(path, detail, section='8.6.4.8/8.6.5.1'):
    raise ValueError(f'Transport configuration invalid ({section}) at {path}: {detail}')


def check_broadcast(type_name, value):
    count = 0
    for role, path, tfs in broadcast_tfs(value):
        required = 'configured' if role == 'rach' else 'allSizes'
        for current, choice in logical_lists(tfs, type_name + '.' + path):
            count += 1
            if choice[0] != required:
                fail(current, f'{role} broadcast TFS logicalChannelList must be {required}, '
                     f'got {choice[0]}', '8.6.5.1')
    return {'broadcast_tfs_logical_lists_checked': count}


def bearers(body):
    for index, rb in enumerate(body.get('srb-InformationSetupList', [])):
        yield rb.get('rb-Identity', index + 1), f'srb-InformationSetupList[{index}]', rb
    for ri, rab in enumerate(body.get('rab-InformationSetupList', [])):
        for bi, rb in enumerate(rab.get('rb-InformationSetupList', [])):
            yield rb['rb-Identity'], f'rab-InformationSetupList[{ri}].rb-InformationSetupList[{bi}]', rb


def check_uplink(body, initial):
    transports = {}
    for index, item in enumerate(body.get('ul-AddReconfTransChInfoList', [])):
        if 'transportFormatSet' in item:
            key = (item['ul-TransportChannelType'], item['transportChannelIdentity'])
            transports[key] = logical_lists(item['transportFormatSet'], f'ul-AddReconfTransChInfoList[{index}].transportFormatSet')
    mappings, deferred, checked = [], 0, 0
    for rb_id, rb_path, rb in bearers(body):
        for oi, option in enumerate(rb.get('rb-MappingInfo', [])):
            ul = option.get('ul-LogicalChannelMappings')
            if ul is None:
                continue
            choices = [ul[1]] if ul[0] == 'oneLogicalChannel' else ul[1]['ul-LogicalChannelMapping']
            for li, mapping in enumerate(choices):
                path = f'{rb_path}.rb-MappingInfo[{oi}].ul-LogicalChannelMappings[{li}]'
                kind, identity = mapping['ul-TransportChannelType']
                choice = mapping['rlc-SizeList']
                record = {'rb': rb_id, 'logical_index': li, 'path': path, 'key': (kind, identity),
                          'size_choice': choice}
                mappings.append(record)
                if kind == 'rach':
                    if choice[0] != 'explicitList':
                        fail(path, 'RACH RB mapping requires an explicit RLC size list')
                    deferred += 1  # Its indices refer to the broadcast PRACH TFS.
                elif record['key'] not in transports:
                    if initial and kind == 'dch':
                        # A present DCH with an omitted TFS is also dependent on context.
                        present = any(x['ul-TransportChannelType'] == kind and x['transportChannelIdentity'] == identity
                                      for x in body.get('ul-AddReconfTransChInfoList', []))
                        if not present:
                            fail(path, f'UL DCH {identity} is not established by this initial setup')
                    deferred += 1
    for key, tfs_lists in transports.items():
        modes = {choice[0] for _, choice in tfs_lists}
        if 'configured' in modes and len(modes) != 1:
            fail(str(key), 'TFS cannot mix configured logical lists with allSizes/explicitList', '8.6.5.1')
        relevant = [m for m in mappings if m['key'] == key]
        for m in relevant:
            mode, entries = m['size_choice']
            if mode in ('allSizes', 'explicitList') and modes != {'configured'}:
                fail(m['path'], f'UL {key[0]} {key[1]} rlc-SizeList {mode} requires every TFS '
                     'logicalChannelList to be configured (not allSizes)')
            if mode == 'explicitList' and any(not 1 <= e['rlc-SizeIndex'] <= len(tfs_lists) for e in entries):
                fail(m['path'], 'explicit RLC size index does not exist in the supplied TFS')
            if mode == 'configured' and not any(choice[0] == 'allSizes' or
                    choice[0] == 'explicitList' and any(e['rb-Identity'] == m['rb'] and
                        e.get('logChOfRb', 0) == m['logical_index'] for e in choice[1])
                    for _, choice in tfs_lists):
                fail(m['path'], f'UL {key[0]} {key[1]} configured RLC size list requires a TFS '
                     'allSizes logical list or an explicit list containing this RB/logical channel')
            checked += 1
        for path, choice in tfs_lists:
            if choice[0] == 'explicitList':
                for entry in choice[1]:
                    matching = [m for m in relevant if entry['rb-Identity'] == m['rb'] and
                                entry.get('logChOfRb', 0) == m['logical_index']]
                    if not matching and not initial:
                        deferred += 1  # A bearer already established in the UE may be referenced.
                    elif not any(m['size_choice'][0] == 'configured' for m in matching):
                        fail(path, 'explicit logical list references an unmapped RB/logical channel '
                             'or an RB whose RLC size list is not configured')
    return {'uplink_rb_tfs_pairs_checked': checked, 'stored_or_broadcast_tfs_dependencies': deferred}


def validate_transport_config(type_name, value):
    if type_name in ('SysInfoType5', 'SysInfoType6'):
        audit = check_broadcast(type_name, value)
    else:
        selected = value
        if type_name in ('DL-CCCH-Message', 'DL-DCCH-Message'):
            label, selected = value['message']
            type_name = {'rrcConnectionSetup': 'RRCConnectionSetup', 'radioBearerSetup': 'RadioBearerSetup'}.get(label)
        if type_name not in ('RRCConnectionSetup', 'RadioBearerSetup') or selected[0] != 'r3':
            return None
        field = 'rrcConnectionSetup-r3' if type_name == 'RRCConnectionSetup' else 'radioBearerSetup-r3'
        audit = check_uplink(selected[1][field], initial=type_name == 'RRCConnectionSetup')
    return {'status': 'pass', 'sections': ['8.6.4.8', '8.6.5.1'], **audit,
            'scope': 'Supplied common TFS and UL RB/TFS relationships; stored UE context and RF allocation are not asserted'}
