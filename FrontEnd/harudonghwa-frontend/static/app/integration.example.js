/* 이 파일은 예시입니다. 실제 주소를 확인한 뒤 templates/index.html의 app.mjs보다 앞에서
   <script src="/static/app/integration.js"></script> 형태로 연결하세요.
   서버 비밀키는 프론트엔드 파일에 넣지 마세요. 기존 Python 파일은 이 전달물에서 변경하지 않았습니다. */
window.HARU_ADAPTERS = {
  async transcribe(file) {
    const form = new FormData();
    form.append('file', file);
    // TODO STT 담당 팀원: 팀 서버의 실제 주소와 파일 필드 이름으로 바꾸세요.
    const response = await fetch('/YOUR_STT_ENDPOINT', { method: 'POST', body: form });
    if (!response.ok) throw new Error('음성 인식에 실패했어요.');
    return (await response.json()).text;
  },
  async createStory(confirmedText) {
    // TODO 이야기 생성 담당 팀원: 보호자가 확인한 글을 받는 실제 API에 연결하세요.
    // 기존 POST /api/stories는 이 JSON 본문을 읽지 않으므로 그대로 쓰면 안 됩니다.
    // 생성 시작 후에는 기존 GET /api/stories/current 상태 형식을 유지하거나 api.mjs도 맞춰주세요.
    const response = await fetch('/YOUR_STORY_ENDPOINT', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: confirmedText })
    });
    if (!response.ok) throw new Error('동화 제작을 시작하지 못했어요.');
    return response.json();
  }
};
