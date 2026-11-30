# 0007 终端 = xterm.js 前端 + 后端 PTY（Windows ConPTY 优先）

背景：要跑 vim/top 这类 TUI，管道不行。

决定：前端 `@xterm/xterm`；后端 Windows 用 `pywinpty`（ConPTY），POSIX 用 `pty`；16ms 合帧、32KB 分片、1MB/256KB 背压。

理由：① xterm.js 是唯一成熟 VT 实现；② ConPTY 是 Windows 上唯一真 PTY；③ 合帧与背压是解决“大输出卡死”的必需手段。

后果：老系统（<Win10 1809）不支持本地终端；需要处理 IME 与编码（GBK）。

何时重审：需要 GUI 图形终端或 X11 转发（不在范围内）。
