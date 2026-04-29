"""人体在场状态机 + 邮件构造工具。

将逐帧检测人数转换为离散事件（进入 / 新增人员 / 持续提醒 / 离开），
让 human_detect_notify.py 和 human_detect_qt.py 共用同一套触发逻辑。
"""
from __future__ import annotations

import os
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from enum import Enum
from typing import Optional


class EventType(Enum):
    ENTRY = "entry"          # 首次进入（从无到有）
    NEW_ENTRY = "new_entry"  # 新增人员（已有人，又来了）
    REMINDER = "reminder"    # 持续滞留提醒
    EXIT = "exit"            # 全部离开


@dataclass
class PresenceEvent:
    type: EventType
    now: float           # 触发时间戳
    entry_time: float    # 本次首入时间戳（用于计算总时长）
    duration: float      # 距首入已持续秒数（ENTRY 时为 0）
    prev_count: int      # 事件前的已确认人数
    current_count: int   # 事件后的已确认人数


class PresenceTracker:
    """边沿触发的人数状态机。

    维护"已确认人数 confirmed_count"，使用滑动窗口去抖：
    - 入场/加人：最近 entry_debounce 帧的**最小**检测人数 > confirmed_count
      （取最小值是为了吃掉遮挡导致的瞬间漏检，要求"持续看到至少 N 个人"）
    - 离场/减人：最近 exit_debounce 帧的**最大**检测人数 < confirmed_count
      （取最大值是为了避免一次抖动就误判为"人少了"）

    Args:
        entry_debounce: 入场窗口大小（帧）。
        exit_debounce: 离场窗口大小（帧），通常远大于入场。
        reminder_interval: 在场期间每 N 秒发一次 REMINDER；<=0 关闭。
        notify_on_exit: 全部离开时是否产出 EXIT 事件。
    """

    def __init__(
        self,
        entry_debounce: int = 3,
        exit_debounce: int = 30,
        reminder_interval: float = 180.0,
        notify_on_exit: bool = True,
    ):
        self.entry_debounce = entry_debounce
        self.exit_debounce = exit_debounce
        self.reminder_interval = reminder_interval
        self.notify_on_exit = notify_on_exit

        self.confirmed_count = 0
        self.entry_window: deque = deque(maxlen=entry_debounce)
        self.exit_window: deque = deque(maxlen=exit_debounce)
        self.entry_time: Optional[float] = None
        self.last_reminder_time = 0.0

    def update(self, detected_count: int, now: float) -> Optional[PresenceEvent]:
        """喂入一帧检测到的人数，返回 PresenceEvent 或 None。"""
        self.entry_window.append(detected_count)
        self.exit_window.append(detected_count)

        # ===== 入场 / 新增人员判定 =====
        if len(self.entry_window) >= self.entry_debounce:
            stable_min = min(self.entry_window)
            if stable_min > self.confirmed_count:
                prev = self.confirmed_count
                self.confirmed_count = stable_min
                if prev == 0:
                    # 首次进入
                    self.entry_time = now
                    self.last_reminder_time = now
                    return PresenceEvent(EventType.ENTRY, now, now, 0.0, prev, stable_min)
                else:
                    # 已有人，新增了人
                    return PresenceEvent(
                        EventType.NEW_ENTRY, now, self.entry_time,
                        now - self.entry_time, prev, stable_min
                    )

        # ===== 离场 / 减员判定 =====
        if self.confirmed_count > 0 and len(self.exit_window) >= self.exit_debounce:
            stable_max = max(self.exit_window)
            if stable_max < self.confirmed_count:
                prev = self.confirmed_count
                if stable_max == 0:
                    # 全部离开
                    duration = now - self.entry_time
                    entry_time = self.entry_time
                    self.confirmed_count = 0
                    self.entry_time = None
                    self.entry_window.clear()
                    self.exit_window.clear()
                    if self.notify_on_exit:
                        return PresenceEvent(EventType.EXIT, now, entry_time, duration, prev, 0)
                else:
                    # 部分人离开，静默更新计数（不发邮件，避免吵）
                    self.confirmed_count = stable_max

        # ===== 持续滞留提醒 =====
        if (self.confirmed_count > 0 and self.reminder_interval > 0
                and now - self.last_reminder_time >= self.reminder_interval):
            self.last_reminder_time = now
            return PresenceEvent(
                EventType.REMINDER, now, self.entry_time,
                now - self.entry_time, self.confirmed_count, self.confirmed_count
            )

        return None


