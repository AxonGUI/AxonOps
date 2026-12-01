# 架构决策记录（ADR）

一条一页：背景、决定、理由、后果、何时重审。改主意时新增一条，不要改旧的。

- [0001 运行时用 Axon，而不是 Electron/Tauri](0001-运行时用-Axon-而不是-Electron-Tauri.md)
- [0002 一个窗口三个区域 + 可撕出，而不是三个独立窗口](0002-一个窗口三个区域-可撕出-而不是三个独立窗口.md)
- [0003 记录采用暂存加显式 flush，不自动记录](0003-记录采用暂存加显式-flush-不自动记录.md)
- [0004 .mdoc 用 ProseMirror JSON 存正文，另给源文本视图](0004-mdoc-用-ProseMirror-JSON-存正文-另给源文本视图.md)
- [0005 插件 = manifest 声明 + Python/Web 双入口](0005-插件-manifest-声明-Python-Web-双入口.md)
- [0006 AI 默认关闭、逐项开关、危险动作必须确认](0006-AI-默认关闭-逐项开关-危险动作必须确认.md)
- [0007 终端 = xterm.js 前端 + 后端 PTY（Windows ConPTY 优先）](0007-终端-xterm-js-前端-后端-PTY-Windows-ConPTY-优先.md)
- [0008 传输自己实现分块 + 断点续传](0008-传输自己实现分块-断点续传.md)
- [0009 打包 PyInstaller onedir，暂不签名](0009-打包-PyInstaller-onedir-暂不签名.md)
- [0010 Windows 优先](0010-Windows-优先.md)
- [0011 存储 SQLite + 手写迁移，不用 Alembic](0011-存储-SQLite-手写迁移-不用-Alembic.md)
- [0012 测试：进程内 asyncssh 夹具 + 真窗口可见性检查](0012-测试-进程内-asyncssh-夹具-真窗口可见性检查.md)
- [0013 三个独立窗口，AI 窗口内嵌完整 DSH](0013-三个独立窗口-AI-内嵌-DSH.md)（取代 0002）
- [0014 验收先只在 Linux，多平台打包收尾](0014-验收先只在-Linux-多平台打包收尾.md)（修订 0010）
