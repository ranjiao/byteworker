# Dreaming：可选后台运行机制

Dreaming 是 Byteworker 的主动后台运行机制。它通过宿主本地定时任务唤醒，统一调度
`process/morning/daily/weekly/maintenance/recovery` job；不是常驻服务，也不是 digest 的新实现。

## 启用闸门

Dreaming 默认关闭。普通 preflight、digest、search、update、brief、dashboard 和
旧自动报告都不读取 Dreaming 状态。Trae 定时任务通过 `features.trae_schedule` 接入，要求在能
访问当前知识库的本地环境中运行。前台单次分析按 `references/dreaming-review.md` 执行。

Dreaming local state 使用 `byteworker-dreaming/v2`。已有 v1 state 第一次被 Dreaming 读取时，
确定性状态层会先在 `state/dreaming/migrations/` 写 `0600` 本地备份，再原子替换为 v2；
`state/dreaming/` 为 `0700`。未知 schema 或迁移失败时 Dreaming fail closed，不要手改 JSON，
既有命令和旧自动报告继续独立工作。

用户明确要求启用时，先加载 `references/dreaming-onboarding.md`，完成其中的能力导览：
讲清 Dreaming 与 digest 的差异、全部 job、Finding/Action 生命周期、默认授权、隐私、成本、
机器条件、维护和退出方式。不能用下面的成本提示代替教程。导览后必须单独询问是否启用。

用户明确同意后，还必须原样说明：

> Dreaming 会周期性读取来源并调用模型，产生额外网络、模型和本地存储开销。若希望按设定时间
> 及时运行，本地机器必须保持开机、唤醒、联网，并允许宿主执行本地任务；休眠或关机期间不会
> 运行，只能在恢复后补跑。

能力导览后先配置运行计划。process 三种模式：

```bash
# quota 充足：每小时
bin/byteworker dreaming configure --kb "<KB>" --timezone Asia/Shanghai \
  --process-kind interval --process-interval-minutes 60 \
  --morning-time 08:30 --maintenance-time 03:30 \
  --recovery-interval-minutes 240 --log-retention-days 30

# quota 有限：每天晚上一次
bin/byteworker dreaming configure --kb "<KB>" --timezone Asia/Shanghai \
  --process-kind daily_time --process-time 22:30

# 更低频：每 3 天晚上一次；配置日是稳定 anchor
bin/byteworker dreaming configure --kb "<KB>" --timezone Asia/Shanghai \
  --process-kind every_n_days --process-every-days 3 --process-time 22:30
```

`--process-enabled/--morning-enabled/--maintenance-enabled/--recovery-enabled true|false`
可独立开关 job；偏好写入 `configured_enabled`，总开关 disable/enable 不会丢失。

配置后运行 `dreaming status`，向用户展示完整 schedule、日志保留期和未来 `next_due_at`。取得
schedule 明确确认后才可以：

1. 调用：

```bash
bin/byteworker dreaming enable \
  --kb "<知识库绝对路径>" \
  --harness "<当前宿主>" \
  --timezone "<context.md 时区>" \
  --acknowledge-capability-tour \
  --acknowledge-schedule \
  --acknowledge-machine-runtime
```

2. 在宿主中真实创建 local 定时任务，工作目录必须是私有知识库目录。Trae 按
   `references/dreaming-trae-schedule.md` 创建或提供手动 prompt。
3. 任务创建并首次触发成功后，登记与 runner `--owner` 一致的实际任务标识：

```bash
bin/byteworker dreaming harness register --kb "<KB>" --task-id "<任务标识>"
```

4. 运行 `dreaming status`，核对 `enabled=true`、`harness.status=installed`、
   `operational=true`、timezone、所有 job schedule 与 `next_due_at`。

禁止在安装、升级或 session preflight 中自动启用或询问。未完成导览并得到确认时不能代填
`--acknowledge-capability-tour`；未确认成本和机器条件时不能代填
`--acknowledge-machine-runtime`；未逐项展示 schedule 时不能代填 `--acknowledge-schedule`。
`enabled=true` 但 harness 为 `pending/error` 时必须明确说“不会自动运行”，不能声称后台已完成。
如果宿主没有真实本地定时任务能力，必须先说明后台不可用，只能按
`references/dreaming-review.md` 做前台单次分析；写入配置不代表任务已接通。用户需要自动运行时，
引导其在支持本地任务的宿主打开同一知识库；不能仅根据产品名称推断当前能力。

## 禁用与状态

