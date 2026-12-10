# 视频提示词生成空间 · 完整复刻包

一句话：这是一套可以在自己的 Muse 里 100% 复刻的方案——
视频提示词空间（润色工坊、205 条提示词库、写法课、我的作品、逆向工坊、
空间内直接生成视频、无限画布按镜头抽卡）+ 多账号指纹浏览器派发池
（订阅导入、测延迟、一账号一代理、验证码登录、自动派发、取回并合并到画布）。

> 诚实说明：代码、脚本、提示词、操作步骤都在这里，可以完整复刻；
> 但仓库里是复刻包（复现空间的完整构建说明）+ 宿主机与远程池的部署代码，
> 不是托管空间源码的直接导出。
> 有三样东西复刻不了、必须用你自己的：① 你自己的 Muse 账号
> （每个账号每周免费视频额度有限）；② 你自己的代理订阅（节点、流量是你买的）；
> ③ 你的电脑/主机资源（4 核 8GB 主机同时开 2-3 个浏览器是上限）。
> 另外多账号绕额度不是 Muse 官方支持的用法，有被限流/锁号的风险，
> 请自己评估，生成时别在额度报错后立刻换号重发同一提示词。

## 版本历史

- **v6（2026-12-10）**：Worker 监控从空间彻底移除（页签、11 个 remotePool action、三张表与两池 API Key 全清）；账号 2 自 16:50 CST 起 BLOCKED（订阅凭证被拒，换节点无效，需重新拉取订阅）；账号 4/5 仍缺登录邮箱；新增线上 action 清单 `space/ACTIONS.md`（实测 70 个 action，无 remotePool）；新增局域网部署方向（Linux 192.168.1.249 只跑 web，Windows 192.168.1.209 跑订阅导入/转 SOCKS5 + AliasMode + 调度器）。`remote-pool/` 只剩独立网关部署代码，不再被空间监控。
- **v5（2026-12-10）**：Worker 监控合并进提示词空间（已于 v6 移除）、调度器 Phase A、看门狗自动重拨、账号 2 换 CTCU 节点、账号 4/5 入池准备、远程池部署。
- **v4（2026-12-09）**：守护进程架构（会话保鲜 + 固定指纹 + 常驻守护进程），派发迁移与串行化。
- **v3（2026-12-08）**：空间内直接生成视频、无限画布（按镜头抽卡）。
- **v2（2026-12-08）**：逆向工坊、防超时修复。

## 目录

| 路径 | 是什么 |
|---|---|
| `replica-pack/视频提示词生成空间复刻包-v6.md` | 复刻空间的完整指令（最新）：把里面的文字发给自己的 Muse，就能建出同款空间；v6 移除 Worker 监控、更新账号 2 BLOCKED 与订阅凭证故障、新增线上 action 清单与局域网部署方向 |
| `replica-pack/视频提示词生成空间复刻包-v5.md` | 上一版复刻包（保留对照，Worker 监控部分已作废）；新部署请用 v6 |
| `replica-pack/视频提示词生成空间复刻包-v4.md` | 更早一版复刻包（保留对照）；新部署请用 v6 |
| `replica-pack/视频提示词生成空间复刻包-v3.md` | 更早一版复刻包（保留对照）；新部署请用 v6 |
| `space/ACTIONS.md` | 线上空间实测 action 清单（2026-12-10，70 个 action，按功能分组，含 8 个核心 action 的请求参数；无 remotePool action） |
| `space/UI_DESIGN.md` | 空间 UI 设计与功能联动说明（2026-12-10 实测：7 个胶囊页签、Liquid Glass token、润色→生成→画布→抽卡→成片链路、镜头节点剖面、账号池面板与向导位置） |
| `account-pool/PHASE1_REPORT.md`、`PHASE2_REPORT.md`、`PHASE3_REPORT.md`、`PHASE4_HOST_REPORT.md`、`PHASE5_REPORT.md` | 守护进程落地的五份验证报告：修误判+固定指纹+快照、守护进程、空间改守护进程客户端、派发迁移+串行化、调度器 Phase A |
| `account-pool/POOL_SCHEDULING_DESIGN.md` | >5 账号调度设计：自适应 MAX_ACTIVE、排队等待、LRU 驱逐、故障退避 |
| `account-pool/login-research-20261209.md` | 登录方案调研：为什么放弃 CDP 接管、为什么选守护进程、备选 AdsPower 对比 |
| `account-pool/POOL_CANVAS_BRIDGE.md` | 账号池 ↔ 无限画布的桥接设计 |
| `account-pool/ONBOARDING_DESIGN.md` | 单人部署 5 步上手向导设计 + 指纹浏览器对比 |
| `account-pool/pool.json.example` | 账号池模板（一账号一节点一出口 IP） |
| `fingerprint-browser/` | Camoufox 安装、订阅解析、测速、登录、派发、取回脚本（含 `pool_status.py` 池状态、`dial_slot4_jp04.py` / `dial_slot5_jp05.py` 拨号脚本模板，仅含占位符） |
| `remote-pool/` | 远程 Camoufox 浏览器池独立部署代码：网关（`camoufox_gateway.py`）、单实例 worker、客户端 SDK、frp 隧道模板、`API.md`、26 节点结构示例（`nodes.json.example`）。**注意：v6 起空间不再监控远程池**，这里只是独立部署代码，见下文 |
| `video-jobs/job-3/` | 一个完整实例：10 秒金毛雪地一镜到底，三段分账号生成再拼接 |

