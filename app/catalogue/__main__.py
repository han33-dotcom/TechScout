"""``python -m app.catalogue refresh`` and ``search``: the commands of ``app.catalogue.search``."""
import sys

from app.catalogue.search import main

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
