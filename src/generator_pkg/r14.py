"""Release 14 validation entry point."""
from generator_pkg import release_schema

STANDARD = release_schema.STANDARDS["r14"]


def validate(module, name, value, data, bits):
    return release_schema.validate("r14", module, name, value, data, bits)
