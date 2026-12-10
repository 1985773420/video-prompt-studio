# 视频提示词生成空间 · 线上 Action 清单

> 来源：2026-12-10 实测的线上空间 `shi-pin-ti-shi-ci-sheng-cheng-kong-jian`（视频提示词生成空间）发布的 action 清单，共 **70 个**。
> 2026-12-10 14:05，Worker 监控已从空间里彻底移除：Worker 监控页签与页面、11 个 remotePool 后端 action（`getRemotePoolStatus`、`getRemotePoolSettings`、`saveRemotePoolSettings`、`clearRemotePoolApiKey`、`remotePoolAdminScale`、`remotePoolAdminReleaseWorker`、`remotePoolAdminSetWorkerProxy`、`getRemotePoolNodes`、`importRemotePoolNodes`、`launchRemoteNodeWorker`、`migrateRemotePoolData`）以及 `remote_pool_*` 三张表全部删除，key 与数据不可恢复。**本清单里已没有任何 remotePool action**。`remote-pool/` 目录仍保留在仓库中，但只是独立网关部署代码，不再被空间监控。
> 说明均为 list_actions 返回的英文描述翻译概括，未编造参数；核心 action 的请求参数见文末「核心 Action 请求参数」。

## 一、提示词库 / 打磨 / 反推

| Action | 说明 |
|---|---|
| `polish` | 把一句话视频想法扩写成结构化 Muse 视频提示词（按所选镜头模式），附逐条改动说明，自动保存到作品。 |
| `reverse` | 用 1:1 复刻方法把参考图、视频链接或文字描述逆向拆解成完整视频提示词，标注推断规格与不确定项。 |
| `listprompts` | 按关键词和类别搜索提示词库，返回摘要（含收藏标记，不含全文）。 |
| `getprompt` | 返回单条提示词全文，含正文、作者、原帖链接与收藏状态。 |
| `togglefavorite` | 切换单条提示词的收藏状态。 |
| `librarystats` | 返回词库统计：总条数、作者数、各类别条数与收藏数。 |
| `seedlibrary` | 首次运行时幂等导入 205 条提示词库，返回导入数与总数。 |
| `savework` | 把成稿（如逆向结果）保存到「我的作品」。 |
| `listworks` | 列出已保存作品（最新在前），可按来源（润色/逆向）或镜头模式筛选。 |
| `getwork` | 返回单个作品全文，含改动说明与空间内生成的视频。 |
| `deletework` | 删除单个已保存作品。 |

## 二、作品与生成

| Action | 说明 |
|---|---|
| `startvideogeneration` | 本账号生成：在空间内为作品生成视频，解析成稿 Clip 分段（最多 6 段），逐段生成、截取、拼接后回填空间。 |
| `createpoolvideojob` | 账号池生成：建池生成任务但不派给本账号，按 Clip 分段轮询分配给可调度的池账号（跳过登录冷却、派发退避、额度用完的账号）。 |
| `getvideojob` | 返回单个生成任务，含每段进度、段视频链接与成品链接。 |
| `updatevideoprogress` | 生成任务的进度回调：标记正在生成第几段或正在拼接。 |
| `savevideosegment` | 保存生成任务的一段视频（由生成任务或池账号上传），标记该段完成，可注明是哪个账号产出的。 |
| `savevideoframe` | 保存一段视频的首/尾帧截图，供画布展示。 |
| `completevideojob` | 保存生成任务的拼接成品视频并标记任务完成。 |
| `failvideojob` | 把生成任务标记为失败并写明原因（由生成任务调用）。 |
| `retryvideosegment` | 只重跑任务的一段（修拼接跳变），再重新拼接整条视频；走调度器 Phase A 排队。 |
| `retryvideoshot` | 只重跑任务的一个分镜，替换其在父 Clip 段内的切片，重新拼接并刷新该分镜的帧与片段。 |
| `extractvideoframes` | 派发后台任务：从已完成的分段提取首/尾帧，并按分镜的精确时间范围切出每镜视频与帧（可只重做一镜）。 |

