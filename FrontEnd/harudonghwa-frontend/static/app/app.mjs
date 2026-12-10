import * as api from './api.mjs?v=20261210-sample-1';
import {pipelineBook,safeMedia} from './book-adapter.mjs?v=20261209-cream-rose-1';
import {Reader} from './reader.mjs?v=20261210-single-player-1';
import {SavedLibrary} from './library.mjs?v=20261209-cream-rose-1';
const $=id=>document.getElementById(id),views=['home','library','record','review','generating','complete','reader'];
let view='home',currentBook=null,jobVersion=0,captureVersion=0,captureState='ready',inputSource='record',recorder=null,stream=null,recordedFile=null,audioUrl=null,time=0,started=0,timer=null;
let navigationTarget='record',readerOrigin='complete',usingTeamSample=false;
const clock=n=>`${String(Math.floor(n/60)).padStart(2,'0')}:${String(Math.floor(n%60)).padStart(2,'0')}`;
function show(name){view=name;$('view-home').parentElement.classList.toggle('home-active',name==='home');for(const v of views)$(`view-${v}`).hidden=v!==name;$('steps').hidden=['home','library','reader'].includes(name);$('nav-library').setAttribute('aria-current',name==='library'?'page':'false');$('nav-create').setAttribute('aria-current',['record','review','generating','complete'].includes(name)?'page':'false');document.querySelectorAll('[data-step]').forEach(n=>n.classList.toggle('active',n.dataset.step===(['complete','reader'].includes(name)?'generating':name)));$('recorded-audio').pause();$('review-audio').pause();window.scrollTo({top:0,behavior:'auto'});}
function toast(text){$('toast').textContent=text;$('toast').hidden=false;setTimeout(()=>$('toast').hidden=true,4500);}
function message(id,text,allowSample=false){$(id).textContent=text;$(id).hidden=!text;if(id==='capture-error'){$('capture-recovery').hidden=!text;$('capture-retry').textContent=recordedFile?'다시 시도':'다시 녹음하기';$('load-team-sample').hidden=!(text&&allowSample&&recordedFile);}}
function textChanged(){$('char-count').textContent=`${$('transcript').value.length.toLocaleString()} / 12,000`;$('create-story').disabled=!$('transcript').value.trim();}
function stopTracks(){stream?.getTracks().forEach(t=>t.stop());stream=null;clearInterval(timer);timer=null;}
function discardCapture(){usingTeamSample=false;$('load-team-sample').hidden=true;captureVersion++;if(recorder&&['recording','paused'].includes(recorder.state)){recorder.onstop=null;recorder.stop();}stopTracks();recorder=null;recordedFile=null;if(audioUrl)URL.revokeObjectURL(audioUrl);audioUrl=null;for(const id of ['recorded-audio','review-audio']){$(id).pause();$(id).removeAttribute('src');}time=0;$('recorded-audio').onloadedmetadata=null;captureState='ready';captureUI();}
function captureUI(){
  const choosing=captureState==='ready',recording=['recording','paused'].includes(captureState),processing=captureState==='processing';
  $('view-record').dataset.choosing=String(choosing);$('input-choices').hidden=!choosing;$('capture-panel').hidden=choosing;$('capture-panel').dataset.source=inputSource;$('capture-panel').dataset.state=captureState;
  $('timer').textContent=clock(time);$('timer').hidden=inputSource==='file'&&!time;
  $('wave').hidden=!recording;$('wave').classList.toggle('paused',captureState==='paused');
  $('mic-orb').classList.toggle('recording',captureState==='recording');$('mic-orb').hidden=inputSource==='file';
  $('capture-source').textContent=inputSource==='file'?'파일로 불러온 이야기':'지금 녹음한 이야기';
  $('selected-file').hidden=!recordedFile;$('selected-file').textContent=recordedFile?(inputSource==='file'?recordedFile.name:'오늘 녹음한 이야기'):'';
  $('prompts').hidden=!choosing;$('recording-guidance').hidden=!choosing;$('file-help').hidden=!choosing;
  $('record-title').textContent=choosing?'아이의 이야기를 들려주세요':processing?'이야기를 글로 옮기고 있어요':recording?'편하게 이야기를 들려주세요':'녹음한 내용을 확인해주세요';
  $('capture-description').textContent=choosing?'아이와 나눈 이야기를, 오래 간직할 동화로 남겨보세요.':recording?'아이의 이야기를 다 들었다면 녹음 완료를 눌러주세요.':'선택한 음성이 맞는지 확인해주세요.';
  $('audio-replay').hidden=!['recorded','processing'].includes(captureState);$('audio-next-hint').hidden=!['recorded','processing'].includes(captureState);$('recorded-audio').hidden=!['recorded','processing'].includes(captureState);
  $('pause-record').hidden=!recording;$('record-action').disabled=processing;
  $('record-action').textContent={ready:'녹음 시작',recording:'녹음 완료',paused:'녹음 완료',recorded:'내용 확인하기',processing:'글로 옮기는 중…'}[captureState];
  $('pause-record').textContent=captureState==='paused'?'녹음 이어하기':'잠시 멈추기';
  $('change-source').disabled=processing;$('change-source').hidden=choosing;
  $('capture-status').textContent={ready:'입력 방법을 선택해주세요.',recording:'녹음 중 · 아이의 목소리를 담고 있어요',paused:'녹음을 잠시 멈췄어요.',recorded:inputSource==='file'?'음성 파일을 불러왔어요. 내용을 다시 들어보세요.':'녹음이 완료됐어요. 다시 들어볼 수 있어요.',processing:'음성을 글로 옮기고 있어요. 잠시만 기다려주세요.'}[captureState];
}
async function startCapture(){if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){message('capture-error','이 브라우저에서는 녹음을 사용할 수 없어요. 녹음 파일을 가져와주세요.');return;}discardCapture();inputSource='record';const own=++captureVersion;message('capture-error','');try{const s=await navigator.mediaDevices.getUserMedia({audio:true});if(own!==captureVersion){s.getTracks().forEach(t=>t.stop());return;}stream=s;const chunks=[];recorder=new MediaRecorder(s);const r=recorder;r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};r.onstop=()=>{stopTracks();if(own!==captureVersion)return;const mime=r.mimeType||'audio/webm',ext=mime.includes('mp4')?'m4a':mime.includes('ogg')?'ogg':'webm';recordedFile=new File(chunks,`recording.${ext}`,{type:mime});if(recordedFile.size>20*1024*1024){discardCapture();message('capture-error','파일이 20MB를 넘었어요. 조금 짧게 녹음해주세요.');return;}audioUrl=URL.createObjectURL(recordedFile);$('recorded-audio').src=audioUrl;$('review-audio').src=audioUrl;captureState='recorded';captureUI();};r.start();time=0;started=performance.now();captureState='recording';timer=setInterval(()=>{if(captureState==='recording')$('timer').textContent=clock(time+(performance.now()-started)/1000);},250);captureUI();}catch{stopTracks();captureState='ready';captureUI();message('capture-error','녹음하려면 마이크 사용을 허용해주세요.');}}
async function toTranscript(){if(!recordedFile)return;message('capture-error','');const own=++captureVersion;captureState='processing';captureUI();try{const text=await api.transcribe(recordedFile);if(own!==captureVersion)return;usingTeamSample=false;$('transcript').value=text;$('transcript-source').textContent=(inputSource==='file'?'불러온 음성 파일':'직접 녹음한 이야기')+'의 인식 결과 · 이름과 사건을 확인해주세요.';message('review-message','');openReview();}catch(e){if(own!==captureVersion)return;message('capture-error','녹음 내용을 글로 옮기지 못했어요.',true);}finally{if(own===captureVersion){captureState='recorded';captureUI();}}}
function openReview(){$('review-audio-wrap').hidden=usingTeamSample||!audioUrl;$('transcript-label').textContent=usingTeamSample?'이야기':'인식된 이야기';textChanged();show('review');$('transcript').focus();}
$('start-record').onclick=()=>startCapture();
$('change-source').onclick=()=>{if(captureState==='processing')return;discardCapture();message('capture-error','');};
$('record-action').onclick=()=>{if(captureState==='ready')startCapture();else if(['recording','paused'].includes(captureState)){if(captureState==='recording')time+=(performance.now()-started)/1000;recorder.stop();}else if(captureState==='recorded')toTranscript();};
$('pause-record').onclick=()=>{if(captureState==='recorded'){discardCapture();return;}if(captureState==='recording'){time+=(performance.now()-started)/1000;recorder.pause();captureState='paused';}else if(captureState==='paused'){recorder.resume();started=performance.now();captureState='recording';}captureUI();};
$('choose-file').onclick=()=>$('audio-file').click();$('audio-file').onchange=e=>{const f=e.target.files?.[0];if(!f)return;if(!f.size||f.size>20*1024*1024){message('capture-error','20MB 이하의 음성 파일을 선택해주세요.');e.target.value='';return;}if(!/\.(wav|mp3|m4a|webm|ogg|mp4|flac|aac)$/i.test(f.name)){message('capture-error','이 파일 형식은 지원하지 않아요.');e.target.value='';return;}discardCapture();inputSource='file';recordedFile=f;audioUrl=URL.createObjectURL(f);$('recorded-audio').src=$('review-audio').src=audioUrl;captureState='recorded';message('capture-error','');$('recorded-audio').onloadedmetadata=()=>{time=Number.isFinite($('recorded-audio').duration)?$('recorded-audio').duration:0;captureUI();};captureUI();e.target.value='';};
$('transcript').oninput=textChanged;
function isGenerating(){return view==='generating'&&$('generation-recovery').hidden;}
function navigate(target){
  if(isGenerating()){toast('동화를 만들고 있어요. 완성되면 이동할 수 있어요.');return;}
  if(target==='record'&&view==='record')return;
  if(['record','review'].includes(view)&&(recordedFile||$('transcript').value.trim()||['recording','paused','processing'].includes(captureState))){navigationTarget=target;$('discard-dialog').showModal();return;}
  finishNavigation(target);
}
function finishNavigation(target){
  jobVersion++;library.cancelOpen();reader.stop();reader.endRecording();$('original-full-audio').pause();
  discardCapture();$('transcript').value='';currentBook=null;message('review-message','');message('capture-error','');
  show(target);
  if(target==='library'){library.load('library');$('library-title').focus();}
  if(target==='home'){library.load('home');}
}
function requestReset(){navigate('record');}
$('rerecord').onclick=$('new-story').onclick=requestReset;
$('cancel-discard').onclick=()=>$('discard-dialog').close();
$('confirm-discard').onclick=()=>{$('discard-dialog').close();finishNavigation(navigationTarget);};
$('create-story').onclick=()=>{if($('transcript').value.trim())$('confirm-dialog').showModal();};$('cancel-create').onclick=()=>$('confirm-dialog').close();$('confirm-create').onclick=()=>{$('confirm-dialog').close();if(view!=='generating')generate();};$('back-review').onclick=()=>show('review');$('retry-generate').onclick=()=>generate();
$('capture-retry').onclick=()=>{message('capture-error','');if(recordedFile)toTranscript();else startCapture();};$('capture-other-file').onclick=()=>$('audio-file').click();

