# 阶段 5A + 5B 准备验证报告 — 调度器 + 账号 4、5 入池准备（2026-12-09）

> 设计文档：POOL_SCHEDULING_DESIGN.md。阶段 A（调度器）主机侧 + 空间侧；阶段 B（账号 4、5 入池）除登录外全部就绪，登录被账号邮箱缺失阻塞。

## 阶段 A — 调度器：改了什么

### 主机侧

- `daemon_manager.py`：新增调度层规则（原 500MB 硬保护不动）。
  - `max_active()`：`2 + floor(max(0, MemAvailable-600)/600)`，封顶 6，下限 2。
  - `can_wake(slot)`：唤醒要求 MemAvailable ≥ 600MB 且活跃守护进程数 < MAX_ACTIVE；拒绝理由明确区分 memory / at-cap，拒绝 = 排队信号，不是失败。
  - `evict_lru()`：只驱逐保温中、无生成占用的按需槽位（≥3 号），按 `status` 的 idle_secs 取最久未用；常驻 1、2 号永不驱逐；无可驱逐时返回 None。
  - `wake(slot)`：唯一合规的冷槽位唤醒入口；已运行直接返回；内存/满额拒绝时先试一次 LRU 驱逐再复查；仍拒绝则返回 False（调用方排队重试）。
  - 新子命令：`wake` / `can-wake` / `max-active` / `evict-lru`；`status all` 覆盖 1–8 号有 Profile 或 pid 文件的槽位；`start` 的按需默认空闲超时从“仅 3 号”推广到“≥3 号全部 30 分钟”。
- `generate_via_daemon.py`：flock 从 fail-fast 改成队列等待（每 30 秒重试，最长 10 分钟可配 `--queue-timeout-mins` / `--queue-poll-secs`）；超时退出码 4（stage queue-timeout，队列项保留、不标失败）；守护进程不在时自动 `daemon_manager.py wake`，内存/满额拒绝进队列等，代理未监听等其他唤醒失败按 stage wake 失败（退出码 2，槽位进 15 分钟退避，空间侧记录）。
- `pool_status.py`（新增，只读）：输出 1–8 号槽位状态（online / warm-idle / busy / cold / unbuilt）+ 节点 + 会话最后复核时间 + MemAvailable + MAX_ACTIVE + 活跃数；状态只走 socket `status`，不开页面、不启动浏览器。供空间任务选账号时用（过滤离线/冷却/退避、优先保温中）。

### 空间侧

- 向导/池面板 + `createpoolvideojob` / `drawshotcard` / `retryvideosegment` / `retryvideoshot` 四个派发动作的提示词 + 新增 `getpoolqueue` / `wakeslot` / `sleepslot` 三个动作：已发 artifact.edit（high），等构建器沙箱验证回报。内容：队列状态机（queued → assigned → running → done/failed，超时保留 queued）、账号选择（过滤 + 优先保温中 + 轮询）、唤醒步骤、LRU 驱逐、每队列项最多自动重试 1 次（换账号，会话失败不重试标离线）、进度回填写清队列位置与预计等待、池面板状态芯片与队列汇总。`setaccountquota` 已有，未新增。

## 阶段 A — 主机实测结果（2026-12-09 10:26–10:33 CST，零额度）

| 检查 | 结果 |
|---|---|
| 三文件语法检查 | `py_compile` 通过 |
| `pool_status.py` | 输出正常：槽位 1、2 online 且 logged_in，槽位 3 cold，槽位 4–8 unbuilt；MemAvailable 与 MAX_ACTIVE 与实测一致 |
| `daemon_manager.py max-active` | MAX_ACTIVE=2（MemAvailable 460MB，active=[1,2]） |
| `can-wake 3` / `can-wake 4` | 均 NO，理由明确（仅 486–489MB 可用，需 ≥600MB），退出码 1 |
| `evict-lru`（无保温中按需槽位） | 正确返回 nothing evictable，退出码 1 |
| flock 争抢演练 | 人工持有槽位 1 的 generate 锁，`generate_via_daemon.py` 每 3 秒打 queued 进度，0.15 分钟后 stage queue-timeout、退出码 4，文案明确“队列项保留、不标失败” |
| `--no-send` 全链路演练（槽位 1） | lock → session-ok（hatch_sess 有效至 2027-01-08）→ chat-ready → 轮询（锚点未找到，符合预期）→ wait-video 失败退出码 2；全程零发送、零额度 |