def _format_duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} 秒"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m} 分 {s} 秒"
    h, m = divmod(m, 60)
    return f"{h} 小时 {m} 分 {s} 秒"


def _subject(event: PresenceEvent, code_name: str) -> str:
    hms = datetime.fromtimestamp(event.now).strftime("%H:%M:%S")
    dur = _format_duration(event.duration)
    if event.type is EventType.ENTRY:
        return f"🚨 [{code_name}] 目标进入监控区域 — {hms}"
    if event.type is EventType.NEW_ENTRY:
        delta = event.current_count - event.prev_count
        return f"🚨 [{code_name}] 新增 {delta} 人，当前共 {event.current_count} 人 — {hms}"
    if event.type is EventType.REMINDER:
        return f"⏳ [{code_name}] {event.current_count} 人已滞留 {dur} — {hms}"
    # EXIT
    return f"✅ [{code_name}] 目标已离开（停留 {dur}）— {hms}"


_EVENT_LABEL = {
    EventType.ENTRY: "首次进入",
    EventType.NEW_ENTRY: "新增人员",
    EventType.REMINDER: "持续滞留",
    EventType.EXIT: "全部离开",
}


def build_alert_email(
    event: PresenceEvent,
    sender: str,
    receiver: str,
    code_name: str,
    conf_threshold: float,
    image_path: Optional[str] = None,
) -> MIMEMultipart:
    """构造一封带 HTML 正文的告警邮件。仅 ENTRY/NEW_ENTRY 事件附带截图。"""
    now_dt = datetime.fromtimestamp(event.now)
    entry_dt = datetime.fromtimestamp(event.entry_time)
    duration_str = _format_duration(event.duration)

    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = receiver
    msg["Subject"] = _subject(event, code_name)

    count_cell = (f"{event.prev_count} → <b>{event.current_count}</b>"
                  if event.prev_count != event.current_count else f"<b>{event.current_count}</b>")

    html = f"""\
<html><body style="font-family: -apple-system, 'Segoe UI', sans-serif; color:#222;">
  <h2 style="color:#d83b01; margin-bottom:8px;">[{code_name}] {_EVENT_LABEL[event.type]}事件</h2>
  <table style="border-collapse:collapse; font-size:14px;">
    <tr><td style="padding:4px 12px;color:#888;">事件类型</td><td style="padding:4px 12px;"><b>{_EVENT_LABEL[event.type]}</b></td></tr>
    <tr><td style="padding:4px 12px;color:#888;">触发时间</td><td style="padding:4px 12px;">{now_dt.strftime('%Y-%m-%d %H:%M:%S')}</td></tr>
    <tr><td style="padding:4px 12px;color:#888;">首入时间</td><td style="padding:4px 12px;">{entry_dt.strftime('%Y-%m-%d %H:%M:%S')}</td></tr>
    <tr><td style="padding:4px 12px;color:#888;">持续时长</td><td style="padding:4px 12px;">{duration_str}</td></tr>
    <tr><td style="padding:4px 12px;color:#888;">人数变化</td><td style="padding:4px 12px;">{count_cell}</td></tr>
    <tr><td style="padding:4px 12px;color:#888;">置信度阈值</td><td style="padding:4px 12px;">{conf_threshold}</td></tr>
  </table>
  <p style="color:#888; font-size:12px; margin-top:16px;">— 由 YOLO防导师 / {code_name} 自动发送</p>
</body></html>"""
    msg.attach(MIMEText(html, "html", "utf-8"))

    if event.type in (EventType.ENTRY, EventType.NEW_ENTRY) and image_path:
        with open(image_path, "rb") as f:
            img = MIMEImage(f.read())
            img.add_header(
                "Content-Disposition", "attachment", filename=os.path.basename(image_path)
            )
            msg.attach(img)

    return msg
