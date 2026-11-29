"""周报语音版：Markdown → 纯文本 → edge-tts → mp3 文件。

edge-tts 是微软免费 TTS（无需 API Key），网络依赖但质量好。
"""
from __future__ import annotations

import re
from pathlib import Path

from loguru import logger


def _strip_markdown(md: str) -> str:
    """Markdown → 纯文本（TTS 输入）：去标题符号/粗体/代码/链接/列表符号。"""
    text = md
    text = re.sub(r"#{1,4}\s+", "", text)  # 标题符号
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)  # 粗体
    text = re.sub(r"\*(.+?)\*", r"\1", text)  # 斜体
    text = re.sub(r"`(.+?)`", r"\1", text)  # 行内代码
    text = re.sub(r"```.*?```", "", text, flags=re.S)  # 代码块
    text = re.sub(r"\[(.+?)\]\(.+?\)", r"\1", text)  # 链接保留文字
    text = re.sub(r"^[-*]\s+", "• ", text, flags=re.M)  # 列表符号
    text = re.sub(r"^>.*$", "", text, flags=re.M)  # 引用行
    text = re.sub(r"\n{3,}", "\n\n", text)  # 多余空行
    return text.strip()


async def generate_voice(md: str, output_dir: Path, voice: str = "zh-CN-YunxiNeural") -> Path:
    """Markdown 周报 → edge-tts → mp3 文件。

    voice: zh-CN-YunxiNeural（云希·年轻男声）/ zh-CN-XiaoxiaoNeural（晓晓·女声）等。
    """
    import edge_tts

    text = _strip_markdown(md)
    if not text.strip():
        text = "本周无数据"
    out = Path(output_dir) / f"weekly-{int(__import__('time').time())}.mp3"
    out.parent.mkdir(parents=True, exist_ok=True)

    tts = edge_tts.Communicate(text, voice=voice)
    await tts.save(str(out))
    size = out.stat().st_size
    logger.info(f"[周报语音] 生成 {out.name} ({size} bytes)")
    return out
