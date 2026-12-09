# Phase 4 主机侧报告：派发迁移到守护进程客户端模式

日期：2026-12-09（CST 09:15–09:23 验证，报告 09:25）
主机：Ubuntu 24.04，4 核，内存 balloon 占用大半（本轮可用 955–1501MB 浮动）
范围：`~/workspace/fingerprint-browser/account-pool/japan/`

## 结论

整条链已在真主机上跑通：**账号 1 守护进程发 3 秒测试片 → 守护进程内取回 → ffprobe 验片通过**。
最终成片：`~/workspace/video-jobs/phase4-test/test.mp4`，720x1280、24.0fps、3.0 秒、有音频（AAC），
内容经逐帧确认是提示词要求的橘猫窗台雨景。**本次任务只发送了一次生成提示词**（91 字符，账号 1，
01:15:21），没有多烧额度。

本轮发现并修复了一个真实缺陷（见“一次取错片”）：第一版轮询用 blob URL 快照判新视频，
在虚拟化聊天列表里会误取旧片；已改为“提示词锚点 + 时长二次校验”，并用 `--no-send` 恢复模式
在同一条已生成的片子上验证了修复（未重发提示词）。

## 改了什么

### 1. `daemon.py`：新增两个命令（现有命令和行为未动）

| 命令 | 参数 | 说明 |
|---|---|---|
| `send_prompt` | `{text}` | Playwright 定位器填聊天输入框（textarea 或 contenteditable）+ Enter 发送。不用 JS 往 contenteditable 硬塞文本。确认方式：输入框清空，或提示词**中间 40 字符**出现在对话中（见下），或发送后页面跳转（新开对话）。15 秒内未确认则报错。 |
| `download_video` | `{out_path, filename?, src?}` | 找目标视频（720x1280 / h-full，排除 480x480 头像视频及 `data-hatch-avatar-layer` 内视频），`src` 可指定客户端轮询时锁定的 blob URL；用页内 `<a download>` 点击包在 `page.expect_download`（120 秒超时）里，`save_as` 到 `out_path`，返回路径和大小。小于 10KB 视为异常报错。 |

其他改动：

- `evaluate` 支持可选 `arg` 参数（`page.evaluate(js, arg)`），供轮询脚本传锚点文本。
- 新增 `FIND_NEW_VIDEO_JS`（轮询脚本，见下）与 `_distinct_slice()`（取提示词中间 40 字符作锚点）。
- **日志脱敏补洞**：原先只脱敏 `code`/`text`。实测发现 `evaluate` 的 `js`/`arg` 参数会原样进日志，
  我的手工探查 JS 里带的提示词片段（4 行）和恢复运行的轮询锚点因此落进 `run/daemon-jp-1.log`。
  已改为：`evaluate` 只记 `js_chars`/`arg_chars`，其余命令脱敏 `code`/`text`/`arg`；
  旧日志里 5 行含提示词片段已原地改写为脱敏标记，复查 `grep 橘猫 run/daemon-jp-1.log` 为 0。
  另验证：新代码下一次带锚点的 `evaluate` 调用，日志只剩 `{'js_chars': 9, 'arg_chars': 11}`。
- 守护进程重启：账号 1 共 3 次（部署新命令、部署锚点轮询修复、部署日志脱敏修复），账号 2 共 1 次
  （一次性部署全部改动）；每次都一个槽位一个槽位地用 `daemon_manager.py restart` 做，
  重启后立即 `check_session` 验会话完好才继续。账号 3 守护进程处于停机（按需）状态，未重启，
  下次启动时自动加载新代码。

### 2. `generate_via_daemon.py`（新建，`japan/` 目录）

```
generate_via_daemon.py <slot> --prompt-file <文件> --out <输出mp4>
    [--timeout-mins 10] [--poll-secs 15] [--expected-secs 3]
generate_via_daemon.py <slot> --prompt-file <文件> --out <输出mp4>
    --no-send [--timeout-mins 5] [--expected-secs 3]   # 恢复模式，不重发提示词
```

