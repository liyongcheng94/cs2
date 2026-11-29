"""弱道具→教学闭环：六维评分发现道具弱 → 按地图+道具类型生成检索关键词 → 自动创建 bili_learn 任务。

CS2HQ 核心差异化：完美只告诉你弱，CS2HQ 告诉你弱 + 自动找教学资源帮你补。
"""
from __future__ import annotations

import asyncio
import json
from typing import Callable

from loguru import logger
from sqlmodel import Session, select

from ..database import session_factory
from ..models import DemoAnalysis, Match, Task, utcnow

WEAK_THRESHOLD = 15  # 低于均值 15+ 分视为弱项

# 中文地图名 → 英文 ID → 检索友好名（B 站 UP 常用叫法）
MAP_KEYWORDS = {
    "de_mirage": "Mirage",
    "de_dust2": "Dust2",
    "de_inferno": "Inferno",
    "de_nuke": "Nuke",
    "de_ancient": "Ancient",
    "de_anubis": "Anubis",
    "de_vertigo": "Vertigo",
}

MAP_ZH_TO_EN = {
    "荒漠迷城": "de_mirage",
    "炙热沙城Ⅱ": "de_dust2",
    "炙热沙城": "de_dust2",
    "炼狱小镇": "de_inferno",
    "核子危机": "de_nuke",
    "远古遗迹": "de_ancient",
    "阿努比斯": "de_anubis",
    "殒命大厦": "de_vertigo",
}

# 道具能力弱 → 优先学的道具类型（按当前版本 META 排序）
UTILITY_KEYWORDS = ["烟雾弹", "闪光弹", "燃烧瓶"]


def detect_weak_utility(ratings: dict, threshold: float = WEAK_THRESHOLD) -> list[dict]:
    """从六维评分找弱点维度：我的评分低于均值 threshold 分以上。"""
    weak = []
    avgs = ratings.get("averages", {})
    mine = (ratings.get("players") or {}).get("76561198339750836") or next(iter(ratings.get("players", {}).values()), {})
    for dim, avg_val in avgs.items():
        my_val = mine.get(dim)
        if my_val is not None and isinstance(my_val, (int, float)) and isinstance(avg_val, (int, float)):
            gap = avg_val - my_val
            if gap >= threshold:
                weak.append({"dimension": dim, "my_score": my_val, "avg_score": avg_val, "gap": round(gap, 1)})
    weak.sort(key=lambda x: -x["gap"])
    return weak


def detect_weak_maps(session: Session, max_matches: int = 10) -> list[str]:
    """从最近 N 场对局统计道具花费最低的地图（道具使用不足的地图优先推荐教学）。"""
    from ..models import DemoAnalysis, Match

    rows = session.exec(select(DemoAnalysis).order_by(DemoAnalysis.created_at.desc()).limit(max_matches)).all()
    map_spend: dict[str, list[int]] = {}
    for r in rows:
        payload = r.payload or {}
        match_raw = session.get(Match, r.match_id)
        if match_raw is None:
            continue
        map_name = match_raw.map_name
        for u in (payload.get("utility") or {}).get("players") or []:
            if str(u.get("player_id")) == str(match_raw.raw.get("playerId") or ""):
                map_spend.setdefault(map_name, []).append(int(u.get("spend") or 0))
                break
    # 花费低的地图优先（道具使用不足）
    ranked = sorted(map_spend.items(), key=lambda x: sum(x[1]) / max(1, len(x[1])))
    return [map_name for map_name, _ in ranked]


def generate_keywords(map_zh: str, weak_dims: list[str]) -> list[str]:
    """弱项维度 → B 站检索关键词列表（每维度 1-2 个关键词）。"""
    map_en = MAP_ZH_TO_EN.get(map_zh, "")
    map_label = MAP_KEYWORDS.get(map_en, map_zh)
    kws = []
    if any("道具" in d for d in weak_dims):
        for gk in UTILITY_KEYWORDS[:2]:
            kws.append(f"CS2 {map_label} {gk} 教学")
    if any("瞄准" in d for d in weak_dims):
        kws.append(f"CS2 {map_label} 急停 爆头线 练习")
    if any("残局" in d for d in weak_dims):
        kws.append(f"CS2 {map_label} 残局 1vX")
    if not kws:
        kws.append(f"CS2 {map_label} 道具 教学")
    return kws


async def weak_utility_learn_handler(task: Task, session_factory_fn: Callable[[], Session]) -> dict:
    """弱道具→教学闭环任务：检测弱点 → 生成关键词 → 创建 bili_learn 子任务。

    用户无需手动搜，CS2HQ 自动找到弱项对应的教学视频并学习入库。
    """
    with session_factory_fn() as session:
        from .ai_client import build_ai_client
        from .wanmei_sync import build_api_from_settings  # noqa: F401 — 确认登录态

        # 获取最近分析的六维评分
        rows = session.exec(select(DemoAnalysis).order_by(DemoAnalysis.created_at.desc()).limit(5)).all()
        if not rows:
            return {"status": "no_data", "message": "最近无 demo 分析数据"}
        latest = rows[0]
        sr = (latest.payload.get("utility") or {}).get("server_ratings")
        if not sr:
            return {"status": "no_ratings", "message": "最近分析无六维评分"}

        weak_dims = detect_weak_utility(sr, threshold=WEAK_THRESHOLD)
        if not weak_dims:
            return {"status": "no_weakness", "message": "当前无显著弱项，无需额外学习"}

        # 取最近场次地图
        match_row = session.exec(select(Match).order_by(Match.played_at.desc()).limit(1)).first()
        map_zh = match_row.map_name if match_row else "荒漠迷城"
        keywords = generate_keywords(map_zh, [w["dimension"] for w in weak_dims])

    # 为每个关键词创建 bili_learn 子任务
    from . import task_manager

    created = []
    for kw in keywords[:2]:  # 每轮最多 2 个关键词（token/限速可控）
        sub = task_manager.create_task(session, "bili_learn", {"keyword": kw}, priority=4)
        created.append({"keyword": kw, "task_id": sub.id})
        logger.info(f"[弱道具闭环] matchId={match_id} 创建关键词任务 {kw!r} taskId={sub.id}")

    return {
        "status": "ok",
        "weak_dims": [w["dimension"] for w in weak_dims],
        "keywords": keywords[:2],
        "sub_tasks": created,
    }


def register() -> None:
    from . import task_manager

    async def handler(task: Task, sf: Callable[[], Session]) -> dict:
        return await weak_utility_learn_handler(task, sf)

    task_manager.HANDLERS["weak_utility_learn"] = handler
