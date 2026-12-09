# Byteworker 工程架构与产品逻辑五阶段演进计划

本计划基于 2026-12 系统性架构与产品审查结论制定，记录已确认的设计边界与分阶段实施方案。

## 已确认的核心决策

1. **工具与 Agent 边界**：坚持工具层不调用 LLM（零独立模型 API Key，完全复用宿主订阅）；节点更新接受结构化 Patch，工具层自动维护双向 links 与 frontmatter。
2. **派生索引与偏好存储**：引入极简只读派生 SQLite（`state/index.db`，含 FTS5）以解决查询与中文召回瓶颈，严格控制复杂度（不做复杂 DB schema migration，版本不匹配直接重建）；本地运行偏好（Dreaming 偏好、Viewer 状态等）不再写入 Git 历史，直接原子写盘。
3. **Dreaming 与宿主边界**：Dreaming 默认关闭，但作为重度用户的核心能力持续打磨；坚持纯桌面 AI 客户端运行，不引入独立后台常驻服务或云端服务器。
4. **日常收录与 Viewer 定位**：日常收录改为默认低摩擦先沉淀，仅高风险事实冲突才暂停；Viewer 升级为真正的本地控制面板。
5. **历史迁移与兼容策略**：当前存量用户极少，允许通过一次性确定性迁移（`doctor` 迁移历史库数据）完成大版本升级，甩掉历史双轨兼容包袱；DoubaoWork 私有日志解析逻辑（`lib/digest_worker_host.py`）暂降优先级，不新增复杂度。

## 分阶段路线

### Phase 1：止血与减负
- 废除 `lib/settings.py` 的“影子 Git”事务实现：本地偏好（`state/viewer.json`、Dreaming 偏好等）直接原子落盘不进 Git；`sources/` 与 `context.md` 等受 Git 管理的文件走标准 `kb_write_lock` + 正常 `git commit`。
- 新增幂等的历史库迁移能力并清理历史兼容层（`digest-plan/v1`、Aeolus v1 Profile、`inbox` tombstone、`todo` 退役残留、旧 `dashboard.md` 兼容）。
- 拆解 `lib/source_capture.py` 至 provider adapter 层；消除 `lib/digest_txn.py` 单来源与批量事务的对称重复。
- 清理 `viewer/index.html` 中的硬编码个人用户名等细节瑕疵。

### Phase 2：极简派生 SQLite 索引与锁治理
- 新增被 Git 忽略的派生 `state/index.db`（`nodes`、`nodes_fts` 含中文 bigram、`raws_provenance`），提交后增量 upsert，版本变化或异常直接重建。
- `lib/kb_query.py` 的 `search`、`conflict_search`、`evidence`、`source_records` 切换查 `index.db`。
- 为现有文件锁补充超时与固定获取顺序，消除嵌套阻塞死锁风险。

### Phase 3：主路径协议瘦身与默认低摩擦收录
- 确定性采集与 Bundle/prepare 单步化，取消 Agent 手写 `capture.json` / `bundle-request.json`。
- `digest-plan` 与 `kb-mutation` 支持结构化 Patch/Append 及工具层自动同步双向 links。
- 压缩 `references/*.md` 必读闭包，落实默认低摩擦沉淀与极简上手引导。

### Phase 4：自动化收口与 Dreaming 结构精简
- 自动迁移旧 `state/report_automation.json`，废除旧 `report_automation.py` 与 `report_owner` / `migration_epoch` 双调度器协议，统一 Codex / Claude / TRAE 体验。
- 拆分 `lib/dreaming_scheduler.py` 巨型函数，围绕桌面端唤醒可靠追补精简状态机。

### Phase 5：Viewer 升级为本地控制面板
- `bin/viewer-server.py` 基于 `index.db` 提供 `/api/index` 结构化 JSON，移除前端正则解析 `INDEX.md`。
- 将 `viewer/index.html` 拆分为原生 CSS + ES Modules（零构建依赖）。
- 补齐 Dreaming 总开关、定期来源管理与受控轻量编辑闭环。
