"""Wrap one uplink dedicated-control payload in UL-DCCH-Message."""
import sys
from generator import main

if __name__ == '__main__':
    main(['ul-dcch', *sys.argv[1:]])
