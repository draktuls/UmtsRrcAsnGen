"""Standalone DL-CCCH parent program (RRCConnectionSetup and other CCCH PDUs)."""
import sys
from generator import main

if __name__ == '__main__':
    main(['ccch', *sys.argv[1:]])
