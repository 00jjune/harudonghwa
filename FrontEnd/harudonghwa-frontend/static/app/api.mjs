import {sampleStoryText} from './sample-story.mjs?v=20261210-sample-1';
// 같은 서버의 API를 사용합니다. 백엔드 파일과 비밀키는 이 프론트에서 변경하지 않습니다.
// 선택 사항: 다른 서버 연결이 필요하면 window.HARU_ADAPTERS로 함수를 주입할 수 있습니다.
export class ApiError extends Error {
  constructor(message,status){super(message);this.name='ApiError';this.status=status;}
}
async function request(url, options = {}) {
  let response;
  try { response = await fetch(url, { ...options, cache: 'no-store' }); }
  catch { throw new ApiError('연결하지 못했어요. 잠시 후 다시 시도해주세요.',0); }
  // 삭제 성공 응답에는 JSON 본문이 없습니다.
  if (response.status === 204) return null;
  let data;
  try { data = await response.json(); }
  catch { throw new ApiError('응답을 확인하지 못했어요. 잠시 후 다시 시도해주세요.',response.status); }
  if (!response.ok) throw new ApiError(typeof data.detail === 'string' ? data.detail : '요청을 완료하지 못했어요. 다시 시도해주세요.',response.status);
  return data;
}
function recognizedText(value) {
  const text = typeof value === 'string' ? value : value?.text;
  if (typeof text !== 'string' || !text.trim()) throw new Error('말한 내용을 찾지 못했어요. 녹음 내용을 확인하고 다시 시도해주세요.');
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

export async function listSavedStories(){
  const data=typeof window.HARU_ADAPTERS?.listSavedStories==='function'
    ? await window.HARU_ADAPTERS.listSavedStories():await request('/api/stories/saved');
  if(!Array.isArray(data))throw new ApiError('동화 목록의 형식을 확인하지 못했어요.',200);
  return data;
}
function savedPath(id){
  if(typeof id!=='string'||!id.trim())throw new ApiError('동화를 찾을 수 없어요.',404);
  return '/api/stories/saved/'+encodeURIComponent(id);
}
export async function getSavedStory(id){
  const path=savedPath(id);
  return typeof window.HARU_ADAPTERS?.getSavedStory==='function'
    ? window.HARU_ADAPTERS.getSavedStory(id):request(path);
}
export async function deleteSavedStory(id){
  const path=savedPath(id);
  return typeof window.HARU_ADAPTERS?.deleteSavedStory==='function'
    ? window.HARU_ADAPTERS.deleteSavedStory(id):request(path,{method:'DELETE'});
}

// 팀 샘플은 정적 파일로 제공하므로 STT 서버가 꺼져 있어도 읽을 수 있습니다.
export async function loadTeamSampleText() {
  const transcript = await request(
    new URL('./sample-transcript.json', import.meta.url)
  );
  return recognizedText(transcript);
}
