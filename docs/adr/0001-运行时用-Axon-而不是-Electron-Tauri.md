# 0001 运行时用 Axon，而不是 Electron/Tauri

背景：需要 Python 侧真跑 SSH/SFTP/pytest，界面要 Web 表达力。

决定：用 `axon-gui`（Python 后端 + Qt WebEngine + Web 前端）。

理由：① 后端能力全在 Python 生态（asyncssh/pyserial/pytest），Electron 要 Node 侧再跨语言；② Tauri 要 Rust 重写协议栈；③ Axon 已有通道/类型生成/多窗口/崩溃恢复/打包链路。

后果：包体 200MB 量级（QtWebEngine）；需要处理 Qt 的线程与信号；受 Axon 版本约束。

何时重审：Axon 无法满足某个硬需求（如需要 GPU 渲染路径），或包体成为主要投诉。