## 三、画布与抽卡

| Action | 说明 |
|---|---|
| `ensurecanvas` | 返回某作品（可指定某生成任务）的画布，不存在则按成稿自动建默认节点图：完整提示词、分镜/故事线、每分镜一个节点（首帧、尾帧、镜头视频在内）、按分镜拼接的连线与成片节点。 |
| `getcanvas` | 按 id 返回已保存的画布，媒体链接已解析。 |
| `listcanvases` | 列出用户的画布（每作品/每任务一张），最新在前。 |
| `savecanvas` | 自动保存画布：标题、完整节点/连线图与视口。 |
| `rebuildcanvas` | 按作品当前成稿与生成任务重建画布默认图（会丢弃手动布局修改）。 |
| `uploadcanvasframe` | 保存用户自选的画布帧替换图，返回 blob key 与链接。 |
| `savevideoshotvideo` | 保存单个分镜的视频片段（从 Clip 段按精确时间切出或新生成），按分镜号落在对应画布节点。 |
| `savevideoshotframe` | 保存单个分镜的首/尾帧截图，按分镜号落在对应画布节点。 |
| `drawshotcard` | 给单个分镜抽一张新卡：往该分镜卡堆追加一张待抽卡（旧卡保留），并派发只生成这一镜的任务，抽卡时锚定相邻分镜已选定卡的拼接帧。 |
| `getshotcarddeck` | 返回某任务每分镜的完整卡堆（最新在前），含锁定状态、已选定版本与实际生效卡。 |
| `saveshotcardvideo` | 保存一张抽卡的视频（由抽卡任务或池账号上传），按分镜号与卡版本归档，不动其他卡。 |
| `saveshotcardframe` | 保存一张抽卡的首/尾帧截图，按分镜号与卡版本归档。 |
| `completeshotcarddraw` | 把一张抽卡标记为完成（抽卡任务存好视频与帧后调用）：本镜的旧锚点标记清除，下一镜标记为可能需要连带重抽。 |
| `failshotcarddraw` | 把一张抽卡标记为失败并写明原因，卡留在卡堆里可重试。 |
| `deleteshotcard` | 删除卡堆里的一张卡；删掉已选定的卡会自动取消选定，改回最新一张已完成卡。 |
| `setshotselectedcard` | 选定（或取消选定，version 为 null）某分镜的一张卡：成片按每镜已选定卡拼接，未选定时用最新已完成卡。 |
| `setshotlocked` | 锁定/解锁某分镜：一键全部抽卡会跳过锁定分镜，单抽锁定分镜会被拒绝。 |
| `stitchselectedcards` | 按每分镜已选定卡（未选定时用最新卡）重新拼接成片：后台任务按分镜顺序下载生效卡视频并拼接。 |

## 四、账号池与调度