## 第 1 步：建空间（5 分钟）

1. 打开 `replica-pack/视频提示词生成空间复刻包-v6.md`，把里面的整段指令
   粘贴给自己的 Muse 发送。
2. Muse 会建出「视频提示词生成空间」：提示词库 205 条、68 位作者、13 个类别，
   导入后核对总数是 205 条。
3. 空间里自带新手向导（第 0-5 步），后面的账号池步骤也可以直接在空间里走。

空间功能：润色工坊（严格一镜到底 / 自由切镜）、提示词库、写法课、
我的作品、逆向工坊（参考 Eric @LiEvancool 的 1:1 复刻方法，
https://x.com/LiEvancool/status/2129942885785325971 ）、
空间内直接生成视频、无限画布（一个节点一个镜头，首尾帧落在对应节点，
每个镜头可抽卡重抽，一键全部抽卡，成品按选定卡拼接，成品节点可下载）。

## 第 2 步：装指纹浏览器（Camoufox，免费）

```bash
bash fingerprint-browser/install-camoufox.sh
python3 fingerprint-browser/test_launch.py
```

要求：Ubuntu 22.04+、Python 3.12、约 3GB 磁盘（浏览器 2.4GB + GeoIP 约 119MB）。
`/tmp` 只有 512MB 的主机要把 `TMPDIR` 和 `XDG_CACHE_HOME` 指到工作目录，
脚本里已经写好了。装完 `test_launch.py` 应显示 Example Domain，
UA 伪装成 Mac Firefox。

想支持更多账号可换 AdsPower（约 $9/月 10 个 Profile 起，Linux headless + Local API + 真 CDP），
对比见 `account-pool/ONBOARDING_DESIGN.md` 与 `account-pool/login-research-20261209.md`。

## 第 3 步：导入订阅、测延迟

```bash
# 1. 把你的 FlClash / Clash 订阅链接里的节点存成本地文件（不要提交！）
#    节点文件只放本地，见 .gitignore
python3 fingerprint-browser/fetch_sub.py '<你的订阅链接>'  # 或用浏览器打开订阅链接复制节点
# 2. 转成 sing-box / Mihomo 配置并逐个测速
python3 fingerprint-browser/singbox/convert_sb.py
python3 fingerprint-browser/singbox/test_speed.py
```

- 47 个节点里实测通了 24 个；日本节点 8 个全通，786-1338ms。
- Hysteria2 走 UDP，主机出口只走 TCP 时测不了也跑不了，先不用。
- 测速只看相对排名：主机出口代理本身到 Google 就要约 0.9 秒，
  800ms 左右就是这台主机的基线。
- 同服务器不同名的节点出口 IP 可能相同，不算两个独立 IP，分配时按出口 IP 去重。

## 第 4 步：加账号、登录（守护进程架构 v4 + 调度器 Phase A v5）

一个账号占一个槽位：`pool.json` 里按延迟从快到慢填，
一账号一 Profile 一代理一出口 IP，不混用。每个账号由一个常驻守护进程
持有浏览器，任务只发指令、不自己开浏览器。

```bash
export VIDEO_PROMPT_STUDIO_HOME=~/video-prompt-studio
export POOL_SLOT_1_EMAIL=your-account@example.com  # 账号邮箱放环境变量，绝不进仓库
cd fingerprint-browser/account-pool/japan
# 启动守护进程（带内存保护：可用内存不足 500MB 时拒绝启动）
python3 daemon_manager.py start 1
# 看会话状态（已登录会直接显示 logged_in）
python3 daemon_client.py 1 check_session
# 未登录时发码（同一守护进程会话里等码、输码，不换浏览器）
python3 daemon_client.py 1 send_code '{"email": "your-account@example.com"}'
python3 daemon_client.py 1 enter_code '{"code": "123456"}'  # 码只用一次，绝不记日志
```

