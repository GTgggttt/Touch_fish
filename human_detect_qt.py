import sys
import cv2
import time
import os
import threading
from datetime import datetime
import smtplib

from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QLabel,
                             QPushButton, QVBoxLayout, QHBoxLayout, QTextEdit,
                             QFrame)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QImage, QPixmap, QFont
from ultralytics import YOLO

from presence_tracker import EventType, PresenceTracker, build_alert_email
from person_filter import filter_truncated_people

# Linux 下 opencv-python 会把 Qt 路径指向其自带插件，与 PyQt5 的 Qt 冲突。
# 必须在 cv2/ultralytics 导入后、创建 QApplication 前清理，保留其他自定义路径。
if sys.platform.startswith("linux"):
    for qt_env_var in ("QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_FONTDIR"):
        if "/cv2/qt/" in os.environ.get(qt_env_var, "").replace("\\", "/"):
            os.environ.pop(qt_env_var, None)

# ================= 配置区域 =================
SENDER_EMAIL = '2412231235@qq.com'
AUTHORIZATION_CODE = 'quidivmprdkueaae'
RECEIVER_EMAIL = '2412231235@qq.com'

CODE_NAME = "人体检测"
CONF_THRESHOLD = 0.5
PERSON_EDGE_MARGIN = 0.02  # 排除贴近画面四边的局部人体（宽/高的 2%）

ENTRY_DEBOUNCE_FRAMES = 3
EXIT_DEBOUNCE_FRAMES  = 30
PRESENCE_REMINDER_SEC = 180
NOTIFY_ON_EXIT        = True
# ===========================================


class EmailWorker(threading.Thread):
    """独立线程发送已构造好的 MIMEMultipart 邮件，避免卡 UI。"""

    def __init__(self, msg, callback):
        super().__init__(daemon=True)
        self.msg = msg
        self.callback = callback

    def run(self):
        try:
            server = smtplib.SMTP_SSL('smtp.qq.com', 465)
            server.login(SENDER_EMAIL, AUTHORIZATION_CODE)
            server.sendmail(SENDER_EMAIL, RECEIVER_EMAIL, self.msg.as_string())
            server.quit()
            self.callback(True, f"✅ 邮件已发送: {self.msg['Subject']}")
        except Exception as e:
            self.callback(False, f"❌ 邮件发送失败: {e}")


