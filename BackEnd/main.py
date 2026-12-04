"""브라우저 요청을 받아 이미 생성된 전사 JSON으로 하루동화를 만든다."""

# HTML을 추가하기 전에는 /docs의 POST /api/stories로 테스트한다.
# 실행 방법 : main.py를 실행 후 http://127.0.0.1:8000 접속 -> default의 post -> Try it out -> Execute 클릭 후 터미널 확인
import asyncio
import json
import logging
from pathlib import Path
from threading import Lock

from pydantic import BaseModel

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from harudonghwa_LLM import TRANSCRIPT_PATH, make_story, read_utf8, save_story
from saved_stories import archive_story, delete_saved_story, list_saved_stories, load_saved_story

PROJECT_DIR = Path(__file__).resolve().parent
HARNESS_PATH = PROJECT_DIR / "harness.txt"
STORY_PATH = PROJECT_DIR / "story.json"
SAVED_STORIES_DIR = PROJECT_DIR / "data" / "saved_stories"
FRONTEND_DIR = PROJECT_DIR.parent / "FrontEnd" / "harudonghwa-frontend"
INDEX_PATH = FRONTEND_DIR / "templates" / "index.html"
# TTS와 이미지 모듈은 서버 실행 폴더 아래 static에 파일을 저장한다.
STATIC_DIR = PROJECT_DIR / "static"

app = FastAPI(title="하루동화 API")
STATIC_DIR.mkdir(exist_ok=True)
app.mount(
    "/static/app",
    StaticFiles(directory=FRONTEND_DIR / "static" / "app"),
    name="frontend-assets",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

logger = logging.getLogger(__name__)
RUNNING_STATUSES = {"generating_story", "generating_audio", "generating_images"}
HARNESS_ERRORS = {
    "needs_guardian": "보호자 확인이 필요해 동화 생성을 중단했습니다.",
    "invalid_input": "하네스가 전사 입력을 사용할 수 없다고 응답했습니다.",
}
state_lock = Lock()
story_state = {
    "status": "idle",
    "story": None,
    "audio_url": None,
    "image_urls": None,
    "error": None,
}


@app.post("/api/transcripts")
def create_transcript(audio: UploadFile = File(...)):
    """업로드 음성을 전처리·화자 분리·ASR 처리해 transcript.json으로 저장한다."""
    from audio_input import AudioPipelineError, process_uploaded_audio

    try:
        return process_uploaded_audio(audio)
    except AudioPipelineError as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/api/transcriptions/preview")
def preview_transcription(audio: UploadFile = File(...)):
    """아이 대사를 인식한 문장만 반환하고 기존 전사 결과는 유지한다."""
    from audio_input import AudioPipelineError, process_preview_audio

    try:
        return process_preview_audio(audio)
    except AudioPipelineError as exc:
        raise HTTPException(422, str(exc)) from exc

def validate_story(story: object) -> list[dict]:
    """하네스가 요구하는 제목과 네 컷의 형식 및 순서를 확인한다."""
    if not isinstance(story, dict):
        raise ValueError("동화 대본은 JSON 객체여야 합니다.")

    title = story.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("대본의 title에 제목이 필요합니다.")

    scenes = story.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != 4:
        raise ValueError("대본의 scenes에 정확히 4컷이 필요합니다.")

    for number, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"{number}컷은 JSON 객체여야 합니다.")
        cut_number = scene.get("cut_number")
        if type(cut_number) is not int or cut_number != number:
            raise ValueError(f"대본의 {number}번째 컷 번호는 {number}여야 합니다.")
        for field in ("speaker", "text"):
            value = scene.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{number}컷의 {field}에 텍스트가 필요합니다.")

    return scenes


def group_story_lines(story_lines: list) -> tuple[dict, list[dict]]:
    """하네스의 대사 배열을 웹 화면용 4컷과 낭독용 대사로 변환한다."""
    lines_by_cut = {number: [] for number in range(1, 5)}
    for index, line in enumerate(story_lines, start=1):
        if not isinstance(line, dict):
            raise ValueError(f"{index}번째 대사는 JSON 객체여야 합니다.")
        cut_number = line.get("cut")
        if type(cut_number) is not int or cut_number not in lines_by_cut:
            raise ValueError(f"{index}번째 대사의 cut에는 1~4 사이의 정수가 필요합니다.")
        speaker = line.get("speaker")
        role = line.get("role")
        text = line.get("text")
        if not isinstance(speaker, str) or not speaker.strip():
            raise ValueError(f"{index}번째 대사의 speaker에 화자 이름이 필요합니다.")
        if role not in ("narrator", "protagonist"):
            raise ValueError(f"{index}번째 대사의 role은 narrator 또는 protagonist여야 합니다.")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{index}번째 대사의 text에 내용이 필요합니다.")
        lines_by_cut[cut_number].append({"speaker": speaker, "role": role, "text": text.strip()})

    scenes = []
    tts_lines = []
    for cut_number, lines in lines_by_cut.items():
        if not lines:
            raise ValueError(f"동화 대본에 {cut_number}컷의 대사가 없습니다.")
        scenes.append({
            "cut_number": cut_number,
            "speaker": lines[0]["speaker"],
            "text": " ".join(line["text"] for line in lines),
            "lines": lines,
        })
        tts_lines.extend(lines)

    # 대사 배열에는 제목이 없으므로 화면에는 프로젝트 이름을 사용한다.
    return {"title": "하루동화", "scenes": scenes}, tts_lines


def update_story_state(**changes) -> None:
    with state_lock:
        story_state.update(changes)


