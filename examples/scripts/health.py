"""巡检示例：跑 ping / 看接口状态。

用法：把本文件复制到 `<状态目录>/scripts/`（工作台「脚本」页能看到），
参数里给 `"conn": "<连接 id>"`（设备页里那条连接的 id）。
"""

from __future__ import annotations

from axonops.testkit import device, params


def test_reachable() -> None:
    """设备能连上、能执行命令。"""
    values = params()
    conn_id = values.get("conn")
    if conn_id is None:
        return  # 没给设备就当跳过，不假装失败
    with device(str(conn_id)) as dev:
        dev.start_shell()
        dev.write("echo axonops-ok\n")
        deadline = __import__("time").time() + 10
        text = ""
        while __import__("time").time() < deadline and "axonops-ok" not in text:
            text += dev.read()
        assert "axonops-ok" in text
