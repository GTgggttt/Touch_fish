# YOLO防导师 · 人体检测

基于 YOLO11 的实时人体检测系统。**事件触发模式**：人进入画面才发邮件，持续滞留只发周期性提醒，离开时通报总停留时长——告别每分钟一封重复邮件。

提供两种运行模式：
- **Web 监控模式**（`human_detect_notify.py`）：浏览器实时查看检测画面，适合无头服务器/远程访问
- **桌面 GUI 模式**（`human_detect_qt.py`）：PyQt5 本地桌面界面，带启停控制和实时日志

## 桌面界面预览

![人体检测桌面监控台的待机界面](docs/desktop-preview.png)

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

CODE_NAME = "人体检测"                  # 邮件主题代号

CONF_THRESHOLD = 0.5                    # YOLO 置信度阈值
PERSON_EDGE_MARGIN = 0.02               # 人体框须离四边至少宽/高的 2%，过滤边缘局部人体
ENTRY_DEBOUNCE_FRAMES = 3               # 连续 N 帧检测到才确认"进入"，防误检
EXIT_DEBOUNCE_FRAMES  = 30              # 连续 N 帧无人才确认"离开"，吸收漏检
PRESENCE_REMINDER_SEC = 180             # 持续在场每 N 秒发一次提醒；0 关闭
NOTIFY_ON_EXIT        = True            # 离场时是否发"已离开"邮件
```

**获取 QQ SMTP 授权码**：QQ邮箱 → 设置 → 账户 → 开启 POP3/SMTP 服务 → 生成授权码（去掉空格）。

### 局部人体过滤

桌面和 Web 模式都先过滤被画面边缘截断的人体，再绘制检测框、统计人数和触发告警。
默认 `PERSON_EDGE_MARGIN = 0.02`：检测框的左右边须离画面左右边超过宽度的 2%，
上下边须离画面上下边超过高度的 2%。只有过滤后连续 3 帧检出目标才触发入场邮件，
仅伸入画面的手臂、侧身等贴边目标不会触发人体提示或入场邮件。

该规则只判断画面边缘截断，不能保证头脚都可见；画面内部被桌椅等遮挡的目标仍可能通过。
边缘处的真实人员也会被忽略，建议让监控区域位于画面中央，并尽量让全身进入画面。
可以调小边距以减少边缘漏检；设为 `0` 时仍过滤紧贴四边的框。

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
| **ENTRY** 首次进入 | 最近 `ENTRY_DEBOUNCE_FRAMES` 帧最少有 1 人，且原本无人 | 🚨 [人体检测] 目标进入监控区域 — 19:34:33 | ✅ |
| **NEW_ENTRY** 新增人员 | 已有人时再来人（如 1→2 人）| 🚨 [人体检测] 新增 1 人，当前共 2 人 — 19:35:10 | ✅ |
| **REMINDER** 滞留 | 仍在画面，距上次提醒超 `PRESENCE_REMINDER_SEC` 秒 | ⏳ [人体检测] 2 人已滞留 3 分 0 秒 — 19:38:10 | ✗ |
| **EXIT** 全部离开 | 最近 `EXIT_DEBOUNCE_FRAMES` 帧最多 0 人 | ✅ [人体检测] 目标已离开（停留 7 分 12 秒）— 19:41:45 | ✗ |

**部分离开**（如 2 人变 1 人）静默更新内部计数，不发邮件——避免吵。但若之后再加人，会再次触发 NEW_ENTRY。

带标注框的截图保存在 `alerts/`（仅 ENTRY/NEW_ENTRY 事件保存）。

## 测试

```bash
python -m unittest test_presence_tracker -v   # 状态机单元测试
python -m unittest test_person_filter -v      # 局部人体过滤与告警回归测试
```

## 模型

`yolo11n.pt`（YOLO11 nano，只检测 person 类别）。如需更高精度可替换为 `yolo11s.pt` / `yolo11m.pt`。
