# 场景（BDD）：对局列表对 raw 为 JSON 字符串的兼容
# 背景：2026-11-30 赛季回填用裸 SQL 插入 74 场历史比赛，raw 字段落库为 JSON 字符串
#       （ORM 插入的是 dict）。list_matches / go_report 里 `(m.raw or {}).get(...)`
#       对 str 直接 AttributeError → 对局页整页 500（「暂无数据」）。
# 场景1：raw 是 JSON 字符串时，GET /api/matches 返回 200 且 my_score 正确换算
# 场景2：raw 是 JSON 字符串且缺 team 时，用 win+比分推断（legacy 口径）不崩
# 场景3：dict 与 str raw 混存同一张表时，列表接口对两种类型都正常返回
import json
from datetime import datetime

import pytest
from sqlmodel import Session

from app.database import get_engine
from app.models import Match


def _login(client):
    resp = client.post("/api/auth/login", json={"username": "testadmin", "password": "pw123456"})
    assert resp.status_code == 200, resp.text
    return resp.cookies.get("cs2hq_token")


def _insert_raw_sql(raw: dict, **kw):
    """模拟裸 SQL 回填：raw 以 JSON 字符串落库。"""
    with Session(get_engine()) as s:
        m = Match(match_id=kw["match_id"], map_name=kw.get("map_name", "荒漠迷城"),
                  score1=kw["score1"], score2=kw["score2"], win=kw["win"],
                  played_at=kw.get("played_at", datetime(2026, 9, 5, 14, 30)),
                  raw=json.dumps(raw))  # str，绕过 ORM JSON 反序列化
        s.add(m)
        s.commit()


def test_str_raw_list_matches_ok(client):
    """场景1：raw 为 JSON 字符串（team=2, score 3:13, win）→ 200 且 my_score=13。"""
    _insert_raw_sql({"team": 2, "winTeam": 2, "matchId": "PVP@bk_t2"},
                    match_id="PVP@bk_t2", score1=3, score2=13, win=True)
    cookie = _login(client)
    resp = client.get("/api/matches?limit=50", headers={"Cookie": f"cs2hq_token={cookie}"})
    assert resp.status_code == 200, resp.text
    row = next(m for m in resp.json() if m["match_id"] == "PVP@bk_t2")
    assert row["my_score"] == 13
    assert row["opponent_score"] == 3


def test_str_raw_without_team_fallback(client):
    """场景2：raw 为 JSON 字符串且缺 team（win=False, score1>score2）→ my=score2。"""
    _insert_raw_sql({"winTeam": 1, "matchId": "PVP@bk_not"},
                    match_id="PVP@bk_not", score1=13, score2=4, win=False)
    cookie = _login(client)
    resp = client.get("/api/matches?limit=50", headers={"Cookie": f"cs2hq_token={cookie}"})
    assert resp.status_code == 200, resp.text
    row = next(m for m in resp.json() if m["match_id"] == "PVP@bk_not")
    assert row["my_score"] == 4
    assert row["opponent_score"] == 13


def test_mixed_dict_and_str_raw(client):
    """场景3：dict raw 与 str raw 混存 → 列表两种都返回且不互相影响。"""
    with Session(get_engine()) as s:
        s.add(Match(match_id="PVP@mix_dict", map_name="荒漠迷城", score1=13, score2=3,
                    win=True, played_at=datetime(2026, 11, 20, 10, 0), raw={"team": 1, "winTeam": 1}))
        s.add(Match(match_id="PVP@mix_str", map_name="荒漠迷城", score1=3, score2=13,
                    win=True, played_at=datetime(2026, 11, 21, 10, 0),
                    raw=json.dumps({"team": 2, "winTeam": 2})))
        s.commit()
    cookie = _login(client)
    resp = client.get("/api/matches?limit=50", headers={"Cookie": f"cs2hq_token={cookie}"})
    assert resp.status_code == 200, resp.text
    by_id = {m["match_id"]: m for m in resp.json()}
    assert by_id["PVP@mix_dict"]["my_score"] == 13
    assert by_id["PVP@mix_str"]["my_score"] == 13
