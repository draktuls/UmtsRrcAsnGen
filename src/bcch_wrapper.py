"""Parent program: information-block input -> encoded BCCH message buffers."""
import sys
from generator import main

if __name__ == '__main__':
    main(['bcch', *sys.argv[1:]])
