"""PyInstaller 실행 파일 진입점 (EVE.exe)."""
import sys

from eve.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