```bash
bin/byteworker dreaming status --kb "<知识库绝对路径>"
bin/byteworker dreaming disable --kb "<知识库绝对路径>"
bin/byteworker dreaming retry-job --kb "<知识库绝对路径>" --job process
bin/byteworker dreaming retry-job --kb "<知识库绝对路径>" --job maintenance
```

- 缺失状态等同 `disabled`，且 `status` 不创建状态文件。
- `status.jobs.*.next_due_at` 是按 timezone 计算的下一次到期；`due=true` 表示已到期等待领取。
- `operational` 只有 enabled 且宿主任务已登记时为 true。
- 有活跃租约时禁用失败；等待完成或租约过期后重试。
- 禁用不删除 findings、receipt、报告，也不修改旧 `report-automation` 配置。
- 宿主任务已在宿主侧删除后，用 `dreaming harness unregister --kb <KB>` 清理本地登记。
- Dreaming 状态损坏只影响 Dreaming；不要转而修改或阻塞既有命令。

## 宿主 tick

local 宿主按唤醒间隔运行 `templates/dreaming-runner.md`；推荐 2 小时，最短 5 分钟：

```bash
bin/byteworker dreaming run-due \
  --kb "<知识库绝对路径>" \
  --owner "<宿主任务 id>" \
  --lease-seconds 7200
```

宿主使用 runner 模板中的 `dreaming tick`，它在启动检查前留下唤醒编号 `DT-…`，再执行
上述领取命令。直接调用 `run-due` 仍兼容，但独立调用不会补造宿主唤醒记录。

`disabled/idle/busy` 安静退出；`leased` 只执行返回的 `job/period` 并保存 `lease.token`。
宿主结果优先说明实际收获和未完成的工作。启动失败时说明影响及已知原因，诊断编号在日志中查询。
完成 `process catchup:*` 后立即用 `--followup-after-run-id <run_id>` 续跑报告。日报按原日期继续处理新增缺口，归档即结束。失败任务遵守 `next_attempt_at`。

长任务在租约到期前可续租：

```bash
bin/byteworker dreaming renew --kb "<知识库绝对路径>" \
  --token "<lease.token>" --lease-seconds 7200
```

每个 lease 带稳定 `run_id`。单阶段超过 60 秒，或阶段发生真实变化时写 heartbeat：

```bash
bin/byteworker dreaming heartbeat --kb "<KB>" --token "<lease.token>" \
  --stage collection --detail-code IM_DISCOVERY \
  --progress-current 3 --progress-total 10
```

stage 只允许 scheduled/collection/analysis/consolidation/action/report/maintenance/recovery/complete。
heartbeat 不保存业务文本，`detail-code` 必须是有限机器码。

## 运行日志

运行日志位于 `state/dreaming/run-logs/<UTC-date>[-NNNN].jsonl`，目录 `0700`、文件 `0600`。
默认保留 30 天，可配置 1..365 天；单文件达到 5 MiB 后轮转。日志只允许：

- run/job/period/owner/epoch 与时间；
- leased/heartbeat/renewed/completed/lease_expired；
- stage、status、error code、artifact path、终态的私有摘要相对路径；
- process batch id、duration/item/finding/gap/progress 等非负计数。

禁止写消息正文、Finding summary、人员、群名、URL、凭据、命令 argv 或 stderr 原文。查询：

```bash
bin/byteworker dreaming runs list --kb "<KB>" --limit 20
bin/byteworker dreaming runs show --kb "<KB>" "<run_id>"
bin/byteworker dreaming runs tail --kb "<KB>" --run-id "<run_id>" --limit 50
```

完成回执和 `runs show` 的 `summary.brief` 是给知识库主人的简报，宿主直接返回，本地 Viewer 优先展示。
Agent 在 `complete --result-input` 的 `summary` 说明具体发现、日期及影响。只看消息就按消息计数；
来源提到或链接的文档不计入已读。失败或暂缓用 `source_notes[{source_key,summary}]` 写清原因。
系统按来源回执列出文档数量、名称、各项结果和可核验的节点名称。此前已处理、尚未处理和失败分别列出。
节点缺少写入证据时标明未知。耗时、诊断编号、技术步骤留在详情。报告采用已经生成的内容摘要。
正文仅用于本机查询和宿主本轮结果，技术日志只关联 `state/dreaming/run-results/<run_id>.json`。
已准备来源被拒绝提前收尾时，日志记录 `DREAMING_DIGEST_EXECUTION_REQUIRED` 和关联 Digest 编号。
已登记的来源失败证据保存在 `summary.accounting.routine_sources[].failure_evidence`，可用
`digest-run show` 按 Digest 编号查看分片预算、尝试编号和核验过的宿主错误。
process 的摘要同时保存 `accounting.performance`，来自本轮租约内已关联的 Digest 事件。
逐阶段耗时为子运行累加；并发可能超过整轮墙钟。子运行内无已结束阶段的时间和子运行之外的墙钟
单列，不能推断为模型耗时。宿主实际调用耗时、间隔和 token 仅在上报后汇总，估算与实测分开。

