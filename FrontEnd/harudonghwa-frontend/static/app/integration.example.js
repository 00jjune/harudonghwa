/* 선택 사항: api.mjs에 팀 API가 기본 연결되어 있어 이 파일을 추가로 로드할 필요는 없습니다.
   외부 서버나 별도 인증을 연결할 경우에만 HARU_ADAPTERS를 재정의하세요.
   transcribe(file): POST /api/transcripts, multipart의 audio 필드, 응답 {text}
   createStory(text): POST /api/stories, JSON {text}, 생성 시작 후 currentStory로 조회
   previewTranscription(file): POST /api/transcriptions/preview, audio 필드, 응답 {text}
   상태 조회: GET /api/stories/current (api.mjs)
   API 키는 프론트엔드에 넣지 않습니다. */
