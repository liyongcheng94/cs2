"""导播剪辑服务：关键回合选择 + 帧渲染 + ffmpeg 合成（v1）。

数据源：DemoAnalysis.payload（highlights/turnpoints 已由 demo_analyze 产出）。
渲染：PIL 逐帧画 SimpleRadar + 播报叠层 → imageio_ffmpeg 合成 mp4。
CPU 密集：调用方必须 asyncio.to_thread + Semaphore(1)（AGENTS.md）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

MAX_ROUNDS = 4


def _score(h: dict) -> float:
    """可看性评分：kills 为主，残局/胜利/爆头加权（与 highlights 生成口径独立，仅排序用）。"""
    s = float(h.get("kills") or 0)
    if h.get("clutch"):
        s += 1.5
    if h.get("round_won"):
        s += 0.5
    s += 0.2 * float(h.get("headshots") or 0)
    return s


def select_highlight_rounds(payload: dict | None, max_rounds: int = MAX_ROUNDS) -> list[dict]:
    """从分析 payload 选 ≤max_rounds 个关键回合。

    返回 [{"round_no", "label", "score", "clutch"}]，评分降序。
    highlights 缺失时回退 turnpoints（label="转折 R{n}"）。
    payload 为空/损坏 → []，不抛异常。
    """
    if not isinstance(payload, dict):
        return []
    highlights = payload.get("highlights")
    picks: list[dict] = []
    seen: set[int] = set()
    if isinstance(highlights, list):
        for h in highlights:
            if not isinstance(h, dict):
                continue
            rno = h.get("round_no")
            if not isinstance(rno, int) or rno in seen:
                continue
            seen.add(rno)
            picks.append({
                "round_no": rno,
                "label": str(h.get("label") or "精彩回合"),
                "score": _score(h),
                "clutch": bool(h.get("clutch")),
            })
    if not picks:
        tps = payload.get("turnpoints")
        if isinstance(tps, list):
            for t in tps:
                if not isinstance(t, dict):
                    continue
                rno = t.get("round_no")
                if not isinstance(rno, int) or rno in seen:
                    continue
                seen.add(rno)
                picks.append({
                    "round_no": rno,
                    "label": f"转折 R{rno}",
                    "score": 0.0,  # 回退路径不参与重排，保持 turnpoints 原序（叙事顺序）
                    "clutch": False,
                })
        return picks[:max_rounds]
    picks.sort(key=lambda p: p["score"], reverse=True)
    return picks[:max_rounds]
