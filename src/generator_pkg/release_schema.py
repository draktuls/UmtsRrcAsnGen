"""Verify values and meaningful UPER bits against pinned historical schemas."""
from copy import deepcopy
from importlib import import_module

STANDARDS = {'r11': '3GPP TS 25.331 V11.18.0', 'r14': '3GPP TS 25.331 V14.5.0'}


def check_extensions(node, value):
    if node.TYPE in ('SEQUENCE', 'SET'):
        for key, item in value.items():
            if key not in node._cont:
                raise ValueError(f'{node._name}.{key} is unknown to the selected schema')
            if key.endswith('-add-ext') and isinstance(item, tuple) and isinstance(item[0], int):
                raise ValueError(f'cannot verify the contents of opaque extension {key}')
            check_extensions(node._cont[key], item)
    elif node.TYPE == 'CHOICE':
        key, item = value
        if key not in node._cont or (key == 'criticalExtensions' and item == {}):
            raise ValueError(f'unsupported {node._name} alternative {key}')
        check_extensions(node._cont[key], item)
    elif node.TYPE in ('SEQUENCE OF', 'SET OF'):
        for item in value:
            check_extensions(node._cont, item)
    elif node.TYPE in ('BIT STRING', 'OCTET STRING') and node._const_cont is not None:
        if not isinstance(value, tuple) or isinstance(value[0], int):
            raise ValueError(f'{node._name} requires a decoded CONTAINING value for release validation')
        check_extensions(node._const_cont, value[1])
    elif node.TYPE == 'ENUMERATED' and value not in node._cont:
        raise ValueError(f'{node._name} value {value} is unknown to the selected schema')


def validate(release, module, name, value, data, bits):
    reference = import_module(f'rrc_{release}_ref')
    namespace = getattr(reference, release.upper() + 'Ref_' + module.replace('-', '_'), None)
    if namespace is None or name not in namespace._type_:
        raise ValueError(f'{module}.{name} is absent from Release {release[1:]}')
    obj = getattr(namespace, name.replace('-', '_'))
    obj.reset_val()
    try:
        check_extensions(obj, value)
        obj.set_val(deepcopy(value))
        if obj.to_uper() != data or obj._to_per_ws().get_bl() != bits:
            raise ValueError('UPER bytes or meaningful bit length differ')
    except Exception as exc:
        raise ValueError(f'{name} is incompatible with Release {release[1:]}: {str(exc)[:400]}') from exc
    return {'standard': STANDARDS[release], 'release': release, 'reference_uper_match': True, 'reference_bits': bits}
