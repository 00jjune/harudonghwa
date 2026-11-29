// 순수 변환 함수: 기존 main.py의 응답을 읽기 플레이어 형식으로 바꿉니다.
export function safeMedia(value) {
  if (typeof value !== 'string' || !value.trim()) return null;
  if (/^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(value)) return value;
  try { const u = new URL(value, 'http://localhost'); return ['http:', 'https:'].includes(u.protocol) ? value : null; } catch { return null; }
}
export function pipelineBook(state) {
  const story = state?.story;
  if (!story || !Array.isArray(story.scenes) || story.scenes.length !== 4) throw new Error('4쪽의 동화 데이터를 확인해주세요.');
  const scenes = [...story.scenes].sort((a,b)=>a.cut_number-b.cut_number);
  if (scenes.some((s,i)=>s.cut_number!==i+1 || typeof s.text!=='string')) throw new Error('페이지 순서와 본문을 확인해주세요.');
  return { title: story.title || '하루동화', demo: false, fullAudioUrl: safeMedia(state.audio_url), pages: scenes.map((scene,i)=>{
    const raw = Array.isArray(scene.audio_segments) && scene.audio_segments.length ? scene.audio_segments : Array.isArray(scene.lines) ? scene.lines : [{role:'narrator',speaker:scene.speaker,text:scene.text}];
    const segments = raw.filter(x=>typeof x.text==='string' && x.text.trim()).map(x=>({role:x.role==='protagonist'?'protagonist':'narrator',speaker:x.speaker||'',text:x.text,audioUrl:safeMedia(x.audio_url)}));
    return { imageUrl: safeMedia(state.image_urls?.[i]), imageAlt:`${i+1}쪽 삽화`, scene:`오늘의 이야기 ${i+1}`, narration: segments.filter(x=>x.role!=='protagonist').map(x=>x.text).join('\n'), dialogue:segments.filter(x=>x.role==='protagonist').map(x=>x.text).join('\n'), segments };
  }) };
}
export function demoBook(text) {
  // 샘플 모드는 생성형 AI를 실행하지 않습니다. 수정한 글을 순서대로 4쪽에 나눕니다.
  const sentences = text.match(/[^.!?。！？\n]+[.!?。！？]?/g)?.map(x=>x.trim()).filter(Boolean) || [];
  if (!sentences.length) throw new Error('이야기를 입력해주세요.');
  return {title:'우리 아이의 오늘 이야기',demo:true,pages:Array.from({length:4},(_,i)=>{
    const start=Math.floor(i*sentences.length/4),end=Math.floor((i+1)*sentences.length/4);
    const narration=sentences.slice(start,end).join(' ') || sentences[Math.min(i,sentences.length-1)];
    return {scene:`오늘의 이야기 ${i+1}`,narration,dialogue:'',imageUrl:'/static/app/demo-storyboard.png',panel:i,imageAlt:`샘플 삽화 ${i+1}`,segments:[{role:'narrator',speaker:'narrator',text:narration,audioUrl:null}]};
  })};
}
