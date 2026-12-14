# 智瞳监测 · VisionGuard

基于 **YOLO11-Pose** 的实时人体监测与邮件告警工具，通过躯干关键点识别过滤纯人脸误检，采用事件触发机制（入场 / 新增 / 滞留提醒 / 离场），避免重复刷屏通知。

- **桌面端**（`human_detect_qt.py`）：PyQt5 深色监控台，支持实时画面、躯干骨架渲染、状态指标与日志查看
- **Web 端**（`human_detect_notify.py`）：Flask 实时视频流与响应式态势看板，适合远程或无头环境查看

## 界面与邮件预览

![智瞳监测桌面监控台待机界面](docs/desktop-preview.png)

<img src="docs/alert-email-preview.png" alt="首次进入告警邮件示意" width="440">

## 快速开始

```bash
pip install -r requirements.txt
```

在脚本顶部配置邮箱与检测参数（QQ 邮箱需填写 SMTP 授权码）：

```python
SENDER_EMAIL = 'your_qq@qq.com'
AUTHORIZATION_CODE = 'xxxx'
RECEIVER_EMAIL = 'receiver@email.com'

MODEL_PATH = "yolo11m-pose.pt"   # 首次运行自动下载，可按需换 yolo11s/l-pose.pt
CONF_THRESHOLD = 0.5             # 检测置信度阈值
MIN_BODY_KEYPOINTS = 3           # 躯干/四肢关键点下限（过滤纯人脸与孤立手臂）
ENTRY_DEBOUNCE_FRAMES = 5        # 入场防抖帧数
EXIT_DEBOUNCE_FRAMES = 45        # 离场防抖帧数
PRESENCE_REMINDER_SEC = 180      # 持续滞留提醒周期（秒），0 为关闭
```

启动运行（Python 3.8+，需连接摄像头）：

```bash
python human_detect_qt.py        # 桌面 GUI 模式
python human_detect_notify.py    # Web 模式（http://localhost:5000）
```

## 告警事件

| 事件 | 触发时机 | 附带截图 |
|------|----------|----------|
| **ENTRY** | 监控区域从无人变为有人 | ✅ |
| **NEW_ENTRY** | 在场人数增加 | ✅ |
| **REMINDER** | 持续滞留达到提醒周期 | ✗ |
| **EXIT** | 画面内人员全部离开并汇总停留时长 | ✗ |

告警截图自动保存至 `alerts/` 目录。

## 测试

```bash
python -m unittest test_person_filter test_ui_and_renderer -v
```
