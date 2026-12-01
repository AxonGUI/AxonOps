# 09 数据与安全

## 数据放在哪

```
<数据目录>                        # Windows %APPDATA%\AxonOps；其它 ~/.local/share/AxonOps
├─ axonops.db                     # SQLite：设备、连接、运行、审计、索引
├─ workspace/                     # 用户的工作区（文档 + 附件），可被 git 管理
│  ├─ 2026-11/*.mdoc
│  └─ assets/
├─ keys/                          # 导入的私钥（0600）
├─ journal/                       # 写前日志（崩溃恢复）
├─ runs/<run_id>/stdout.log       # 自动化原始日志
├─ ai/dsh-home/                   # DSH 自己的配置与历史（与用户 ~/.dsh 隔离）
│  ├─ ai/dsh.pid                  # {pid, port, started_at}：防重复起、退出时清理
│  └─ ai/workspace/               # DSH 的工作目录（默认放在这里）
└─ logs/axonops.log               # 应用日志（滚动 20 MB × 5）
```

`AXONOPS_HOME` 可覆盖整个数据目录（验收脚本用它建临时目录）。

工作区独立于数据库：**删掉数据库不丢文档**，重建索引即可。

## SQLite 表

```sql
CREATE TABLE devices (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, host TEXT, vendor TEXT, model TEXT,
  group_name TEXT, tags TEXT, note TEXT, created_at TEXT, updated_at TEXT
);

CREATE TABLE profiles (                -- 怎么连
  id TEXT PRIMARY KEY, device_id TEXT REFERENCES devices(id) ON DELETE CASCADE,
  name TEXT, protocol TEXT NOT NULL,   -- ssh/telnet/serial/local
  host TEXT, port INTEGER, username TEXT,
  auth_method TEXT,                    -- password/key/agent
  credential_ref TEXT,                 -- cred:<uuid>（明文在钥匙串）
  key_path TEXT, jump_json TEXT, options_json TEXT
);

CREATE TABLE sessions_hist (           -- 会话历史（不是实时状态）
  id TEXT PRIMARY KEY, device_id TEXT, profile_id TEXT,
  started_at TEXT, ended_at TEXT, close_reason TEXT, bytes_in INTEGER, bytes_out INTEGER
);

CREATE TABLE documents (
  id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, title TEXT,
  created_at TEXT, updated_at TEXT, size_bytes INTEGER, sha256 TEXT
);

CREATE TABLE doc_versions (
  id TEXT PRIMARY KEY, document_id TEXT REFERENCES documents(id) ON DELETE CASCADE,
  ts TEXT NOT NULL, sha256 TEXT, size_bytes INTEGER
);

CREATE TABLE runs (
  id TEXT PRIMARY KEY, script TEXT, devices_json TEXT, params_json TEXT,
  status TEXT, started_at TEXT, ended_at TEXT, passed INTEGER, failed INTEGER, skipped INTEGER
);

CREATE TABLE run_cases (
  run_id TEXT REFERENCES runs(id) ON DELETE CASCADE, nodeid TEXT, outcome TEXT,
  duration_ms INTEGER, message TEXT
);

CREATE TABLE ai_audit ( ... 见 08 ... );
CREATE TABLE plugin_state ( plugin_id TEXT, key TEXT, value_json TEXT, PRIMARY KEY (plugin_id, key) );
CREATE TABLE ui_state (                 -- 每个顶层窗口的几何与局部布局
  window    TEXT PRIMARY KEY,           -- 'ops' | 'record' | 'ai'（三窗口，见 18）
  geom_json TEXT NOT NULL,              -- {x,y,w,h,maximized,alwaysOnTop,collapsed}
  updated   REAL NOT NULL
);

CREATE VIRTUAL TABLE docs_fts USING fts5(doc_id UNINDEXED, text, commands, devices);
```

迁移：`schema_version` 表 + `migrations/NNN_*.sql`，启动时按序执行（不用 Alembic 的自动生成，
手写 SQL 更可控；如果将来上 Postgres 再换）。

## 凭证与脱敏

### 存储

- 密码/私钥口令/API token → 系统钥匙串（`keyring`），键 `axonops:<uuid>`；
- DB 与配置文件只存 `cred:<uuid>` 引用；
- 私钥文件复制到 `~/.axonops/keys/` 时 `chmod 600`（Windows 用 ACL 等价设置）。

### 脱敏管道（所有出口都过）

出口 = 日志、记录块、AI 上下文、导出、崩溃报告。规则按顺序应用：

| 规则 | 命中 | 替换 |
| --- | --- | --- |
| 已知 secret 精确匹配 | 钥匙串里取出的值 | `<secret:keyring>` |
| 私钥块 | `-----BEGIN .* PRIVATE KEY-----` 到 END | `<redacted:private-key>` |
| 常见 key=value | `(password\|passwd\|secret\|token\|community)=\S+` | `\1=<redacted>` |
| 华为/思科 `set authentication password cipher` | 整行 | `... cipher <redacted>` |
| 用户自定义正则 | 设置里可加 | `<redacted:custom-N>` |

命中后事件里记录 `redactions: ["password"]`，记录块上显示一个小标签（提醒「这段被脱敏过」）。

## 安全边界

| 面 | 策略 |
| --- | --- |
| 网络监听 | 默认不监听任何端口；「本机小服务」功能默认关闭，开启时只绑 `127.0.0.1` |
| 主机指纹 | 默认 `known_hosts` 严格；宽松/关闭需显式勾选并在界面标红 |
| 插件 | 权限声明式；`session.write` 插件发起的操作在记录里标注来源 |
| AI | 默认关；危险工具确认门；上下文里不含凭证；审计持久化 |
| 文档 | 普通文件权限；不加密（用户自己决定是否盘加密）；**不提供云端同步** |
| 崩溃报告 | 只写本地日志；不上传 |

## 威胁模型（写清楚不防御什么）

防御：误操作（危险命令确认）、凭证泄露（钥匙串 + 脱敏）、AI 越权（开关 + 确认 + 审计）、
插件胡来（权限 + 来源标注）。

**不防御**：本机已被攻破（同用户权限下读内存/钥匙串）、恶意插件（它有 Python 代码执行权，
权限只是纪律不是沙箱）、中间人（除 known_hosts 外不做额外校验）。
这两条要写进 README 的「安全说明」，不要让用户误以为是堡垒机。