流程：`run/daemon-jp-N.generate.lock` 做 flock（拿不到直接报错退出码 3，不排队）
→ `check_session` 确认已登录 → `goto` 回 muse.ai 首页 → `send_prompt`
→ 每 15 秒 `evaluate` 轮询（最长 `--timeout-mins`）→ `download_video` 取回
→ ffprobe 校验（720x1280、23–25fps、时长与 `--expected-secs` 相差 ≤1.5 秒、有音频流）
→ 打印最终 JSON。进度按 JSON 行打到 stdout（stage + elapsed_secs），供空间任务实时回填。
提示词只从 `--prompt-file` 读进内存，日志和输出里都不出现（只记字符数）。

### 3. `accept_downloads` 问题的实测结论：不需要改

守护进程的 Camoufox 上下文创建时没有传 `accept_downloads=True`。
实测 `page.expect_download` + `save_as` **可以直接拿到文件**（Playwright 默认即接受下载），
本轮共 4 次下载全部成功（1.1–4.1MB）。因此没有给上下文加该参数，也没有为此多重启守护进程。

## 验证结果（真主机）

### 第 1 次运行：生成成功，取回取错了片（缺陷复现）

时间 09:15:11–09:15:38，账号 1，提示词为第 5 步测试片同款
（3 秒、9:16、720x1280、24fps、有声音，橘猫窗台雨景），`--expected-secs 3`。

| 步骤 | 结果 |
|---|---|
| prompt-loaded | 91 字符 |
| session-ok | 3.7s，`hatch_sess` 有效至 2027-01-07 13:22 UTC |
| chat-ready | 8.9s，快照到 1 个已存视频（头像视频） |
| prompt-sent | 11.4s，`confirmed_by: prompt-echo-in-chat`（注：当时用的是前 30 字符回显，见缺陷 2） |
| video-appeared | 26.5s（发送后 15.1s，第一轮轮询即命中） |
| downloaded | 26.8s，4,139,607 字节 |
| ffprobe | **失败退出码 2**：720x1280、24.0fps、**11.05 秒**、有音频，`duration_matches: false` |

逐帧确认下载到的是**旧片**：11 秒金毛雪地视频（job-3 素材），不是橘猫。

**根因（实测确认的两点）：**

1. **blob URL 快照不可靠**。聊天列表是虚拟化的：旧视频在发送前未挂载（快照只看到 1 个头像视频），
   发送后重新挂载时带上**全新 blob URL**。同一旧片两次读取的 blob 分别是
   `f5a20d6c-…` 和 `c0ea309d-…`。于是“src 不在快照里 = 新视频”误判，把旧片当新片取回。
   附带发现：页面上同时存在多个 720x1280 旧片（3 秒列车火山测试片、11 秒金毛雪地片、
   3 秒列车火山分镜 5），只看尺寸/时长无法区分。
2. **回显确认也可能误判**。`send_prompt` 原先用提示词前 30 字符
   （`请帮我生成一段3秒的视频，9:16竖屏，720x1280`）确认发送，但对话里已有一条旧提示词共享同一前缀，
   回显检查可能命中旧消息。已改为中间 40 字符（`橘猫坐在窗台上看着镜头…`，旧消息没有）。

**修复（已部署到账号 1、2 守护进程）：**

- 轮询改锚点法：取提示词中间 40 字符，在 DOM 里找包含它的叶子节点（即本条提示词消息），
  只要**该消息之后、文档顺序第一个**目标视频（即这条提示词的回复视频）；每轮先把锚点
  `scrollIntoView`，让虚拟化列表把回复挂载出来。锚点未出现时不回退到“最后一个视频”
  （那正是误取的路径），继续等。
- `--expected-secs` 给出时，已加载出时长且相差 >1.5 秒的候选直接拒绝、继续轮询。
- 锚点算法客户端与守护进程共用同一实现（`distinct_slice` / `_distinct_slice`）。

### 诊断与取证（未烧额度）

- 逐帧确认：误取的 `test.mp4`（初版）= 金毛雪地；同页另一 3 秒片 `test-3s.mp4` = 列车窗外火山
  （账号 1 旧测试片）；滚动到猫消息后挂载出的两个 3 秒候选分别下载验证：
  `cand-a.mp4`（1,129,404 字节）= **橘猫窗台雨景，即本次生成的片子**，
  `cand-b.mp4`（2,145,606 字节）= 列车火山分镜 5。
- 锚点规则在真页上预验证：相对猫提示词锚点，狗片在锚点之前，猫片是锚点之后第一个目标视频，
  火山分镜 5 在其后——规则成立。

