# 0015 两个工作窗口共用 dockview 的 IDE 外壳

状态：已决定（2026-12-01，用户指令 + 选型实测）· 细化 0013

## 背景

用户 2026-12-01：

> 除了dsh是独立的dsh页面，另外两个页面要一样的布局形式，都采用和vscode类似的IDE布局，
> 你可以看看开源的参考甚至能直接用的开源库

现有 ①② 是手写三段布局（左栏 + 中央页签 + 右栏），不能拖 tab、不能拆、不能存布局，加一个面板就改 `App.vue`。

## 备选（2026-12-01 实测版本）

| 库 | 版本/更新 | 结论 |
| --- | --- | --- |
| `dockview` + `dockview-vue` | 8.11.0 / 2026-11-29 | 选 |
| `@lumino/widgets` | 2.11.0 / 2026-11-26 | 备选（要手写 Vue 宿主） |
| `golden-layout` | 2.6.0 / 2023-02 停更 | 不用 |
| `flexlayout-react` | 0.11.2 | React only，不用 |

## 决定

1. 引入 `dockview` + `dockview-vue`，写一个共享外壳 `web/src/shell/IdeShell.vue`：活动栏 / 侧栏 / 编辑区 / 底部面板 / 状态栏。
2. 两个窗口只在「注册了哪些面板」和「默认布局模板」上不同，外壳代码一份。
3. 布局用 `toJSON()` 存进 `ui_state`（`layout:ops` / `layout:record`），未知面板 id 丢弃、坏 JSON 回默认。
4. 主题只做 `axon-dark` / `axon-light` 两套，映射 VS Code 语义变量，库的颜色变量全部覆盖。
5. 顺带引入命令注册表 `web/src/commands.ts`，命令面板与快捷键都读它（补 `docs/14` 里标 🚧 的快捷键）。

## 代价

- CSS 161 KB 未压缩（gzip ≈20 KB），JS 增量实测后写进 `docs/10-dependencies.md`。
- 不支持移动端触控拖拽——AxonOps 不做移动端，可接受。

## 影响

- 旧 `App.vue` 的三段布局、`float.html`、`splitpanes` 用法在迁移完成后删除。
- `accept_m0` 里「三区可见」的断言改成「五区可见」。
