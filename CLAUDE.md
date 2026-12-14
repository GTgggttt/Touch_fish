# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

YOLO防导师（代号：**人体检测 / Slacker Shield**）：基于 YOLO11 的实时人体检测 + 事件触发邮件告警。

## 核心文件

| 文件 | 说明 |
|------|------|
| `presence_tracker.py` | **核心状态机**：`PresenceTracker` 把逐帧检测转换成 ENTRY/REMINDER/EXIT 事件；`build_alert_email()` 构造 HTML 告警邮件。两个主脚本共用。 |
| `human_detect_notify.py` | Flask Web 模式：摄像头推流到浏览器，事件触发时异步发邮件 |
| `human_detect_qt.py` | PyQt5 桌面 GUI 模式：本地窗口 + 启停按钮 + 日志面板 |
| `test_presence_tracker.py` | 状态机单元测试（8 个 case，覆盖入场去抖、漏检吸收、提醒周期、再入场等）|
| `yolo11n.pt` | YOLO11 nano 预训练权重（只检测 person，`classes=[0]`）|
| `alerts/` | 运行时生成，存放 ENTRY 事件截图 |

## 安装与运行

```bash
pip install -r requirements.txt

python human_detect_notify.py        # Web 模式
python human_detect_qt.py            # 桌面模式
python -m unittest test_presence_tracker -v   # 测试
```

## 架构要点

### 事件触发逻辑（核心改动）

旧版：`if person_detected and cooldown_ok: send_email()` → 人不走就刷屏；新人进来无感知。

新版：`PresenceTracker` 按**人数**做边沿触发，用滑动窗口去抖。主循环：

```python
event = tracker.update(person_count, time.time())  # 直接传人数
if event:
    if event.type in (EventType.ENTRY, EventType.NEW_ENTRY):
        cv2.imwrite(...)  # 入场或加人时保存截图
    msg = build_alert_email(event, ...)
    sender.send_async(msg)
```

**事件类型**：
- `ENTRY`：从 0 人 → ≥1 人（首次进入）
- `NEW_ENTRY`：从 K 人 → K+M 人（已有人，又来了；解决"导师不动+师兄进来"盲区）
- `REMINDER`：在场期间每 N 秒提醒一次
- `EXIT`：所有人都离开

**去抖机制（用 deque 滑动窗口）**：
- 入场判定：最近 `entry_debounce` 帧人数的**最小值** > `confirmed_count` → 触发 ENTRY/NEW_ENTRY
  （取最小值=要求"持续看到至少 N 个人"，吃掉遮挡瞬断）
- 离场判定：最近 `exit_debounce` 帧人数的**最大值** < `confirmed_count` → 减员
  - 减到 0 → EXIT 事件
  - 减到 >0（部分离开）→ 静默更新计数，不发邮件
  （取最大值=避免一次抖动就误判减员）

**关键状态字段**：`confirmed_count`、`entry_window`/`exit_window` (deque)、`entry_time`、`last_reminder_time`。

**默认参数**：
- `ENTRY_DEBOUNCE_FRAMES=3`、`EXIT_DEBOUNCE_FRAMES=30`（≈1秒@30fps）
- `PRESENCE_REMINDER_SEC=180`、`NOTIFY_ON_EXIT=True`

### human_detect_notify.py
- `EmailSender.send_async(msg)`：丢到独立线程发，不阻塞推理循环（关键改动；旧版同步发送会丢帧）
- `detect_loop()` 后台线程：YOLO 推理 → `tracker.update` → 发事件邮件 → 更新 `output_frame`
- Flask `/video_feed`：`generate()` 以 `multipart/x-mixed-replace` 推 JPEG 流
- 主线程跑 Flask，`threading.Lock` 保护帧共享

### human_detect_qt.py
- `DetectionThread(QThread)`：推理 + 状态机；`status_signal` 仍每帧发以驱动 UI 实时指示器
- `EmailWorker(threading.Thread)`：接收已构造好的 `MIMEMultipart`，独立线程发送 + callback 回传结果
- `ModernWindow`：左 800×600 视频，右控制面板 + 日志

### 邮件构造（`presence_tracker.py:build_alert_email`）
- HTML 正文，包含事件类型、触发/进入时间、持续时长、检出人数、置信度阈值
- 主题按事件类型差异化（emoji + 代号 + 时长）
- **仅 ENTRY 附带截图**，REMINDER/EXIT 无附件以减少邮件体积

## SMTP

- QQ 邮箱 SSL 端口 465；如该端口被网络封锁，需改 587 + STARTTLS（`smtplib.SMTP` + `starttls()`）
- 授权码不是 QQ 密码，QQ邮箱设置里生成；要去掉空格

## 配置项汇总（两脚本顶部一致）

```python
SENDER_EMAIL / AUTHORIZATION_CODE / RECEIVER_EMAIL  # 邮件账号
CODE_NAME              # 主题代号（默认"人体检测"）
CONF_THRESHOLD         # YOLO 置信度
ENTRY_DEBOUNCE_FRAMES  # 入场去抖
EXIT_DEBOUNCE_FRAMES   # 离场去抖
PRESENCE_REMINDER_SEC  # 滞留提醒周期；0 关闭
NOTIFY_ON_EXIT         # 是否发离场邮件
WEB_PORT               # Flask 端口（仅 notify 版）
```
