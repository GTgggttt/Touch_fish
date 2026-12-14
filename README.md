# 智瞳监测 · VisionGuard

基于 YOLO11 的实时人体监测与事件告警系统。**事件触发模式**：人员进入监控区域才发邮件，持续滞留按周期提醒，全部离开时汇总停留时长——告别刷屏式重复通知。

提供两种运行模式（统一深色监测台视觉风格与 HUD 检测渲染）：
- **Web 监控模式**（`human_detect_notify.py`）：响应式浏览器控制台，支持实时画面流、`/api/status` 态势指标与近期事件时间线，适合无头服务器/远程访问
- **桌面 GUI 模式**（`human_detect_qt.py`）：PyQt5 本地桌面监控台，带自适应缩放画布、2×2 实时指标卡片、分级着色日志、启停控制与截图目录快捷入口

## 桌面界面预览

![智瞳监测桌面监控台待机界面](docs/desktop-preview.png)

## 告警邮件示意

<img src="docs/alert-email-preview.png" alt="首次进入告警邮件，时间和附件文件名已遮盖" width="440">

## 安装

```bash
pip install -r requirements.txt
```

> 需要 Python 3.8+，以及可用的摄像头（USB 或内置）。

## 配置

编辑脚本顶部的配置区：

```python
SENDER_EMAIL = 'your_qq@qq.com'        # QQ 邮箱发件地址
AUTHORIZATION_CODE = 'xxxx'             # SMTP 授权码（不是QQ密码）
RECEIVER_EMAIL = 'receiver@email.com'   # 收件地址
SMTP_SERVER = 'smtp.qq.com'             # SMTP 服务器（优先 465 SSL，异常自动回退 587 STARTTLS）
SMTP_PORT = 465

APP_NAME = "智瞳监测"                    # 系统名称（用于窗口标题与邮件主题）
MODEL_PATH = "yolo11m-pose.pt"           # YOLO11-Pose 躯干关键点模型（首次运行自动下载）

CONF_THRESHOLD = 0.5                    # YOLO 置信度阈值
PERSON_EDGE_MARGIN = None               # Pose 模式默认关闭四边裁切（允许半身/贴边）；需严格留白时可设如 0.02
MIN_BODY_KEYPOINTS = 3                  # 至少检出 N 个非人脸躯干/四肢关键点（索引 5~16，不要求完整全身）
KEYPOINT_CONF = 0.35                    # 单个关键点可见置信度阈值
ENTRY_DEBOUNCE_FRAMES = 5               # 连续 N 帧检测到才确认"进入"，防误检
EXIT_DEBOUNCE_FRAMES  = 45              # 连续 N 帧无人才确认"离开"，吸收漏检
PRESENCE_REMINDER_SEC = 180             # 持续在场每 N 秒发一次提醒；0 关闭
NOTIFY_ON_EXIT        = True            # 离场时是否发"已离开"邮件
```

**获取 QQ SMTP 授权码**：QQ邮箱 → 设置 → 账户 → 开启 POP3/SMTP 服务 → 生成授权码（去掉空格）。

> **排查 `TLS/SSL connection has been closed (EOF)`**：若本机开启了代理（特别是 TUN / Fake-IP 模式，导致 `smtp.qq.com` 被解析为 `198.18.x.x`），代理节点通常会拦截 SMTP 465/587 端口。请将 `smtp.qq.com` 加入代理直连规则（`DIRECT`）或关闭 TUN 模式后重试。

### 人体躯干过滤（排除纯人脸误检，无需完整全身）

桌面和 Web 模式默认使用 `yolo11m-pose.pt`（COCO 17 关键点姿态模型），在绘制检测框、统计人数和触发告警前执行躯干关键点过滤（[person_filter.py](person_filter.py)）：
1. **不要求完整全身 / 默认允许贴边半身**（`PERSON_EDGE_MARGIN = None`）：坐姿、近距办公或人物腰腿/手臂贴近画面底部及左右边缘时均会稳定检出，不会出现静止在镜头前却“闪一下就消失”的误过滤。
2. **躯干关键点过滤**（`MIN_BODY_KEYPOINTS = 3`，`KEYPOINT_CONF = 0.35`）：忽略 0–4 号人脸五官点，要求至少检出 3 个非人脸躯干/四肢关键点（双肩、肘、腕、髋、膝、踝，索引 5–16），且包含至少 1 个躯干锚点（肩或髋）与 1 个肩部以下关键点（肘/腕/髋/膝/踝）。因此纯人脸、屏幕头像、极近头肩特写或孤立挥手均不会触发告警，而上半身入镜、站立、行走或背身均可稳定识别。

> 如需调节严格程度：可调整 `MIN_BODY_KEYPOINTS`（例如设为 `2` 更宽松，`5` 更严格）；若希望强制要求目标四周留白不贴边，可将 `PERSON_EDGE_MARGIN` 设为 `0.02`。

## 运行

```bash
# Web 模式（浏览器访问 http://localhost:5000）
python human_detect_notify.py

# 桌面 GUI 模式
python human_detect_qt.py
```

使用已有的 Conda `yolo` 环境时，先执行 `conda activate yolo`，再运行上述命令。
如果报 `ModuleNotFoundError: No module named 'ultralytics'`，说明当前 Python
没有安装依赖；请切换到已安装依赖的环境，或在当前环境执行
`python -m pip install -r requirements.txt`。VS Code 的 Python 解释器也应选择同一个环境。

Linux 桌面模式已处理 OpenCV 自带 Qt 插件与 PyQt5 的路径冲突，避免出现
`Could not load the Qt platform plugin "xcb"` 后直接退出。

## 事件类型与邮件

状态机按"已确认人数"跟踪，使用滑动窗口去抖（最近 N 帧的最小/最大检测人数）。

| 事件 | 触发条件 | 邮件主题示例 | 附图 |
|------|---------|------|------|
| **ENTRY** 首次进入 | 最近 `ENTRY_DEBOUNCE_FRAMES` 帧最少有 1 人，且原本无人 | 🚨 [智瞳监测] 目标进入监控区域 — 19:34:33 | ✅ |
| **NEW_ENTRY** 新增人员 | 已有人时再来人（如 1→2 人）| 🚨 [智瞳监测] 新增 1 人，当前共 2 人 — 19:35:10 | ✅ |
| **REMINDER** 滞留 | 仍在画面，距上次提醒超 `PRESENCE_REMINDER_SEC` 秒 | ⏳ [智瞳监测] 2 人已滞留 3 分 0 秒 — 19:38:10 | ✗ |
| **EXIT** 全部离开 | 最近 `EXIT_DEBOUNCE_FRAMES` 帧最多 0 人 | ✅ [智瞳监测] 目标已离开（停留 7 分 12 秒）— 19:41:45 | ✗ |

**部分离开**（如 2 人变 1 人）静默更新内部计数，不发邮件——避免吵。但若之后再加人，会再次触发 NEW_ENTRY。

带标注框的截图保存在 `alerts/`（仅 ENTRY/NEW_ENTRY 事件保存）。

## 测试

```bash
python -m unittest test_person_filter -v       # 人体躯干过滤与告警回归测试
python -m unittest test_ui_and_renderer -v     # 画面渲染、邮件模板、Web 安全头与桌面 UI 测试
```

## 模型

默认使用 `yolo11m-pose.pt`（YOLO11 Medium Pose，兼顾高精度人体躯干识别与 GPU 实时性能）。如需更轻量可改为 `yolo11s-pose.pt` / `yolo11n-pose.pt`，追求极限精度可改为 `yolo11l-pose.pt`。
