# 필요 사항 : Whisper STT(파일 업로드 or 녹음기능) 후 서버에 JSON파일 저장 필요 + harness.txt(규칙, 생성방식, 제한사항 등)
# 코드 결과 : harness.txt(규칙 = 대본 형식)와 STT결과(JSON)을 이용하여 LLM을 통해 동화 대본 스크립트를 생성

import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from httpx2 import RequestError

from dotenv import load_dotenv
from google import genai
from google.genai import types, errors

SCRIPT_DIR = Path(__file__).resolve().parent
load_dotenv(SCRIPT_DIR / ".env", override=True)

# DEFAULT_BASE_URL = "http://work.soundmind.life:9020/v1"
# DEFAULT_MODEL_ID = "gemma-4-12b-it"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_HARNESS = SCRIPT_DIR / "harness.txt"

# 실제 테스트할 때 서버에 저장한 Whisper 전사 JSON의 절대 경로로 바꾼다.
TRANSCRIPT_PATH = SCRIPT_DIR / "transcript.json"
STORY_OUTPUT_PATH = Path("story.json")


def call_LLM(prompt, api_key, *, system_prompt=None):
    try:
        with genai.Client(api_key=api_key) as client:
            response = client.models.generate_content(
                model="gemini-3.6-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json"
                ),
            )
    except errors.APIError as exc:
        raise ValueError(f"Gemini API 요청 실패 (HTTP {exc.code}).") from exc

    content = response.text
    if not content or not content.strip():
        raise ValueError("Gemini가 빈 응답을 반환했습니다.")
    return content


def read_utf8(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"'{path}' 파일을 UTF-8로 저장한 뒤 다시 실행하세요.") from exc


def parse_story_json(content: str):
    """LLM 응답에서 대본 JSON을 읽는다."""
    content = content.strip().removeprefix("\ufeff").strip()
    opening, _, block = content.partition("\n")
    if opening.strip().lower() in {"```", "```json"} and block.endswith("\n```"):
        content = block.removesuffix("\n```").strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        start = content.find("{")
        if start == -1 or content.startswith(("[", '"')):
            raise

        # 설명문이 붙어도 대본 객체가 하나로 명확한 경우에는 그 객체를 사용한다.
        story, end = json.JSONDecoder().raw_decode(content, start)
        outside = content[:start] + content[end:]
        if {"title", "scenes"} <= story.keys() and "{" not in outside and "}" not in outside:
            return story
        raise

def generate_story(transcript, api_key, *, harness=None):
    """전사와 하네스를 보내고, JSON 형식이 잘못되면 한 번 더 요청한다."""
    instructions = read_utf8(DEFAULT_HARNESS) if harness is None else harness
    prompt = transcript if isinstance(transcript, str) else json.dumps(transcript, ensure_ascii=False)
    content = call_LLM(prompt, api_key, system_prompt=instructions)
    try:
        story = parse_story_json(content)
    except json.JSONDecodeError:
        retry_instructions = (
            instructions + "\n\n[응답 형식 재확인]\n"
            "최종 답변에는 설명과 마크다운 없이 title과 scenes를 가진 JSON 객체 하나만 쓰세요. "
            "대본에 쓸 사건이 없을 때는 JSON 값 null만 쓰세요."
        )
        content = call_LLM(prompt, api_key, system_prompt=retry_instructions)
        try:
            story = parse_story_json(content)
        except json.JSONDecodeError as exc:
            first_char = content.lstrip("\ufeff \t\r\n")[:1]
            raise ValueError(
                f"LLM 응답을 재요청 후에도 JSON으로 읽을 수 없습니다 "
                f"({exc.lineno}행 {exc.colno}열, 응답 첫 문자 {first_char!r})."
            ) from exc

    if story is None:
        raise ValueError("LLM이 대본을 반환하지 않았습니다. 전사 내용을 확인하세요.")
    return story



def make_story(transcript, harness_path=DEFAULT_HARNESS, *, api_key=None):
    """음성 입력 코드와 명령줄에서 사용할 동화 생성 함수."""
    if api_key is None:
        api_key = os.getenv("API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(".env에 API 키를 설정하세요.")
    return generate_story(transcript, api_key, harness=read_utf8(harness_path))


def save_story(path, output):
    path = path.resolve()
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary_path = Path(file.name)
            file.write(output + "\n")
        temporary_path.replace(path)
    finally: 
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


# GEMMA_API_KEY를 설정한 뒤 python test_gemma.py로 실행한다.
def main() -> int:
    api_key = os.getenv("API_KEY", "").strip()
    if not api_key:
        print("GEMMA_API_KEY에 배정받은 팀 API 키를 설정하세요.", file=sys.stderr)
        return 1

    try:
        transcript_path = TRANSCRIPT_PATH.expanduser().resolve()
        output_path = STORY_OUTPUT_PATH.expanduser().resolve()
        if output_path in {transcript_path, DEFAULT_HARNESS.resolve(), Path(__file__).resolve()}:
            raise ValueError("대본은 전사 JSON, 하네스, 코드 파일과 다른 경로에 저장하세요.")

        try:
            transcript = json.loads(read_utf8(transcript_path))
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"'{transcript_path}'의 JSON 형식을 확인하세요 ({exc.lineno}행 {exc.colno}열)."
            ) from exc
        story = make_story(transcript, api_key=api_key)
        output = json.dumps(story, ensure_ascii=False, indent=2, allow_nan=False)
        save_story(output_path, output)
        print(output)
    except (RequestError, TimeoutError) as exc:
        print(f"Gemini API 연결 실패 또는 시간 초과. {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"파일 읽기 또는 저장 실패. {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"테스트 실행 실패. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
