"""导播剪辑任务 handler：payload → 帧渲染 → mp4（data/videos/）。

CPU 密集：asyncio.to_thread + Semaphore(1)（与 demo 解析共用 ANALYSIS_SEMAPHORE）。
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable

from loguru import logger
from sqlmodel import Session, select

from ..config import get_data_dir
from ..models import DemoAnalysis, Match, Task
from .broadcast import select_highlight_rounds

RENDER_SEMAPHORE = asyncio.Semaphore(1)


def video_path(match_pk: int) -> Path:
    return get_data_dir() / "videos" / f"{match_pk}_broadcast.mp4"


def _demo_path_for(match: Match) -> Path:
    num = str(match.match_id).split("@")[-1]
    return get_data_dir() / "demos" / f"{num}_0.dem"


async def broadcast_handler(task: Task, session_factory_fn: Callable[[], Session]) -> dict:
    """导播剪辑任务：读 DemoAnalysis payload 挑关键回合 → 渲帧 → ffmpeg 合成。"""
    from .broadcast_render import _load_radar_meta, build_clip_frames, encode_video

    match_pk = int(task.payload.get("match_pk") or 0)
    if not match_pk:
        raise ValueError("payload 缺 match_pk")

    with session_factory_fn() as session:
        match = session.get(Match, match_pk)
        if match is None:
            raise ValueError(f"对局不存在：{match_pk}")
        dem = _demo_path_for(match)
        if not dem.exists():
            raise ValueError(f"demo 文件缺失：{dem}（先下载）")
        da = session.exec(select(DemoAnalysis).where(DemoAnalysis.match_id == match.match_id)).first()
        payload = (da.payload if da is not None else None) or {}
        from .settings_service import get_value
        steam_id = get_value(session, "wanmei.steam_id") or ""

    picks = select_highlight_rounds(payload)
    if not picks:
        raise ValueError("无可选关键回合（payload 无 highlights/turnpoints）")

    map_name = str(payload.get("map_name") or payload.get("map") or _map_from_match(match))
    meta, radar_png = _load_radar_meta(map_name)
    if not meta:
        raise ValueError(f"无雷达投影数据：{map_name}")

    out_dir = get_data_dir() / "videos" / f"{match_pk}_frames"

    def _render_all() -> tuple[int, Path]:
        from awpy import Demo

        demo = Demo(path=str(dem))
        n = build_clip_frames(demo, steam_id, picks, radar_png, meta, out_dir)
        if n == 0:
            raise ValueError("渲染 0 帧（回合数据缺失）")
        out = video_path(match_pk)
        encode_video(out_dir, out)
        return n, out

    async with RENDER_SEMAPHORE:
        n_frames, out = await asyncio.to_thread(_render_all)

    logger.info(f"[导播剪辑] matchPk={match_pk} rounds={len(picks)} frames={n_frames} video={out.name}")
    return {"video": str(out), "picks": picks, "frames": n_frames}


def _map_from_match(match: Match) -> str:
    """Match.map_name（中文）→ 雷达文件名（de_*）；未知回退 mirage。"""
    zh2en = {
        "荒漠迷城": "de_mirage", "沙二": "de_dust2", "死亡游乐园": "de_overpass",
        "炼狱小镇": "de_inferno", "核子危机": "de_nuke", "远古遗迹": "de_ancient",
        "阿努比斯": "de_anubis", "殒命大厦": "de_vertigo", "列车停放站": "de_train",
        "mirage": "de_mirage", "dust": "de_dust2", "inferno": "de_inferno",
        "nuke": "de_nuke", "ancient": "de_ancient", "anubis": "de_anubis",
        "vertigo": "de_vertigo", "overpass": "de_overpass", "train": "de_train",
    }
    raw = str(match.map_name or "").strip().lower()
    for key, en in zh2en.items():
        if key in raw:
            return en
    if raw.startswith("de_"):
        return raw
    return "de_mirage"


def register() -> None:
    from . import task_manager

    task_manager.HANDLERS["broadcast"] = broadcast_handler