### 第 2 次运行：`--no-send` 恢复模式，修复验证通过

时间约 09:20，账号 1，同一提示词文件，**未重发提示词**，`--timeout-mins 5 --expected-secs 3`。

| 步骤 | 结果 |
|---|---|
| session-ok | 4.4s，`hatch_sess` 有效至 2027-01-08 01:15 UTC |
| chat-ready | 9.2s |
| resume-no-send | 提示词已发送，只轮询回复 |
| video-appeared | 24.3s（第一轮轮询），`anchor_found: true`，`candidate_dur: 3` |
| downloaded | 24.7s，**1,129,404 字节** |
| ffprobe | **全部通过，退出码 0**：720x1280、24.0fps、3.0 秒、有音频 |

最终 `test.mp4` 与取证用的 `cand-a.mp4` MD5 完全一致
（`3186c568a9c3f8d8db1234a8d39a2f0e`），即已逐帧确认过的橘猫成片。
日志：`~/workspace/video-jobs/phase4-test/run-2-resume.log`；
第一次误取运行的日志保留为 `run-1-wrong-pick.log`。

### 其他已验证项

- **锁互斥**：手动占住 `run/daemon-jp-1.generate.lock` 时再跑一次，立即以退出码 3 报错
  `slot 1 already has a generation running … not queued`，未产生任何输出文件。
- **守护进程状态**（最后一次检查）：账号 1、2 RUNNING（rss 各约 125MB），会话均已登录，
  `hatch_sess` 分别至 2027-01-08 / 2027-01-07；账号 3 DOWN（按需，未动）。
- **会话完好**：四次守护进程重启后每次都 `check_session` 通过，无登出、无验证码发送、无 Profile 删除。

### 只逻辑检查、未真机验证的项

- `generate_via_daemon.py` 在账号 2、3 上未跑过（只在账号 1 上验证；账号 2、3 的守护进程已部署同一份新代码，
  但 `send_prompt`/`download_video` 在那两个槽位上没实际跑过）。
- 10 分钟超时轮询的完整走满未测（两次运行都在第一轮轮询内命中）。
- 空间侧的 `createpoolvideojob` / `drawshotcard` 尚未接入本脚本（见遗留问题）。

## 旧脚本清单与 DEPRECATED 状态

全部只加文件头注释，**未删除任何文件**。分四类：

**生成/取回类——被 `daemon.py`（send_prompt/download_video）+ `generate_via_daemon.py` 取代：**

| 文件 | 说明 |
|---|---|
| `dispatch_test.py` | 直接开 Camoufox 发提示词 |
| `download_anchor.py` | 直接开浏览器做 `<a download>` 取回（方法本身正确，已移入守护进程） |
| `download_video.py` | `ctx.request.get` 下载（已证实不可靠） |
| `download_blob.py` | 页内 blob fetch（已证实不可靠） |
| `download_net.py` | 抓网络响应体（已证实不可靠） |
| `inspect_video.py` | 直接开浏览器探查 video 元素 |
| `copy_link.py` / `share_video.py` | 分享/剪贴板取链接（已证实不可靠） |

**登录类——被 `daemon.py`（send_code/enter_code）+ `daemon_client.py` 取代：**

`login_combined.py`、`login_enter_code.py`、`login_send_code.py`、
`login_send_code_keepalive.py`、`login_send_code_keepalive_slot2.py`、
`login_send_code_keepalive_slot3.py`、`login_send_code_slot3_restart.py`、
`login_send_code_slot3_v2.py`、`login_jp3_merged.py`、`login_jp3_vg45.py`、
`login_jp3_clear_site.py`、`login_jp3_diag_error.py`、`login_probe.py`、`probe_jp3.py`。
其中 `login_jp3_recovery.py`、`login_jp3_recovery2.py`、`enter_code_jp3.py`
早在 Phase 1 已标记 DEPRECATED（被 `login_jp3_merged.py` 取代，该文件本次也被标记）。

**拨号启动类——被 `dial_slot1_vg07.py` / `dial_slot2_vg37.py` / `dial_slot3_vg41.py` 取代：**

`start_slot.py`、`start_slot3_task.py`（另含已证实不可靠的 ifconfig.me 精确出口 IP 校验）。
`control_slot1.py` 早在 Phase 1 已标记 DEPRECATED。

**维护类：**

