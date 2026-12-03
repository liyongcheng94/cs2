"""导播剪辑：帧渲染器（纯函数，PIL）。

场景（BDD）：
- Given 某 tick 的十人状态（坐标/血/活/武器/阵营）+ 雷达底图 + 投影 meta
  When render_frame
  Then 输出 1280x720 RGB：顶部比分条、雷达区十人点（T橙/CT蓝/阵亡灰叉）、
       我的玩家金色描边、右侧击杀滚动条、底部经济条
- Given 阵亡玩家
  When render_frame
  Then 该点画灰色 X，不画阵营圆点
- Given 我的玩家
  When render_frame
  Then 该点外圈金色描边
- Given 无击杀
  When render_frame
  Then 击杀条区域保持底色（不崩）
"""
from __future__ import annotations

from PIL import Image

from app.services.broadcast_frames import (
    CANVAS_W,
    CANVAS_H,
    HEADER_H,
    ECON_H,
    render_frame,
)

SIZE = 1024  # 方形雷达底图渲染区（左侧）


def _meta():
    return {"pos_x": -3240.0, "pos_y": 1730.5, "scale": 5.02, "width": SIZE, "height": SIZE}


def _player(sid, name, x, y, team="T", alive=True, health=100, weapon="ak47", money=4000):
    return {"steamid": sid, "name": name, "x": x, "y": y, "team": team,
            "alive": alive, "health": health, "weapon": weapon, "money": money}


def _bg():
    # 雷达底图：纯深灰方块（占满左侧渲染区）
    return Image.new("RGB", (SIZE, SIZE), (18, 19, 24))


def _state(players, kills=None, score=("7", "5")):
    return {
        "round_no": 12,
        "score_t": score[0],
        "score_ct": score[1],
        "players": players,
        "kills_recent": kills or [],
    }


def _canvas_disp():
    """雷达显示区边长与左偏移（与实现保持一致）。"""
    return CANVAS_H - HEADER_H, (CANVAS_W - (CANVAS_H - HEADER_H)) // 2


def _world_xy_for_px(cx, cy):
    """把期望画布像素位置反推为世界坐标，便于精确断言。"""
    meta = _meta()
    disp, x0 = _canvas_disp()
    scale = disp / 1024
    px = (cx - x0) / scale
    py = (cy - HEADER_H) / scale
    wx = meta["pos_x"] + px / (SIZE / 1024) * meta["scale"]
    wy = meta["pos_y"] - py / (SIZE / 1024) * meta["scale"]
    return wx, wy


def test_canvas_size_and_layout_strips():
    img = render_frame(_bg(), _meta(), _state([]))
    assert img.size == (CANVAS_W, CANVAS_H)
    # 顶部比分条：y=10 处应有非底色横条（比分条底色 (30,32,40)）
    assert img.getpixel((CANVAS_W // 2, HEADER_H // 2)) == (30, 32, 40)
    # 底部经济条：底色 (30,32,40)
    assert img.getpixel((CANVAS_W // 2, CANVAS_H - 10)) == (30, 32, 40)


def test_alive_player_draws_team_dot():
    wx, wy = _world_xy_for_px(500, 500)
    players = [_player("s1", "甲", wx, wy, team="T")]
    img = render_frame(_bg(), _meta(), _state(players))
    # T 橙色圆点中心
    assert img.getpixel((500, 500)) == (255, 140, 0)


def test_dead_player_draws_gray_cross_not_dot():
    wx, wy = _world_xy_for_px(500, 500)
    players = [_player("s1", "甲", wx, wy, team="CT", alive=False, health=0)]
    img = render_frame(_bg(), _meta(), _state(players))
    assert img.getpixel((500, 500)) != (70, 130, 255)  # 无 CT 蓝点
    assert img.getpixel((500, 500)) == (120, 120, 120)  # 灰叉中心


def test_my_player_gets_gold_ring():
    wx, wy = _world_xy_for_px(400, 400)
    players = [_player("me", "will.li", wx, wy, team="T")]
    img = render_frame(_bg(), _meta(), _state(players), my_steamid="me")
    # 金色描边：圆点正上方半径+3 处
    assert img.getpixel((400, 400 - 13)) == (255, 215, 0)


def test_kill_feed_without_kills_ok():
    img = render_frame(_bg(), _meta(), _state([]))
    assert img.size == (CANVAS_W, CANVAS_H)  # 不抛异常


def test_kill_feed_draws_entries():
    kills = [{"attacker": "s1", "victim": "s2", "weapon": "ak47", "headshot": True}]
    img = render_frame(_bg(), _meta(), _state([], kills=kills))
    # 击杀条背景（右侧栏）应为 (24,26,32)
    assert img.getpixel((CANVAS_W - 30, HEADER_H + 30)) == (24, 26, 32)


def test_full_map_visible_bottom_site():
    """雷达必须完整显示（缩放适配 664px 显示区），下包点不可被裁掉。"""
    from app.services.broadcast_frames import render_frame

    # 画布内贴近显示区底部的点（下包点方向）
    cy = CANVAS_H - ECON_H - 10
    cx = CANVAS_W // 2 + 100
    wx, wy = _world_xy_for_px(cx, cy)
    players = [_player("s1", "甲", wx, wy, team="T")]
    img = render_frame(_bg(), _meta(), _state(players), my_steamid=None)
    assert img.getpixel((cx, cy)) == (255, 140, 0), "雷达底部点位被裁切"
