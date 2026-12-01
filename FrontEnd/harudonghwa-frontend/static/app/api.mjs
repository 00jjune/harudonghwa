// 같은 서버의 API를 사용합니다. 백엔드 파일과 비밀키는 이 프론트에서 변경하지 않습니다.
// 선택 사항: 다른 서버 연결이 필요하면 window.HARU_ADAPTERS로 함수를 주입할 수 있습니다.
async function request(url, options = {}) {
  const response = await fetch(url, { ...options, cache: 'no-store' });
  let data;
  try { data = await response.json(); }
  catch { throw new Error('서버 응답을 확인하지 못했어요. 잠시 후 다시 시도해주세요.'); }
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '요청을 완료하지 못했어요. 음성 파일과 서버 연결을 확인해주세요.');
  return data;
}
function recognizedText(value) {
  const text = typeof value === 'string' ? value : value?.text;
  if (typeof text !== 'string' || !text.trim()) throw new Error('말한 내용을 찾지 못했어요. 다시 시도하거나 직접 입력해주세요.');
  return text.trim();
}
async function uploadAudio(url, file) {
  const form = new FormData();
  form.append('audio', file, file.name || 'recording.webm');
  // Content-Type은 브라우저가 multipart 경계값과 함께 설정합니다.
  return recognizedText(await request(url, { method: 'POST', body: form }));
}
export async function transcribe(file) {
  if (typeof window.HARU_ADAPTERS?.transcribe === 'function') return recognizedText(await window.HARU_ADAPTERS.transcribe(file));
  return uploadAudio('/api/transcripts', file);
}
export async function previewTranscription(file) {
  if (typeof window.HARU_ADAPTERS?.previewTranscription === 'function') return recognizedText(await window.HARU_ADAPTERS.previewTranscription(file));
  return uploadAudio('/api/transcriptions/preview', file);
}
export async function createStory(text) {
  const confirmedText = text.trim();
  if (!confirmedText) throw new Error('동화로 만들 이야기를 입력해주세요.');
  if (typeof window.HARU_ADAPTERS?.createStory === 'function') return window.HARU_ADAPTERS.createStory(confirmedText);
  return request('/api/stories', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: confirmedText }) });
}
export const currentStory = () => request('/api/stories/current');
export async function sampleTranscript() { return recognizedText(await request('/static/app/team-transcript.json')); }
