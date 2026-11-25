"""Deterministic ASN.1 boundary examples with an explicit selection audit."""
import copy
import hashlib
import re

from asn1_value import resolve_type

PROFILES = ('minimal', 'normal', 'extreme')
SIB_PATTERN = re.compile(r'SysInfoType\d+(?:bis|ter|-\d+)?$')


def sib_types():
    import rrc_r19
    return [n for n in rrc_r19.InformationElements._type_ if SIB_PATTERN.fullmatch(n)]


class Builder:
    def __init__(self, profile, list_cap=8, duplex='fdd'):
        if profile not in PROFILES:
            raise ValueError(f'Unknown profile: {profile}')
        self.profile, self.list_cap, self.duplex = profile, list_cap, duplex
        self.audit = {'choices': [], 'omitted': [], 'bounded_lists': [], 'unbounded': []}
        self.nodes = 0

    def count(self, obj, path, default=0):
        constraint = getattr(obj, '_const_sz', None)
        lo = max(0, int(constraint.lb)) if constraint and constraint.lb is not None else default
        hi = int(constraint.ub) if constraint and constraint.ub is not None else None
        if self.profile == 'minimal':
            return lo
        if self.profile == 'normal':
            return min(hi, max(lo, 1)) if hi is not None else max(lo, 1)
        limit = self.list_cap if obj.TYPE in ('SEQUENCE OF', 'SET OF') else 32
        upper = max(lo, min(hi if hi is not None else limit, limit))
        n = lo + self.sample(path, upper - lo + 1)
        if hi is None:
            self.audit['unbounded'].append({'path': path, 'chosen': n})
        elif n < hi:
            self.audit['bounded_lists'].append({'path': path, 'chosen': n, 'schema_max': hi})
        return n

    @staticmethod
    def sample(path, size):
        if size <= 1:
            return 0
        indices = re.findall(r'\[(\d+)\]', path)
        index = int(indices[-1]) if indices else 0
        base = re.sub(r'\[\d+\]', '[]', path)
        seed = int.from_bytes(hashlib.sha256(base.encode()).digest()[:4], 'big')
        positions = [0, size - 1, (size - 1) // 2, 1, max(0, size - 2),
                     (size - 1) // 4, 3 * (size - 1) // 4, (size - 1) // 3]
        return positions[(seed + index) % len(positions)]

    def scalar(self, obj, path):
        constraint = getattr(obj, '_const_val', None)
        lo = constraint.lb if constraint and constraint.lb is not None else 0
        hi = constraint.ub if constraint and constraint.ub is not None else max(lo, 255)
        if self.profile == 'minimal':
            return lo
        if self.profile == 'extreme':
            value = lo + self.sample(path, hi - lo + 1)
            return value if not constraint or constraint.in_root(value) else lo
        if lo <= 0 <= hi:
            value = 0
        else:
            value = (lo + hi) // 2
        if constraint and not constraint.in_root(value):
            value = lo
        return value

    def choice(self, obj, path):
        names = list(obj._root)
        viable = [n for n in names if not n.lower().startswith(('spare', 'dummy'))]
        names = viable or names
        if self.duplex == 'fdd' and 'convolutional' in names:
            selected = 'convolutional'
            self.audit['choices'].append({'path': path, 'selected': selected,
                                           'alternatives': list(obj._cont)})
            return selected
        mode_order = ('tdd', 'tdd384', 'tdd128', 'tdd768', 'fdd') if self.duplex == 'tdd' else ('fdd', 'tdd', 'tdd384')
        for preferred in (*mode_order, 'setup', 'explicit', 'rlc-Info', 'gsm-MAP', 'dedicatedTransChTFS',
                          'normalTFCI-Signalling', 'complete', 'noDiscard'):
            if preferred in names:
                selected = preferred
                break
        else:
            selected = names[0]
            if self.profile == 'extreme' and obj._name not in ('criticalExtensions', 'modeSpecificInfo'):
                # Prefer a populated alternative over NULL when exercising fields.
                selected = max(names, key=lambda n: self.richness(obj._cont[n]))
        self.audit['choices'].append({'path': path, 'selected': selected,
                                       'alternatives': list(obj._cont)})
        return selected

    @staticmethod
    def richness(obj):
        if obj.TYPE in ('SEQUENCE', 'SET'):
            return 10 + len(obj._cont)
        if obj.TYPE in ('SEQUENCE OF', 'SET OF'):
            return 8
        if obj.TYPE == 'CHOICE':
            return 5
        return 0 if obj.TYPE == 'NULL' else 1

    def value(self, obj, path='', ancestors=()):
        self.nodes += 1
        if self.nodes > 1500000:
            raise ValueError(f'Example exceeds node budget at {path}; reduce list cap')
        path = path or obj._name
        if len(ancestors) > 100:
            raise ValueError(f'Recursive example at {path}')
        ancestors = ancestors + (id(obj),)
        kind = obj.TYPE
        if kind in ('SEQUENCE', 'SET'):
            result = {}
            for name, field in obj._cont.items():
                optional = field._opt or field._def is not None
                include = not optional or self.profile == 'extreme'
                if optional and (name.lower().startswith(('dummy', 'spare')) or name.endswith('-add-ext')):
                    include = False
                    reason = 'obsolete/reserved field or opaque later-extension container'
                else:
                    reason = 'optional/default omitted in this profile'
                if include:
                    result[name] = self.value(field, path + '.' + name, ancestors)
                else:
                    self.audit['omitted'].append({'path': path + '.' + name, 'reason': reason})
            return result
        if kind == 'CHOICE':
            selected = self.choice(obj, path)
            return selected, self.value(obj._cont[selected], path + ':' + selected, ancestors)
        if kind in ('SEQUENCE OF', 'SET OF'):
            return [self.value(obj._cont, f'{path}[{i}]', ancestors)
                    for i in range(self.count(obj, path, 1))]
        if kind == 'INTEGER':
            return self.scalar(obj, path)
        if kind == 'ENUMERATED':
            names = [n for n in obj._root if not n.lower().startswith(('spare', 'reserved', 'dummy'))]
            names = names or list(obj._root)
            if self.profile == 'minimal':
                return names[0]
            if self.profile == 'extreme':
                return names[self.sample(path, len(names))]
            return names[(len(names) - 1) // 2]
        if kind == 'BOOLEAN':
            return self.profile == 'extreme' and bool(self.sample(path, 2))
        if kind == 'NULL':
            return 0
        if kind == 'BIT STRING':
            n = self.count(obj, path)
            pattern = [0, (1 << n) - 1, int('10' * ((n + 1) // 2), 2) & ((1 << n) - 1) if n else 0]
            return (pattern[self.sample(path, len(pattern))] if self.profile == 'extreme' else 0, n)
        if kind == 'OCTET STRING':
            return bytes([255 if self.profile == 'extreme' else 0]) * self.count(obj, path)
        if kind in ('UTF8String', 'IA5String', 'PrintableString', 'VisibleString', 'NumericString',
                    'BMPString', 'UniversalString'):
            n = self.count(obj, path)
            return ('9' if kind == 'NumericString' else 'Z' if self.profile == 'extreme' else 'A') * n
        raise ValueError(f'Unsupported ASN.1 example type {kind} at {path}')

    def build(self, type_name, module=None):
        module, obj = resolve_type(type_name, module)
        value = self.value(obj)
        obj.set_val(copy.deepcopy(value))
        return module, obj, value