本地 viewer 启用访问保护时，日志 API 与知识库文件、设置 API 均需本次会话口令。打开 Viewer 后，可从设置页的「查看运行日志」进入带口令的调试页。
本地 viewer 提供专用调试页，路径固定为 `/app/dreaming-debug.html`；启动 `bin/browse.sh` 后访问：
`http://localhost:<端口>/app/dreaming-debug.html`。该页面不挂到主页面导航，供 Agent 和维护者直接
通过 URL 查看 run list、阶段事件、process Finding/evidence、报告产物和 maintenance/recovery
结构化结果。

用户问“为什么后台没跑”时先执行 `bin/byteworker dreaming diagnose --kb "<KB>"`。
无需用户提供编号。默认查看最近一次唤醒，用 `recent_wakes` 的时间对照宿主显示的失败；
如果最新唤醒与目标时间不符，用对应 `tick_id` 查询，或用 `dreaming runs list` 找已领取的任务。
可用 `--job morning` 看该任务最近尝试，或用 `--tick-id` / `--run-id` 查看一次选定的唤醒或运行。
先解释实际调度决定，再说明当前状态、下次到期、最后心跳、终态和报告投递证据。
没有唤醒记录只表示 Byteworker 未观察到启动，进一步查宿主本地任务历史。
有状态但缺日志时照实显示缺口。该命令只读，禁止为诊断执行 `retry-job` 或重新领取。
用户明确要反馈时，使用相同编号和 [反馈流程](digest-feedback.md)。Viewer 可直接预览草稿或下载
仅含技术元数据的 ZIP；本地证据与报告不打包。

## Job 执行

### `process`

每次后台 process 先加载 `features.routine_digest` 中的 [定期摄取细则](dreaming-routine.md)。
`process digest-scan` 快照全部启用的 Profile 和兼容历史来源，并发检查可自动抓取的来源。
空窗口和未变化由确定性回执直接登记；对其余来源先完成检查，再按变化来源加载 Digest 规则。
失败或待裁决的来源单独保留进度，其它独立来源继续。完整扫描仍须核验分页、配置版本和窗口。

`process digest-complete --allow-partial` 收尾时按来源推进已核验覆盖，缺口保持未覆盖。
整轮只有全部来源完成后才成功。普通缺口写入结果，后续按调度自动检查。预算超限、依赖范围、
独立冲突和单源权限按定期摄取细则处理；用户可另外发起交互处理。旧来源复核摘要保留供本机查询，
技术诊断和反馈只投影固定原因码。

任务级授权缺失、状态损坏或写入回滚失败时，结束相关任务并说明具体修复条件。需要人工解除的
严重阻塞才进入 `waiting_for_user`；修复完成后可用 `dreaming retry-job` 恢复该 job。
旧版来源或预算等普通等待在读取时自动解除。

IM grant 默认关闭：

```bash
bin/byteworker dreaming grant set-im --kb "<KB>" --mode monitored
bin/byteworker dreaming grant set-im --kb "<KB>" --mode all_visible \
  --acknowledge-all-visible
bin/byteworker dreaming grant set-im --kb "<KB>" --mode off
```

`all_visible` 会扫描当前用户可见的 P2P 和免打扰会话，未明确确认不得代填
`--acknowledge-all-visible`。`--persist-finding` 是独立授权；I3 之前即使开启也不会产生 Finding。

当前 I2 提供确定性采集：

```bash
bin/byteworker dreaming process prepare --kb "<KB>" --source im \
  --start "<ISO8601>" --end "<ISO8601>"
bin/byteworker dreaming process abort --kb "<KB>" \
  --batch-id "<EB-id>" --error-code "<stable-code>"
```

`prepare` 只生成私密 spool 与 `collected` EvidenceBatch，返回 batch id、相对 manifest path、数量和
coverage，不返回消息正文。monitored 读取已登记的 chat Profile；all_visible 的 queryless search
永远标 `best_effort`。预算截断形成时间切片 gap，page token 不跨 attempt 保存。
普通 digest 按自己的上次成功时间和配置频率运行，报告补采另计。近期范围从知识库时区昨天零点到本轮领取时。
每批 commit 后省略 --start/--end 再次 prepare，按已提交的进度和缺口续采，直到返回 stage=covered。较早的未采区间记入缺口，待近期摄取、日报完成后回补。
自动 IM 采集最多回看 14 天。完全超龄的窗口在读取来源前返回 `DREAMING_IM_WINDOW_EXPIRED`；
跨界窗口只采集近期部分，`skipped_window` 记录未采集范围。用户明确指定历史时间可用前台单次处理。