## 阶段 A 实施中发现的两个现场问题

### 1. 虚拟机在 02:26 UTC 重启过（不是 OOM）

- 演练期间发现槽位 1、2 的守护进程与 sing-box 全都不在；查 `uptime` 显示 `up 2 min`，daemon 日志停在 02:26:21，看门狗 02:25 还报 up——虚拟机在约 02:26:30 重启/替换过。
- 恢复：槽位 1 重新拨号成功（出口 JP），`daemon_manager.py start 1` 成功，`check_session` 验证 logged_in=true、hatch_sess 至 2027-01-08。槽位 2 恢复被下面的节点故障拦住。
- 影响：重启后看门狗下一次巡检会尝试重启常驻槽位；若代理未恢复，manager 的端口检查会拒绝（设计如此）；连续 3 次失败后看门狗留阻塞标记停手。

### 2. 槽位 2 的 VPN Gate #39 节点已失效（设计文档 §1.3 预警过）

- 槽位 2 拨号 4 次尝试（2 轮 × 2 次，每次都是全新生成的配置与当前 egress token）全部空出口 IP；同一 token 下槽位 1 拨号一次成功；槽位 2 的 sing-box 进程在跑、端口 18202 在监听，但经它的请求 0.5 秒即失败（000）。结论：VG #39 节点本身已不可达，不是 token、不是订阅节点集体故障。
- 已按任务约束停住，不再重试。槽位 2 的守护进程未启动（死代理上起浏览器只会浪费内存并产生误导状态），账号 2 当前离线。
- 恢复选项（需 Zoe/parent 定夺，不擅自换节点）：(a) 等节点恢复后重拨；(b) 换回槽位 2 之前用过的 VG #37 节点（dial_slot2_vg37.py 已存在）；(c) 按设计文档 §1.3 把槽位 2 改指到订阅的空闲 CTCU 日本节点（会占用一个预留给 9–11 号的日本节点）。换节点只需重拨 18202 端口的 sing-box，守护进程的代理地址不变。

### 3. MAX_ACTIVE 公式实测偏保守（已标注，需上线后调参）

- 当前 MemAvailable 在 460–862MB 之间波动时，MAX_ACTIVE=2，意味着按需槽位基本唤醒不了、任务排队等气球松。这是设计原意（宁可排队、不顶 swap），但与“中档气球可并行 3–4 个”的文档表述有出入——文档的分档表没有扣掉已跑浏览器的占用。实施时以实测调参，不写死。

## 阶段 B — 账号 4、5 入池准备（除登录外全部就绪）

| 准备项 | 状态 |
|---|---|
| 槽位 4、5 节点绑定核对（pool.json） | ✅ 槽位 4 = 日本高速04\|BGP\|CUCM（18204，jp-4），槽位 5 = 日本高速05\|BGP\|CUCM（18205，jp-5），状态 ready-unassigned |
| 拨号脚本 | ✅ 新建 `dial_slot4_jp04.py` / `dial_slot5_jp05.py`（由 nodes.json 的全参数生成，模式 700，本地专用，含节点 UUID——绝不进 Git）；每次运行都用当前 HTTPS_PROXY token 现生成配置 |
| 指纹 preset | ✅ `load_or_create_fingerprint(4/5)` 已建 profile-jp-4/5 + fingerprint.json（模式 600，macOS preset） |
| 拨号 + 出口验证 | ✅ 槽位 4 出口 JP、muse.ai 200；槽位 5 出口 JP、muse.ai 200；`pool.json` 已回填本次出口 IP（last-seen） |
| sing-box 进程 | ✅ 18204（pid 2893）、18205（pid 2920）在跑；登录时仍需重拨一次（token 会轮换） |
| 账号邮箱 | ❌ **缺失：pool.json、空间账号池、MEMORY.md 里都没有槽位 4、5 的邮箱** |

