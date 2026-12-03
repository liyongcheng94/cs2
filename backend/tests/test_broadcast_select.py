"""导播剪辑：关键回合选择器。

场景（BDD）：
- Given 分析 payload 含高光时刻（多杀/残局/胜利标记）
  When select_highlight_rounds
  Then 按 可看性评分 降序选出 ≤4 个回合，round 去重
- Given highlights 为空但 turnpoints 有转折回合
  When select_highlight_rounds
  Then 回退用 turnpoints 的回合号
- Given payload 为空/损坏
  When select_highlight_rounds
  Then 返回空列表（不抛异常）
- Given 高光超过 4 个
  When select_highlight_rounds
  Then 只保留评分最高的 4 个
"""
from __future__ import annotations

from app.services.broadcast import select_highlight_rounds


def _payload(highlights, turnpoints=None):
    return {"highlights": highlights, "turnpoints": turnpoints or []}


def test_select_top_by_score_and_dedupe():
    payload = _payload(
        [
            {"round_no": 5, "kills": 2, "headshots": 1, "clutch": False, "round_won": True, "score": 0.6, "label": "双杀"},
            {"round_no": 12, "kills": 3, "headshots": 2, "clutch": True, "round_won": True, "score": 0.9, "label": "3K残局"},
            {"round_no": 5, "kills": 1, "headshots": 0, "clutch": False, "round_won": False, "score": 0.3, "label": "击杀"},  # 重复回合
        ]
    )
    picks = select_highlight_rounds(payload)
    assert [p["round_no"] for p in picks] == [12, 5]  # 分数降序、round 去重


def test_fallback_to_turnpoints_when_no_highlights():
    payload = _payload(
        [],
        [
            {"round_no": 7, "winner_side": "T", "score": "6:3", "reason": "bomb_defused", "kills": 4, "kill_lines": []},
            {"round_no": 19, "winner_side": "CT", "score": "9:9", "reason": "terrorists_killed", "kills": 5, "kill_lines": []},
        ],
    )
    picks = select_highlight_rounds(payload)
    assert [p["round_no"] for p in picks] == [7, 19]
    assert picks[0]["label"].startswith("转折")


def test_empty_or_broken_payload_returns_empty():
    assert select_highlight_rounds({}) == []
    assert select_highlight_rounds(None) == []
    assert select_highlight_rounds({"highlights": "broken"}) == []


def test_cap_at_four_rounds():
    payload = _payload(
        [
            {"round_no": i, "kills": k, "headshots": 0, "clutch": False, "round_won": True, "score": k / 10, "label": "x"}
            for i, k in enumerate([1, 2, 3, 4, 5, 6], start=2)
        ]
    )
    picks = select_highlight_rounds(payload)
    assert len(picks) == 4
    assert [p["round_no"] for p in picks] == [7, 6, 5, 4]  # kills 最高前 4


def test_each_pick_carries_render_fields():
    payload = _payload(
        [{"round_no": 3, "kills": 2, "headshots": 2, "clutch": True, "round_won": True, "score": 0.8, "label": "2K"}],
    )
    p = select_highlight_rounds(payload)[0]
    assert set(p) >= {"round_no", "label", "score", "clutch"}
