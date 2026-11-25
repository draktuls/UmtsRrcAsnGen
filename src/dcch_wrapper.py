"""Standalone DL-DCCH parent program (dedicated downlink RRC messages)."""
import sys
from generator import main

if __name__ == '__main__':
    main(['dcch', *sys.argv[1:]])