**阻塞：需要 Zoe 提供账号 4 和账号 5 的登录邮箱。** 拿到邮箱后按设计文档 §4.2 逐个登录（不并行）：守护进程合并登录 → 成功后立即快照（tar + storage_state，模式 600）→ 每账号 1 个 3 秒测试片验证（B 阶段预算 4 个测试片含重试，不超）。登录前不需再准备其他东西。

## 阶段 A 空间侧验证结果（构建器回报，2026-12-09 10:40 CST，沙箱通过）

- 构建一次通过。新增 pool_queue 队列模型（迁移 0016）：每派发单元一条队列项，状态机 queued → assigned → running → done/failed；四个派发动作建项，既有 save/fail 回调推进终态；新增 updatePoolQueueItem 让任务在 flock 被占/唤醒被内存拒绝时把队列项置回 queued 不标失败。
- 新增 POOL_SCHEDULER_RULE 追加在 GEN_DAEMON_RULE 之后写进四个派发动作的提示词（原规则一字未动）：选账号前先跑 pool_status.py、排除离线/登录冷却/故障退避/额度用完、优先保温中、冷槽位走 daemon_manager.py wake、每项最多换账号重试 1 次、进度回填写清队列位置与预计等待；初始分配同步改用 schedulableAccounts 跳过冷却/退避/额度用完账号。
- 故障退避落库（lastFailAt/failCount/backoffUntil，连续 2 次失败退避 15 分钟，成功清零）。
- 池面板升级：每账号状态芯片（常驻在线/保温中/冷/离线/冷却中/退避中）、节点国家、当前任务、最近成功、剩余额度；池顶汇总（在线/保温/冷/离线 + 队列深度/最长等待/预计等待）；新增派发队列区块与按需槽位的唤醒/休眠按钮；新增动作 getPoolQueue、wakeSlot、sleepSlot（拒绝停常驻 1、2 号）与回报通道 saveSlotState。
- 沙箱实测通过：listAccountPool 返回新增字段（账号 1/2 poolState=resident、账号 3=cold，summary 与 queue 汇总齐全）；getPoolQueue 空队列返回深度 0；sleepSlot 对常驻槽位正确拒绝；updatePoolQueueItem 对不存在 id 正确报错；setAccountQuota 标记额度用完后 checkAccountPool 正确标注“调度会跳过”。

## 未验证 / 待跟进

1. 队列项全生命周期（建项→running→done/failed）依赖四个派发动作的真实后台任务，沙箱里调用会真烧主机额度故未触发；wakeSlot/sleepSlot 真实主机端到端需 Zoe 下一次真实派发/手动唤醒时验证。
2. 真实派发走队列的端到端（需 Zoe 下一次真实派发；主机侧队列逻辑已演练通过）。
3. 槽位 2 节点故障的恢复（见上，等定夺）。
4. MAX_ACTIVE 公式上线调参（见上）。
5. 账号 4、5 登录（缺邮箱，等 Zoe 提供）。
6. 看门狗只查 socket 响应、不验代理/会话健康：槽位 2 这种“守护进程活着、代理死了”的情况看门狗会误判为 up——已知缺口，本次不改。

## 遗留说明

- 本次没有发过任何验证码、没有登出过任何账号、没有删过 Profile；演练用的提示词是占位文本，未产生任何生成额度。
- 阶段 A 的空间编辑进行中时，主机侧未再动任何派发相关配置。

## 追加：槽位 2 换节点至 CTCU 日本订阅节点（2026-12-09 10:42–10:45 CST）

背景：槽位 2 原 VPN Gate #39 节点失效（4 次拨号全部空出口 IP），账号 2 离线，守护进程因死代理拿不到地理信息、起来 4–5 秒即退出，看门狗连续失败 3 次后进 blocked。Zoe 定方案 (c)：改指空闲的 CTCU 日本订阅节点。

### 节点选择
- 选定：日本高速02|CTCU|0.5x（2026-12-08 测速 786ms，三 CTCU 日本节点中最快）。
- 空闲确认：未被槽位 1、3、4–8 占用（槽位 4–8 用 BGP|CUCM 节点；槽位 1、3 用 VPN Gate）。该节点属设计文档中预留给 9–11 号的 3 个空闲 CTCU 日本节点之一；本次占用其一，剩余 2 个。