| Action | 说明 |
|---|---|
| `listaccountpool` | 列出多账号派发池：每账号标签、邮箱、代理槽位/节点、出口 IP、状态、当前任务，以及当前派发模式。 |
| `checkaccountpool` | 报告账号池健康度：账号总数、在线/忙碌/离线数、当前派发模式与每账号一行摘要。 |
| `upsertaccount` | 新增账号或编辑已有账号（标签、登录邮箱、代理槽位、Profile 名、代理节点名、出口 IP）。 |
| `removeaccount` | 从池里删除账号并在主机上清理：先停该槽位守护进程，再删浏览器 Profile 与保存的登录态。 |
| `setaccountstatus` | 设置单个池账号状态：在线（可接活）、忙碌或离线（派发跳过）；离线会清空当前任务备注。 |
| `setaccountquota` | 保存用户填写的单个账号剩余额度备注（向导汇总表与池面板展示用）。 |
| `swapaccountnode` | 把单个池账号换绑到另一个已测速代理节点（手动覆盖自动分配），换绑后标记需重新测速并重置 IP 核验。 |
| `assignpoolaccounts` | 向导第 3 步：把一批账号邮箱一对一绑定到所选国家（或全部国家）最快的可用代理节点，一账号一 Profile 一节点一出口 IP，绝不共用。 |
| `startaccountlogin` | 向导第 4 步：为单个池账号启动守护进程客户端登录任务（验证码方式），任务绝不自己开浏览器。 |
| `restartaccountlogin` | 向导第 4 步重启：守护进程所持会话已死（发码后会话失效、码作废）时，重启守护进程并发一张新码。 |
| `submitlogincode` | 向导第 4 步：把部署者输入的一次性验证码交给正在等码的登录任务（不新开任务），码取到即删。 |
| `fetchlogincode` | 仅供进行中的第 4 步登录任务轮询取码（约每 10 秒一次，最长 10 分钟），取到后交给该账号常驻守护进程输码。 |
| `saveloginprogress` | 记录向导登录进度（由第 4 步守护进程客户端登录任务调用）：确认守护进程在运行、经 daemon_client 发码/输码、等码、核验会话的状态机。 |
| `prewarmaccountlogin` | 已移除功能的兼容空操作：第 4 步曾用独立后台任务预热浏览器，已被守护进程架构取代，不再使用。 |
| `startaccounttest` | 向导第 5 步：验证单个池账号端到端——后台任务以守护进程客户端方式在该账号上生成一条 3 秒测试片，绝不自己开浏览器。 |
| `saveaccounttestprogress` | 记录第 5 步验证进度（测试任务在每个子阶段调用）：请求已提交、视频元素出现、下载中/已取回、正在验片，并刷新阶段时间戳。 |
| `saveaccounttestresult` | 记录第 5 步验证结果：通过（生成+取回+ffprobe 验 720x1280/24fps/约 3 秒/有音频）标记账号在线并打上最近成功时间；失败则保持离线并写明原因。 |
| `getpoolqueue` | 返回账号池派发队列：进行中的队列项（排队/已分配/运行中，按先进先出）与最近已完成项，含队列深度、最长等待与预计等待。 |
| `updatepoolqueueitem` | 池派发任务的进度回调（调度器 Phase A）：移动队列项状态并记录进度备注（等待时须写明排队位置与预计等待）。 |
| `wakeslot` | 手动唤醒一个按需池槽位：主机任务跑 `daemon_manager.py wake <slot>`（唯一合规唤醒入口，内存门 ≥600MB、自适应 MAX_ACTIVE、内存不足时先 LRU 驱逐最久未用的按需守护进程；常驻槽位 1、2 不适用）。 |
| `sleepslot` | 手动让一个按需池槽位休眠：主机任务跑 `daemon_manager.py stop <slot>` 并经 `saveSlotState` 上报变冷；拒绝常驻槽位 1、2，账号忙碌时也拒绝。 |
| `saveslotstate` | 上报一个按需槽位的守护进程状态（唤醒/休眠任务调用）：warm 表示守护进程在运行（30 分钟空闲窗口内），cold 表示已停。 |

## 五、向导（订阅 / 节点 / 设置）

