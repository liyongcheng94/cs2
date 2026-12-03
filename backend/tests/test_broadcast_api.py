"""导播剪辑 API：任务创建 / 状态查询 / mp4 流式播放。

场景（BDD）：
- Given 对局 demo_status=pending_demo
  When POST /api/matches/{id}/broadcast
  Then 409 提示先下载
- Given 对局已 analyzed 且有 DemoAnalysis payload（含高光）
  When POST /api/matches/{id}/broadcast
  Then 202 建 type=broadcast 任务；handler 执行后 data/videos/ 出现 mp4，
       GET .../broadcast 查到 success，GET .../broadcast/video 200 video/mp4
- Given 成片不存在
  When GET .../broadcast/video
  Then 404
"""
from __future__ import annotations

import pytest
from datetime import datetime


def _login(client):
    r = client.post("/api/auth/login", json={"username": "testadmin", "password": "pw123456"})
    assert r.status_code == 200


def _mk_match(client, match_id="PVP@111", demo_status="analyzed", with_payload=True):
    """直插 DB：Match + 可选 DemoAnalysis payload。返回 Match.id。"""
    from sqlmodel import Session, select

    from app.database import get_engine
    from app.models import DemoAnalysis, Match, User

    with Session(get_engine()) as s:
        u = s.exec(select(User)).first()
        m = Match(user_id=u.id, match_id=match_id, map_name="Mirage",
                  played_at=datetime(2026, 12, 1, 10, 0, 0), win=True, demo_status=demo_status)
        s.add(m)
        s.commit()
        s.refresh(m)
        if with_payload:
            s.add(DemoAnalysis(match_id=match_id, schema_version="1", payload={
                "highlights": [
                    {"round_no": 3, "kills": 3, "headshots": 1, "clutch": True,
                     "round_won": True, "score": 0.9, "label": "3K"},
                ],
            }))
            s.commit()
        return m.id


def test_create_409_when_demo_missing(client, monkeypatch, tmp_path):
    _login(client)
    mid = _mk_match(client, match_id="PVP@222", demo_status="pending_demo", with_payload=False)
    r = client.post(f"/api/matches/{mid}/broadcast")
    assert r.status_code == 409


def test_create_run_and_stream(client, monkeypatch, tmp_path):
    _login(client)
    monkeypatch.setenv("CS2HQ_DATA_DIR", str(tmp_path))
    calls = []
    from app.services import broadcast_render

    def fake_build(demo, my_steamid, picks, radar_png, meta, out_dir, sample_ticks=64):
        calls.append(("build", len(picks)))
        out_dir.mkdir(parents=True, exist_ok=True)
        for i in range(4):
            (out_dir / f"f_{i:04d}.png").write_bytes(b"png")
        return 4

    def fake_encode(frames_dir, out_path, fps=10):
        calls.append(("encode", str(out_path)))
        out_path.write_bytes(b"fake-mp4-bytes")
        return out_path

    monkeypatch.setattr(broadcast_render, "build_clip_frames", fake_build)
    monkeypatch.setattr(broadcast_render, "encode_video", fake_encode)

    mid = _mk_match(client)
    (tmp_path / "demos").mkdir(exist_ok=True)
    (tmp_path / "demos" / "111_0.dem").write_bytes(b"fake")

    r = client.post(f"/api/matches/{mid}/broadcast")
    assert r.status_code == 202
    task_id = r.json()["task_id"]

    # handler 在后台任务线程跑（TestClient 下 scheduler 关闭，手动触发）
    import asyncio

    from app.services.task_manager import run_task
    task = asyncio.run(run_task(task_id))
    assert task.status == "success", task.error
    assert ("build", 1) in calls
    mp4 = tmp_path / "videos" / f"{mid}_broadcast.mp4"
    assert mp4.exists()

    # 状态查询
    st = client.get(f"/api/matches/{mid}/broadcast")
    assert st.status_code == 200
    assert st.json()["status"] == "success"

    # 视频流
    v = client.get(f"/api/matches/{mid}/broadcast/video")
    assert v.status_code == 200
    assert v.headers["content-type"].startswith("video/mp4")
    assert b"fake-mp4" in v.content


def test_video_404_when_missing(client, monkeypatch, tmp_path):
    _login(client)
    monkeypatch.setenv("CS2HQ_DATA_DIR", str(tmp_path))
    mid = _mk_match(client, match_id="PVP@333", with_payload=False)
    v = client.get(f"/api/matches/{mid}/broadcast/video")
    assert v.status_code == 404