- 登录只用邮箱/手机验证码：muse.ai 没有密码登录、没有 SSO。
  码只用一次、用完即删，登录态存在 Profile 里（会话约 13 个月）。
- **不要让两个任务/进程各开浏览器去接管同一个会话**：Camoufox 是
  Firefox 系、走 juggler-pipe，外部 CDP 连不上，接管必失败。
  发码和输码必须在同一个守护进程会话里完成。
- 输码后跳站点通用错误页不等于登录失败：先用 `check_session`
  复核会话（查 `hatch_sess` 是否有效、能否直接进聊天界面），
  会话有效就是登录成功，不要再发一张码。
- 登录后校验出口国家、时区/语言是否和实际出口一致（出口池轮换
  可能出韩国 IP，语言/时区要跟着实际出口走，不要硬编码日本）。
- 登录成功立即备份 Profile：`python3 snapshot_profiles.py`（tar 包
  + storage_state，权限 600，只存本机，绝不提交）。

## 第 5 步：派发、取回、合并到画布（守护进程架构 v4 + 调度器 Phase A v5）

```bash
cd fingerprint-browser/account-pool/japan
# 派发唯一入口：先拿槽位锁、验会话、发提示词、轮询、最长 10 分钟、取回、ffprobe 验片
python3 generate_via_daemon.py 1 --prompt-file ../../video-jobs/job-3/clips/clip1-prompt.txt --out ../../video-jobs/job-3/clips/clip1.mp4
# 验片
ffprobe -v error -show_entries stream=width,height,r_frame_rate \
  -show_entries format=duration -of default=noprint_wrappers=1 clips/clip1.mp4
# 拼接（硬切，不加转场）
ffmpeg -f concat -safe 0 -i list.txt -c copy final-10s.mp4
```

空间里的生成/抽卡任务也是同一个入口，不再自己开浏览器。
旧的 `dispatch_golden.py` / `download_golden.py` / `login_combined.py`
等脚本已标记 DEPRECATED，只留作参考，不要再跑（会撞守护进程的 Profile 锁）。

取回时注意：页面上最后一个 `<video>` 是 Muse 头像视频（480x480），
不是生成的片子；要按 720x1280 认，别下错了。
每段取回后用 ffprobe 验 720x1280、24fps、时长与写定秒数一致、有音频流。

合并到画布：空间里有现成接口——`savevideosegment`（按 Clip 存段）、
`savevideoshotvideo` / `savevideoshotframe`（按分镜存镜头视频和首尾帧）、
`completevideojob`（存成品）、`ensurecanvas`（建画布）。
生成来源选「账号池自动」时，空间建任务后立即经守护进程派发
（同账号段严格串行、不同账号可并行；守护进程侧有“生成占用”，
发提示词后一直持有到这次生成完成，别的路子最多等 120 秒）；
没有账号时回落本账号。抽卡锚点是文锚：先下载尾帧图、把锚点写进
提示词文字里再发给守护进程。

## 守护进程架构（v4 新增）与实测状态

- 常驻：账号 1、2 的守护进程常驻（单个约 550MB），账号 3 按需唤醒、
  空闲 30 分钟自动退出；看门狗每 5 分钟巡检，死了自动重启。
- 已验证（2026-12-09，真主机）：3 秒测试片经守护进程派发、取回、
  ffprobe 全过（720x1280、24fps、3.0 秒、有音频）；杀掉守护进程后
  19 秒内重启、会话完好；串行化经 10 项单元测试 + 真机并发测试通过；
  三个账号会话有效期约 13 个月。
- 待实测：空间任务驱动守护进程的端到端（下一次真实派发即是验证）；
  用真实验证码走完发码→输码全程（按设计不主动发码测试，下次有账号
  真实掉线时验证）。

### v6 变化：Worker 监控移除、账号 2 BLOCKED、局域网部署方向

