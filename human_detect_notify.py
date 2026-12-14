import cv2
import smtplib
import time
import os
import threading
from ultralytics import YOLO
from datetime import datetime
from flask import Flask, Response, render_template_string

from presence_tracker import EventType, PresenceTracker, build_alert_email
from person_filter import filter_truncated_people

# ================= 配置区域 (请修改这里) =================
# 发送者邮箱
SENDER_EMAIL = '2412231235@qq.com'
# 授权码 (注意：不是QQ密码，是SMTP授权码)
AUTHORIZATION_CODE = 'quidivmprdkueaae'
# 接收者邮箱 (可以是同一个)
RECEIVER_EMAIL = '2412231235@qq.com'

# 系统代号（出现在邮件主题里）
CODE_NAME = "人体检测"

# 检测阈值 (置信度)
CONF_THRESHOLD = 0.5
PERSON_EDGE_MARGIN = 0.02  # 排除贴近画面四边的局部人体（宽/高的 2%）

# 事件触发参数
ENTRY_DEBOUNCE_FRAMES = 3      # 连续 N 帧检测到才确认"进入"
EXIT_DEBOUNCE_FRAMES  = 30     # 连续 N 帧无人才确认"离开"
PRESENCE_REMINDER_SEC = 180    # 持续在场每 N 秒发一次"仍在"提醒；0 关闭
NOTIFY_ON_EXIT        = True   # 离场时是否发"已离开"邮件

# Web服务器端口
WEB_PORT = 5000
# ========================================================

# 初始化 Flask
app = Flask(__name__)

# 全局变量
output_frame = None
lock = threading.Lock()
cap = None
model = None


class EmailSender:
    """异步发送预先构造好的 MIMEMultipart 邮件。"""

    def __init__(self, sender, auth_code, receiver):
        self.sender = sender
        self.auth_code = auth_code
        self.receiver = receiver
        self.smtp_server = 'smtp.qq.com'
        self.smtp_port = 465  # SSL端口

    def send_async(self, msg):
        threading.Thread(target=self._send, args=(msg,), daemon=True).start()

    def _send(self, msg):
        try:
            server = smtplib.SMTP_SSL(self.smtp_server, self.smtp_port)
            server.login(self.sender, self.auth_code)
            server.sendmail(self.sender, self.receiver, msg.as_string())
            server.quit()
            print(f"✅ [{datetime.now().strftime('%H:%M:%S')}] 邮件发送成功: {msg['Subject']}")
        except Exception as e:
            print(f"❌ 邮件发送失败: {e}")


def detect_loop():
    global output_frame, cap, model

    print("正在加载模型...")
    model = YOLO('yolo11n.pt')

    sender = EmailSender(SENDER_EMAIL, AUTHORIZATION_CODE, RECEIVER_EMAIL)
    tracker = PresenceTracker(
        entry_debounce=ENTRY_DEBOUNCE_FRAMES,
        exit_debounce=EXIT_DEBOUNCE_FRAMES,
        reminder_interval=PRESENCE_REMINDER_SEC,
        notify_on_exit=NOTIFY_ON_EXIT,
    )

    print("正在打开摄像头...")
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("❌ 无法打开摄像头，请检查连接。")
        return

    print(f"✅ 摄像头已启动 | 代号: {CODE_NAME}")
    print(f"📡 Web 监控页面: http://0.0.0.0:{WEB_PORT}")

    if not os.path.exists("alerts"):
        os.makedirs("alerts")

    while True:
        ret, frame = cap.read()
        if not ret:
            print("无法读取摄像头画面")
            time.sleep(1)
            continue

        try:
            results = model.predict(frame, conf=CONF_THRESHOLD, classes=[0], verbose=False)
            result = filter_truncated_people(results[0], PERSON_EDGE_MARGIN)
            annotated_frame = result.plot()
            person_count = len(result.boxes)

            event = tracker.update(person_count, time.time())
            if event is not None:
                print(f"📌 [{datetime.now().strftime('%H:%M:%S')}] 事件: {event.type.value.upper()} "
                      f"({event.prev_count} → {event.current_count} 人, 持续 {int(event.duration)}s)")

                image_path = None
                if event.type in (EventType.ENTRY, EventType.NEW_ENTRY):
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    image_path = f"alerts/alert_{timestamp}.jpg"
                    cv2.imwrite(image_path, annotated_frame)

                msg = build_alert_email(
                    event=event,
                    sender=SENDER_EMAIL,
                    receiver=RECEIVER_EMAIL,
                    code_name=CODE_NAME,
                    conf_threshold=CONF_THRESHOLD,
                    image_path=image_path,
                )
                sender.send_async(msg)

        except Exception as e:
            print(f"检测出错: {e}")
            annotated_frame = frame

        with lock:
            output_frame = annotated_frame.copy()


def generate():
    global output_frame
    while True:
        with lock:
            if output_frame is None:
                continue
            (flag, encodedImage) = cv2.imencode(".jpg", output_frame)
            if not flag:
                continue

        yield(b'--frame\r\n' b'Content-Type: image/jpeg\r\n\r\n' +
              bytearray(encodedImage) + b'\r\n')
        time.sleep(0.03)


@app.route("/")
def index():
    return render_template_string("""
        <html>
        <head>
            <title>YOLO 防导师 · {{ code }}</title>
            <style>
                body { background-color: #222; color: white; text-align: center; font-family: sans-serif; }
                h1 { margin-top: 20px; }
                img { border: 2px solid #555; max-width: 100%; height: auto; }
                .status { color: #0f0; margin-bottom: 20px; }
                .code { color: #ffb84d; font-weight: bold; }
            </style>
        </head>
        <body>
            <h1>📸 YOLO 防导师 <span class="code">[{{ code }}]</span></h1>
            <p class="status">✅ 系统运行中 | 📧 事件式邮件告警已开启</p>
            <img src="/video_feed">
        </body>
        </html>
    """, code=CODE_NAME)


@app.route("/video_feed")
def video_feed():
    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")


if __name__ == "__main__":
    t = threading.Thread(target=detect_loop)
    t.daemon = True
    t.start()

    try:
        app.run(host="0.0.0.0", port=WEB_PORT, debug=False, use_reloader=False)
    except KeyboardInterrupt:
        pass
    finally:
        if cap:
            cap.release()
