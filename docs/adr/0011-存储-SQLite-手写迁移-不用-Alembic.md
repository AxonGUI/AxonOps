# 0011 存储 SQLite + 手写迁移，不用 Alembic

背景：单机文件数据库；表结构会随插件演进。

决定：SQLite（WAL）+ `schema_version` 表 + `migrations/NNN_*.sql` 顺序执行；SQLAlchemy 2 只用于查询。

理由：迁移是“可读的 SQL 文件”，比 autogenerate 的 diff 更好审；数据库只有本机一个消费者。

后果：改表要手写迁移与回滚脚本；CI 要跑迁移往返测试。

何时重审：表规模与关联复杂度上升（如做多设备同步）。