| Action | 说明 |
|---|---|
| `getpoolsetup` | 返回向导状态：所选引擎/运行位置、是否已设 API Key、算出的并发上限、向导进度与每个已导入代理节点的测速结果。 |
| `savepoolsetup` | 保存向导第 0 步选择（引擎、运行位置、托管引擎的 API Key）与向导进度（当前步骤、所选国家、完成标记），并发上限由服务端按引擎+位置重算。 |
| `importsubscriptionbyurl` | 按 URL 导入 Clash/FlClash 订阅：派发主机任务下载订阅（URL 带凭证，仅用一次、绝不存储）、解析节点后经 `savepoolnodes` 存储。 |
| `savepoolnodes` | 保存从订阅解析出的代理节点（本地粘贴/上传解析，或取订阅 URL 的主机任务解析）；只存解析出的节点列表，绝不存订阅 URL；每个节点必须带完整连接参数。 |
| `startnodetest` | 启动代理节点的快速延迟测试，可按国家筛选（默认日本，但订阅里有的国家都可选）；订阅默认多数节点可用，测试以快速排序为目标。 |
| `savenodetestresults` | 保存单进程 urltest 节点测试的延迟结果（测试任务在组延迟返回瞬间调用一次，排名立即显示）：每节点成功/失败、延迟与失败原因，仅延迟一层。 |
| `startnodeexitiplookup` | 启动尚未有出口 IP 的可用节点的懒查询：延迟测试不含出口 IP；范围为指定节点或某国家最快的若干节点。 |
| `savenodeexitips` | 保存后台查到的出口 IP：每台实际查询过的代表节点一条，同服务器的其他可用节点复用该出口 IP（同服务器即同出口）。 |

## 核心 Action 请求参数

> 以下 8 个核心 action 的请求 schema 实测于 2026-12-10。必填字段标 ★；未列出的字段不存在。

### `createpoolvideojob` / `startvideogeneration`（两者请求参数相同）

- ★ `content`：string，成稿全文，1–60000 字符。
- `workId`：integer，可选，已保存作品的 id。
- `title`：string，可选，最长 200 字符。
- `idea`：string，可选，最长 4000 字符。
- `mode`：`one-take`（严格一镜到底）或 `free-cut`（自由切镜），可选。
- `source`：`polish`（润色）或 `reverse`（逆向），默认 `polish`。
- `forceNew`：boolean，默认 false。
- 区别：`createpoolvideojob` 建池任务、不派给本账号；`startvideogeneration` 派给本账号生成。

### `drawshotcard`

- ★ `canvasId`：integer，画布 id。
- ★ `shotIndex`：integer，分镜号，1–200。
- `forceUnlock`：boolean，默认 false。

### `getpoolqueue`

- 无请求参数。

### `startaccountlogin`

- ★ `accountId`：integer，池账号 id。
- ★ `method`：`code` 或 `password`。注意：muse.ai 只有邮箱/手机验证码登录，没有密码、没有 SSO，实际只用 `code`；`password` 是 schema 里的枚举值，不可用于登录。

### `savepoolnodes`

- ★ `nodes`：array，1–500 个节点，每节点：
  - ★ `name`：string，1–120 字符，节点名。
  - `server`：string，服务器地址，最长 200 字符。
  - `port`：integer，0–65535。
  - `protocol`：string，如 vless，最长 30 字符。
  - `country`：string，国家代码，最长 8 字符。
  - `countryZh`：string，国家中文名，最长 20 字符。
  - `config`：string，完整连接参数，最长 8000 字符。
- `replaceExisting`：boolean，默认 false（false 为按名+服务器合并，true 为整表替换）。

### `stitchselectedcards`

- ★ `jobId`：integer，生成任务 id。

### `setshotselectedcard`

- ★ `jobId`：integer，生成任务 id。
- ★ `shotIndex`：integer，分镜号，1–200。
- ★ `version`：integer（1–500）或 null；填版本号为选定该卡，填 null 为取消选定（回落最新已完成卡）。

## 已从空间移除（不在本清单中）

2026-12-10 14:05 移除的 Worker 监控 11 个 action：`getRemotePoolStatus`、`getRemotePoolSettings`、`saveRemotePoolSettings`、`clearRemotePoolApiKey`、`remotePoolAdminScale`、`remotePoolAdminReleaseWorker`、`remotePoolAdminSetWorkerProxy`、`getRemotePoolNodes`、`importRemotePoolNodes`、`launchRemoteNodeWorker`、`migrateRemotePoolData`。同时删除 `remote_pool_settings`（两池 API Key）、`remote_pool_nodes`（26 节点）、`remote_pool_snapshots` 三张表。远程网关本身未关停，部署代码见本仓库 `remote-pool/`，但空间不再监控它。
