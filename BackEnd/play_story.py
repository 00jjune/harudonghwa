
import os
import json
import hashlib
import asyncio
import logging
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import edge_tts
from aiohttp import WSServerHandshakeError

logger = logging.getLogger(__name__)

# 오디오 경로 수정
AUDIO_DIR = Path(__file__).resolve().parent / "static" / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
VOICE = "ko-KR-SunHiNeural"
MAX_TTS_ATTEMPTS = 5
TTS_REQUEST_INTERVAL = 0.8

# edge-tts 출력 규격(24kHz, 48kbps, mono)과 같은 무음 MP3 프레임 (144바이트 = 24ms)
SILENT_FRAME = bytes([0xFF, 0xF3, 0x64, 0xC0]) + bytes(140)
BYTES_PER_SEC = 6000   # 48kbps = 6000 bytes/sec
FRAME_SEC = 0.024


def get_hash(text: str) -> str:
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:8]


def make_silence(seconds: float) -> bytes:
    """지정한 길이(초)만큼의 무음 MP3 바이트 생성"""
    return SILENT_FRAME * max(1, round(seconds / FRAME_SEC))

# 오류발생시 재시도 요청 딜레이
def _retry_delay(error: WSServerHandshakeError, attempt: int) -> float:
    delay = float(2 ** attempt)
    retry_after = (error.headers or {}).get("Retry-After", "").strip()
    if not retry_after:
        return delay
    if retry_after.isdecimal():
        return max(delay, float(retry_after))
    try:
        retry_at = parsedate_to_datetime(retry_after)
    except (ValueError, OverflowError):
        return delay
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(delay, (retry_at - datetime.now(timezone.utc)).total_seconds())


async def generate_single_line(text: str, role: str, protagonist_mode: bool, idx: int, *, pause_after_request:bool=False) -> str:
    os.makedirs(AUDIO_DIR, exist_ok=True)
    # 주인공 대사는 모드와 상관없이 항상 아기 목소리로 생성
    # (주인공 모드 ON이면 이후 합칠 때 무음으로 대체되고, 길이 계산에만 쓰임)
    is_kid_voice = (role == "protagonist")
    mode_tag = "kid" if is_kid_voice else "narr"

    file_hash = get_hash(f"{text}_{mode_tag}")
    save_path = f"{AUDIO_DIR}/line_{idx + 1}_{mode_tag}_{file_hash}.mp3"

    if os.path.exists(save_path) and os.path.getsize(save_path) > 0:
        return save_path

    pitch = "+80Hz" if is_kid_voice else "+0Hz"
    rate = "+5%" if is_kid_voice else "-5%"

    # 합성이 끝난 파일만 캐시에 남깁니다.
    with NamedTemporaryFile(dir=AUDIO_DIR, suffix=".mp3", delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        for attempt in range(1, MAX_TTS_ATTEMPTS + 1):
            communicate = edge_tts.Communicate(text=text, voice=VOICE, pitch=pitch, rate=rate)
            try:
                await communicate.save(str(temporary_path))
            except WSServerHandshakeError as exc:
                if exc.status != 429 or attempt == MAX_TTS_ATTEMPTS:
                    raise
                delay = _retry_delay(exc, attempt)
                logger.warning(
                    "Edge TTS 요청 제한(429), %d번째 대사를 %.1f초 후 재시도합니다.",
                    idx + 1,
                    delay,
                )
                await asyncio.sleep(delay)
            else:
                temporary_path.replace(save_path)
                if pause_after_request:
                    await asyncio.sleep(TTS_REQUEST_INTERVAL)
                return save_path
    finally:
        temporary_path.unlink(missing_ok=True)


# 모든 대사를 한번에 처리하지 말고 한 대사씩 처리하도록 수정
async def generate_story_tts(script_list: list, protagonist_mode: bool = True) -> list:
    line_paths = []
    for idx, item in enumerate(script_list):
        path = await generate_single_line(
            text=item.get("text", ""),
            role=item.get("role", "narrator"),
            protagonist_mode=protagonist_mode,
            idx=idx,
            pause_after_request=idx < len(script_list) - 1,
        )
        line_paths.append(path)
    return line_paths


def play_story(script_json, protagonist_mode: bool = True):
    script_list = json.loads(script_json) if isinstance(script_json, str) else script_json

    # 1. 텍스트 전체 합치기 (주인공 모드여도 텍스트는 그대로)
    full_text = " ".join([item.get("text", "").strip() for item in script_list if item.get("text")])

    # 2. 보이스 추출 후 통합 오디오 1개 생성
    line_paths = asyncio.run(generate_story_tts(script_list, protagonist_mode))
    story_hash = get_hash(f"{full_text}_{protagonist_mode}")
    merged_audio_path = f"{AUDIO_DIR}/full_story_{story_hash}.mp3"

    with open(merged_audio_path, "wb") as outfile:
        for item, path in zip(script_list, line_paths):
            # 주인공 모드 + 주인공 대사 → 같은 길이의 무음으로 대체
            if protagonist_mode and item.get("role") == "protagonist":
                duration = os.path.getsize(path) / BYTES_PER_SEC
                outfile.write(make_silence(duration))
            else:
                with open(path, "rb") as infile:
                    outfile.write(infile.read())

    return {
        "full_text": full_text,
        "audio_url": f"/static/audio/{Path(merged_audio_path).name}",
        "line_audio_urls": [
            f"/static/audio/{Path(path).name}"
            for path in line_paths
        ],
    }


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    json_path = os.path.join(base_dir, "test.json")

    with open(json_path, "r", encoding="utf-8") as f:
        script_data = json.load(f)

    # 주인공 모드 활성화 여부 먼저 묻기 (잘못 입력하면 다시 질문)
    YES = ("y", "yes", "ㅛ", "네", "응")
    NO = ("n", "no", "ㅜ", "아니", "아니오", "ㄴ")

    while True:
        answer = input("주인공 모드를 활성화할까요? (y/n): ").strip().lower()
        if answer in YES:
            protagonist_mode = True
            break
        if answer in NO:
            protagonist_mode = False
            break
        print("⚠️ y 또는 n으로 입력해주세요.")

    res = play_story(script_data, protagonist_mode=protagonist_mode)
    print("📖 1단계 합쳐진 텍스트:", res["full_text"])
    print("🎵 1단계 생성된 오디오:", res["audio_url"])
