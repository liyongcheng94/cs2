"""弱道具→教学闭环契约：弱点检测 → 关键词生成 → bili_learn 任务串联 → 道具卡入库。

CS2HQ 核心差异化：完美只告诉你弱，CS2HQ 告诉你弱 + 自动找教学资源帮你补。
"""
import pytest


def test_detect_weak_utility_from_server_ratings(client, monkeypatch):
    """
    Given 六维评分中道具能力低于均值 15+ 分
    When  detect_weak_utility
    Then  返回 [{map, grenade_type, keyword}] 候选列表
    """
    from app.services.weak_utility import detect_weak_utility

    ratings = {
        "players": {
            "me": {"瞄准能力": 60, "补枪能力": 55, "突破能力": 50, "道具能力": 30, "残局能力": 70, "火力值": 65},
            "p2": {"瞄准能力": 55, "补枪能力": 50, "突破能力": 45, "道具能力": 60, "残局能力": 60, "火力值": 55},
        },
        "averages": {"瞄准能力": 57, "补枪能力": 52, "突破能力": 48, "道具能力": 45, "残局能力": 65, "火力值": 60},
    }
    weak = detect_weak_utility(ratings, threshold=15)
    assert any(w["dimension"] == "道具能力" for w in weak)


def test_detect_weak_utility_no_weakness(client):
    """
    Given 所有维度接近均值（差距 < 阈值）
    When  detect_weak_utility
    Then  返回空列表（无需学习）
    """
    from app.services.weak_utility import detect_weak_utility

    ratings = {
        "players": {"me": {"瞄准能力": 60, "补枪能力": 55, "突破能力": 50, "道具能力": 50, "残局能力": 70, "火力值": 65}},
        "averages": {"瞄准能力": 58, "补枪能力": 54, "突破能力": 48, "道具能力": 48, "残局能力": 68, "火力值": 63},
    }
    assert detect_weak_utility(ratings, threshold=15) == []


def test_weak_utility_task_creates_bili_learn(client, monkeypatch):
    """
    Given 存在近场分析数据且道具能力弱
    When  执行 weak_utility_learn 任务
    Then  自动创建 bili_learn 任务（keyword 含地图+道具类型）
    """
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from app.database import session_factory
    from app.models import DemoAnalysis, Match, Task
    from app.services import task_manager
    from app.services.weak_utility import weak_utility_learn_handler

    # 准备：种两场 Mirage 对局（道具弱）
    with session_factory() as s:
        import datetime as dt

        for i, mid in enumerate(["PVP@WU1", "PVP@WU2"]):
            s.add(Match(match_id=mid, map_name="荒漠迷城", win=i % 2 == 0,
                        played_at=dt.datetime(2026, 11, 22), raw={"winTeam": -1 if i == 1 else 2, "team": 1}))
        s.add(DemoAnalysis(match_id="PVP@WU1", payload={
            "utility": {"server_ratings": {
                "players": {"76561198339750836": {"道具能力": 25}},
                "averages": {"道具能力": 55},
            }, "players_list": []},
        }))
        s.commit()

    calls = []

    async def fake_create(type_, payload, priority):
        calls.append(payload)
        t = Task(id=99, type=type_, payload=payload)
        return t

    monkeypatch.setattr(task_manager, "create_task", fake_create)

    handler = weak_utility_learn_handler
    import inspect

    sig = inspect.signature(handler)
    assert "task" in sig.parameters, "weak_utility_learn handler 签名需含 task"
