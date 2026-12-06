"""Load the asn1c reference codec from a source checkout or frozen executable."""
import ctypes as ct
from pathlib import Path
import sys


BUILD = Path(__file__).resolve().parents[2] / 'build'
NATIVE = BUILD / ('ninja-linux' if sys.platform == 'linux' else 'ninja')
EXE_SUFFIX = '.exe' if sys.platform == 'win32' else ''


def native_executable(name):
    return NATIVE / (name + EXE_SUFFIX)


def bridge_filename(fixed=False):
    stem = 'codec_bridge_fixed' if fixed else 'codec_bridge'
    return stem + '.dll' if sys.platform == 'win32' else 'lib' + stem + '.so'


class Bridge:
    def __init__(self, fixed=False):
        root = Path(sys._MEIPASS) if getattr(sys, 'frozen', False) else NATIVE
        self.lib = ct.CDLL(str(root / bridge_filename(fixed)))
        self.buf = ct.create_string_buffer(2 * 1024 * 1024)
        self.bits, self.length = ct.c_size_t(), ct.c_size_t()
        self.lib.ber_to_uper.argtypes = [ct.c_char_p, ct.c_char_p, ct.c_size_t, ct.c_void_p,
                                         ct.c_size_t, ct.POINTER(ct.c_size_t)]
        self.lib.uper_to_der.argtypes = [ct.c_char_p, ct.c_char_p, ct.c_size_t, ct.c_void_p,
                                        ct.c_size_t, ct.POINTER(ct.c_size_t), ct.POINTER(ct.c_size_t)]

    def encode(self, name, ber):
        status = self.lib.ber_to_uper(name.encode(), ber, len(ber), self.buf, len(self.buf), ct.byref(self.bits))
        if status:
            errors = {-1: 'type not present in the C codec catalog', -2: 'BER value transfer failed',
                      -3: 'ASN.1 constraint failure', -4: 'UPER encoding failed or output too large'}
            raise ValueError(f'asn1c {name}: {errors.get(status, status)}')
        return self.buf.raw[:(self.bits.value + 7) // 8], self.bits.value

    def decode(self, name, data):
        status = self.lib.uper_to_der(name.encode(), data, len(data), self.buf, len(self.buf),
                                     ct.byref(self.length), ct.byref(self.bits))
        if status:
            raise ValueError(f'asn1c UPER decoding failed for {name}: status {status}')
        return self.buf.raw[:self.length.value], self.bits.value