- `snapshot_profiles.py`：直接开 live Profile 做快照/导出——守护进程持有 Profile 时会撞锁；
  仅限先 `daemon_manager.py stop N` 停守护进程后使用。
- `test_fingerprint.py`：被守护进程启动时的指纹自检取代；守护进程持有 Profile 时不要跑。
- `bidi_jp3.mjs`、`probe_bidi_jp3.mjs`、`submit_code_jp3.mjs`：旧 CDP/BiDi 登录尝试，已标记。

**保留（未标记）：** `daemon.py`、`daemon_client.py`、`daemon_manager.py`、`daemon_watchdog.py`、
`pool_common.py`、`dial_slot1_vg07.py`、`dial_slot2_vg37.py`、`dial_slot3_vg41.py`。

## 遗留问题

1. **客户端锁防不住原始 `send_prompt` 并发**。本轮在守护进程日志里看到一次非本任务的调用：
   01:15:40 有另一进程经守护进程发了一条 604 字符提示词（即随后出现的列车火山分镜 5；
   本任务只在 01:15:21 发过一次 91 字符提示词）。`generate_via_daemon.py` 的 flock 只约束
   它自己的多次运行，拦不住直接调 `daemon_client.py send_prompt` 的并发。
   后续若多路并行派发，应在守护进程侧对 `send_prompt` 加串行化，或统一走带锁的编排脚本。
2. **账号 3 守护进程仍是旧代码**，下次按需启动时才加载新命令；启动后应用 `check_session` + 一次
   `status` 确认。账号 2 已部署但未实际跑过生成。
3. **空间侧尚未接入**：`createpoolvideojob` / `drawshotcard` 仍走直接开浏览器的旧路径，
   需按 Phase 3 报告的待办迁移到 daemon-client 模式（goto/evaluate 协议已预留），
   否则会与守护进程撞 Profile 锁。迁移时直接复用 `generate_via_daemon.py` 的流程与锚点轮询。
4. **同一对话多轮生成时锚点依赖提示词文本唯一性**。若同一对话里两次发完全相同的提示词，
   中间 40 字符锚点会定位到较早那条（取 `leaves` 最后一个，正常是最新的那条，但文本完全相同时
   无法区分）。多轮同提示词的场景应再加时间/顺序维度，当前未处理。
5. **轮询间隔 15 秒是折中值**。视频出现后最长 15 秒才发现；第 5 步旧实现是 5 秒轮询。
   若空间侧要更快回填，可把 `--poll-secs` 调小（每次 `evaluate` 只是轻量 DOM 查询）。

## 文件清单

- `~/workspace/fingerprint-browser/account-pool/japan/daemon.py`（已扩展）
- `~/workspace/fingerprint-browser/account-pool/japan/generate_via_daemon.py`（新建）
- `~/workspace/fingerprint-browser/account-pool/PHASE4_HOST_REPORT.md`（本报告）
- `~/workspace/video-jobs/phase4-test/test.mp4`（最终成片，MD5 `3186c568a9c3f8d8db1234a8d39a2f0e`）
- `~/workspace/video-jobs/phase4-test/prompt.txt`、`test-mid.png`（成片中帧）、
  `run-1-wrong-pick.log`、`run-2-resume.log`
- 取证中间件：`cand-a.mp4`（猫片）、`cand-b.mp4`（火山分镜 5）、`test-3s.mp4`（账号 1 旧测试片）、
  `cand-a-mid.png`、`cand-b-mid.png`、`frame-3s-mid.png`

报告、日志与代码中均不含验证码、订阅链接、代理凭证、账号邮箱原文以外的敏感信息；
提示词文本只存在于 `prompt.txt`（任务输入文件）与守护进程内存中，不在任何日志里。

---

# 附录：守护进程 send_prompt 串行化小修（2026-12-09 09:44–09:51 CST）

## 问题

`daemon.py` 的 `send_prompt` 没有守护进程侧串行化。`generate_via_daemon.py`
的 flock 只约束走脚本的调用，拦不住直接调守护进程 socket 的原始
`send_prompt`。01:15:40 日志里有一条别的进程发的 604 字符提示词（随后出现
列车火山分镜 5），说明多路并行派发时提示词可能交错发到同一个对话里。

## 01:15:40 那条 604 字符提示词的来源（已定位）

