import os
import re
import json
import math
from play_story import play_story


def get_4_cuts(script_json, protagonist_mode: bool = True):
    story_data = play_story(script_json, protagonist_mode)
    full_text = story_data["full_text"].strip()

    if not full_text:
        cuts_4 = ["fairytale illustration"] * 4
    else:
        # 1. 마침표(.), 느낌표(!), 물음표(?) 뒤 공백 기준으로 완전한 문장 단위 분리
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', full_text) if s.strip()]

        # 2. 문장 리스트를 4개 그룹으로 균등 분배
        cuts_4 = []
        total = len(sentences)
        for i in range(4):
            start = math.floor(i * total / 4)
            end = math.floor((i + 1) * total / 4)
            part = " ".join(sentences[start:end])

            # 문장이 4개 미만이라 빈 구간이 생기면 직전 컷 내용 유지
            if not part:
                part = cuts_4[-1] if cuts_4 else sentences[0]
            cuts_4.append(part)

    return {
        "cuts_4": cuts_4,
        "audio_url": story_data["audio_url"]
    }


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    json_path = os.path.join(base_dir, "test.json")

    with open(json_path, "r", encoding="utf-8") as f:
        script_data = json.load(f)

    res = get_4_cuts(script_data, protagonist_mode=True)
    for idx, cut in enumerate(res["cuts_4"], 1):
        print(f"✂️ {idx}컷: {cut}")