class DetectionThread(QThread):
    change_pixmap_signal = pyqtSignal(QImage)
    log_signal = pyqtSignal(str)
    status_signal = pyqtSignal(bool)  # True: Detected, False: Clear

    def __init__(self):
        super().__init__()
        self._run_flag = True
        self.model = None
        self.tracker = PresenceTracker(
            entry_debounce=ENTRY_DEBOUNCE_FRAMES,
            exit_debounce=EXIT_DEBOUNCE_FRAMES,
            reminder_interval=PRESENCE_REMINDER_SEC,
            notify_on_exit=NOTIFY_ON_EXIT,
        )

    def run(self):
        self.log_signal.emit(f"⏳ 正在加载 YOLO 模型... [代号: {CODE_NAME}]")
        try:
            self.model = YOLO('yolo11n.pt')
            self.log_signal.emit("✅ 模型加载完成")
        except Exception as e:
            self.log_signal.emit(f"❌ 模型加载失败: {e}")
            return

        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            self.log_signal.emit("❌ 无法打开摄像头")
            return

        self.log_signal.emit("🎥 开始监控（事件触发模式）")

        if not os.path.exists("alerts"):
            os.makedirs("alerts")

        while self._run_flag:
            ret, frame = cap.read()
            if not ret:
                break

            results = self.model.predict(frame, conf=CONF_THRESHOLD, classes=[0], verbose=False)
            result = filter_truncated_people(results[0], PERSON_EDGE_MARGIN)
            annotated_frame = result.plot()

            person_count = len(result.boxes)
            person_detected = person_count > 0
            self.status_signal.emit(person_detected)

            event = self.tracker.update(person_count, time.time())
            if event is not None:
                self.log_signal.emit(
                    f"📌 事件 [{event.type.value.upper()}] "
                    f"{event.prev_count} → {event.current_count} 人, 持续 {int(event.duration)}s"
                )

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
                EmailWorker(msg, self.handle_email_result).start()

            # 图像格式转换 (BGR -> RGB)
            rgb_image = cv2.cvtColor(annotated_frame, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb_image.shape
            bytes_per_line = ch * w
            convert_to_qt_format = QImage(rgb_image.data, w, h, bytes_per_line, QImage.Format_RGB888)
            p = convert_to_qt_format.scaled(800, 600, Qt.KeepAspectRatio)
            self.change_pixmap_signal.emit(p)

        cap.release()
        self.log_signal.emit("🛑 监控已停止")

    def handle_email_result(self, success, message):
        self.log_signal.emit(message)

    def stop(self):
        self._run_flag = False
        self.wait()


class ModernWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"YOLO  · {CODE_NAME}")
        self.setGeometry(100, 100, 1000, 700)

        self.setStyleSheet("""
            QMainWindow { background-color: #1e1e1e; }
            QLabel { color: #ffffff; font-family: 'Segoe UI', sans-serif; }
            QTextEdit {
                background-color: #252526;
                color: #cccccc;
                border: 1px solid #3e3e42;
                border-radius: 5px;
                padding: 10px;
                font-family: 'Consolas', monospace;
            }
            QPushButton {
                background-color: #007acc;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px 20px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #0098ff; }
            QPushButton:pressed { background-color: #0062a3; }
            QPushButton#stopButton { background-color: #d83b01; }
            QPushButton#stopButton:hover { background-color: #ff5e1e; }
            QFrame#statusFrame {
                background-color: #2d2d30;
                border-radius: 10px;
                border: 1px solid #3e3e42;
            }
        """)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(20)

        # === 左侧：视频区域 ===
        video_container = QWidget()
        video_layout = QVBoxLayout(video_container)
        video_layout.setContentsMargins(0, 0, 0, 0)

        self.header_label = QLabel(f"📷 实时监控画面  ·  代号 [{CODE_NAME}]")
        self.header_label.setFont(QFont('Segoe UI', 16, QFont.Bold))
        video_layout.addWidget(self.header_label)

        self.image_label = QLabel()
        self.image_label.setStyleSheet("background-color: #000; border-radius: 10px;")
        self.image_label.setFixedSize(800, 600)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setText("等待启动...")
        video_layout.addWidget(self.image_label)

        video_layout.addStretch()
        main_layout.addWidget(video_container)

        # === 右侧：控制与日志 ===
        control_container = QWidget()
        control_container.setFixedWidth(300)
        control_layout = QVBoxLayout(control_container)
        control_layout.setContentsMargins(0, 0, 0, 0)
        control_layout.setSpacing(15)

        status_frame = QFrame()
        status_frame.setObjectName("statusFrame")
        status_layout = QVBoxLayout(status_frame)

        status_title = QLabel("系统状态")
        status_title.setStyleSheet("color: #aaaaaa; font-size: 12px;")

        self.status_label = QLabel("🟢 待机中")
        self.status_label.setFont(QFont('Segoe UI', 18, QFont.Bold))
        self.status_label.setStyleSheet("color: #cccccc;")

        self.detect_indicator = QLabel("当前检测: 无目标")
        self.detect_indicator.setStyleSheet("color: #4CAF50; font-weight: bold;")

        status_layout.addWidget(status_title)
        status_layout.addWidget(self.status_label)
        status_layout.addWidget(self.detect_indicator)
        control_layout.addWidget(status_frame)

        log_title = QLabel("📜 运行日志")
        log_title.setFont(QFont('Segoe UI', 12, QFont.Bold))
        control_layout.addWidget(log_title)

        self.log_console = QTextEdit()
        self.log_console.setReadOnly(True)
        control_layout.addWidget(self.log_console)

        self.start_btn = QPushButton("▶ 启动监控")
        self.start_btn.clicked.connect(self.start_detection)
        control_layout.addWidget(self.start_btn)

        self.stop_btn = QPushButton("⏹ 停止监控")
        self.stop_btn.setObjectName("stopButton")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_detection)
        control_layout.addWidget(self.stop_btn)

        main_layout.addWidget(control_container)

        self.thread = None

    def start_detection(self):
        self.thread = DetectionThread()
        self.thread.change_pixmap_signal.connect(self.update_image)
        self.thread.log_signal.connect(self.append_log)
        self.thread.status_signal.connect(self.update_status_indicator)
        self.thread.start()

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status_label.setText("🔴 运行中")
        self.status_label.setStyleSheet("color: #4CAF50;")

    def stop_detection(self):
        if self.thread:
            self.thread.stop()
            self.thread = None

        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.status_label.setText("🟢 待机中")
        self.status_label.setStyleSheet("color: #cccccc;")
        self.image_label.setText("监控已停止")
        self.image_label.clear()

    def update_image(self, q_img):
        self.image_label.setPixmap(QPixmap.fromImage(q_img))

    def append_log(self, text):
        timestamp = datetime.now().strftime("[%H:%M:%S]")
        self.log_console.append(f"{timestamp} {text}")
        cursor = self.log_console.textCursor()
        cursor.movePosition(cursor.End)
        self.log_console.setTextCursor(cursor)

    def update_status_indicator(self, detected):
        if detected:
            self.detect_indicator.setText("⚠️ 发现异常目标!")
            self.detect_indicator.setStyleSheet("color: #FF5252; font-weight: bold; font-size: 14px;")
        else:
            self.detect_indicator.setText("✅ 画面正常")
            self.detect_indicator.setStyleSheet("color: #4CAF50; font-weight: bold; font-size: 14px;")

    def closeEvent(self, event):
        self.stop_detection()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    window = ModernWindow()
    window.show()
    sys.exit(app.exec_())
