"""测试公共准备：把 Python 3.15 的惰性导入钉死（见 axonops/ssh/session.py 的说明）。"""

from __future__ import annotations

import axonops.ssh.session  # noqa: F401 - 导入即预热 ThreadPoolExecutor
