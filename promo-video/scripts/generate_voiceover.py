"""Edge-TTS 中英文旁白音频生成脚手架（需联网运行：uv run --with edge-tts python scripts/generate_voiceover.py）。"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

DEFAULT_VOICES = {
    "zh": "zh-CN-YunxiNeural",
    "en": "en-US-AndrewNeural",
}


async def _synthesize(text: str, voice: str, out_path: Path) -> None:
    import edge_tts

    out_path.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(out_path))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成宣传片分幕 Edge-TTS 旁白音频")
    parser.add_argument("--lang", choices=("zh", "en"), default="zh", help="语言")
    parser.add_argument("--voice", default=None, help="覆盖默认语音角色")
    parser.add_argument("--input", default="public/audio/script.json", help="文案 JSON 路径")
    parser.add_argument("--out-dir", default="public/audio", help="输出目录")
    args = parser.parse_args(argv)

    script_path = Path(args.input)
    if not script_path.exists():
        print(f"未找到旁白脚本文件: {script_path}（请先导出需要合成的各幕文本 JSON）")
        return 1

    data = json.loads(script_path.read_text(encoding="utf-8"))
    voice = args.voice or DEFAULT_VOICES[args.lang]
    out_dir = Path(args.out_dir) / args.lang

    async def _run_all() -> None:
        for scene_key, text in data.items():
            if not str(text).strip():
                continue
            await _synthesize(str(text), voice, out_dir / f"{scene_key}.mp3")
            print(f"已生成: {out_dir / f'{scene_key}.mp3'}")

    asyncio.run(_run_all())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
