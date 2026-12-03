"""导播剪辑：帧渲染器（纯函数层，PIL）。

布局（1280x720）：
- 顶部 56px 比分条（回合计 + T/CT 比分）
- 左侧 1024x1024 雷达区（底图由调用方传入，SimpleRadar 或纯色测试底图）
- 右侧击杀滚动条（最近击杀，爆头标记）
- 底部经济条（双方 money 求和）

投影：与 DeathScatter 同源（x_px=(x-pos_x)/scale 缩放到雷达区，y 翻转）。
颜色：T 橙 (255,140,0) / CT 蓝 (70,130,255) / 阵亡灰叉 (120,120,120) / 我金框 (255,215,0)。
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

CANVAS_W = 1280
CANVAS_H = 720
HEADER_H = 56
ECON_H = 40
RADAR_SIZE = 1024
RADAR_SCALE = RADAR_SIZE / 1024  # 世界→像素后整体缩放

COLOR_T = (255, 140, 0)
COLOR_CT = (70, 130, 255)
COLOR_DEAD = (120, 120, 120)
COLOR_GOLD = (255, 215, 0)
COLOR_STRIP = (30, 32, 40)
COLOR_FEED_BG = (24, 26, 32)

DOT_R = 9
RING_R = DOT_R + 4

_FONT = None


def _font():
    global _FONT
    if _FONT is None:
        from PIL import ImageFont
        for size in (14, 16):
            for cand in (
                "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",  # 镜像内 apt fonts-wqy-microhei
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ):
                if Path(cand).exists():
                    try:
                        _FONT = ImageFont.truetype(cand, size)
                        break
                    except Exception:
                        continue
            if _FONT is not None:
                break
        if _FONT is None:
            _FONT = ImageFont.load_default(size=14)
    return _FONT


def _to_radar_px(meta: dict, x: float, y: float) -> tuple[float, float]:
    px = (x - meta["pos_x"]) / meta["scale"] * (meta["width"] / 1024)
    py = (meta["pos_y"] - y) / meta["scale"] * (meta["height"] / 1024)
    return px, py


def _layout() -> tuple[int, int, float]:
    """(显示区边长 disp, 左偏移 x0, 缩放 scale)：雷达完整放进画布，不再裁切。"""
    disp = CANVAS_H - HEADER_H
    x0 = (CANVAS_W - disp) // 2
    return disp, x0, disp / RADAR_SIZE


def render_frame(bg: Image.Image, meta: dict, state: dict, my_steamid: str | None = None) -> Image.Image:
    """渲染单帧：雷达底图 + 播报叠层。state 结构见 tests/test_broadcast_frames.py。"""
    img = Image.new("RGB", (CANVAS_W, CANVAS_H), (12, 13, 16))
    draw = ImageDraw.Draw(img)

    # 顶部比分条
    draw.rectangle([0, 0, CANVAS_W, HEADER_H], fill=COLOR_STRIP)
    font = _font()
    round_no = state.get("round_no", 0)
    score_text = f"R{round_no}   T {state.get('score_t', '0')} : {state.get('score_ct', '0')} CT"
    draw.text((16, HEADER_H // 2 - 7), score_text, fill=(230, 230, 235), font=font)

    # 雷达（等比缩放完整显示，居中）
    disp, x0, scale = _layout()
    img.paste(bg.resize((disp, disp)), (x0, HEADER_H))

    # 玩家（映射到画布坐标）
    for p in state.get("players", []):
        px, py = _to_radar_px(meta, float(p["x"]), float(p["y"]))
        cx, cy = int(x0 + px * scale), int(HEADER_H + py * scale)
        if not (x0 <= cx < x0 + disp and HEADER_H <= cy < HEADER_H + disp):
            continue
        if p.get("alive", True):
            color = COLOR_T if p.get("team") == "T" else COLOR_CT
            draw.ellipse([cx - DOT_R, cy - DOT_R, cx + DOT_R, cy + DOT_R], fill=color)
            name = str(p.get("name") or "")
            if name:
                draw.text((cx + DOT_R + 2, cy - 7), name[:10], fill=(235, 235, 235), font=font)
            if my_steamid and p.get("steamid") == my_steamid:
                draw.ellipse([cx - RING_R, cy - RING_R, cx + RING_R, cy + RING_R],
                             outline=COLOR_GOLD, width=2)
        else:
            d = 7
            draw.line([cx - d, cy - d, cx + d, cy + d], fill=COLOR_DEAD, width=3)
            draw.line([cx - d, cy + d, cx + d, cy - d], fill=COLOR_DEAD, width=3)

    # 右侧击杀条
    feed_x = x0 + disp + 8
    draw.rectangle([feed_x, HEADER_H, CANVAS_W, CANVAS_H - ECON_H], fill=COLOR_FEED_BG)
    y = HEADER_H + 12
    for k in state.get("kills_recent", [])[-9:]:
        hs = " HS" if k.get("headshot") else ""
        line = f"{k.get('attacker','?')}  >{k.get('weapon','')}{hs}>  {k.get('victim','?')}"
        draw.text((feed_x + 8, y), line[:34], fill=(210, 210, 215), font=font)
        y += 22

    # 底部信息条（真实经济数据 awpy ticks 不提供，v1 显示回合信息不造假）
    draw.rectangle([0, CANVAS_H - ECON_H, CANVAS_W, CANVAS_H], fill=COLOR_STRIP)
    draw.text((16, CANVAS_H - ECON_H + 11), f"回合 {state.get('round_no', 0)}", fill=(200, 200, 205), font=font)
    return img
