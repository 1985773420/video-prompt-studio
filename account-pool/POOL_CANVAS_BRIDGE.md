# 账号池 ↔ 无限画布 桥接方案（2026-12-08）

## 用户定的规则
- 有多个账号时，自动派发；没有多个账号时，只在本账号派发。
- 其他账号生成的视频，要合并到无限画布上，每个镜头的首尾帧落在对应节点。

## 现状：空间里已经有的接口
空间（视频提示词生成空间，slug `shi-pin-ti-shi-ci-sheng-cheng-kong-jian`）已经有全套外部导入接口，不需要改数据模型：
- `savework`：存作品草稿 → 返回 workId
- `startvideogeneration`：建 job 并派给**本账号**的 Muse 生成（已有行为，保留作无池子时的回落）
- `savevideosegment`：按 jobId + segmentIndex（Clip 序号）存一段生成好的视频
- `savevideoframe`：按 segment 存首尾帧
- `savevideoshotvideo` / `savevideoshotframe`：按 shotIndex（分镜序号）存每镜头的视频和首/尾帧，落在该镜头的画布节点里
- `completevideojob`：存拼好的成品视频，job 标记完成
- `ensurecanvas` / `rebuildcanvas` / `getcanvas`：按 work + job 生成/查看画布，一镜一节点
- `drawshotcard` / `saveshotcardvideo` / `saveshotcardframe` / `completeshotcarddraw`：抽卡重抽某镜头

## 缺的一块：建 job 不要自动派给本账号
`startvideogeneration` 建 job 的同时就派给本账号。账号池要的是：先建 job，派发由池子调度器决定。
空间需要新增一个动作（已提给空间编辑）：
- `createpoolvideojob`（新建池子生成任务）：入参 workId/content/title/mode，建 job，状态为 `pool-pending`，**不派给本账号**，记录 `source=account-pool`。
- 生成页加一个生成来源选择：`本账号` / `账号池自动`。选本账号走老路 `startvideogeneration`；选账号池走 `createpoolvideojob`，然后由主机调度器接手。

## 调度器（主机侧，`pool_dispatch.py`）
输入：一个 work 的 Clip 列表（每段的提示词、时长、首尾衔接描述、所属分镜）。
1. 读 `account-pool/japan/pool.json`，取 `status=logged-in` 的账号。
2. 没有登录账号 → 回落：走空间 `startvideogeneration`（本账号），并在 job 上注明回落原因。
3. 有 N 个账号 → 按 Clip 顺序轮询分配（Clip1→账号1，Clip2→账号2，Clip3→账号1……），一次最多并行 N 个浏览器（主机 4 核，N>3 时排队）。
4. 一镜到底的衔接：后一段的提示词里写明上一段的结尾状态（文字锚点），和 job-3 金毛的做法一样；不靠传图片，因为各账号之间不共享上一个视频文件。
5. 每段派发后轮询等视频出现（每 60 秒看一次，最多 10 分钟），然后用已验证的办法取回文件：在页内用 `<a download>` 点 blob URL 下载（blob 不能直接 fetch，剪贴板复制也不可靠）。
6. 每段取回后立刻验：ffprobe 查 720x1280、24fps、时长与写定的秒数一致、有音频流；不合格标失败，可重派一次。

## 导入器（主机侧，`pool_import.py` + 空间动作调用）
一段视频到手后，按顺序做：
1. ffmpeg 按写定秒数裁到精确时长（3.0 / 3.0 / 4.0……），不加转场。
2. 按分镜时间切出每镜头的视频（`savevideoshotvideo`，shotIndex=分镜号）。
3. 每镜头抽首帧和尾帧图片（`savevideoshotframe`，kind=first/last）。
4. 按 Clip 存段视频（`savevideosegment`，segmentIndex=Clip 号）+ 段首尾帧（`savevideoframe`）。
5. 全部段齐了：ffmpeg 硬切拼接成品（禁 0.5 秒交叉淡化），`completevideojob` 存成品。
6. `ensurecanvas`（或 `rebuildcanvas`）生成画布，检查每个分镜节点里首帧、尾帧、镜头视频都落位。
7. 抽卡也走同一条路：`drawshotcard` 建卡 → 池子只生成该镜头 → `saveshotcardvideo`/`saveshotcardframe` → `completeshotcarddraw`，旧卡保留，选定卡不变。

## 文件归属
- 每个作品一个任务目录：`~/workspace/video-jobs/job-N/`，里面 `spec.md`（分镜）、`clips/clipN-prompt.txt`、`results/clipN.mp4`、`results/final.mp4`、`frames/shotN-first.jpg` 等。
- 金毛 job-3 是第一个走这条路的作品：Clip1→账号1、Clip2→账号2、Clip3→账号1（Clip1 后），三段 + 10 秒成品导入同一 job 的画布。

## 注意事项
- 同一时间不要两个进程开同一个 Camoufox Profile（profile 锁会冲突），调度器一次只开一个浏览器实例 per slot。
- sing-box 代理常驻（slot1/slot2 在跑），Camoufox 每次启动都走对应 slot 的本地代理口。
- 验证码只在登录时用一次，用完即删，不进任何文件。
- 本账号每周免费额度已用完（2026-12-11 09:07 重置），所以无池子回落时本账号生成可能失败，要如实告诉用户。
