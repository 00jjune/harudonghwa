# 하루동화 저장 및 다시 보기 API 안내

동화 목록을 불러오고 선택한 동화를 기존 읽기 화면에서 열거나 삭제할 때 사용하는 API입니다. 모든 접속자가 같은 목록을 조회합니다. 세 요청 모두 로그인과 요청 본문 없이 호출합니다. 아래 JSON은 로컬 테스트 응답 예시이며, team1에서는 새 백엔드 배포 후 호출할 수 있습니다.

## 저장된 동화 목록

`GET /api/stories/saved`

HTTP `200`으로 최신순 배열을 반환합니다. 저장된 동화가 없으면 `[]`를 반환합니다.

```json
[
  {
    "id": "4a9f798b37ce48c985d4deaf14f8605b",
    "title": "Story 6",
    "created_at": "2026-12-04T02:57:58.887915+00:00",
    "cover_image_url": "/static/images/4a9f798b37ce48c985d4deaf14f8605b/cut_1_shared.png"
  }
]
```

| 필드 | 의미 |
| --- | --- |
| `id` | 상세 조회에 사용하는 동화 고유 ID |
| `title` | 목록에 표시하는 제목 |
| `created_at` | UTC 기준 ISO 8601 저장 시각 |
| `cover_image_url` | 첫 번째 컷의 그림 주소. 목록 카드의 이미지에 사용 |

## 저장된 동화 상세

`GET /api/stories/saved/{story_id}`

목록의 `id`를 경로에 넣어 호출합니다. HTTP `200`으로 동화 한 편을 반환합니다.

```json
{
  "id": "4a9f798b37ce48c985d4deaf14f8605b",
  "title": "Story 6",
  "created_at": "2026-12-04T02:57:58.887915+00:00",
  "story": {
    "title": "Story 6",
    "scenes": [
      {
        "cut_number": 1,
        "speaker": "Narrator",
        "text": "Page 1.",
        "audio_segments": [
          {
            "speaker": "Narrator",
            "role": "narrator",
            "text": "Page 1.",
            "audio_url": "/static/audio/4a9f798b37ce48c985d4deaf14f8605b/line_1.mp3"
          }
        ]
      },
      {
        "cut_number": 2,
        "speaker": "Narrator",
        "text": "Page 2.",
        "audio_segments": [
          {
            "speaker": "Narrator",
            "role": "narrator",
            "text": "Page 2.",
            "audio_url": "/static/audio/4a9f798b37ce48c985d4deaf14f8605b/line_2.mp3"
          }
        ]
      },
      {
        "cut_number": 3,
        "speaker": "Narrator",
        "text": "Page 3.",
        "audio_segments": [
          {
            "speaker": "Narrator",
            "role": "narrator",
            "text": "Page 3.",
            "audio_url": "/static/audio/4a9f798b37ce48c985d4deaf14f8605b/line_3.mp3"
          }
        ]
      },
      {
        "cut_number": 4,
        "speaker": "Narrator",
        "text": "Page 4.",
        "audio_segments": [
          {
            "speaker": "Narrator",
            "role": "narrator",
            "text": "Page 4.",
            "audio_url": "/static/audio/4a9f798b37ce48c985d4deaf14f8605b/line_4.mp3"
          }
        ]
      }
    ]
  },
  "image_urls": [
    "/static/images/4a9f798b37ce48c985d4deaf14f8605b/cut_1_shared.png",
    "/static/images/4a9f798b37ce48c985d4deaf14f8605b/cut_2_shared.png",
    "/static/images/4a9f798b37ce48c985d4deaf14f8605b/cut_3_shared.png",
    "/static/images/4a9f798b37ce48c985d4deaf14f8605b/cut_4_shared.png"
  ],
  "audio_url": "/static/audio/4a9f798b37ce48c985d4deaf14f8605b/full_story_shared.mp3"
}
```

| 필드 | 의미 |
| --- | --- |
| `id` | 동화 고유 ID |
| `title` | 읽기 화면에 표시하는 제목 |
| `created_at` | UTC 기준 ISO 8601 저장 시각 |
| `story` | 기존 읽기 화면의 대본 객체. `story.scenes`에 4컷이 들어 있음 |
| `image_urls` | 1~4컷 순서의 그림 URL 4개 |
| `audio_url` | 전체 동화 낭독 URL |

## 읽기 화면 연동

1. 목록 카드의 `<img src>`에 `cover_image_url`을 넣고, 카드를 선택하면 해당 `id`로 상세 조회를 호출합니다.
2. 상세 응답 객체를 기존 `pipelineBook(detail)`에 전달할 수 있습니다. 화면에서 직접 연결할 경우 `image_urls[scene.cut_number - 1]`을 해당 컷의 이미지로 사용합니다.
3. 전체 낭독은 `audio_url`을 `<audio src>`에 넣어 재생합니다. 대사별로 재생할 때는 `story.scenes[].audio_segments[].audio_url`을 사용합니다.

미디어 주소는 API 서버의 루트 기준 경로입니다. 프론트엔드와 API가 같은 출처라면 그대로 사용합니다. 출처가 다르면 `new URL(mediaUrl, apiOrigin).href`로 API 서버 기준의 전체 주소를 만듭니다.

## 동화를 찾을 수 없는 경우

없는 ID나 형식이 잘못된 ID를 요청하면 HTTP `404`를 반환합니다.

```json
{"detail": "저장된 동화를 찾을 수 없습니다."}
```

상세 조회에서 `response.status === 404`를 확인하고, 안내를 표시한 뒤 목록으로 돌아갈 수 있게 처리합니다.

## 저장된 동화 삭제

`DELETE /api/stories/saved/{story_id}`

목록의 `id`를 경로에 넣어 요청합니다. 삭제에 성공하면 HTTP `204`와 빈 응답 본문을 반환합니다. 이후 목록을 다시 조회하면 삭제한 동화가 빠져 있습니다. 삭제된 동화의 상세 조회와 전용 그림·음성 URL도 더 이상 제공되지 않습니다.

없는 ID나 형식이 잘못된 ID는 HTTP `404`와 `{"detail": "저장된 동화를 찾을 수 없습니다."}`를 반환합니다. 이 API에는 로그인 확인이 없으므로 접속자 누구나 저장된 동화를 삭제할 수 있습니다. 화면에서는 삭제 버튼을 누른 사용자에게 대상 동화를 확인한 뒤 요청을 보내는 방식이 적합합니다.
