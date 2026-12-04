"""완성된 동화와 다시 보기에 필요한 미디어를 보관한다."""

import json
import re
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from shutil import copyfile, rmtree
from uuid import uuid4

from harudonghwa_LLM import read_utf8, save_story


def copy_media(static_dir: Path, destination: Path, url: str) -> str:
    path = PurePosixPath(url)
    if path.parent != PurePosixPath("/static", destination.parent.name) or path.name == "..":
        raise ValueError("미디어 주소가 생성 결과 경로와 일치하지 않습니다.")

    source = destination.parent / path.name
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError(f"저장할 미디어 파일이 없습니다: {path.name}")

    archived_file = destination / path.name
    copyfile(source, archived_file)
    return f"/static/{archived_file.relative_to(static_dir).as_posix()}"


def archive_story(
    directory: Path, static_dir: Path, story: dict, image_urls: list[str], audio_url: str
) -> None:
    story_id = uuid4().hex
    image_dir = static_dir / "images" / story_id
    audio_dir = static_dir / "audio" / story_id
    directory.mkdir(parents=True, exist_ok=True)

    with ExitStack() as cleanup:
        for destination in (image_dir, audio_dir):
            destination.mkdir()
            cleanup.callback(rmtree, destination, ignore_errors=True)

        archived_story = {
            **story,
            "scenes": [
                {
                    **scene,
                    "audio_segments": [
                        {**segment, "audio_url": copy_media(static_dir, audio_dir, segment["audio_url"])}
                        for segment in scene["audio_segments"]
                    ],
                }
                for scene in story["scenes"]
            ],
        }
        record = {
            "id": story_id,
            "title": story["title"],
            "created_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            "story": archived_story,
            "image_urls": [copy_media(static_dir, image_dir, url) for url in image_urls],
            "audio_url": copy_media(static_dir, audio_dir, audio_url),
        }
        # 대본을 마지막에 원자적으로 저장해 미디어가 준비된 기록만 조회되게 한다.
        save_story(directory / f"{story_id}.json", json.dumps(record, ensure_ascii=False, allow_nan=False))
        cleanup.pop_all()


def list_saved_stories(directory: Path) -> list[dict]:
    items = []
    for path in directory.glob("*.json"):
        try:
            story = json.loads(read_utf8(path))
        except FileNotFoundError:
            continue
        items.append({
            "id": story["id"],
            "title": story["title"],
            "created_at": story["created_at"],
            "cover_image_url": story["image_urls"][0],
        })
    return sorted(items, key=lambda item: (item["created_at"], item["id"]), reverse=True)


def load_saved_story(directory: Path, story_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f]{32}", story_id):
        return None
    try:
        return json.loads(read_utf8(directory / f"{story_id}.json"))
    except FileNotFoundError:
        return None


def delete_saved_story(directory: Path, static_dir: Path, story_id: str) -> bool:
    """목록에서 숨긴 뒤 해당 동화의 전용 미디어와 기록을 삭제한다."""
    if not re.fullmatch(r"[0-9a-f]{32}", story_id):
        return False

    record = directory / f"{story_id}.json"
    deleting = directory / f"{story_id}.deleting"
    try:
        record.rename(deleting)
    except FileNotFoundError:
        if not deleting.is_file():
            return False

    # 삭제가 중간에 끊겨도 같은 ID로 다시 요청하면 남은 파일을 정리한다.
    for media_type in ("images", "audio"):
        media_dir = static_dir / media_type / story_id
        if media_dir.exists():
            rmtree(media_dir)
    deleting.unlink(missing_ok=True)
    return True
