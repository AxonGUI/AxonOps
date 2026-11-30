"""PyInstaller 的入口脚本：只做一件事——把控制权交给 axonops.__main__。"""

import sys

from axonops.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