拿到 collected batch 后，读取 `references/dreaming-analysis.md` 生成 FindingBundle，再调用
`process commit`。持久化与恢复规则见 `references/dreaming-consolidation.md`。

IM 分支只生成/整合 Finding；它不自动订阅新来源或写报告。已登记 routine 来源的
知识入库不是 Finding action，而是 process 对普通 digest 的原样重放。

Finding 需要进入报告、来源确认或知识候选时，必须读取
`references/dreaming-actions.md`，通过 Action Policy + Ledger 执行。不得从 Finding 直接调用
KB mutation 或 DigestTxn。

用户显式单次处理、Finding review/explain/feedback 和 shadow 评估见
`references/dreaming-review.md`。这些前台能力不等于启用 Dreaming 后台。

### `morning`

按 `references/dreaming-reports.md` 读取 committed Finding 和已有 KB，生成
`reports/morning/<YYYY-MM-DD>.md`。事实必须遵守 citations；没有完整 coverage 时明确标 partial。

### `daily` / `weekly`

迁移完成前默认禁用。启用后按 `references/dreaming-reports.md` 消费 process 已完成的来源
checkpoint 和 Finding history；报告 job 不能再次独立执行完整 routine digest。

### `recovery`

只补偿一个过期 lease、近期 gap、失败 receipt 或 delivery outbox。IM 缺口使用租约的
`im_recovery.window`，最多取最近 14 天内最新的一个窗口。`expired_windows` 统计含超龄部分的缺口，
旧缺口留作记录。没有待补偿项时成功 no-op。补跑仅结清实际覆盖的范围，已有采集进度取较晚值。
摘要恢复先调用 `dreaming report delivery-check`，只选择 retryable_outbox_ids 中的条目；
99992361 的 blocked 项等待确认收件人并单独修正，不重复发送，也不挡住其它恢复项。

### `maintenance`

工作日低频运行 KB doctor。必须加载 `references/dreaming-maintenance.md`：先只读 scan，再只通过
公开 doctor facade 执行 finding 明确声明的确定性低风险修复；复扫后筛选真正需要用户判断的
error、证据/身份风险和自动化阻断项。不得猜业务字段、创建 Profile 或扩大来源授权。

重要问题按 Doctor 的稳定标识记录在 `maintenance_issues`。当前宿主任务只汇总本轮新增或变化项，
已有待办不影响后续扫描和独立的安全修复。技术失败进入退避，待办保留。maintenance 失败只影响
自身，不阻塞 process、报告或 recovery。

## 完成回执

成功：

```bash
bin/byteworker dreaming complete \
  --kb "<知识库绝对路径>" \
  --token "<lease.token>" \
  --run-status success \
  --artifact-path "<可选 KB 相对路径>" \
  --coverage-checkpoint "<有限 checkpoint>" \
  --item-count 710 --finding-count 5 --gap-count 0
```

部分或失败必须提供稳定错误码：

```bash
bin/byteworker dreaming complete \
  --kb "<知识库绝对路径>" \
  --token "<lease.token>" \
  --run-status failed \
  --error-code "SOURCE_AUTH_REQUIRED"
```

`partial/failed` 不覆盖 `last_success`。报告生成和投递是不同成功状态；没有投递回执时不能声称用户
已收到。

## 日报/周报迁移

启用 Dreaming 不接管现有日报/周报。只有用户明确要求统一迁移、旧宿主任务已停用后，才运行：

```bash
bin/byteworker dreaming manage-reports \
  --kb "<知识库绝对路径>" \
  --enabled true \
  --acknowledge-owner-released
```

如果 `state/report_automation.json` 仍显示日报或周报已配置启用，命令必须以
`DREAMING_REPORT_OWNER_CONFLICT` 拒绝。Dreaming 不修改该文件，也不替用户停旧任务。

## 解耦边界

- Dreaming 只通过 `bin/byteworker` 公开工具调用既有能力。
- 不修改 digest/search/update 等命令参数、返回值和成功判定。
- 既有命令不 import Dreaming，也不需要 Dreaming state。
- Dreaming state 位于 `state/dreaming/`，只写 `/state/` Git 排除目录。
- Dreaming 失败不能触发对既有知识、报告或自动报告状态的回滚。
