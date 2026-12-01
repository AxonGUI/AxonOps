# 0010 Windows 优先

> **已被 0014 修订（2026-12-01）**：目标平台仍是 Windows 优先，但当前验收只在 Linux。
背景：目标用户（网络工程师/现场交付）绝大多数用 Windows。

决定：Windows 是一等公民，CI 主矩阵在 `windows-latest`；跨平台冲突以 Windows 行为为准。

理由：见 docs/15；Windows 的编码、路径、进程、权限语义差异最大，先把它做对。

后果：macOS/Linux 只保证核心路径；某些特性（原生菜单）只有 Windows 实现。

何时重审：macOS 用户占比显著上升。
