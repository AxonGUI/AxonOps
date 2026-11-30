# 16 实现前的探针（spike）

> 目的：在写 M0 之前，把「可能推翻设计」的三件事先跑通，结论落成可复跑的脚本。
> 探针代码在 `spikes/`，CI 里每次推送都跑。

## 已跑通：asyncssh 同进程双角色

`spikes/spike_ssh/spike.py`（CI: `spikes` job，Windows + Linux × Python 3.12/3.15）。

要验证的三件事，结果全部成立：

| 问题 | 结果 |
| --- | --- |
| 一个进程能不能起真 SSH 服务端当「设备」 | 能（`asyncssh.create_server` + 自定义 `SSHServerSession`） |
| 客户端的交互 shell 能不能像真设备一问一答（含中文） | 能：`display version` 回 VRP 版本、中文「设备型号」、提示符 `<S5735>` |
| 端口转发（`direct-tcpip`）能不能同进程打通 | 能：经 SSH 转发读到本地 HTTP 的 `200 OK`；服务端需实现 `connection_requested` |

踩到的两个坑（已写进脚本注释，避免 M0 重踩）：

1. `session_requested` 只覆盖 shell；`conn.run()` 走 `exec`，要在 session 里实现
   `exec_requested()` 并返回 `True`，否则 `ChannelOpenError: Session request failed`；
2. exec 的输出与 `exit()` **不能在 `exec_requested` 里同步写**——请求回包还没发出去，
   客户端会一直等。要 `loop.call_soon(...)` 推到下一轮再写。

**对 M1 的意义**：集成测试不需要网络、不需要真交换机、不需要 root；设备命令集写成
Python 类即可。M1 的 `fixtures/device.py` 直接把这个脚本泛化。

## 待跑：本地终端 × Axon × Windows

要验证：ConPTY 的字节流经 Axon 通道送到 xterm.js 是否满足（`vim` 全屏、`ping` 的 Ctrl+C、
resize、中文不乱码、大输出不卡）。

本机（Linux）只能先验 POSIX `pty` 版本；Windows 版本需要在 win-axon 虚机上跑，
结论写回本节。判据：`vim` 能进能出、`Ctrl+C` 能中断、`top` 刷新正常、8MB 输出不崩。

## 待跑：TipTap 自定义块往返与性能

要验证：① 自定义节点（命令块/输出块/传输块/测试结果块）序列化 → 反序列化内容一致；
② 1MB 文档（约 2000 个块）打开、滚动、编辑的耗时。

判据：往返 JSON 深度相等；1MB 文档首屏 ≤300ms、滚动不掉帧。

## 结论怎么用

- 探针结果**可以推翻设计**：例如 ConPTY 在 QtWebEngine 里若吞吐不达标，就要改成
  「xterm 走 WebSocket 直连本地 relay」而不是 Axon 通道；
- 结论写进本篇 + `docs/notes/verified`（等文档站有位置时），代码留在 `spikes/` 供回归。