### 拨号验证（新脚本 dial_slot2_ctcu02.py，模式 700，本地专用）
- 当次会话取最新出口代理 token、现生成 sing-box 配置（端口 18202），未复用存盘 token；旧 VG #39 配置的 sing-box 已停。
- 结果：一次成功；出口国家 JP；经代理访问 muse.ai 内容正常。拨号脚本已同步更新 pool.json 槽位 2（节点名、类型 vless、延迟 786ms、上次所见出口、换节点备注）。

### 守护进程与会话
- 内存检查：重启前 MemAvailable 696MB，can-wake 返回 YES（674MB 可用、1 个活跃槽位、MAX_ACTIVE=2）；未触发内存保护拦截。
- 经 daemon_manager.py restart 2 重启：daemon up，rss 约 107–108MB；check_session 验证 logged_in=true，hatch_sess 存在、未过期、有效期至 2027-01-08 01:31 UTC。
- 指纹自检 ok=true：语言 ja-JP、时区 Asia/Tokyo、出口国家 JP 三者一致。
- 看门狗：手动跑一次，槽位 1、2 均为 up，退出码 0；blocked 标记已自动清除。

### 空间账号池
- CTCU 节点先经 savepoolnodes 入库（id 179，含完整连接参数），再经 swapaccountnode 把账号 2 绑过去；账号 2 现显示节点为该 CTCU 节点、国家 JP、状态 online、常驻。
- 附带修复：换绑后发现账号 2 的邮箱字段为空，已用 upsertaccount 按 pool.json 记录恢复（其他字段原样）；原因未定位到具体动作，已在报告中记下。
- saveLoginProgress 已回填换节点备注（时间、原因、验证结果、无需重新登录）。

### 未动
- 槽位 1、3、4、5 的配置与记录均未动；槽位 4、5 的拨号（18204/18205）仍在跑。
- 本次没有发过任何验证码、没有登出过任何账号、没有删过 Profile。

### 遗留
- 账号 2 的邮箱字段在换绑后为空的原因未定位（换绑动作本身按描述只改节点绑定与重测标记）；已恢复，若再次出现需查 swapaccountnode 的实现。
- 换绑后空间将账号 2 标记为 nodeRetest=true（需重测延迟）；主机侧拨号已验证（出口 JP、muse.ai 200），空间侧重测可在下次向导测速时顺带完成。

---

## 后续（2026-12-09 12:20，主动巡检时补记）

### 虚拟机第二次重启与看门狗自动重拨

- 当天虚拟机重启两次（凌晨一次，12:02 左右第二次）。重启后 sing-box 代理全灭，看门狗重启守护进程失败：daemon_manager 拒绝启动代理端口未监听的槽位，只能人工重拨。
- 已改 daemon_watchdog.py：常驻槽位守护进程 DOWN 且代理端口未监听时，先用该槽位的 dial_slotN_*.py 重拨（取当次运行的 HTTPS_PROXY 新 token，拨号脚本自验出口国家 + muse.ai 200），再走原来的 manager start；每槽位每 30 分钟最多重拨一次；守护进程在跑或代理已监听时绝不重拨。
- 验证：语法通过、手动跑退出码 0（槽位 1、2 up）；12:20 的定时巡检跑了新代码，日志写了 egress token present: yes，说明定时任务环境里也有新 token，重拨能走通；拨号流程本身用槽位 4 的真实拨号脚本跑过一遍（见下）。未验证：真正的下一次虚拟机重启后全自动恢复，届时以看门狗日志为准。

### 槽位 4 节点失效（B 阶段前置发现）

- 上文“槽位 4、5 的拨号仍在跑”已过期：18204/18205 随 12:05 重启一起没了。
- 12:20 两次重拨槽位 4 均失败：sing-box 日志 `open connection to ip-api.com:80 using outbound/vless[日本高速04|BGP|CUCM]: unexpected status: 403 Forbidden`，出口 IP 为空。同期槽位 1、2 代理正常（日本出口，muse.ai 200），当次 egress token 也有效，故是该节点本身被拒，不是 token 或集体故障。
- 结论：账号 4 入池时不能再用预分配的日本高速04，需换一个空闲节点。失败的 18204 监听已清掉，未留残留进程。
