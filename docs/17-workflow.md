# 17 规范化落地：现成 workflow 的取舍

> 结论先说：**发布/质量这类「机器能判对错」的环节，直接用现成生态；需求/流程这类「判断性」环节，
> 我们已有的 16 篇 + ADR + schema 就是规范，不再叠一层。**

## 一、可直接用（已采用或建议采用）

| 环节 | 现成方案 | 我们怎么用 | 状态 |
| --- | --- | --- | --- |
| Git 钩子 | `pre-commit` + `pre-commit-hooks` + `ruff-pre-commit` | 尾空格、EOF、JSON/YAML 合法性、大文件、ruff 格式化；契约检查做成 local hook | **已接**（`.pre-commit-config.yaml`） |
| Python 依赖/环境 | `uv`（`setup-uv` action、`uv sync --extra dev`） | 与四个仓一致；CI 钉 `v10.4.0`（无浮动 `v10` 标签） | 已用 |
| 打包发布（PyPI） | `pypa/gh-action-pypi-publish` + Trusted Publishing | Axon / AxonShell 已用；AxonOps 目前不发 PyPI（桌面应用） | 既有 |
| Release 资产 | `softprops/action-gh-release` | 打 tag → 三平台产物 + sha256 | 已接（`.github/workflows/release.yml`，当前以 Linux 为主） |
| 跨平台二进制 | GitHub Reusable Workflows（如 `repomatic` 的编译矩阵思路） | 参考其矩阵组织，但产物用我们的 PyInstaller onedir；不整包引入 repomatic（它会接管版本/标签/changelog，与四仓既有流程冲突） | 参考 |
| 规范驱动（SDD） | `github/spec-kit`（constitution → specify → plan → tasks → implement）、`OpenSpec`（delta spec：proposal/specs/design/tasks） | **只借两条纪律**：① 每个里程碑先写验收（`tools/accept_m0.py` 已做）；② 变更写成 delta（ADR 的「何时重审」已做）。不引入 CLI 与目录结构 | 借鉴 |
| 契约代码生成 | `datamodel-code-generator`（JSON Schema → Python 模型）、`json-schema-to-typescript` | 从 `contracts/*.schema.json` 生成 `axonops/contracts.py` 与 `web/src/contracts.ts`，CI 校验生成物不过期 | 已接（`tools/gen_contracts.py` + `tools/check_contracts.py`） |

## 二、明确不引入

| 方案 | 为什么不 |
| --- | --- |
| `spec-kit` / `OpenSpec` 整包 | 我们已有 16 篇设计 + 12 条 ADR + 3 个 schema 作为单一真相源；再把 `.specify/` 或 `openspec/` 叠上去就是两套规格，改一处忘另一处。它们的价值在「从零开始、团队大、AI 主导」，我们不是。 |
| `repomatic` 整包 | 它接管版本号、tag、changelog、发布——四仓已经有自己的发布链（PR-only + tag + dispatch），引入会形成第二套发布路径。它的「跨平台矩阵 + 复用 workflow」组织方式值得抄。 |
| `semantic-release` / `commitizen` 强制提交格式 | 我们的提交信息是工程语言（「为什么」写在正文），强制 `feat(scope):` 收益低；PR 标题已足够生成 release notes。 |
| `tox` / `nox` | `uv` + `pytest` 已够；多 Python 版本用 CI matrix（已验证 3.12–3.15）。 |
| `pact` 契约测试 | 我们没有服务间消费者；契约是「事件/清单 schema」，用 JSON Schema + 示例即可。 |
| `playwright` 引入 Electron 那套 | 我们跑的是真 Qt 窗口，判据用 `isVisible()/isExposed()` + 页面断言，见 Axon 的 `run_window_visibility_test.py`。 |

## 三、为什么是这两条纪律，而不是整套 SDD

SDD 的核心主张是「规格可执行、代码最后产生」。我们的处境不同：

- 规格已经写得很细（甚至过细），问题不是「没规格」，而是「规格与实现对不上」；
- 真正的风险是**契约漂移**与**验收口径含糊**，不是「需求没写清」。

所以取它的两个可执行件：**先写验收再写实现**、**变更用 delta 记录**。这两条已经在
`tools/accept_m0.py` 与 `docs/adr/` 里落成机制，不需要额外的 CLI。

## 四、M0 前要接的三步（按顺序）

1. `pre-commit install` —— 已接，贡献者各自装一次；
2. 契约代码生成 + CI 校验（生成物提交入库，`--check` 不过即红）；
3. Release workflow 骨架：`windows-latest` 主 + macOS/Linux 冒烟，产物命名与 Axon 一致
   （`AxonOps-windows-x64.zip` 等），M0 完成时直接可用。
