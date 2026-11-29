import os
import re
import json
import urllib.parse
import hashlib
import asyncio
import aiohttp
from deep_translator import GoogleTranslator
from text_splitter import get_4_cuts

IMAGE_DIR = "static/images"
GAP_SECONDS = 25
QUOTA_WAIT = 60
MAX_ATTEMPTS = 4

def get_hash(text: str) -> str:
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:8]

def fallback_translate(ko_text: str) -> str:
    try:
        return GoogleTranslator(source='ko', target='en').translate(ko_text)
    except Exception:
        return ko_text

async def convert_cuts_to_visual_prompts(session, cuts_4: list) -> list:
    """
    4컷 한국어 스토리를 이미지 생성 AI가 정확히 이해할 수 있는
    '시각 묘사 중심의 영어 프롬프트 4개'로 변환 (API 키 불필요)
    """
    story_text = "\n".join([f"{i+1}. {cut}" for i, cut in enumerate(cuts_4)])
    system_instruction = (
        "You are an expert prompt engineer for children's storybook illustrations. "
        "Convert the 4 Korean story scenes below into 4 English image generation prompts. "
        "CRITICAL RULES:\n"
        "1. Keep the main character's appearance 100% consistent across all 4 prompts (e.g., 'a cute small white rabbit wearing a blue vest').\n"
        "2. Describe ONLY visual elements: character, pose, facial expression, key objects, and background. Remove all dialogue, questions, or abstract feelings.\n"
        "3. Output ONLY a valid JSON array of 4 English strings, nothing else. Example: [\"prompt 1\", \"prompt 2\", \"prompt 3\", \"prompt 4\"]"
    )

    payload = {
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": story_text}
        ],
        "model": "openai",
        "jsonMode": True
    }

    try:
        async with session.post(
            "https://text.pollinations.ai/",
            json=payload,
            timeout=aiohttp.ClientTimeout(total=30)
        ) as resp:
            if resp.status == 200:
                raw_text = await resp.text()
                match = re.search(r'\[.*\]', raw_text, re.DOTALL)
                if match:
                    prompts = json.loads(match.group(0))
                    if isinstance(prompts, list) and len(prompts) == 4:
                        return [str(p).strip() for p in prompts]
    except Exception as e:
        print(f"⚠️ LLM 프롬프트 변환 실패, 기본 번역 사용: {e}")

    # 실패 시 기존 번역기로 폴백
    return [fallback_translate(cut) for cut in cuts_4]

async def download_single_image(session, eng_prompt: str, save_path: str, cut_num: int) -> bool:
    seed_val = int(hashlib.sha256(eng_prompt.encode('utf-8')).hexdigest(), 16) % 1000000
    full_prompt = (
        f"{eng_prompt}, cute fairytale children storybook illustration, "
        f"no text, no speech bubbles, single scene, warm lighting, high quality"
    )
    encoded_prompt = urllib.parse.quote(full_prompt)
    headers = {"User-Agent": "Mozilla/5.0"}

    if os.path.exists(save_path) and os.path.getsize(save_path) > 0:
        print(f"⏭️ {cut_num}번 그림 캐시 사용: {save_path}")
        return True

    for attempt in range(MAX_ATTEMPTS):
        url = (f"https://image.pollinations.ai/prompt/{encoded_prompt}"
               f"?width=1024&height=1024&seed={seed_val + attempt}&nologo=true&model=flux")
        try:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                if resp.status == 200 and resp.headers.get("Content-Type", "").startswith("image"):
                    os.makedirs(os.path.dirname(save_path), exist_ok=True)
                    with open(save_path, "wb") as f:
                        f.write(await resp.read())
                    print(f"🖼️ {cut_num}번 그림 생성 완료: {save_path}")
                    return True
                if resp.status == 402:
                    await asyncio.sleep(QUOTA_WAIT)
                    continue
        except Exception as e:
            print(f"⚠️ {cut_num}번 그림 에러: {e}")
        await asyncio.sleep(5 * (attempt + 1))
    return False

async def generate_4_images(cuts_4: list) -> list:
    os.makedirs(IMAGE_DIR, exist_ok=True)
    image_paths = []
    conn = aiohttp.TCPConnector(ssl=False)

    async with aiohttp.ClientSession(connector=conn) as session:
        # 1. 4컷 대본을 이미지 묘사 전용 영어 프롬프트 4개로 변환
        visual_prompts = await convert_cuts_to_visual_prompts(session, cuts_4)

        # 2. 변환된 프롬프트로 이미지 4장 생성
        for idx, eng_prompt in enumerate(visual_prompts):
            cut_num = idx + 1
            print(f"🎨 [{cut_num}컷 프롬프트]: {eng_prompt}")
            save_path = f"{IMAGE_DIR}/cut_{cut_num}_{get_hash(eng_prompt)}.png"

            if idx > 0:
                await asyncio.sleep(GAP_SECONDS)

            ok = await download_single_image(session, eng_prompt, save_path, cut_num)
            image_paths.append(f"/{save_path}" if ok else None)

    return image_paths

if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(base_dir, "test.json"), "r", encoding="utf-8") as f:
        data = json.load(f)

    # splitter로 나눈 4개 가져오기
    res = get_4_cuts(data, protagonist_mode=True)
    cuts_4 = res["cuts_4"]

    # 나눈 4개를 넣어서 그림 4개 생성
    images = asyncio.run(generate_4_images(cuts_4))
    print("✅ 생성된 그림 4개:", images)