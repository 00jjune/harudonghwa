// 프론트엔드 연결 지점. 원본 Python 파일은 수정하지 않습니다.
// 팀원이 window.HARU_ADAPTERS = { transcribe(file), createStory(text) }를 주입하거나
// 이 모듈의 두 함수만 실제 서버 형식에 맞춰 교체하면 됩니다.
async function request(url, options={}) {
  const response=await fetch(url,{...options,cache:'no-store'});
  let data;try{data=await response.json();}catch{throw new Error('서버 응답을 확인하지 못했어요.');}
  if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'요청을 완료하지 못했어요.');
  return data;
}
export async function transcribe(file){
  if(typeof window.HARU_ADAPTERS?.transcribe==='function'){
    const value=await window.HARU_ADAPTERS.transcribe(file);
    const text=typeof value==='string'?value:value?.text;
    if(typeof text!=='string'||!text.trim())throw new Error('음성을 확인하지 못했어요. 다시 시도하거나 직접 입력해주세요.');
    return text.trim();
  }
  throw new Error('음성을 글로 바꾸는 연결이 아직 준비되지 않았어요. 직접 입력으로 계속할 수 있어요.');
}
export async function createStory(text){
  if(typeof window.HARU_ADAPTERS?.createStory==='function')return window.HARU_ADAPTERS.createStory(text);
  // 원본 POST /api/stories는 본문을 받지 않고 서버 transcript.json을 읽습니다.
  // 여기서 수정한 글을 POST했다고 가정하면 다른 이야기로 생성될 수 있어 자동 연결하지 않습니다.
  throw new Error('확인한 글을 동화 제작으로 보내는 연결이 아직 준비되지 않았어요. 샘플 미리보기는 사용할 수 있어요.');
}
export const currentStory=()=>request('/api/stories/current');
// 팀의 기존 동작을 그대로 시험할 때만 명시적으로 호출합니다. 입력한 글은 사용하지 않습니다.
export const startServerSample=()=>request('/api/stories',{method:'POST'});
export async function sampleTranscript(){const d=await request('/static/app/team-transcript.json');return d.text;}
