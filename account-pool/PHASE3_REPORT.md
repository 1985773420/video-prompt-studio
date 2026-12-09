# 阶段 3 验证报告 — 空间改动：向导第 4/5 步守护进程客户端模式（2026-12-09）

> 构建器沙箱验证通过。真主机端到端登录仍需下次真实登录实测（见末尾）。

## 改了什么（空间 slug：shi-pin-ti-shi-ci-sheng-cheng-kong-jian，无 schema 变更）

- `startAccountLogin` / `restartAccountLogin` 任务提示词整体重写为守护进程客户端模式：任务绝不启动浏览器、绝不跑 `login_jp3_merged.py` / `login_combined.py`、绝不碰 Camoufox、不尝试接管浏览器；先 `daemon_manager.py status <槽位>` 确认守护进程在跑（不通才 start；槽位 3 按需带 30 分钟空闲超时；manager 内存保护拒绝时直接回填失败写明原因、不重试）；再用 `daemon_client.py` 按 `status` → `check_session`（已登录直接回填 done、不发码）→ `send_code` → 每 10 秒轮询 `fetchLoginCode`（最长 10 分钟）→ `enter_code` 驱动登录；码只走内存；任务结束绝不关浏览器、绝不停守护进程。
- 输码后错误页识别与冷却保护保留：守护进程 `enter_code` 已做重载+再试+`hatch_sess` 会话复核，只有复核失败才回 `site-error-after-code`；任务据此带 `failureKind` 与码发送时间回填；1 小时 2 次失败进 30 分钟冷却的服务端规则不变；各节点照旧经 `saveLoginProgress` 回填。
- 第 5 步 `startAccountTest` 同步改守护进程客户端：先 `check_session`，再用 `goto`/`evaluate` 在守护进程页面上发 3 秒测试片，绝不自己开浏览器撞 Profile 锁；取回规则不变（720x1280 视频元素出现即取、排除 480x480 头像视频、页内锚点下载、ffprobe 校验、每步 60 秒超时、`saveAccountTestProgress` 实时回填）。
- 向导文案改守护进程口径：常驻守护进程持有登录会话、任务只发指令；session-dead 改为“守护进程会话已断开，验证码已作废”，说明先重启守护进程再复核会话；重启按钮改名「重启守护进程并重新发码」。
- `removeAccount` 清理任务先 `daemon_manager.py stop <槽位>` 停守护进程再删 Profile。

## 构建器验证（沙箱）

- 构建一次通过；审计 verdict=pass、无 console 错误、无移动端溢出。
- 内容评审确认第 4/5 步向导文案与 session-dead/按钮文案已按守护进程口径渲染；探针实际打开新手向导页，渲染正常。
- 源码核对：`server/dist/actions.js` 含 `LOGIN_DAEMON_CLIENT_RULE`（3 处引用）、`check_session` 16 处、`enter_code` 17 处、`daemon_manager.py`/`daemon_client.py` 共 22 处；`mergedLoginTaskMessage`、`startAccountTest` 任务消息、`removeAccount` 清理任务均已重写；旧的 `LOGIN_MERGED_SESSION_RULE` / `LOGIN_SESSION_WAIT_RULE` 已删除且无残留引用。

## 未验证（需下次真实登录）

- 空间任务按新提示词在真主机上驱动守护进程完成一次完整发码→输码：沙箱无 Camoufox/代理环境，做不了；需 Zoe 下次任一账号真实掉线登录时实测。守护进程本身的 `send_code` 安全路径（已登录不发码）与 `enter_code` 的错误页复核逻辑已在主机上分别验证，但真码全程尚未跑通。
