# 阶段 2 验证报告 — 守护进程（2026-12-09）

> 全部在真主机上实测通过。未验证项见末尾。

## 建了什么

- `daemon.py`：每账号一个常驻进程，持有自己的 Camoufox 持久上下文（固定指纹、槽位代理），Unix socket（`run/daemon-jp-N.sock`）接受换行分隔 JSON 指令；socket 线程只排队，主线程执行全部页面操作（Playwright 同步 API 的线程要求）。命令：`status / check_session / send_code / enter_code / goto / evaluate / screenshot / shutdown`。30 分钟空闲心跳用**新页面**查登录态，不打扰主页面上的登录流程。码只走内存（stdin→socket→页面），不落盘、不记日志。
- `daemon_client.py`：短命客户端，一条指令一次，`enter_code` 的码参数不打印。
- `daemon_manager.py`：start/stop/status/restart；内存硬保护——可用内存 < 500MB 时拒绝启动；启动前确认槽位代理在监听。
- `daemon_watchdog.py` + cron `daemon-watchdog`（每 5 分钟，goal-owned）：常驻槽位（1、2）socket 无响应即重启；连续 3 次重启失败则停手并留 `run/watchdog-blocked-jp-N` 标记。账号 3 不在常驻名单。
- `run/` 目录：socket、PID、日志（轮转 2MB×3）。

## 实测结果（主机，2026-12-09 08:50–08:55 CST）

| 检查 | 结果 |
|---|---|
| 槽位 1、2 常驻启动 | ✅ 均已登录，`hatch_sess` 有效至 2027-01-07 |
| 槽位 3 按需启动 | ✅ 已登录，`hatch_sess` 有效至 2027-01-08 |
| 空闲退出（槽位 3，1 分钟超时测试） | ✅ 到时自动干净退出，pid/socket 文件已清 |
| `send_code` 安全路径（已登录账号） | ✅ 返回 `already-logged-in`，**没有发码** |
| `check_session` / `evaluate` / `goto` 协议 | ✅ 均经客户端实测通过；`evaluate` 拿到 ja-JP / Asia/Tokyo / muse.ai |
| 并发客户端 | ✅ 两个客户端同时发指令，均正常返回、串行执行 |
| 杀进程恢复：SIGKILL 槽位 2 守护进程 | ✅ 客户端立刻 Connection refused；看门狗 19 秒内重启成功；会话完好；无孤儿浏览器残留 |
| 内存：单个守护进程树 | ✅ PSS 约 550MB（Python 103 + 驱动 94 + 浏览器主进程 288 + 内容进程）；两个常驻时可用内存 714–2040MB（气球浮动）；三个同时跑也验证过，但槽位 3 仍按需（见下） |
| 看门狗 cron | ✅ 已创建（每 5 分钟，`daemon-watchdog`）；手动跑一次，状态 succeeded，无错误 |
| 守护进程日志 | ✅ 只有 INFO，无 error/traceback |

## 设计决策（实测依据）

- **systemd user service 不可用**：`systemctl --user` 报 `Failed to connect to bus: No medium found`（本环境无 user bus）；且 /etc 下的 unit 不随 VM 替换存活。按 `~/docs/chat/scheduling-and-watching.md`，用运行时 cron 看门狗作为等效的可靠恢复路径（cron 由运行时管理、随替换存活）。
- **常驻只放 1、2，3 按需**：单个守护进程树 PSS 约 550MB；两个常驻约 1.1GB，三个约 1.65GB。可用内存随气球在 950–2040MB 间浮动，三个全常驻在气球收紧时会顶到 swap。槽位 3 以 30 分钟空闲超时按需唤醒。
- **status 里的 rss 是 Python 进程本身（~110MB），不是整棵树**；整树 PSS 见上。看内存以 PSS/可用内存为准。

## 未验证（需下次真实登录）

- `send_code` → `enter_code` 全程（真发码、真输码）：按任务约束绝不主动发验证码做测试。已验证的是“已登录时不发码”的安全路径和输码后错误页的复核逻辑（代码与合并脚本同源）。下次任一账号真实掉线登录时实测。

## 迁移注意（阶段 3 要闭合）

- 守护进程持有 Profile 期间，旧脚本直接打开同一 Profile 会因 Profile 锁失败——必须走 `daemon_client.py`。空间任务的迁移在阶段 3。
