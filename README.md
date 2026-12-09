# 视频提示词生成空间 · 完整复刻包

一句话：这是一套可以在自己的 Muse 里 100% 复刻的方案——
视频提示词空间（润色工坊、205 条提示词库、写法课、我的作品、逆向工坊、
空间内直接生成视频、无限画布按镜头抽卡）+ 多账号指纹浏览器派发池
（订阅导入、测延迟、一账号一代理、验证码登录、自动派发、取回并合并到画布）。

> 诚实说明：代码、脚本、提示词、操作步骤都在这里，可以完整复刻。
> 但有三样东西复刻不了、必须用你自己的：① 你自己的 Muse 账号
> （每个账号每周免费视频额度有限）；② 你自己的代理订阅（节点、流量是你买的）；
> ③ 你的电脑/主机资源（4 核 8GB 主机同时开 2-3 个浏览器是上限）。
> 另外多账号绕额度不是 Muse 官方支持的用法，有被限流/锁号的风险，
> 请自己评估，生成时别在额度报错后立刻换号重发同一提示词。

## 目录

| 路径 | 是什么 |
|---|---|
| `replica-pack/视频提示词生成空间复刻包-v4.md` | 复刻空间的完整指令（最新）：把里面的文字发给自己的 Muse，就能建出同款空间；v4 新增守护进程架构（登录与派发走每账号常驻守护进程） |
| `replica-pack/视频提示词生成空间复刻包-v3.md` | 上一版复刻包（保留对照）；新部署请用 v4 |
| `account-pool/PHASE1_REPORT.md`、`PHASE2_REPORT.md`、`PHASE3_REPORT.md`、`PHASE4_HOST_REPORT.md` | 守护进程落地的四份验证报告：修误判+固定指纹+快照、守护进程、空间改守护进程客户端、派发迁移+串行化 |
| `account-pool/login-research-20261209.md` | 登录方案调研：为什么放弃 CDP 接管、为什么选守护进程、备选 AdsPower 对比 |
| `account-pool/POOL_CANVAS_BRIDGE.md` | 账号池 ↔ 无限画布的桥接设计 |
| `account-pool/ONBOARDING_DESIGN.md` | 单人部署 5 步上手向导设计 + 指纹浏览器对比 |
| `account-pool/pool.json.example` | 账号池模板（一账号一节点一出口 IP） |
| `fingerprint-browser/` | Camoufox 安装、订阅解析、测速、登录、派发、取回脚本 |
| `video-jobs/job-3/` | 一个完整实例：10 秒金毛雪地一镜到底，三段分账号生成再拼接 |

## 第 1 步：建空间（5 分钟）

1. 打开 `replica-pack/视频提示词生成空间复刻包-v4.md`，把里面的整段指令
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

## 第 4 步：加账号、登录（守护进程架构，v4）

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

## 第 5 步：派发、取回、合并到画布（守护进程架构，v4）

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

## 派发规则

- 2 个以上账号在线：自动并行轮流分，分配记在分段和卡片上。
- 1 个账号在线：全给它顺序生成。
- 池里没账号：回落本账号，行为和以前一样。
- 一镜到底的衔接靠文字锚点：下一段提示词写明上一段的结尾状态，
  不要指望跨账号传上一段视频文件。
- 主机 4 核 8GB 时同时开 2-3 个浏览器是上限，多了排队。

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