async function loadTeamSample() {
  const button = $('load-team-sample');
  if (button.disabled || button.hidden || !recordedFile || view !== 'record') return;
  const own = ++captureVersion;
  button.disabled = true;
  button.textContent = '샘플 불러오는 중…';
  try {
    const text = await api.loadTeamSampleText();
    if (own !== captureVersion || view !== 'record') return;
    usingTeamSample = true;
    $('transcript').value = text;
    $('transcript-source').textContent = '팀 샘플';
    message('capture-error', '');
    message('review-message', '');
    openReview();
  } catch (error) {
    if (own === captureVersion && view === 'record') message('capture-error', '샘플을 불러오지 못했어요. 다시 시도해주세요.', true);
  } finally {
    button.disabled = false;
    button.textContent = '팀 샘플 전사 불러오기';
  }
}
$('load-team-sample').onclick = loadTeamSample;

const stages=['generating_story','generating_audio','generating_images'];function generationStart(){show('generating');$('generation-title').textContent='동화를 만들고 있어요';$('generation-note').textContent='창을 열어둔 채 조금만 기다려주세요.';message('generation-error','');$('generation-recovery').hidden=true;$('image-slots').replaceChildren(...Array.from({length:4},(_,i)=>{const slot=document.createElement('div');slot.className='image-slot';slot.textContent=`${i+1}쪽`;return slot;}));}
function stage(s){const active=stages.indexOf(s);document.querySelectorAll('#generation-steps li').forEach((n,i)=>{n.classList.toggle('current',i===active);n.classList.toggle('done',i<active);n.querySelector('em').textContent=i<active?'완료':i===active?'진행 중':'대기';});$('generation-description').textContent=s==='generating_images'?'장면마다 그림을 만들고 있어요. 조금 오래 걸릴 수 있어요.':s==='generating_audio'?'이야기를 읽어줄 목소리를 준비하고 있어요.':'확인한 이야기를 네 장면으로 구성하고 있어요.';}
function imageSlots(urls,atlas=false){$('image-slots').replaceChildren(...Array.from({length:4},(_,i)=>{const slot=document.createElement('div');slot.className='image-slot';const url=safeMedia(urls?.[i]);if(url){const img=document.createElement('img');img.src=url;img.alt=`${i+1}쪽 생성된 그림`;img.onerror=()=>{slot.textContent=`${i+1}쪽 그림 대기`;};if(atlas){slot.style.position='relative';Object.assign(img.style,{position:'absolute',width:'200%',height:'200%',left:`-${(i%2)*100}%`,top:`-${Math.floor(i/2)*100}%`});}slot.append(img);}else slot.textContent=`${i+1}쪽`;return slot;}));}
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function generate(){
  const text=$('transcript').value.trim();
  if(!text)return;
  const own=++jobVersion;
  generationStart();stage('generating_story');
  try{await api.createStory(text);if(own===jobVersion)await poll(own);}
  catch(e){if(own!==jobVersion)return;show('review');message('review-message','동화 제작을 시작하지 못했어요. 다시 시도해주세요.');}
}
function generationStopped(text,resume=false){
 $('generation-title').textContent=resume?'제작 상태 확인이 필요해요':'동화 제작이 멈췄어요';
 $('generation-description').textContent=resume?'결과를 다시 불러와 진행 상황을 확인해주세요.':'확인한 글은 그대로 남아 있어요.';
 $('generation-note').textContent='';
 document.querySelectorAll('#generation-steps li').forEach(n=>{if(n.classList.contains('current')){n.classList.remove('current');n.querySelector('em').textContent=resume?'확인 필요':'중단';}});
 message('generation-error',text);$('generation-recovery').hidden=false;
 $('retry-generate').textContent=resume?'결과 다시 불러오기':'다시 만들기';
 $('retry-generate').onclick=resume?()=>{message('generation-error','');$('generation-recovery').hidden=true;poll(++jobVersion);}:()=>generate();
}
async function poll(own){for(;;){if(own!==jobVersion)return;let state;try{state=await api.currentStory();}catch{generationStopped('제작 상태를 불러오지 못했어요.',true);return;}if(own!==jobVersion)return;if(state.status==='failed'){generationStopped('동화 제작이 중단됐어요.');return;}if(['completed','partial'].includes(state.status)){currentBook=pipelineBook(state);complete(state.status==='partial');return;}if(state.status==='idle'){generationStopped('진행 중인 동화가 없어요.');return;}stage(state.status);if(Array.isArray(state.image_urls))imageSlots(state.image_urls);$('image-count').textContent=`삽화 ${state.image_urls?.filter(Boolean).length||0} / 4쪽 준비`;await delay(1400);}}
function complete(partial=false){$('complete-book-title').textContent=currentBook.title;$('complete-description').textContent='아이의 하루를 그림과 목소리로 만나보세요.';const p=currentBook.pages.find(x=>x.imageUrl);$('cover-image').hidden=!p;if(p){$('cover-image').src=p.imageUrl;if(Number.isInteger(p.panel)){Object.assign($('cover-image').style,{position:'absolute',width:'200%',height:'200%',left:'0',top:'0'});}else $('cover-image').style.cssText='';}message('partial-message',partial?'아직 완성되지 않은 그림이 있어요. 이야기는 읽을 수 있어요.':'');show('complete');}
const reader=new Reader(()=>{show(readerOrigin);if(readerOrigin==='library')$('library-title').focus();});$('open-reader').onclick=()=>{if(currentBook){readerOrigin='complete';reader.load(currentBook);show('reader');}};
$('help').onclick=()=>$('help-dialog').showModal();$('close-help').onclick=()=>$('help-dialog').close();$('logo').onclick=e=>{e.preventDefault();navigate('home');};
window.addEventListener('pagehide',()=>{jobVersion++;captureVersion++;if(recorder&&['recording','paused'].includes(recorder.state)){recorder.onstop=null;recorder.stop();}stopTracks();reader.stop();reader.endRecording();if(audioUrl)URL.revokeObjectURL(audioUrl);});
const library=new SavedLibrary({
 onOpen(detail){
   const book=pipelineBook(detail);book.title=detail.title||book.title;
   currentBook=book;readerOrigin='library';reader.load(book);show('reader');
 },
 onCreate:()=>navigate('record'),onNotice:toast
});
$('nav-create').onclick=()=>navigate('record');$('nav-library').onclick=()=>navigate('library');
$('complete-library').onclick=()=>navigate('library');
document.querySelectorAll('[data-create]').forEach(b=>b.onclick=()=>navigate('record'));
document.querySelectorAll('[data-library]').forEach(b=>b.onclick=()=>navigate('library'));
document.querySelectorAll('[data-home-section]').forEach(b=>b.onclick=()=>{
  if(isGenerating()){toast('동화를 만들고 있어요. 완성되면 이동할 수 있어요.');return;}
  if(view!=='home')navigate('home');
  if(view==='home')$(b.dataset.homeSection).scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});
});
captureUI();show('home');library.load('home');
