import os
import re
import json
import time
import base64
import hashlib
import asyncio
import aiohttp
from dotenv import load_dotenv
from deep_translator import GoogleTranslator
from text_splitter import get_4_cuts
from pathlib import Path

load_dotenv()   # .env에서 CF_ACCOUNT_ID, CF_API_TOKEN 불러오기

# ==========================================
# Cloudflare Workers AI 설정 (무료 플랜)
# .env 파일:
#   CF_ACCOUNT_ID=...
#   CF_API_TOKEN=...   (Workers AI 권한이 있는 토큰)
# ==========================================
CF_ACCOUNT_ID = os.environ.get("CF_ACCOUNT_ID", "")
CF_API_TOKEN = os.environ.get("CF_API_TOKEN", "")

CF_LLM_MODEL = "@cf/meta/llama-3.1-8b-instruct"
CF_IMG_MODEL = "@cf/black-forest-labs/flux-1-schnell"

# 이미지 경로 수정
IMAGE_DIR = Path(__file__).resolve().parent / "static" / "images"
IMAGE_DIR.mkdir(parents=True, exist_ok=True)

CHARACTER_FILE = "character_hint.json"
MAX_ATTEMPTS = 3
REQUEST_TIMEOUT = 45
MAX_SCENE_WORDS = 25        # 컷 묘사 최대 단어 수
MAX_CHAR_WORDS = 30         # 캐릭터 묘사 최대 단어 수
IMG_STEPS = 6               # 최대 8. 4로 낮추면 무료 사용량을 더 아낌
MAX_CONSECUTIVE_FAIL = 2

# 현재 실행에서 쓰는 캐릭터 영어 묘사 (실행 시 입력으로 채워짐)
CHARACTER_HINT = ""

STYLE = (
    "children's picture book illustration, soft watercolor style, pastel colors, "
    "clean simple background, centered composition, "
    "warm lighting, no text, no speech bubbles, single scene"
)
ABSTRACT_FALLBACK_SCENE = "cozy pastel forest meadow, soft morning light"

LLM_PREAMBLE = re.compile(
    r"^\s*(here is|here's|sure|certainly|okay|ok|description|english description|prompt)\b[^:\n]*:\s*",
    re.IGNORECASE,
)


def get_hash(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:8]


# ==========================================
# 번역 (Google 번역 재시도 -> 실패하면 빈 문자열)
# ==========================================
def translate_with_retry(ko_text: str, tries: int = 3) -> str:
    """번역기 재시도. 끝까지 실패하면 빈 문자열 반환 (한국어 원문을 돌려주지 않음)"""
    for i in range(tries):
        try:
            return GoogleTranslator(source="ko", target="en").translate(ko_text) or ""
        except Exception as e:
            print(f"⚠️ 번역기 오류({i + 1}/{tries}): {str(e)[:80]}")
            if i < tries - 1:
                time.sleep(3 * (i + 1))
    return ""


def clean_phrase(text: str, max_words: int) -> str:
    """서두/따옴표/괄호/한글 등을 제거하고 문장 구조는 유지"""
    text = (text or "").strip()
    text = LLM_PREAMBLE.sub("", text)
    text = text.splitlines()[0] if text else ""   # 첫 줄만 사용
    text = re.sub(r"[\"\[\]{}()]", " ", text)
    text = re.sub(r"[^A-Za-z0-9\s,.'-]", " ", text)
    words = text.split()
    return " ".join(words[:max_words]).strip(" ,.-")


def cf_headers() -> dict:
    return {"Authorization": f"Bearer {CF_API_TOKEN}", "Content-Type": "application/json"}


