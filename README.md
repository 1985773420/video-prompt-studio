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
| `replica-pack/视频提示词生成空间复刻包-v3.md` | 复刻空间的完整指令：把里面的文字发给自己的 Muse，就能建出同款空间 |
| `account-pool/POOL_CANVAS_BRIDGE.md` | 账号池 ↔ 无限画布的桥接设计 |
| `account-pool/ONBOARDING_DESIGN.md` | 单人部署 5 步上手向导设计 + 指纹浏览器对比 |
| `account-pool/pool.json.example` | 账号池模板（一账号一节点一出口 IP） |
| `fingerprint-browser/` | Camoufox 安装、订阅解析、测速、登录、派发、取回脚本 |
| `video-jobs/job-3/` | 一个完整实例：10 秒金毛雪地一镜到底，三段分账号生成再拼接 |

## 第 1 步：建空间（5 分钟）

1. 打开 `replica-pack/视频提示词生成空间复刻包-v3.md`，把里面的整段指令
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

想支持更多账号可换 AdsPower（100 个 Profile 约 $36/月，Linux headless + Local API），
对比见 `account-pool/ONBOARDING_DESIGN.md`。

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

## 第 4 步：加账号、登录

一个账号占一个槽位：`pool.json` 里按延迟从快到慢填，
一账号一 Profile 一代理一出口 IP，不混用。

```bash
# 启动某槽位的代理（验出口 IP 是否等于分配的 IP）
python3 fingerprint-browser/account-pool/japan/start_slot.py 1
# 登录：浏览器保持打开等验证码，码发到邮箱后填进去
python3 fingerprint-browser/account-pool/japan/login_combined.py 1 your-account@example.com
# 码到了就写进 code-jp-1.txt，脚本会自动输进去完成登录
echo -n '123456' > fingerprint-browser/account-pool/japan/code-jp-1.txt
```

- 首选验证码登录，码只用一次、用完即删，登录态存在 Profile 里。
- **发码后不要关浏览器，关了会话就没了**（实测踩过的坑）。
- 密码登录走 Muse 的 Secure Vault 安全表单，密码绝不在聊天里发。
- 登录后校验出口 IP、时区/语言是否和节点国家一致，不一致就停用该账号。

## 第 5 步：派发、取回、合并到画布

```bash
# 按 Clip 顺序轮流分给各账号（2 个账号：Clip1→账号1、Clip2→账号2、Clip3→账号1）
python3 video-jobs/job-3/dispatch_golden.py 1 clips/clip1-prompt.txt clip1
python3 video-jobs/job-3/dispatch_golden.py 2 clips/clip2-prompt.txt clip2
# 取回：页内用 <a download> 点 blob URL 下载（blob 不能直接 fetch）
python3 video-jobs/job-3/download_golden.py 1 clips/clip1.mp4
# 验片
ffprobe -v error -show_entries stream=width,height,r_frame_rate \
  -show_entries format=duration -of default=noprint_wrappers=1 clips/clip1.mp4
# 拼接（硬切，不加转场）
ffmpeg -f concat -safe 0 -i list.txt -c copy final-10s.mp4
```

取回时注意：页面上最后一个 `<video>` 是 Muse 头像视频（480x480），
不是生成的片子；要按 720x1280 认，别下错了。
每段取回后用 ffprobe 验 720x1280、24fps、时长与写定秒数一致、有音频流。

合并到画布：空间里有现成接口——`savevideosegment`（按 Clip 存段）、
`savevideoshotvideo` / `savevideoshotframe`（按分镜存镜头视频和首尾帧）、
`completevideojob`（存成品）、`ensurecanvas`（建画布）。
生成来源选「账号池自动」时，空间建 pool-pending 任务不派给本账号，
由主机调度器按分配生成、取回、回填；没有账号时回落本账号。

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
