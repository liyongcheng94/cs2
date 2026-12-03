"""2D 回放数据提取：awpy Demo → 目标回合逐 tick 采样帧（前端 ECharts 动画数据源）。

采样间隔 = tick_rate / sample_interval（默认 64/64=1s 一帧），
每帧含 10 人 {name, x, y, z, side, hp, weapon} + 击杀/投掷/炸弹事件标记。
"""
from __future__ import annotations

from typing import Any

import polars as pl
from loguru import logger

TICK_RATE = 64
SAMPLE_INTERVAL = 64  # 每秒 1 帧


def extract_round_replay(
    dem_path: str,
    round_num: int,
    sample_interval: int = SAMPLE_INTERVAL,
) -> dict[str, Any]:
    """从 demo 提取指定回合的逐 tick 采样帧（2D 回放动画数据）。"""
    from awpy import Demo

    demo = Demo(path=dem_path)
    # awpy 3.3：ticks 是方法（逐玩家 tick 帧）；旧版/测试 mock 可能是属性 DataFrame
    raw_ticks = demo.ticks
    ticks = raw_ticks() if callable(raw_ticks) else raw_ticks
    if ticks is None or ticks.height == 0:
        return _empty(round_num, demo.header.get("map_name", ""))
    players_info = demo.players  # steamid/name/side
    name_by_sid: dict[int, str] = {}
    side_by_sid: dict[int, str] = {}
    try:
        players_rows = players_info.to_dicts() if players_info is not None else []
    except Exception:
        players_rows = []
    for row in players_rows if isinstance(players_rows, list) else []:
        sid = int(row.get("steamid") or 0)
        if sid:
            name_by_sid[sid] = str(row.get("name") or "")
            side_by_sid[sid] = str(row.get("side") or "")

    rounds = demo.rounds
    target = rounds.filter(pl.col("round_num") == round_num)
    if target.height == 0:
        return _empty(round_num, demo.header.get("map_name", ""))

    start_tick = int(target["start_tick"][0])
    end_tick = int(target["official_end_tick"][0])
    step = max(1, TICK_RATE // sample_interval)

    # 采样 tick 列表
    sample_ticks = list(range(start_tick, end_tick + 1, step))
    tick_df = ticks.filter(pl.col("tick").is_in(sample_ticks) & (pl.col("steamid") != 0))
    # awpy 3.3 tick 列名是大写 X/Y/Z、health；steamid 是 u64
    tick_df = tick_df.rename({"X": "x", "Y": "y", "Z": "z", "health": "hp"}) if "X" in tick_df.columns else tick_df

    # 只保留存活玩家帧的关键字段
    frames: list[dict] = []
    for st in sample_ticks:
        frame_players = tick_df.filter(pl.col("tick") == st)
        if frame_players.height == 0:
            continue
        frames.append({
            "tick": st,
            "players": [
                {
                    "name": name_by_sid.get(int(row.get("steamid") or 0), ""),
                    "x": round(row["x"], 1), "y": round(row["y"], 1),
                    "z": round(row["z"], 1), "side": side_by_sid.get(int(row.get("steamid") or 0)),
                    "hp": row.get("hp"),
                    "weapon": row.get("weapon_name") or row.get("active_weapon_name") or "",
                }
                for row in frame_players.to_dicts()
            ],
        })

    # 击杀事件（本回合内）
    kills = demo.kills.filter(
        (pl.col("tick") >= start_tick) & (pl.col("tick") <= end_tick)
    ).to_dicts()

    # 投掷事件
    nades = demo.grenades.filter(
        (pl.col("start_tick") >= start_tick) & (pl.col("start_tick") <= end_tick)
    ).to_dicts()

    # 炸弹事件
    bomb = demo.bomb.filter(
        (pl.col("tick") >= start_tick) & (pl.col("tick") <= end_tick)
    ).to_dicts() if demo.bomb is not None else []

    return {
        "round_num": round_num,
        "map": demo.header.get("map_name", ""),
        "tick_rate": TICK_RATE,
        "sample_interval": sample_interval,
        "start_tick": start_tick,
        "end_tick": end_tick,
        "frames": frames,
        "kills": [
            {"tick": int(k["tick"]), "attacker": k.get("attacker_name"), "victim": k.get("victim_name"),
             "weapon": k.get("weapon"), "headshot": bool(k.get("headshot")),
             "attacker_x": k.get("attacker_x"), "attacker_y": k.get("attacker_y"),
             "victim_x": k.get("victim_x"), "victim_y": k.get("victim_y")}
            for k in kills
        ],
        "grenades": [
            {"tick": int(n["start_tick"]), "type": n.get("type"), "thrower": n.get("thrower_name"),
             "x": round(n.get("x") or 0, 1), "y": round(n.get("y") or 0, 1)}
            for n in nades
        ],
        "bomb": [
            {"tick": int(b["tick"]), "site": b.get("site"), "event": b.get("event_type") or ""}
            for b in bomb
        ],
    }


def _empty(round_num: int, map_name: str) -> dict[str, Any]:
    return {
        "round_num": round_num, "map": map_name, "tick_rate": TICK_RATE,
        "sample_interval": SAMPLE_INTERVAL, "start_tick": 0, "end_tick": 0,
        "frames": [], "kills": [], "grenades": [], "bomb": [],
    }
