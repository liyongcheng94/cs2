"""周报语音版契约：markdown → edge-tts → mp3 → 本地文件（可推送 MindVault capture/media）。"""
import asyncio
from pathlib import Path

import pytest

from app.services.weekly_voice import generate_voice


def _tts_reachable() -> bool:
    """edge-tts 依赖微软 TTS 服务器 HTTPS，探测可达才跑测试。"""
    import urllib.request

    try:
        req = urllib.request.Request("https://speech.platform.bing.com/health", method="HEAD")
        urllib.request.urlopen(req, timeout=3)
        return True
    except Exception:
        return False


@pytest.mark.anyio
async def test_generate_voice_produces_mp3(tmp_path):
    """
    Given 一段周报 Markdown 文本
    When  generate_voice(md, tmp_path)
    Then  生成 .mp3 文件且非空
    """
    md = "# CS2 周报\n\n本周 3 场对局，胜率 67%。\n\n## AI 周评\n\n补枪能力需要提升。"
    if not _tts_reachable():
        pytest.skip("edge-tts 网络不可达")
    out = await generate_voice(md, tmp_path)
    assert out.exists()
    assert out.stat().st_size > 1000
    assert out.suffix == ".mp3"


@pytest.mark.anyio
async def test_generate_voice_strips_markdown_syntax(tmp_path):
    """
    Given 含 Markdown 标记的周报
    When  generate_voice
    Then  输出 mp3 不报错（标记已在脚本层剥离）
    """
    md = "# 标题\n## 子标题\n- 列表项\n**粗体** `code`"
    if not _tts_reachable():
        pytest.skip("edge-tts 网络不可达")
    out = await generate_voice(md, tmp_path)
    assert out.exists()