async def translate_character_with_llm(ko_text: str) -> str:
    """Google 번역이 실패했을 때 Cloudflare LLM으로 캐릭터 묘사를 영어로 변환"""
    url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/{CF_LLM_MODEL}"
    payload = {"messages": [
        {"role": "system", "content": (
            "Translate the Korean character description into a short English visual description "
            "for an image prompt. Describe appearance only (age, hair, clothes, features). "
            f"At most {MAX_CHAR_WORDS} words. Output ONLY the English text."
        )},
        {"role": "user", "content": ko_text},
    ]}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, headers=cf_headers(), json=payload,
                                    timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    raw = (data.get("result") or {}).get("response", "")
                    if isinstance(raw, str):
                        return clean_phrase(raw, MAX_CHAR_WORDS)
                else:
                    print(f"⚠️ 캐릭터 LLM 응답 {resp.status}: {(await resp.text())[:120]}")
    except Exception as e:
        print(f"⚠️ 캐릭터 LLM 변환 실패: {e}")
    return ""


# ==========================================
# 캐릭터 입력/저장
# ==========================================
def load_saved_character() -> dict:
    if not os.path.exists(CHARACTER_FILE):
        return {"raw": "", "character_hint": ""}
    try:
        with open(CHARACTER_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {
            "raw": (data.get("raw") or "").strip(),
            "character_hint": (data.get("character_hint") or "").strip(),
        }
    except Exception:
        return {"raw": "", "character_hint": ""}


def write_character_file(raw: str, hint: str):
    with open(CHARACTER_FILE, "w", encoding="utf-8") as f:
        json.dump({"raw": raw, "character_hint": hint}, f, ensure_ascii=False, indent=2)


def save_character(raw_text: str) -> str:
    """캐릭터 묘사를 영어로 변환해 저장하고 영어 문자열 반환.
    한글이면 Google 번역(재시도) -> 실패 시 Cloudflare LLM 순서로 시도"""
    cleaned = (raw_text or "").strip()
    en_hint = ""

    if cleaned:
        if re.search(r"[가-힣]", cleaned):
            en_hint = clean_phrase(translate_with_retry(cleaned), MAX_CHAR_WORDS)
            if not en_hint:
                print("ℹ️ 번역기 실패 → Cloudflare LLM으로 변환합니다.")
                en_hint = asyncio.run(translate_character_with_llm(cleaned))
        else:
            en_hint = clean_phrase(cleaned, MAX_CHAR_WORDS)

    write_character_file(cleaned, en_hint)
    return en_hint


def ask_character_hint() -> str:
    """엔터=기존 유지, '-'=초기화. 영어 변환이 비어 있으면 다시 변환 시도"""
    saved = load_saved_character()
    if saved["character_hint"]:
        print(f"현재 저장된 주인공: {saved['raw']}  ->  {saved['character_hint']}")
    elif saved["raw"]:
        print(f"저장된 주인공: {saved['raw']} (영어 변환이 비어 있음)")

    user_input = input(
        "주인공은 어떤 느낌일까요? (예: 파란 조끼를 입은 작은 흰 토끼)\n"
        "엔터=기존 값 유지, -=초기화: "
    ).strip()

    if user_input == "-":
        write_character_file("", "")
        print("💾 주인공 설정을 초기화했습니다.")
        return ""

    # 새로 입력했거나, 기존 raw는 있는데 영어 변환이 비어 있으면 (재)변환
    target = user_input or (saved["raw"] if not saved["character_hint"] else "")
    if target:
        hint = save_character(target)
        if hint:
            print(f"💾 주인공 설정 저장 완료: {hint}")
        else:
            print("⚠️ 영어 변환에 실패했습니다. 잠시 후 다시 실행해 주세요.")
        return hint

    return saved["character_hint"]


# ==========================================
# 경로/캐시 (캐릭터·스타일·steps가 바뀌면 새로 생성)
# ==========================================
def cut_path(cut_num: int, ko_text: str, ext: str = "png") -> str:
    key = f"{ko_text}|{CHARACTER_HINT}|{STYLE}|{IMG_STEPS}"
    return f"{IMAGE_DIR}/cut_{cut_num}_{get_hash(key)}.{ext}"


def find_cached(cut_num: int, ko_text: str):
    """png/jpg 중 이미 있는 파일 경로를 반환, 없으면 None"""
    for ext in ("png", "jpg"):
        p = cut_path(cut_num, ko_text, ext)
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return p
    return None


# ==========================================
# 한국어 컷 -> 영어 시각 묘사 (번역 필수)
# safe=True: 안전 필터(NSFW) 오탐 시 순한 표현으로 다시 변환
# ==========================================
async def convert_cut_to_prompt(session, ko_text: str, cut_num: int, safe: bool = False) -> str:
    """한국어 컷 1개 -> 영어 시각 묘사 (Cloudflare Llama, 실패하면 번역기)"""
    url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/{CF_LLM_MODEL}"

    system_instruction = (
        "You turn ONE Korean story line into ONE English image prompt for a children's picture book. "
        "Describe only what is visible: the characters, their action and facial expression, "
        "key objects, and the setting. No dialogue, no abstract feelings, no quotation marks. "
        f"At most {MAX_SCENE_WORDS} words. Output ONLY the English description, nothing else."
    )
    if CHARACTER_HINT:
         system_instruction += (
            " The main character's appearance is already described elsewhere. "
            "If the story line mentions the main character (by name or as the protagonist), "
            "refer to them only as 'the character'. "
            "NEVER describe the main character's age, gender, hair, or clothes, "
            "and never invent a different main character. "
            "Describe only the character's action, expression, and the setting."
        )
    if safe:
        system_instruction += (
            " Use only wholesome, family-friendly wording. Characters are fully clothed. "
            "Avoid words about bodies, hugging, bathing, bed, lying down, or wet clothes. "
            "Prefer simple actions like standing, smiling, walking, holding hands, looking up."
        )

    payload = {"messages": [
        {"role": "system", "content": system_instruction},
        {"role": "user", "content": ko_text},
    ]}

    scene = ""
    try:
        async with session.post(url, headers=cf_headers(), json=payload,
                                timeout=aiohttp.ClientTimeout(total=20)) as resp:
            if resp.status == 200:
                data = await resp.json()
                raw = (data.get("result") or {}).get("response", "")
                if isinstance(raw, str):
                    scene = clean_phrase(raw, MAX_SCENE_WORDS)
            else:
                print(f"⚠️ {cut_num}번 컷 CF LLM 응답 {resp.status}: {(await resp.text())[:120]}")
    except Exception as e:
        print(f"⚠️ {cut_num}번 컷 CF LLM 변환 실패: {e}")

    if not scene:
        print(f"ℹ️ {cut_num}번 컷: 번역기로 대체합니다.")
        translated = await asyncio.to_thread(translate_with_retry, ko_text, 2)
        scene = clean_phrase(translated, MAX_SCENE_WORDS)
    if not scene:
        print(f"⚠️ {cut_num}번 컷: 영어 변환에 실패해서 기본 배경으로 대체됩니다 (스토리와 안 맞을 수 있음)")
        scene = ABSTRACT_FALLBACK_SCENE

    # 캐릭터 묘사를 모든 컷 맨 앞에 고정
    return f"{CHARACTER_HINT}, {scene}" if CHARACTER_HINT else scene


# ==========================================
# 이미지 생성
# ==========================================
async def generate_single_cf_image(session, eng_prompt: str, cut_num: int, ko_text: str):
    """(저장 경로 또는 None, 실패 원인 코드) 반환.
    원인: quota / auth / nsfw / param / limit / timeout / server / empty / error"""
    url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/{CF_IMG_MODEL}"
    full_prompt = f"{eng_prompt}. {STYLE}"
    payload = {"prompt": full_prompt, "steps": IMG_STEPS}
    start = time.monotonic()
    reason = "error"

    for attempt in range(MAX_ATTEMPTS):
        wait = 3
        try:
            async with session.post(url, headers=cf_headers(), json=payload,
                                    timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    img_b64 = (data.get("result") or {}).get("image")
                    if img_b64:
                        raw = base64.b64decode(img_b64)
                        ext = "png" if raw[:4] == b"\x89PNG" else "jpg"
                        save_path = cut_path(cut_num, ko_text, ext)
                        os.makedirs(os.path.dirname(save_path), exist_ok=True)
                        with open(save_path, "wb") as f:
                            f.write(raw)
                        print(f"🖼️ {cut_num}번 그림 생성 완료 ({time.monotonic() - start:.1f}초): {save_path}")
                        return save_path, None
                    reason = "empty"
                    print(f"⚠️ {cut_num}번 그림: 응답에 이미지가 없음")
                else:
                    err_text = await resp.text()
                    low = err_text.lower()
                    print(f"⚠️ {cut_num}번 그림 API 오류 ({resp.status}): {err_text[:200]}")
                    if resp.status in (401, 403):
                        return None, "auth"
                    if "daily free allocation" in low:
                        return None, "quota"
                    if "nsfw" in low or "8007" in low:
                        return None, "nsfw"             # 같은 프롬프트로 재시도해도 소용없음
                    if resp.status == 400:
                        return None, "param"
                    if resp.status == 429:
                        reason = "limit"
                        wait = 5 * (attempt + 1)
                    else:
                        reason = "server"
        except asyncio.TimeoutError:
            reason = "timeout"
            print(f"⚠️ {cut_num}번 그림: {REQUEST_TIMEOUT}초 안에 응답 없음")
        except Exception as e:
            reason = "error"
            print(f"⚠️ {cut_num}번 그림 요청 에러: {e}")

        if attempt < MAX_ATTEMPTS - 1:
            await asyncio.sleep(wait)

    print(f"❌ {cut_num}번 그림 생성 실패")
    return None, reason


def print_failure_guide(failed: dict):
    """실패한 컷과 원인별 후속 조치 안내. failed = {컷번호: 원인코드}"""
    if not failed:
        return
    reasons = set(failed.values())
    print("\n" + "=" * 50)
    print(f"❌ 이미지 생성 실패: {sorted(failed)}번 컷")

    if "quota" in reasons:
        print("원인: 오늘의 Cloudflare 무료 사용량을 다 썼음")
        print("👉 매일 00:00 UTC(한국 시간 오전 9시)에 초기화됩니다. 그 이후에 다시 실행하세요.")
        print("   (성공한 컷은 저장돼 있어서 실패한 컷만 새로 만듭니다. IMG_STEPS를 4로 낮추면 사용량이 줄어요)")
    if "auth" in reasons:
        print("원인: 계정 ID나 토큰 문제")
        print("👉 .env의 CF_ACCOUNT_ID, CF_API_TOKEN을 확인하고, 토큰에 Workers AI 권한이 있는지 보세요.")
    if "nsfw" in reasons:
        print("원인: 이미지 모델의 안전 필터가 프롬프트를 오탐함")
        print("👉 주인공 묘사나 해당 컷 문장에서 신체·자세 관련 표현을 순하게 바꿔 다시 실행하세요.")
    if "param" in reasons:
        print("원인: 요청 형식 오류 (위의 API 오류 메시지 확인)")
        print("👉 그 메시지를 그대로 복사해서 알려주면 어떤 파라미터가 문제인지 바로 고칠 수 있어요.")
    if reasons & {"limit", "timeout", "server", "empty", "error"}:
        print("원인: 일시적인 서버 문제나 요청 과다")
        print("👉 1~2분 뒤 같은 코드를 다시 실행하세요. (실패한 컷만 새로 만듭니다)")
    print("=" * 50)


async def generate_4_images(cuts_4: list) -> list:
    global CHARACTER_HINT
    if not CF_ACCOUNT_ID or not CF_API_TOKEN:
        raise ValueError(".env에 CF_ACCOUNT_ID와 CF_API_TOKEN을 먼저 설정해주세요.")

    # 외부(웹 서버 등)에서 호출할 때도 저장된 캐릭터를 사용
    if not CHARACTER_HINT:
        CHARACTER_HINT = load_saved_character()["character_hint"]

    os.makedirs(IMAGE_DIR, exist_ok=True)
    total_start = time.monotonic()

    cached_paths = [find_cached(i + 1, cut) for i, cut in enumerate(cuts_4)]

    if all(cached_paths):
        print("⏭️ 같은 내용·같은 캐릭터의 사진 4장이 모두 있어서 생성을 건너뜁니다.")
        # 경로 수정
        return [f"/static/{IMAGE_DIR.name}/{Path(p).name}" for p in cached_paths]

    state = {"stop_reason": None}
    failed = {}
    results = [None] * 4
    consecutive_fail = 0

    async with aiohttp.ClientSession() as session:
        for idx, ko_text in enumerate(cuts_4):
            cut_num = idx + 1

            if cached_paths[idx]:
                print(f"⏭️ {cut_num}번 그림: 이미 같은 내용의 사진이 있어 건너뜀 ({cached_paths[idx]})")
                # 경로 수정
                results[idx] = f"/static/{IMAGE_DIR.name}/{Path(cached_paths[idx]).name}"
                continue

            if state["stop_reason"]:
                print(f"⛔ {cut_num}번 그림: 앞선 실패 때문에 시도하지 않습니다.")
                failed[cut_num] = state["stop_reason"]
                continue

            print(f"\n📖 [{cut_num}/4컷] {ko_text[:40]}")
            eng_prompt = await convert_cut_to_prompt(session, ko_text, cut_num)
            print(f"🎨 [{cut_num}컷 프롬프트]: {eng_prompt}")

            saved, reason = await generate_single_cf_image(session, eng_prompt, cut_num, ko_text)

            # 안전 필터(NSFW) 오탐: 순한 표현으로 다시 변환해서 한 번 더 시도
            if not saved and reason == "nsfw":
                print(f"ℹ️ {cut_num}번 컷: 안전 필터에 걸려 순한 표현으로 다시 시도합니다.")
                safe_prompt = await convert_cut_to_prompt(session, ko_text, cut_num, safe=True)
                print(f"🎨 [{cut_num}컷 순화 프롬프트]: {safe_prompt}")
                saved, reason = await generate_single_cf_image(session, safe_prompt, cut_num, ko_text)

                # 그래도 막히면 마지막 수단: 캐릭터 + 무난한 장면 (스토리와 안 맞을 수 있음)
                if not saved and reason == "nsfw":
                    base = f"{CHARACTER_HINT}, " if CHARACTER_HINT else ""
                    fallback = f"{base}smiling happily in a cozy pastel meadow"
                    print(f"⚠️ {cut_num}번 컷: 기본 장면으로 대체합니다 (스토리와 안 맞을 수 있음)")
                    saved, reason = await generate_single_cf_image(session, fallback, cut_num, ko_text)

            if saved:
                consecutive_fail = 0
                # 경로 수정
                results[idx] = f"/static/{IMAGE_DIR.name}/{Path(saved).name}"
            else:
                consecutive_fail += 1
                failed[cut_num] = reason
                if reason in ("quota", "auth", "param") or consecutive_fail >= MAX_CONSECUTIVE_FAIL:
                    state["stop_reason"] = reason

    print(f"\n🕒 총 소요 시간: {time.monotonic() - total_start:.1f}초")
    print_failure_guide(failed)
    return results


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(base_dir, "test2.json"), "r", encoding="utf-8") as f:
        data = json.load(f)

    # 이벤트 루프 시작 전에 실행됨 (내부의 asyncio.run 사용 가능)
    CHARACTER_HINT = ask_character_hint()

    res = get_4_cuts(data, protagonist_mode=True)
    cuts_4 = res["cuts_4"]

    images = asyncio.run(generate_4_images(cuts_4))
    if all(images):
        print("✅ 4컷 모두 준비 완료")
    print("생성된 그림:", images)