**手动探查会话经 `daemon_client.py` 直接驱动守护进程发的火山卡 5 抽卡，
不是系统故障、不是别的账号池任务。**证据：

- 同一时段日志里是手写探查命令序列：列出页面链接/按钮 → 截图到
  `~/workspace/video-jobs/job-3/logs/volcano-card-5-v1-daemon-home.png` →
  点页面上“列車動画を生成”按钮 → 查视频与“火山”字样 → 01:15:40 发 604 字
  提示词 → 随后截图 `volcano-card-5-v1-t1/t2/t3.png`、下载
  `phase4-test/test-3s.mp4`、`cand-a.mp4` 做取证。
- 对应派发日志 `~/workspace/video-jobs/job-3/logs/volcano-card-5-v1-dispatch.log`
  显示客户端 ID 是 `cli-18305` / `cli-18307`，即 `daemon_client.py` 的短命
  客户端，没有走 `generate_via_daemon.py`（后者用 `gen-<pid>-<时间戳>` ID
  且持 flock）。Phase 4 任务自己只在 01:15:21 发过一次 91 字符橘猫测试提示词。
- 两次发送相隔 19 秒、进同一个对话、没有任何协调——这正是本次要修的缺口。
  附带发现：01:38:18（591 字，job-4 seg-1）与 01:41:27（820 字，火山卡 8）
  也是空间任务直接调守护进程发的，说明多路并发是常态，不是偶发。

## 关键认识：锁必须跨命令持有，不能只锁 send 操作本身

守护进程主线程本来就一次只执行一个命令，所以两次 `send_prompt` 不可能
在一次发送操作**内部**交错。真正的危险是**跨命令**的：A 发完提示词、视频
还在生成时，B 又往同一个对话里发提示词。于是本修加的是“生成占用”（generation
hold），不是发送互斥量：`send_prompt` 拿到占用后一直持有，直到该次生成
完成（同 owner 的 `download_video` 成功）、显式释放、或过期。

等在主线程里会死锁（释放占用的下载命令永远排不上队），所以占用在
**socket 处理线程、入队之前**获取；主线程只负责执行与释放。

## 改了什么

### `daemon.py`

- 新增占用状态：`_gen_guard`（`threading.Lock`，只保护占用记录本身）、
  `_gen_holder = None | {"owner", "started_at"}`。
- `acquire_generation(owner, wait_secs)`：无占用 → 占用；同一 owner 重入
  免费；占用超过 `GEN_HOLD_TIMEOUT_SECS = 600` 秒视为过期（其客户端已死，
  生成轮询最长 10 分钟），记警告后强制释放再占用；其他 owner 每秒重试，
  最多等 `GEN_ACQUIRE_TIMEOUT_SECS = 120` 秒（小于 socket 超时 180 秒），
  超时返回明确的 slot busy 错误（含占用方 owner、已占用秒数、清理提示）。
- `release_generation(owner, force=False)`：只有 owner 匹配（或 force）
  才能释放；外人释放返回 owner-mismatch 且占用保留。
- `status` 返回当前占用（owner、开始时间、已占用秒数），供排障与任务侧判断。
- 入队前拦截（`handle()`）：`send_prompt`、`attach_image`、`goto` 三个
  改页面状态的命令先拿占用，拿不到直接回“slot busy”错误，不入队；
  `wait_secs` 参数可调（默认 120，上限 120），入队前从参数里摘掉。
- `download_video` 成功后按 owner 释放占用；owner 不匹配时记警告、占用保留。
- 新增 `release_generation` 命令。
- 日志只记 owner 与时长，不记提示词文本（沿用现有脱敏规则）。

**纳入同一把锁的决定：** `send_prompt`、`attach_image`、`goto`——三者都改
共享主页面/输入框状态：并发的 `goto` 会切走页面、让轮询锚点失效；并发的
`attach_image` 会改输入框附件、干扰正在发送的提示词。**不纳入：**
`status`、`check_session`（新开页面）、`evaluate`（只读 DOM 查询，轮询
依赖它；锚点法本身能容忍滚动竞争）、`screenshot`（只读）、`download_video`
（只读且负责释放）、`send_code`/`enter_code`（登录流程，任务要求不动；
残留边界：登录命令在生成进行时仍会直接操作主页面，属罕见的手动场景，
报告里记下，不扩大范围）。