- **Worker 监控已从空间彻底移除（2026-12-10 14:05）**：Worker 监控页签与页面、11 个 remotePool 后端 action、`remote_pool_settings`（两池 API Key）、`remote_pool_nodes`（26 节点）、`remote_pool_snapshots` 三张表全部删除，Key 与数据不可恢复。线上 action 清单实测 70 个，无 remotePool action（见 `space/ACTIONS.md`）。**不要按 v5 复刻包重建监控页签**；v5 的 Worker 监控内容在 v6 复刻包里已改为“已移除”。
- `remote-pool/` 现状：只剩独立网关部署代码，不再被空间监控。远程池本身没有关停，如需单独部署按 `remote-pool/README.md` 走独立流程。网关地址 `8.137.162.154` 在 v5 里有意保留为部署端点（不是代理出口 IP），下版是否换成占位符尚未决定，v6 保持原样。
- **账号 2 BLOCKED（2026-12-10 16:50 CST 起）**：看门狗连续 3 次重启失败后停手。根因是订阅凭证被拒——3 个 CTCU 节点共用同一上游服务器与同一个订阅 UUID，VLESS 层返回 authentication required；换两个空闲 CTCU 节点同样失败。换节点修不了，恢复需重新拉取订阅刷新参数（UUID 可能已轮换）+ 可用内存 ≥500MB，再手动清除 blocked 标记后重启。账号 4 预分配节点（日本高速04）同属订阅凭证失效一类故障；账号 4/5 登录邮箱仍未拿到。
- **局域网部署方向（v6 新增，设计书已交付、未实施）**：`局域网部署设计书.md`（1441 行，2026-12-10 交付，随部署包另行交付，不在本仓库内）——Linux（192.168.1.249）只跑 web 服务，Windows（192.168.1.209）跑订阅导入、VLESS 转本地 SOCKS5 + AliasMode + 调度器；队列在 Linux web 服务数据库里，Windows 调度器拉取模式取任务。实施前先按设计书附录 D 的 13 项未核实清单逐项核对。未决：设计书里仍保留旧宿主机 Camoufox 池的 `linux` 执行器路由，是否彻底去掉旧池、只留 Windows 池，部署者自行决定。

### v5 新增（保留）：调度器 Phase A、看门狗自动重拨

- 调度器 Phase A（`account-pool/PHASE5_REPORT.md`、`POOL_SCHEDULING_DESIGN.md`）：
  自适应 MAX_ACTIVE（可用内存 ≥600MB 才能唤醒，上限 6）、排队等待
  （flock 拿不到锁时每 30 秒重试、最长 10 分钟，超时保留队列项）、
  LRU 驱逐（不碰常驻槽位 1、2）、故障退避（连续失败 2 次退避 15 分钟）。
  宿主机侧已实测，空间侧队列完整生命周期仍待下一次真实派发验证。
- 看门狗自动重拨（`daemon_watchdog.py`）：宿主机重启后，守护进程掉线
  且代理端口不监听时自动重拨代理再重启守护进程；2026-12-09 的 3 次
  重启均实测恢复成功。
- Worker 监控（v5 时曾合并进空间，v6 已移除，见上文 v6 变化）：当时是远程
  Camoufox 浏览器池（池 A 新网关上限 40、池 B 已更新上限 20）的监控 +
  管理 + 26 节点快绑；B 池管理接口当时已实测可用（扩容 added=1、
  释放 released=1）。会话操作（打开 URL、截图、关闭会话）当时明确不做。
- 账号 2 曾换到订阅内最快的 CTCU 日本节点（日本高速02），2026-12-10 16:50 CST
  起因订阅凭证被拒进入 BLOCKED（见上文 v6 变化）；账号 4/5
  拨号与指纹预设就绪，仍缺登录邮箱，且 4 号预分配节点同属订阅凭证失效、
  登录前需等订阅刷新后再换已验证的空闲节点。

## 派发规则

- 2 个以上账号在线：自动并行轮流分，分配记在分段和卡片上。
- 1 个账号在线：全给它顺序生成。
- 池里没账号：回落本账号，行为和以前一样。
- 一镜到底的衔接靠文字锚点：下一段提示词写明上一段的结尾状态，
  不要指望跨账号传上一段视频文件。
- 主机 4 核 8GB 时同时开 2-3 个浏览器是上限，多了排队。
- 内存不足时 on-demand 槽位排队等待（最多 10 分钟），不要绕开内存门槛强行唤醒。

## 安全提醒

- 订阅链接、节点文件、账号邮箱、验证码、密码只存本机，绝不提交到 GitHub。
  本仓库已用 `.gitignore` 挡住这些文件，提交前请再检查一次。
- 一账号一 IP，粘性 IP 生成中途不换。
- 额度报错后别立刻换号重发同一提示词。
- 提示词库 205 条版权归原作者，详情保留作者与原帖出处；不要把词库打包出售。

## 实例：10 秒金毛雪地一镜到底

见 `video-jobs/job-3/`：严格一镜到底，9:16，720p，24fps，3+3+4 秒，
第一人称手机实拍，雪地里大金毛由远及近扑到镜头前甩雪撒娇。
Clip1→账号1、Clip2→账号2、Clip3→账号1（Clip1 后），三段 + 10 秒成品。
