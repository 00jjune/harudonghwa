from __future__ import annotations

import json
import logging
import math
import os
import subprocess
import time
import uuid
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

import requests
from fastapi import UploadFile


logger = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
PROCESSED_DIR = DATA_DIR / "processed"
TRANSCRIPT_PATH = PROJECT_DIR / "transcript.json"

# STT 서버가 지원하는 형식과 브라우저 업로드 형식을 함께 허용합니다.
ALLOWED_SUFFIXES = {
    ".wav", ".mp3", ".m4a", ".flac",
    ".ogg", ".webm", ".mp4", ".aac",
}
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
DEFAULT_STT_API_URL = "https://work.soundmind.life:9000/runtime/v1/luxops/stt"
SOUNDMIND_ASR_URL = "https://work.soundmind.life:9010"
STT_REQUEST_TIMEOUT = 120
STT_POLL_TIMEOUT = 120
STT_POLL_INTERVAL = 2


class AudioPipelineError(RuntimeError):
    pass


def env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def run_command(command: list[str], description: str) -> None:
    # FFmpeg 오류 내용을 API 응답에서 확인할 수 있도록 변환합니다.
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise AudioPipelineError("ffmpeg가 설치되어 있지 않습니다.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()[-1000:]
        raise AudioPipelineError(f"{description} 실패: {detail}") from exc


def save_upload(upload: UploadFile) -> Path:
    # 확장자와 크기를 확인한 뒤 이름 충돌이 없도록 UUID로 저장합니다.
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        allowed = ", ".join(sorted(ALLOWED_SUFFIXES))
        raise AudioPipelineError(f"지원하지 않는 음성 형식입니다: {allowed}")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    destination = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    total_bytes = 0

    with destination.open("wb") as output:
        while chunk := upload.file.read(1024 * 1024):
            total_bytes += len(chunk)
            if total_bytes > MAX_UPLOAD_BYTES:
                destination.unlink(missing_ok=True)
                raise AudioPipelineError("음성 파일은 100MB 이하여야 합니다.")
            output.write(chunk)

    if total_bytes == 0:
        destination.unlink(missing_ok=True)
        raise AudioPipelineError("빈 음성 파일입니다.")
    return destination


def preprocess_audio(source: Path) -> Path:
    # STT 입력을 16kHz, mono, PCM WAV로 통일합니다.
    # 너무 강한 잡음 제거는 아이의 발음을 손상시킬 수 있어 약하게 적용합니다.
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    destination = PROCESSED_DIR / f"{source.stem}_clean.wav"
    audio_filter = "highpass=f=80,lowpass=f=7800,afftdn=nf=-25"

    run_command(
        [
            "ffmpeg", "-y", "-i", str(source), "-vn", "-ac", "1",
            "-ar", "16000", "-c:a", "pcm_s16le", "-af", audio_filter,
            "-f", "wav", str(destination),
        ],
        "음성 전처리",
    )
    return destination


def soundmind_number(value: object, field: str) -> float:
    try:
        number = float(value) if isinstance(value, (int, float)) else math.nan
    except OverflowError:
        number = math.nan
    if isinstance(value, bool) or not math.isfinite(number):
        raise AudioPipelineError(f"SoundMind ASR 응답의 {field} 값이 유효한 숫자가 아닙니다.")
    return number


def soundmind_intervals(result: dict, field: str) -> list[dict]:
    entries = result.get(field)
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise AudioPipelineError(f"SoundMind ASR 응답의 {field} 필드가 배열이 아닙니다.")

    intervals = []
    for index, entry in enumerate(entries):
        path = f"result.results[0].{field}[{index}]"
        if not isinstance(entry, dict) or not isinstance(entry.get("text"), str):
            raise AudioPipelineError(f"SoundMind ASR 응답의 {path}.text가 문자열이 아닙니다.")
        start = soundmind_number(entry.get("start_time"), f"{path}.start_time")
        end = soundmind_number(entry.get("end_time"), f"{path}.end_time")
        if start < 0 or end < start:
            raise AudioPipelineError(f"SoundMind ASR 응답의 {path} 시간 범위가 올바르지 않습니다.")
        intervals.append({"text": entry["text"], "start": round(start, 3), "end": round(end, 3)})
    return intervals


def normalize_soundmind_result(payload: dict) -> dict:
    job_result = payload.get("result")
    if not isinstance(job_result, dict):
        raise AudioPipelineError("SoundMind ASR 응답의 result 필드가 객체가 아닙니다.")
    errors = job_result.get("errors")
    if isinstance(errors, list) and errors:
        raise AudioPipelineError(f"SoundMind ASR이 파일 처리 오류 {len(errors)}건을 반환했습니다.")
    results = job_result.get("results")
    if not isinstance(results, list) or len(results) != 1 or not isinstance(results[0], dict):
        raise AudioPipelineError("SoundMind ASR 응답의 result.results에 단일 파일 결과가 필요합니다.")

    result = results[0]
    text = result.get("text")
    if not isinstance(text, str) or not text.strip():
        raise AudioPipelineError("SoundMind ASR 응답의 result.results[0].text가 비어 있거나 문자열이 아닙니다.")
    normalized = {
        "text": text,
        "speech_segments": soundmind_intervals(result, "segments"),
        "language": result.get("language"),
        "stt_service": "soundmind-asr",
        "diarization": "unknown",
    }
    for source, target in (("duration", "duration_seconds"), ("rtf", "rtf")):
        value = result.get(source)
        if value is not None:
            normalized[target] = soundmind_number(value, f"result.results[0].{source}")
    if "words" in result:
        normalized["words"] = soundmind_intervals(result, "words")
    return normalized


def soundmind_response(response: requests.Response, expected_statuses: set[int]) -> dict:
    if response.status_code not in expected_statuses:
        raise AudioPipelineError(f"SoundMind ASR 요청 실패 (HTTP {response.status_code}).")
    try:
        payload = response.json()
    except ValueError as exc:
        raise AudioPipelineError("SoundMind ASR이 올바른 JSON을 반환하지 않았습니다.") from exc
    if not isinstance(payload, dict):
        raise AudioPipelineError("SoundMind ASR 응답이 JSON 객체가 아닙니다.")
    status = str(payload.get("status", "")).strip().lower()
    if status in {
        "failed", "failure", "error", "cancelled", "canceled", "expired", "timeout", "timed_out",
    }:
        raise AudioPipelineError(f"SoundMind ASR 작업 실패 (상태: {status}).")
    if payload.get("error"):
        raise AudioPipelineError("SoundMind ASR이 작업 오류를 반환했습니다.")
    return payload


def call_soundmind_stt(audio_path: Path, params: dict, verify_tls: bool | str) -> dict:
    api_key = os.getenv("STT_API_KEY", "").strip()
    if not api_key:
        raise AudioPipelineError("STT_API_KEY가 설정되지 않았습니다.")
    headers = {"X-API-Key": api_key}

    stage = "POST /v1/transcribe"
    try:
        with audio_path.open("rb") as audio_file:
            response = requests.post(
                f"{SOUNDMIND_ASR_URL}/v1/transcribe",
                headers=headers,
                data=params,
                files={"files": (audio_path.name, audio_file, "audio/wav")},
                timeout=STT_REQUEST_TIMEOUT,
                verify=verify_tls,
                allow_redirects=False,
            )
        payload = soundmind_response(response, {200, 201, 202})
        job_id = payload.get("job_id")
        if not isinstance(job_id, str) or not job_id.strip():
            raise AudioPipelineError("SoundMind ASR 응답에 유효한 job_id가 없습니다.")
        result_url = f"{SOUNDMIND_ASR_URL}/v1/jobs/{quote(job_id, safe='')}/result"
        stage = "GET /v1/jobs/{job_id}/result"
        deadline = time.monotonic() + STT_POLL_TIMEOUT
        while (remaining := deadline - time.monotonic()) > 0:
            response = requests.get(
                result_url,
                headers=headers,
                timeout=remaining,
                verify=verify_tls,
                allow_redirects=False,
            )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if response.status_code != 202:
                return normalize_soundmind_result(soundmind_response(response, {200}))
            time.sleep(min(STT_POLL_INTERVAL, remaining))
        raise AudioPipelineError("SoundMind ASR 결과 대기 시간이 초과되었습니다.")
    except requests.Timeout as exc:
        raise AudioPipelineError(f"{stage} 요청 시간이 초과되었습니다.") from exc
    except requests.RequestException as exc:
        raise AudioPipelineError(f"{stage} 연결 실패 ({type(exc).__name__}).") from exc
    except AudioPipelineError as exc:
        raise AudioPipelineError(f"{stage}: {exc}") from exc


def call_stt(
    audio_path: Path,
    *,
    timestamps: bool = True,
    enable_diarization: bool = True,
) -> dict:
    params = {
        "language": "ko",
        "silence_threshold": 800,
        "timestamps": str(timestamps).lower(),
        "enable_diarization": str(enable_diarization).lower(),
    }
    # 내부 CA 개발 환경에서는 TLS 검증을 끌 수 있습니다.
    # 운영 환경에서는 STT_CA_BUNDLE에 CA 인증서 경로를 지정합니다.
    ca_bundle = os.getenv("STT_CA_BUNDLE", "").strip()
    verify_tls: bool | str = ca_bundle or env_flag("STT_VERIFY_TLS", default=False)
    backend = os.getenv("STT_BACKEND", "soundmind").strip().lower()
    try:
        if backend == "soundmind":
            return call_soundmind_stt(audio_path, params, verify_tls)
        if backend == "runtime":
            return call_runtime_stt(audio_path, params, verify_tls)
        raise AudioPipelineError("STT_BACKEND는 soundmind 또는 runtime이어야 합니다.")
    except AudioPipelineError as exc:
        logger.error("STT 처리 실패: %s", exc)
        raise


def call_runtime_stt(audio_path: Path, params: dict, verify_tls: bool | str) -> dict:
    # 교수님이 제공한 Runtime REST API로 STT와 화자 분리를 함께 요청합니다.
    api_url = os.getenv("STT_API_URL", "").strip() or DEFAULT_STT_API_URL
    api_key = os.getenv("VOICEAI_API_KEY", "").strip()
    if not api_key:
        raise AudioPipelineError("VOICEAI_API_KEY가 설정되지 않았습니다.")

    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        with audio_path.open("rb") as audio_file:
            response = requests.post(
                api_url,
                headers=headers,
                params=params,
                files={"file": (audio_path.name, audio_file, "audio/wav")},
                timeout=STT_REQUEST_TIMEOUT,
                verify=verify_tls,
            )
    except requests.RequestException as exc:
        raise AudioPipelineError(f"Runtime STT 연결 실패 ({type(exc).__name__}).") from exc

    if response.status_code != 200:
        error_messages = {
            401: "STT API 키가 없거나 올바르지 않습니다.",
            402: "STT API 사용 예산을 초과했거나 승인이 필요합니다.",
            404: "계정에 luxops.stt 기능이 활성화되어 있지 않습니다.",
            422: "STT 서버가 음성 파일을 해석하지 못했습니다.",
        }
        message = error_messages.get(response.status_code, "STT API 호출에 실패했습니다.")
        raise AudioPipelineError(f"{message} HTTP {response.status_code}.")

    try:
        result = response.json()
    except ValueError as exc:
        raise AudioPipelineError("STT API가 JSON이 아닌 응답을 반환했습니다.") from exc

    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise AudioPipelineError("STT 응답에 text 필드가 없습니다.")
    return result


def format_speaker(value: object) -> str:
    # 숫자 화자 ID를 프로젝트에서 사용할 일정한 문자열로 바꿉니다.
    if value is None:
        return "UNKNOWN"
    if isinstance(value, int):
        return f"SPEAKER_{value:02d}"
    text = str(value).strip()
    if text.isdigit():
        return f"SPEAKER_{int(text):02d}"
    return text or "UNKNOWN"


def build_transcript(result: dict, original_filename: str | None) -> dict:
    # 화자 정보가 있는 speech_segments를 프로젝트 transcript 형식으로 변환합니다.
    source_segments = result.get("speech_segments") or result.get("segments") or []
    transcript_segments = []

    for index, segment in enumerate(source_segments, start=1):
        if not isinstance(segment, dict):
            continue

        text = str(segment.get("text", "")).strip()
        if not text:
            continue

        start = segment.get("start", segment.get("start_time", 0.0))
        end = segment.get("end", segment.get("end_time", 0.0))
        transcript_segments.append(
            {
                "id": index,
                "start": round(float(start or 0.0), 3),
                "end": round(float(end or 0.0), 3),
                "speaker": format_speaker(segment.get("speaker")),
                # 화자 분리는 아이와 보호자를 자동 판별하지는 않습니다.
                "role": "unknown",
                "text": text,
            }
        )

    # 구간이 비어 있어도 전체 인식 문장이 있으면 단일 구간으로 보존합니다.
    full_text = " ".join(str(result.get("text", "")).split())
    if not transcript_segments and full_text:
        transcript_segments.append(
            {
                "id": 1,
                "start": 0.0,
                "end": round(float(result.get("duration_seconds") or 0.0), 3),
                "speaker": "UNKNOWN",
                "role": "unknown",
                "text": full_text,
            }
        )

    if not full_text:
        full_text = " ".join(segment["text"] for segment in transcript_segments)
    if not full_text:
        raise AudioPipelineError("STT 인식 결과가 비어 있습니다.")

    transcript = {
        "schema_version": "1.0",
        "source_audio": original_filename,
        "text": full_text,
        "speakers": sorted({segment["speaker"] for segment in transcript_segments}),
        "segments": transcript_segments,
        "preprocessing": {
            "sample_rate": 16000,
            "channels": 1,
            "noise_reduction": "ffmpeg-afftdn-mild",
            "stt_service": result.get("stt_service", "luxops.stt"),
            "diarization": result.get("diarization", "runtime-api"),
            "language": result.get("language"),
            "duration_seconds": result.get("duration_seconds"),
            "rtf": result.get("rtf"),
        },
    }
    if result.get("stt_service") == "soundmind-asr" and "words" in result:
        transcript["words"] = result["words"]
    return transcript


def save_transcript(transcript: dict, destination: Path = TRANSCRIPT_PATH) -> None:
    # 임시 파일을 완성한 뒤 교체하여 저장 중 JSON이 깨지는 것을 방지합니다.
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(
                transcript,
                temporary_file,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )
            temporary_file.write("\n")
        temporary_path.replace(destination)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def process_uploaded_audio(upload: UploadFile) -> dict:
    # 업로드 → 잡음 제거 → STT·화자 분리 → transcript.json 저장 순서입니다.
    source_path = save_upload(upload)
    processed_path = preprocess_audio(source_path)
    stt_result = call_stt(processed_path)
    transcript = build_transcript(stt_result, upload.filename)
    save_transcript(transcript)
    return transcript

def process_preview_audio(upload: UploadFile) -> dict:
    # 아이 대사만 인식하고 기존 transcript.json은 변경하지 않습니다.
    source_path = save_upload(upload)
    processed_path = None

    try:
        processed_path = preprocess_audio(source_path)
        result = call_stt(
            processed_path,
            timestamps=False,
            enable_diarization=False,
        )
        text = result["text"].strip()

        if not text:
            raise AudioPipelineError("아이 대사를 인식하지 못했습니다.")

        return {"text": text}
    finally:
        source_path.unlink(missing_ok=True)
        if processed_path is not None:
            processed_path.unlink(missing_ok=True)
