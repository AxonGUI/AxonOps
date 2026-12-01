# 13 运行与运维


> 实现状态以 [11 实现现状](11-testing-roadmap.md#实现现状v0115) 为准；本文里标「计划」的条目尚未落地。
> 这一篇回答「我怎么把它装起来、升级、备份、出问题怎么查」。
> 设计文档之前缺了这一层：01–12 讲的是产品与实现，没有一个从零到能用的路径。

## 安装

三种方式，按用户类型分：

| 方式 | 给谁 | 怎么做 |
| --- | --- | --- |
| 安装包（Release） | 终端用户 | 下载对应平台压缩包 → 解压 → 运行 `AxonOps`；不写注册表、不装服务 |
| 源码运行 | 想看代码 / 改代码 | `uv sync --extra dev` → `uv run axonops` |
| 从源码构建 | 打包者 | `uv run python tools/build.py` → `dist/AxonOps/` |

**系统要求**

| 项 | 要求 |
| --- | --- |
| 系统 | Windows 10+（x64）、macOS 12+（arm64 / x64）、Linux x64（glibc ≥ 2.28） |
| 内存 | 建议 4 GB（应用常驻约 450–700 MB，取决于窗口与文档大小） |
| 磁盘 | 程序约 400 MB；数据另算 |
| Python（仅源码运行） | 3.12 / 3.13 / 3.14 / 3.15 |

**Linux 额外依赖**：Qt/xcb 库（`libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1
libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0`
+ `libgl1-mesa-dri`）；串口要加入 `dialout` 组。

**Windows 抓包**（可选插件）需要 Npcap；串口驱动由设备厂商提供。

### 首次启动

1. 建数据目录（`~/.axonops`，或 `--data-dir` 指定；Windows 为 `%USERPROFILE%\.axonops`）；
2. 首次向导三步：语言（中/英）→ 数据目录 → 是否生成示例工作区（3 篇示例文档 + 1 个本地终端会话）；
3. 生成默认配置 `settings.json`（见 14 的配置表），不覆盖已存在项；
4. 打开主窗口，停在「设备库为空」的引导页（按钮：新建连接 / 打开示例 / 导入会话）。

导入 MobaXterm 会话（`MobaXterm.ini` 解析）是 P1，不在首发。

## 升级

**程序与数据分离**：升级只替换程序目录，`~/.axonops` 不动。

启动时按顺序做四件事：

1. 读 `schema_version`（数据库）与 `workspace_format`（工作区）；
2. 需要迁移 → **先备份** `axonops.db.bak-<旧版本>-<时间戳>`，再按 `migrations/NNN_*.sql` 顺序执行；
3. 迁移失败 → 回滚到备份、以只读模式启动、提示导出诊断包；
4. 版本三元组不满足兼容矩阵（见 14）→ 拒绝启动并说明原因，不「尽力而为」。

**降级不支持**：迁移是不可逆的。想退回旧版只能用备份恢复，界面在更新前会明说这一点。

## 卸载与数据保留

- 卸载 / 删程序目录**不删数据**；
- 设置里「清除全部数据」需要输入 `CLEAR` 二次确认，并列出将删除的路径与大小；
- 不写系统服务、不写开机启动（除非用户在设置里显式打开）。

## 备份、恢复、迁移

**导出备份**（设置 → 数据 → 导出备份）：生成一个 zip：

```
axonops-backup-2026-11-30.zip
├─ manifest.json          # 版本三元组、生成时间、文件清单与 sha256
├─ axonops.db
├─ workspace/             # 文档与附件
├─ keys/                  # 可选（不含钥匙串内容）
└─ runs/                  # 可选（自动化原始日志，通常很大，默认不含）
```

**恢复**：选 zip → 校验 manifest 与 sha256 → 解到**新目录**（不覆盖现有）→ 提示切换。

**换机器要知道的两件事**：① 钥匙串不随包走，密码/私钥口令要重新输入；② 插件按 `plugin_id`
重新解析，本地目录插件需一起拷。

**用 git 管 workspace**：`.mdoc` 是文本，天然可 diff。建议 `.gitignore` 掉 `.axonops/`、
`assets/*.cast` 这类大文件（或者用 LFS），文档本身进库。

## 日志与诊断

| 命令 | 作用 |
| --- | --- |
| `axonops --doctor` | 自检：依赖、系统库、数据库完整性、钥匙串可用、目录权限、端口占用、插件加载 |
| `axonops --safe-mode` | 禁插件、禁 AI、禁自动重连，用于排查「是不是插件/网络搞的」 |
| `axonops --log-level debug` | 临时开调试日志（不写进配置） |
| 设置 → 导出诊断包 | 日志尾部 + 配置摘要 + 版本三元组 + 系统信息，**过脱敏管道**后打包 |

日志：`~/.axonops/logs/axonops.log`，按 20 MB × 5 滚动；崩溃另写 `crash.log`（异常栈 +
最近 200 条日志 + 版本号）。**不上传任何东西**。

常见故障对照表：

| 现象 | 先查什么 |
| --- | --- |
| 窗口白屏 | `--safe-mode` 是否恢复；若恢复 → 插件；看 `crash.log` 的 renderer 崩溃记录 |
| 终端乱码 | 设备编码设置（UTF-8 / GBK）；串口波特率与校验 |
| 连不上 | `--doctor` 的网络与 known_hosts；跳板链是否可达；钥匙串是否解锁 |
| 串口打不开 | Linux 的 `dialout` 组、Windows 的 COM 口被占用、macOS 的驱动 |
| AI 无响应 | 窗口③ 的 DSH 是否在跑（`ai/dsh.pid`、端口）、`ai.enabled` 与工具开关、DSH 里配的模型端点能否直连 |
| 插件没生效 | 插件页的加载错误、API 版本、权限声明 |

## 数据目录

| 平台 | 路径 |
| --- | --- |
| Windows | `%APPDATA%\AxonOps` |
| Linux / macOS | `~/.local/share/AxonOps` |

`AXONOPS_HOME` 可覆盖（验收脚本用它建临时目录）。库文件 `axonops.db`；记录在工作区目录下；
DSH 自己的数据在 `<数据目录>/ai/dsh-home`（与用户 `~/.dsh` 隔离，见 [18](18-three-windows.md)）。

## 单实例与并发（计划）

> 尚未实现：当前没有 `instance.lock`/`--allow-multi-instance`。


- **默认单实例**：`~/.axonops/instance.lock` 里存 PID + 启动时间；第二次启动时通过本地
  套接字/命名管道唤起已运行实例并把窗口前置，自己退出。
- `--allow-multi-instance` 只给测试用：SQLite 开 WAL，工作区用文件锁，**不做保证**——
  两个实例同时改同一篇 `.mdoc` 会以「外部修改」提示取代静默覆盖。
- **外部修改**：打开中的文档被外部编辑器改过（mtime/sha 变化）→ 提示三选：
  重新加载 / 保留我的（另存为副本）/ 合并（仅当无冲突块）。

## 平台差异

目标：**Windows 一等公民**（真实用户在主战场）；当前验收：**Linux 先行**（用户 2026-12-01 定，多平台打包收尾再补）。实现细节见 [15 Windows 优先](15-windows.md)。

| 项 | Windows（一等公民） | macOS | Linux |
| --- | --- | --- | --- |
| 本地终端 | **ConPTY（`pywinpty`），必需** | `pty` | `pty` |
| 串口名 | `COM3` | `/dev/tty.usbserial-*` | `/dev/ttyUSB0` |
| 钥匙串 | Windows Credential Manager | Keychain | Secret Service（GNOME Keyring / KWallet），无则退回加密文件 + 主密码 |
| 抓包 | Npcap | BPF 权限（`/dev/bpf*`） | `CAP_NET_RAW` 或 root |
| 字体 | Consolas / Cascadia Mono | SF Mono / Menlo | 系统等宽（可配） |
| 高 DPI | Qt 自动缩放，xterm 单独设 `devicePixelRatio` | 同 | 同 |

## 发布流程

1. 版本号只有一处：`axonops/__init__.py` 的 `__version__`（`pyproject.toml` 用 `dynamic` 读它）；
   `web/package.json` 的 version 不参与发布，不必同步。
2. CHANGELOG 写「用户能感知的变化」，不写内部重构；
3. `tools/build_app.py` 出 onedir 产物 + `--smoke` 自检（能起窗口、能开本地终端、能建文档）；
   当前只做 Linux；Windows/macOS 的打包在收尾阶段恢复（`release.yml` 的 job 保留）。
4. 打 tag → Release 附产物 + sha256；
5. 升级说明里写明：schema 是否迁移、格式版本是否变化、插件 API 是否破坏。
