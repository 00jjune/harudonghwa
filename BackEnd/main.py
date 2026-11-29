"""브라우저 요청을 받아 이미 생성된 전사 JSON으로 하루동화를 만든다."""

# HTML을 추가하기 전에는 /docs의 POST /api/stories로 테스트한다.
# 실행 방법 : main.py를 실행 후 http://127.0.0.1:8000 접속 -> default의 post -> Try it out -> Execute 클릭 후 터미널 확인
import asyncio
import json
import logging
from pathlib import Path
from threading import Lock

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from harudonghwa_LLM import TEST_TRANSCRIPT_PATH, make_story, read_utf8, save_story

PROJECT_DIR = Path(__file__).resolve().parent
TRANSCRIPT_PATH = TEST_TRANSCRIPT_PATH
HARNESS_PATH = PROJECT_DIR / "harness.txt"
STORY_PATH = PROJECT_DIR / "story.json"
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


def select_diary_speaker(transcript: dict | str, target_speaker: str | None):
    """여러 화자 중 보호자가 확인한 아이 화자만 동화 입력으로 사용한다."""
    if not isinstance(transcript, dict):
        return transcript

    segments = transcript.get("segments")
    if not isinstance(segments, list):
        return transcript

    speakers = sorted(
        {
            segment.get("speaker")
            for segment in segments
            if isinstance(segment, dict) and isinstance(segment.get("speaker"), str)
        }
    )
    if len(speakers) > 1 and not target_speaker:
        raise HTTPException(
            422,
            {
                "message": "여러 화자가 감지되었습니다. 아이 화자를 target_speaker로 지정하세요.",
                "speakers": speakers,
            },
        )
    if target_speaker and target_speaker not in speakers:
        raise HTTPException(
            422,
            {"message": "존재하지 않는 화자입니다.", "speakers": speakers},
        )

    selected = target_speaker or (speakers[0] if speakers else None)
    if selected is None:
        return transcript

    diary_segments = []
    for segment in segments:
        if not isinstance(segment, dict) or segment.get("speaker") != selected:
            continue
        diary_segment = segment.copy()
        diary_segment["role"] = "diary"
        diary_segments.append(diary_segment)

    if not diary_segments:
        raise HTTPException(422, "선택한 화자의 전사 문장이 없습니다.")

    return {
        **transcript,
        "text": " ".join(segment.get("text", "") for segment in diary_segments).strip(),
        "selected_speaker": selected,
        "segments": diary_segments,
    }


def run_pipeline(transcript: dict | str) -> None:
    """전사 결과로 Gemma 대본, 낭독, 그림을 만들고 화면에 진행 상태를 제공한다."""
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
            tts_lines = [{"text": text, "role": "narrator"} for text in cuts]
        audio = play_story(tts_lines)

        step = "그림 생성"
        update_story_state(status="generating_images", audio_url=audio["audio_url"])
        from image_generator_2 import generate_4_images

        image_urls = asyncio.run(generate_4_images(cuts))
        status = "partial" if None in image_urls else "completed"
        update_story_state(status=status, image_urls=image_urls)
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


@app.post("/api/stories", status_code=202)
def start_story(background_tasks: BackgroundTasks, target_speaker: str | None = None):
    """서버에 준비된 transcript.json으로 생성 작업을 시작한다."""
    with state_lock:
        if story_state["status"] in RUNNING_STATUSES:
            raise HTTPException(409, "동화를 생성 중입니다.")

        # /api/transcripts에서 저장한 STT 결과를 읽어 동화 생성에 사용한다.
        try:
            transcript = json.loads(read_utf8(TRANSCRIPT_PATH))
        except FileNotFoundError as exc:
            raise HTTPException(404, "서버에 transcript.json이 없습니다.") from exc
        except ValueError as exc:
            raise HTTPException(422, "transcript.json의 JSON 형식과 인코딩을 확인하세요.") from exc
        if not isinstance(transcript, (dict, str)) or not transcript:
            raise HTTPException(422, "transcript.json에 전사 객체 또는 문장이 필요합니다.")
        transcript = select_diary_speaker(transcript, target_speaker)

        story_state.update(
            status="generating_story", story=None, audio_url=None, image_urls=None, error=None
        )
    background_tasks.add_task(run_pipeline, transcript)
    return {"status": "generating_story"}


@app.get("/api/stories/current")
def get_current_story(response: Response):
    """현재 작업 상태와 준비된 대본 및 미디어 주소를 반환한다."""
    response.headers["Cache-Control"] = "no-store"
    with state_lock:
        return story_state.copy()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000, workers=1)
