/* 개발 연결 1: 생성된 책을 아래 형식으로 넣으세요.
   pages의 길이만큼 자동으로 페이지를 만들며 4쪽 이외 분량도 지원합니다.
   실제 그림은 imageUrl로 지정하세요. panel은 현재 샘플 합본 그림을 자르는 용도이므로 삭제하세요.
   narrationAudioUrl, dialogueAudioUrl에 팀 TTS 결과 파일 URL을 넣으면 실제 오디오 재생바가 연결됩니다. */
window.HARU_BOOK={title:'공을 찾아준 친구',childName:'준이',meta:'준이의 하루 · 놀이터 이야기',pages:[
 {scene:'데굴데굴 굴러간 공',narration:'놀이터에서 공이 데굴데굴 굴러갔어요.\n준이는 멀어지는 공을 바라보았지요.',dialogue:'앗, 내 공!',imageUrl:'storyboard.png',panel:0,imageAlt:'숲속 놀이터에서 공이 굴러가는 것을 바라보는 준이',narrationAudioUrl:null,dialogueAudioUrl:null},
 {scene:'공을 찾아준 친구',narration:'나무 옆에 멈춘 공을 민지가 찾았어요.\n민지는 공을 두 손으로 집어 들었지요.',dialogue:'민지야, 공을 찾았구나!',imageUrl:'storyboard.png',panel:1,imageAlt:'나무 옆에서 노란 공을 찾은 민지',narrationAudioUrl:null,dialogueAudioUrl:null},
 {scene:'고마운 마음을 전해요',narration:'민지가 공을 찾아 건네주었어요.\n준이는 민지를 보며 활짝 웃었지요.',dialogue:'고마워, 민지야!',imageUrl:'storyboard.png',panel:2,imageAlt:'민지가 준이에게 공을 건네주는 모습',narrationAudioUrl:null,dialogueAudioUrl:null},
 {scene:'함께라서 즐거운 하루',narration:'준이와 민지는 함께 공을 가지고 놀았어요.\n오늘의 이야기에 친구의 웃음이 담겼지요.',dialogue:'우리 같이 놀자!',imageUrl:'storyboard.png',panel:3,imageAlt:'준이와 민지가 숲속 놀이터에서 함께 공놀이하는 모습',narrationAudioUrl:null,dialogueAudioUrl:null}
]};
/* 개발 연결 2: 팀원의 STT 함수를 넣습니다. API 키는 브라우저 코드에 넣지 마세요.
 window.HARU_TRANSCRIBE = async function(blob, { mimeType, expectedText }) {
   const form = new FormData(); form.append('audio', blob, 'speech.webm');
   const response = await fetch('/api/transcribe', { method:'POST', body:form });
   if (!response.ok) throw new Error('인식 요청 실패');
   return (await response.json()).text; // 들은 문장 문자열 반환, 읽기 정확도 채점은 별도 구현
 };
 개발 연결 3: window.HARU_ON_EXIT = () => { ...이전 화면으로 이동... };
 개발 연결 4: 실행 중 생성 결과로 교체하려면 window.haruReader.loadBook(bookData)를 호출하세요. */