def run_pipeline(transcript: dict | str) -> None:
    """전사 결과로 LLM 대본, 낭독, 그림을 만들고 화면에 진행 상태를 제공한다."""
    step = "4컷 대본 생성"
    try:
        story = make_story(transcript, harness_path=HARNESS_PATH)
        error_code = story.get("error") if isinstance(story, dict) else None
        if isinstance(error_code, str) and error_code in HARNESS_ERRORS:
            update_story_state(status="failed", error=HARNESS_ERRORS[error_code])
            return

        tts_lines = None
        if isinstance(story, list):
            story, tts_lines = group_story_lines(story)
        scenes = validate_story(story)
        output_path = STORY_PATH.resolve()
        if output_path == TRANSCRIPT_PATH.resolve() or output_path.suffix.lower() != ".json":
            raise ValueError("대본을 전사 JSON과 다른 JSON 파일에 저장해야 합니다.")
        save_story(output_path, json.dumps(story, ensure_ascii=False, indent=2, allow_nan=False))

        step = "낭독 생성"
        update_story_state(status="generating_audio", story=story)
        from play_story import play_story

        cuts = [scene["text"].strip() for scene in scenes]
        if tts_lines is None:
            lines_by_scene = [
                [{"speaker": scene["speaker"], "role": "narrator", "text": text}]
                for scene, text in zip(scenes, cuts, strict=True)
            ]
            tts_lines = [lines[0] for lines in lines_by_scene]
        else:
            lines_by_scene = [scene["lines"] for scene in scenes]

        audio = play_story(tts_lines)
        line_audio_urls = audio["line_audio_urls"]
        if len(line_audio_urls) != len(tts_lines):
            raise ValueError("대사 수와 음성 파일 수가 일치하지 않습니다.")

        urls = iter(line_audio_urls)
        scenes_with_audio = []
        for scene, lines in zip(scenes, lines_by_scene, strict=True):
            audio_segments = [
                {**line, "audio_url": next(urls)} for line in lines
            ]
            scenes_with_audio.append({**scene, "audio_segments": audio_segments})

        story = {**story, "scenes": scenes_with_audio}
        step = "그림 생성"
        update_story_state(
            status="generating_images",
            audio_url=audio["audio_url"],
            story=story,
        )
        from image_generator_2 import generate_4_images

        image_urls = asyncio.run(generate_4_images(cuts))
        if len(image_urls) != 4 or None in image_urls:
            update_story_state(status="partial", image_urls=image_urls)
            return

        step = "동화 저장"
        archive_story(
            SAVED_STORIES_DIR, STATIC_DIR, story, image_urls, audio["audio_url"]
        )
        update_story_state(status="completed", image_urls=image_urls)
    except Exception as exc:
        logger.exception("%s 실패", step)
        if step == "4컷 대본 생성" and isinstance(exc, ValueError):
            message = str(exc)
        else:
            message = f"{step} 단계에서 오류가 발생했습니다."
        update_story_state(status="failed", error=message)


@app.get("/", include_in_schema=False)
def index():
    # 첫 화면을 추가하기 전에는 브라우저에서 API를 테스트할 수 있게 한다.
    if INDEX_PATH.is_file():
        return FileResponse(INDEX_PATH)
    return RedirectResponse("/docs")

class StoryRequest(BaseModel):
    text: str

@app.post("/api/stories", status_code=202)
def start_story(
    background_tasks: BackgroundTasks,
    request: StoryRequest | None = None,
):
    """보호자가 확인한 문장 또는 서버의 전사 결과로 동화 생성을 시작한다."""
    with state_lock:
        if story_state["status"] in RUNNING_STATUSES:
            raise HTTPException(409, "동화를 생성 중입니다.")

        if request is not None:
            # 보호자가 화면에서 수정하고 확정한 전체 문장
            transcript = request.text.strip()
            if not transcript:
                raise HTTPException(422, "동화로 만들 문장을 입력하세요.")
        else:
            # 기존 서버 샘플 테스트용
            try:
                transcript = json.loads(read_utf8(TRANSCRIPT_PATH))
            except FileNotFoundError as exc:
                raise HTTPException(404, "서버에 transcript.json이 없습니다.") from exc
            except ValueError as exc:
                raise HTTPException(
                    422, "transcript.json의 JSON 형식과 인코딩을 확인하세요."
                ) from exc

            if not isinstance(transcript, (dict, str)) or not transcript:
                raise HTTPException(
                    422, "transcript.json에 전사 객체 또는 문장이 필요합니다."
                )

        story_state.update(
            status="generating_story",
            story=None,
            audio_url=None,
            image_urls=None,
            error=None,
        )

    background_tasks.add_task(run_pipeline, transcript)
    return {"status": "generating_story"}


@app.get("/api/stories/current")
def get_current_story(response: Response):
    """현재 작업 상태와 준비된 대본 및 미디어 주소를 반환한다."""
    response.headers["Cache-Control"] = "no-store"
    with state_lock:
        return story_state.copy()


@app.get("/api/stories/saved")
def get_saved_stories(response: Response):
    """완성된 동화의 목록을 최신순으로 반환한다."""
    response.headers["Cache-Control"] = "no-store"
    return list_saved_stories(SAVED_STORIES_DIR)


@app.get("/api/stories/saved/{story_id}")
def get_saved_story(story_id: str):
    """저장된 한 동화의 대본과 미디어 주소를 반환한다."""
    story = load_saved_story(SAVED_STORIES_DIR, story_id)
    if story is None:
        raise HTTPException(404, "저장된 동화를 찾을 수 없습니다.")
    return story


@app.delete("/api/stories/saved/{story_id}", status_code=204)
def remove_saved_story(story_id: str):
    """선택한 동화의 기록과 전용 그림·음성을 삭제한다."""
    if not delete_saved_story(SAVED_STORIES_DIR, STATIC_DIR, story_id):
        raise HTTPException(404, "저장된 동화를 찾을 수 없습니다.")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000, workers=1)
