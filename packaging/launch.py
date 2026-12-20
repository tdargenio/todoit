"""PyInstaller entry point (absolute import, so the frozen app finds the package)."""
import sys

from todoit.app import main

if __name__ == "__main__":
    sys.exit(main())
