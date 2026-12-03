"""导播剪辑：合成管线（帧序列 → mp4）。

场景（BDD）：
- Given mock demo（ticks/kills/rounds/players DataFrames）+ picks + 雷达底图
  When build_clip_frames
  Then 每个关键回合产出按 64 tick 采样的帧 PNG 序列，比分按回合 winner_side 累计
- Given 帧序列目录
  When encode_video
  Then 产出非空 mp4（真实 imageio_ffmpeg 合成）
- Given demo 无对应回合
  When build_clip_frames
  Then 跳过该回合不崩
"""
from __future__ import annotations

import polars as pl
from PIL import Image


def _mock_demo():
    """最小 demo mock：1 个回合 0..256 tick，2 名玩家，1 次击杀，CT 胜。"""
    d = type("D", (), {})()
    d.header = {"map_name": "de_mirage"}
    d.rounds = pl.DataFrame([
        {"round_num": 1, "start_tick": 0, "official_end_tick": 256, "winner_side": "ct"},
    ])
    d.ticks = lambda: pl.DataFrame([
        {"tick": t, "steamid": sid, "X": 100.0 + sid, "Y": 200.0, "Z": 0.0,
         "health": 0 if (sid == 222 and t >= 128) else 100, "team_num": 3 if sid == 111 else 2}
        for t in (0, 64, 128, 192, 256) for sid in (111, 222)
    ])
    d.players = pl.DataFrame([
        {"steamid": 111, "name": "甲", "side": "ct"},
        {"steamid": 222, "name": "乙", "side": "terrorist"},
    ])
    d.kills = pl.DataFrame([
        {"tick": 128, "attacker_name": "甲", "victim_name": "乙", "weapon": "m4a1", "headshot": True},
    ])
    d.grenades = pl.DataFrame(schema={"start_tick": pl.Int64})
    d.bomb = None
    return d


def _bg(tmp_path):
    p = tmp_path / "bg.png"
    Image.new("RGB", (1024, 1024), (18, 19, 24)).save(p)
    return p


META = {"pos_x": -3240.0, "pos_y": 1730.5, "scale": 5.02, "width": 1024, "height": 1024}


def test_build_clip_frames(tmp_path):
    from app.services.broadcast_render import build_clip_frames

    out = tmp_path / "frames"
    n = build_clip_frames(_mock_demo(), my_steamid=111,
                          picks=[{"round_no": 1, "label": "转折 R1", "score": 1.0, "clutch": False}],
                          radar_png=_bg(tmp_path), meta=META, out_dir=out)
    # 0..256 step 64 → 5 帧
    assert n == 5
    pngs = sorted(out.glob("f_*.png"))
    assert len(pngs) == 5
    img = Image.open(pngs[2])
    assert img.size == (1280, 720)


def test_build_clip_skips_missing_round(tmp_path):
    from app.services.broadcast_render import build_clip_frames

    out = tmp_path / "frames"
    n = build_clip_frames(_mock_demo(), my_steamid=111,
                          picks=[{"round_no": 99, "label": "x", "score": 0, "clutch": False}],
                          radar_png=_bg(tmp_path), meta=META, out_dir=out)
    assert n == 0


def test_encode_video(tmp_path):
    from app.services.broadcast_render import encode_video

    fd = tmp_path / "frames"
    fd.mkdir()
    for i in range(3):
        Image.new("RGB", (1280, 720), (i * 40, 0, 0)).save(fd / f"f_{i:04d}.png")
    mp4 = tmp_path / "clip.mp4"
    encode_video(fd, mp4, fps=10)
    assert mp4.exists() and mp4.stat().st_size > 0


def test_side_normalization_full_names(tmp_path):
    """awpy 3.3 winner_side/side 是全名（counter-terrorist/terrorist），必须归一为 T/CT。"""
    from app.services.broadcast_render import _norm_side, _round_score_prefix

    assert _norm_side("counter-terrorist") == "CT"
    assert _norm_side("terrorist") == "T"
    assert _norm_side("ct") == "CT"
    assert _norm_side(None) == ""
    rounds = pl.DataFrame([
        {"round_num": 1, "start_tick": 0, "official_end_tick": 64, "winner_side": "counter-terrorist"},
        {"round_num": 2, "start_tick": 64, "official_end_tick": 128, "winner_side": "terrorist"},
        {"round_num": 3, "start_tick": 128, "official_end_tick": 256, "winner_side": "terrorist"},
    ])
    assert _round_score_prefix(rounds, 3) == (1, 1)
