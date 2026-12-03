"""导播剪辑：合成管线（关键回合 → 帧序列 → mp4）。

build_clip_frames(demo, picks, ...)：逐回合按 64 tick 采样调 broadcast_frames.render_frame 写 PNG。
encode_video(frames_dir, out, fps)：imageio_ffmpeg 二进制合成（10fps 输入 → 2.5 倍速观感，
CRF28 veryfast 720p）。
CPU 密集：调用方（API handler）必须 asyncio.to_thread + Semaphore(1)。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl
from loguru import logger
from PIL import Image

SAMPLE_TICKS = 64  # 每秒 1 帧采样，encode 时 10fps → 约 2.5 倍速集锦节奏
FRAME_PREFIX = "f_"

_SIDE_NORM = {"t": "T", "terrorist": "T", "ct": "CT",
              "counter-terrorist": "CT", "counterterrorist": "CT"}


def _norm_side(v: Any) -> str:
    """awpy 3.3 side/winner_side 全名 → T/CT。"""
    if v is None:
        return ""
    return _SIDE_NORM.get(str(v).strip().lower(), "")


def _round_score_prefix(rounds: pl.DataFrame, round_no: int) -> tuple[int, int]:
    """回合计前 T/CT 各胜多少回合。"""
    t = ct = 0
    prior = rounds.filter(pl.col("round_num") < round_no)
    for row in prior.to_dicts():
        w = _norm_side(row.get("winner_side"))
        if w == "T":
            t += 1
        elif w == "CT":
            ct += 1
    return t, ct


def build_clip_frames(
    demo: Any,
    my_steamid: int | str,
    picks: list[dict],
    radar_png: Path,
    meta: dict,
    out_dir: Path,
    sample_ticks: int = SAMPLE_TICKS,
) -> int:
    """逐关键回合渲染帧 PNG；返回总帧数。回合缺失/异常跳过。"""
    import io

    from .broadcast_frames import render_frame

    out_dir.mkdir(parents=True, exist_ok=True)
    bg = Image.open(radar_png).convert("RGB").resize((meta["width"], meta["height"]))
    rounds = demo.rounds
    ticks_df = demo.ticks() if callable(demo.ticks) else demo.ticks
    if ticks_df is not None and "X" in ticks_df.columns:
        ticks_df = ticks_df.rename({"X": "x", "Y": "y", "Z": "z", "health": "hp"})
    name_by_sid: dict[int, str] = {}
    side_by_sid: dict[int, str] = {}
    try:
        for row in demo.players.to_dicts():
            sid = int(row.get("steamid") or 0)
            if sid:
                name_by_sid[sid] = str(row.get("name") or "")
                side_by_sid[sid] = _norm_side(row.get("side"))
    except Exception:
        pass
    team_num_by_sid: dict[int, str] = {}
    if ticks_df is not None and "team_num" in ticks_df.columns:
        for row in ticks_df.select(["steamid", "team_num"]).unique().to_dicts():
            try:
                team_num_by_sid[int(row["steamid"])] = "CT" if int(row["team_num"]) == 3 else "T"
            except (TypeError, ValueError):
                continue
    kills = demo.kills.to_dicts() if demo.kills is not None else []

    my_key = int(my_steamid) if str(my_steamid).isdigit() else my_steamid
    idx = 0
    total = 0
    for pick in picks:
        rno = pick["round_no"]
        target = rounds.filter(pl.col("round_num") == rno)
        if target.height == 0:
            logger.warning(f"导播剪辑：回合 {rno} 不在 demo，跳过 matchRound={rno}")
            continue
        start_tick = int(target["start_tick"][0])
        end_tick = int(target["official_end_tick"][0])
        score_t, score_ct = _round_score_prefix(rounds, rno)
        for st in range(start_tick, end_tick + 1, sample_ticks):
            frame_rows = ticks_df.filter(
                (pl.col("tick") == st) & (pl.col("steamid") != 0)
            ).to_dicts()
            players = []
            for row in frame_rows:
                sid = int(row.get("steamid") or 0)
                hp = row.get("hp", row.get("health", 100))
                players.append({
                    "steamid": sid,
                    "name": name_by_sid.get(sid, ""),
                    "x": float(row.get("x", 0.0)),
                    "y": float(row.get("y", 0.0)),
                    "team": side_by_sid.get(sid) or team_num_by_sid.get(sid, "T"),
                    "alive": (hp or 0) > 0,
                    "health": hp or 0,
                    "weapon": row.get("weapon_name") or "",
                    "money": 4000,
                })
            recent = [k for k in kills
                      if start_tick <= int(k.get("tick") or 0) <= st
                      and int(k.get("tick") or 0) > st - sample_ticks * 6]
            state = {
                "round_no": rno,
                "score_t": str(score_t),
                "score_ct": str(score_ct),
                "players": players,
                "kills_recent": [
                    {"attacker": k.get("attacker_name") or "?",
                     "victim": k.get("victim_name") or "?",
                     "weapon": k.get("weapon") or "",
                     "headshot": bool(k.get("headshot"))}
                    for k in recent
                ],
            }
            img = render_frame(bg, meta, state, my_steamid=my_key)
            img.save(out_dir / f"{FRAME_PREFIX}{idx:04d}.png")
            idx += 1
            total += 1
    return total


def encode_video(frames_dir: Path, out_path: Path, fps: int = 10) -> Path:
    """帧序列 → mp4（imageio_ffmpeg 二进制，libx264 CRF28 veryfast 720p）。"""
    import imageio_ffmpeg

    out_path.parent.mkdir(parents=True, exist_ok=True)
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        exe, "-y",
        "-framerate", str(fps),
        "-i", str(frames_dir / f"{FRAME_PREFIX}%04d.png"),
        "-c:v", "libx264", "-crf", "28", "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        str(out_path),
    ]
    import subprocess

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 合成失败：{proc.stderr[-400:]}")
    return out_path


def _load_radar_meta(map_name: str) -> tuple[dict, Path | None]:
    """读雷达投影 meta 与底图；候选根：backend/app/data/radars（容器内打包）→ frontend/public/radar。"""
    import json

    from pathlib import Path as _P

    from ..config import get_project_root

    # 1) app 包内打包资产（容器内 /app/app/data/radars）；2) 仓库 frontend/public（本地 dev）
    base = _P(__file__).resolve().parent.parent / "data" / "radars"
    if not (base / "map_data.json").exists():
        base = get_project_root() / "frontend" / "public" / "radar"
    meta_path = base / "map_data.json"
    if not meta_path.exists():
        return {}, None
    data = json.loads(meta_path.read_text())
    meta = data.get(map_name)
    if not meta:
        return {}, None
    png = base / f"{map_name}.png"
    return {**meta, "width": 1024, "height": 1024}, png if png.exists() else None
