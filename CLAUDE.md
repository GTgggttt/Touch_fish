# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

**智瞳监测（VisionGuard）**：基于 YOLO11 的实时人体监测与事件触发邮件告警系统。

## 核心文件

| 文件 | 说明 |
|------|------|
| `presence_tracker.py` | **核心状态机**：`PresenceTracker` 把逐帧检测转换成 ENTRY/NEW_ENTRY/REMINDER/EXIT 事件；`build_alert_email()` 构造事件分级配色的卡片式 HTML 告警邮件。两个主脚本共用。 |
| `person_filter.py` | 人体躯干过滤：`filter_human_bodies()` 基于 COCO 17 关键点（躯干锚点 + 肩下关键点）排除纯人脸/孤立残肢，同时允许半身/贴边人体稳定检出；保留 `filter_truncated_people()` 供按需启用边缘留白。 |
| `frame_renderer.py` | 共用检测画面渲染：`render_detection_frame()` 绘制安全区角标、取景角框、躯干骨架、置信度标签与顶部半透明 HUD。 |
| `email_sender.py` | 共用异步 SMTP 发送器：支持 465 SSL 与 587 STARTTLS 自动回退、QQ 邮箱 QUIT 异常兼容与代理 Fake-IP EOF 诊断。 |
| `human_detect_notify.py` | Flask Web 模式：响应式深色监控看板、`/video_feed` 推流、`/api/status` 实时态势接口与严格安全响应头，事件触发时异步发邮件。 |
| `human_detect_qt.py` | PyQt5 桌面 GUI 模式：自适应视频画布、实时 KPI 指标卡、分级着色日志与启停控制。 |
| `test_person_filter.py` | 局部人体过滤与告警回归测试（10 个 case）。 |
| `test_ui_and_renderer.py` | 画面渲染、邮件模板、Web 看板安全头及桌面 UI 状态流转测试（8 个 case）。 |
| `yolo11m-pose.pt` | YOLO11 Medium Pose 预训练权重（默认使用，输出人体框 + 17 关键点，彻底区分人体与纯人脸）|
| `alerts/` | 运行时生成，存放 ENTRY/NEW_ENTRY 事件截图 |

## 安装与运行

```bash
pip install -r requirements.txt

python human_detect_notify.py        # Web 模式
python human_detect_qt.py            # 桌面模式
python -m unittest test_person_filter test_ui_and_renderer -v   # 运行全部测试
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
- `NEW_ENTRY`：从 K 人 → K+M 人（已有人，又来了；解决“原有人不动+新成员进入”盲区）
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
- `AsyncEmailSender.send_async(msg, callback)`：独立线程异步发送，不阻塞推理循环
- `detect_loop()` 后台线程：YOLO 推理 → `tracker.update` → 发事件邮件 → 更新 `output_frame`
- Flask `/video_feed`：`generate()` 以 `multipart/x-mixed-replace` 推 JPEG 流
- 主线程跑 Flask，`threading.Lock` 保护帧共享

### human_detect_qt.py
- `DetectionThread(QThread)`：推理 + 状态机 + 遥测信号驱动 UI 实时指标卡
- `AsyncEmailSender`：独立线程发送 + callback 回传结果至分级日志
- `ModernWindow`：响应式左视频主舞台 + 右侧态势与日志面板

### 邮件构造（`presence_tracker.py:build_alert_email`）
- HTML 正文，包含事件类型、触发/进入时间、持续时长、检出人数、置信度阈值
- 主题按事件类型差异化（emoji + 系统名称 + 时长）
- **仅 ENTRY/NEW_ENTRY 附带截图**，REMINDER/EXIT 无附件以减少邮件体积

## SMTP

- 默认优先 QQ 邮箱 SSL 端口 465，握手/连接异常时自动回退 587 + STARTTLS
- 若本机开启代理 TUN/Fake-IP（`198.18.0.0/15`），需将 `smtp.qq.com` 设为直连（DIRECT）以免代理拦截 SMTP 端口导致 SSL EOF
- 授权码不是 QQ 密码，QQ邮箱设置里生成；要去掉空格

## 配置项汇总（两脚本顶部一致）

```python
SENDER_EMAIL / AUTHORIZATION_CODE / RECEIVER_EMAIL  # 邮件账号
SMTP_SERVER / SMTP_PORT                             # SMTP 服务器与首选端口
APP_NAME               # 系统名称（默认"智瞳监测"）
CONF_THRESHOLD         # YOLO 置信度
ENTRY_DEBOUNCE_FRAMES  # 入场去抖
EXIT_DEBOUNCE_FRAMES   # 离场去抖
PRESENCE_REMINDER_SEC  # 滞留提醒周期；0 关闭
NOTIFY_ON_EXIT         # 是否发离场邮件
WEB_PORT               # Flask 端口（仅 notify 版）
```