### `generate_via_daemon.py`

- 全程带 owner：`OWNER = f"gen-{slot}-{pid}"`，透传给 `goto`、`attach_image`、
  `send_prompt`、`download_video`。
- 任何失败路径都调 `release_generation`（finally 里无条件调一次；成功时
  下载已释放，此处是无操作），不让死掉的运行把槽位锁住 10 分钟。
- `--no-send` 恢复模式启动时先 `force` 释放占用（上一次崩掉的运行已无法
  自己释放；本脚本持 flock 在先，保证同一槽位没有别的编排脚本在跑）。

## 验证（未发任何真实提示词、未触发任何生成、未发验证码、未登出账号）

### 单元测试（无浏览器，`/tmp/test_guard_unit.py`，10 项全过）

占用获取/同一 owner 重入/异 owner 零等待快速失败/3 秒等待超时计时/
错 owner 释放被拒且占用保留/对 owner 释放清空/超过 600 秒的占用被下一
个获取方强制释放/force 释放/无占用释放是干净的 no-op。

### 真机串行化验证（账号 1，守护进程重启后）

| 步骤 | 结果 |
|---|---|
| `status` → 占用 None | 通过 |
| `goto` owner=test-A | 成功，占用 test-A（`status` 可见，开始时间与已占用秒数正确） |
| 占用期间 `status` | <1 秒返回（未被锁住） |
| 并发 `goto` owner=test-B，`wait_secs=5` | 等满 5 秒后明确报错退出码 2：`slot busy: another generation is in progress (owner=test-A, started 12s ago); waited the full queue timeout…` |
| 同 owner `goto` test-A | 立即成功（重入） |
| 错 owner `release_generation` test-B | 拒绝（owner-mismatch），占用仍在 |
| 对 owner `release_generation` test-A | 释放成功 |
| 随后 `goto` test-B | 立即成功；再释放，占用清空 |
| `attach_image` 传不存在路径 | 报错“requires an existing file path”，不再是“unknown command”——证明重启加载了新代码（旧进程是 01:21 启动的，早于 attach_image 命令加入的 01:31） |
| `check_session` | 已登录，`hatch_sess` 至 2027-01-08 |

### 端到端 owner 流（无提示词发送）

`generate_via_daemon.py 1 --no-send`（沿用 Phase 4 提示词文件）：
`goto` 拿占用 → 轮询先拒一个 5 秒候选、命中 3 秒锚点视频 → `download_video`
释放占用，退出码 0，ffprobe 720x1280、24fps、3.0 秒、有音频全过；
下载文件 MD5 与已验证的橘猫成片 `test.mp4` 完全一致
（`3186c568a9c3f8d8db1234a8d39a2f0e`）。全程 `send_prompt` 日志计数不变
（本任务在账号 1 上零发送、零额度）。

### 重启与会话（均走 `daemon_manager.py restart`，逐个槽位）

- 账号 1、2、3 全部重启到新代码；重启后 `check_session` 均已登录，
  `hatch_sess` 分别至 2027-01-08 01:15 / 2027-01-08 01:31 / 2027-01-08 01:36 UTC。
- 账号 3 重启前已确认空闲（最后命令是 01:46 的 status 探查，无进行中的生成）。
- 看门狗状态正常（01:50:15 两槽位 up，连续失败 0）。
- 可用内存 1677MB；三守护进程各约 117–126MB RSS。

## 备注与遗留

- 本任务测试窗口内（01:47:04）空间任务在账号 2 上发了一条 878 字提示词
  （owner `gen-2-28973`，火山卡 9），属系统正常派发、不是本任务的发送；
  其下载在 01:48:09 完成，早于账号 2 的重启（01:49:36），重启没有打断
  任何进行中的生成。
- 失败的被锁命令会把占用留在原 owner 名下（设计如此：同一 owner 可重试；
  10 分钟后过期自动释放，或调 `release_generation` 清理）。`status` 可见
  占用方与已占用时长。
- 登录命令（`send_code`/`enter_code`）未纳入占用保护，仍直接操作主页面；
  生成进行中极少会跑登录任务，暂不扩大范围。
- `evaluate` 轮询仍不锁：锚点法按提示词文本定位回复视频，多路并发下各自
  的锚点互不干扰；真正需要串行化的是“往对话里发东西”的操作，现已覆盖。
