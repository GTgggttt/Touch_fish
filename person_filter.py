"""过滤被画面边缘截断的人体检测框，供桌面与 Web 模式共用。"""

import math


def filter_truncated_people(result, edge_margin_ratio=0.02):
    """返回只包含画面内部目标的 Ultralytics Results，不修改原始结果。

    检测框须与四条画面边缘保持指定比例的距离（默认宽/高的 2%）。
    比例为 0 时仍排除贴边目标。此规则用于排除画面裁切，不能保证
    目标解剖学意义上的全身可见，例如无法判断画面内部的桌椅遮挡。
    """
    if not math.isfinite(edge_margin_ratio) or not 0 <= edge_margin_ratio < 0.5:
        raise ValueError("edge_margin_ratio 必须在 [0, 0.5) 之间")

    if result.boxes is None:
        return result

    height, width = result.orig_shape
    margin_x = width * edge_margin_ratio
    margin_y = height * edge_margin_ratio
    boxes = result.boxes.xyxy
    keep = (
        (boxes[:, 0] > margin_x)
        & (boxes[:, 1] > margin_y)
        & (boxes[:, 2] < width - margin_x)
        & (boxes[:, 3] < height - margin_y)
        & (boxes[:, 2] > boxes[:, 0])
        & (boxes[:, 3] > boxes[:, 1])
    )
    return result[keep]
