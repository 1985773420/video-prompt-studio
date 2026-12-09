# 阶段 1 验证报告 — 修误判 + 固定指纹 + 快照（2026-12-09）

> 全部在真主机上实测通过。未验证项见末尾。

## 改了什么

- 新增 `pool_common.py`：共享模块（固定指纹、会话判定、诚实健康检查）。
- `login_jp3_merged.py`：启用固定指纹启动；健康检查改 muse.ai 200；验证步骤 GeoIP 改 ip-api.com，删直连 IP 探测；输码后错误页分支加“复核会话”——新页面重载 + 只读查 `hatch_sess`，任一成立即判登录成功。
- `login_probe.py`：重写为固定指纹启动，输出登录态 + `hatch_sess` 有效期 + 指纹自检。
- `dial_slot1_vg07.py` / `dial_slot2_vg37.py` / `dial_slot3_vg41.py`：出口 IP + 国家改单次 ip-api.com 调用；国家不等于 JP 只警告、不再判拨号失败；删 slot 2 的直连 IP 探测。
- `control_slot1.py` / `enter_code_jp3.py` / `login_jp3_recovery.py` / `login_jp3_recovery2.py`：标记 DEPRECATED（仍用被屏蔽端点，会误判）。
- 新增 `snapshot_profiles.py`、`test_fingerprint.py`。
- `profile-jp-N/fingerprint.json`（每账号一份固定设备指纹，模式 600）。

## 实测结果（主机，2026-12-09 00:41–00:47 UTC）

| 检查 | 结果 |
|---|---|
| 指纹稳定性：槽位 3 同一 preset 连续启动两次 | ✅ UA/平台/语言/时区/屏幕/并发数逐字节相同；自检通过 |
| 指纹自检（muse.ai 真页）：槽位 1/2/3 | ✅ 全部通过 |
| 会话在固定指纹下存活：槽位 3 probe | ✅ 直接进聊天界面（チャット — Muse），`hatch_sess` 有效至 2027-01-08 |
| 健康检查：muse.ai 经 18201/18202/18203 | ✅ 全部 200；ip-api.com 一次返回出口 IP + 国家 + 时区 |
| 槽位 2 出口实测 | ⚠️ **当前出口是 KR（出口 IP 已脱敏，Asia/Seoul），不是 JP**——提供商出口池内轮换所致；节点本身没坏。语言/时区按实际出口走 ko-KR/Asia/Seoul，自检通过 |
| 快照：3 个 Profile tar（~70MB 各）+ storage_state | ✅ 全部模式 600；storage_state 含 `hatch_sess` |
| 恢复验证：快照解到临时目录、启动、开 muse.ai | ✅ 三个槽位全部直接进聊天界面；临时目录已删 |
| 语法检查：全部修改过的脚本 | ✅ `ast.parse` 通过 |
| 旧端点残留 | ✅ 现役脚本无 ifconfig.me / generate_204 / ipwho.is 的生死判定（仅注释里写明不用） |

## 设计上偏离任务原文的一点（有实测依据）

任务原文说 preset 里 locale ja-JP、时区 Asia/Tokyo。但实测槽位 2 出口当前是韩国：硬编码 ja-JP/Asia/Tokyo 会重现“语言/时区/IP 对不上”的问题。改成：**设备指纹固定不变；语言/时区在启动时按实际出口国家解析**（JP→ja-JP/Asia/Tokyo，KR→ko-KR/Asia/Seoul，见 `pool_common.GEO_MAP`），自检三者一致才继续。任务原文里的“语言与 IP 国家一致”正是这条规则。

## 遗留说明

- WebGL 在 headless 下 `getContext('webgl')` 返回 null（三个槽位、真页、两次启动都一样）：环境特性（无 GPU 的 headless），不是本次改动引入的；身份值本身稳定。
- `login_combined.py`（旧脚本，有 input.first 等已知 bug）未改——已被 `login_jp3_merged.py` 取代；如需再用，应先标废弃。
- 输码后错误页的“复核会话”逻辑已写入合并脚本，但**下一次真实输码才能实测**（按任务约束，绝不主动发验证码做测试）。
- 快照文件位置：`profile-backups/`（tar + storage-state.json + README 凭证警告），模式 600，不进 Git。
