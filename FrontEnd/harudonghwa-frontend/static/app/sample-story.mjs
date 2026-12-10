// story.json의 장면별 글만 읽습니다. 요약 text와 lines를 중복해서 붙이지 않습니다.
export function sampleStoryText(story) {
  if (!story || !Array.isArray(story.scenes) || !story.scenes.length) {
    throw new Error('샘플 이야기의 장면을 확인해주세요.');
  }
  const scenes = story.scenes.map(scene => {
    if (!scene || typeof scene !== 'object') throw new Error('샘플 이야기의 장면을 확인해주세요.');
    const lines = Array.isArray(scene.lines) ? scene.lines : [];
    const texts = lines.filter(line => typeof line?.text === 'string' && line.text.trim()).map(line => line.text.trim());
    if (texts.length) return texts.join('\n');
    if (typeof scene.text === 'string' && scene.text.trim()) return scene.text.trim();
    throw new Error('샘플 이야기에 내용이 없습니다.');
  });
  const text = scenes.join('\n\n');
  if (text.length > 12000) throw new Error('샘플 이야기는 12,000자 이하여야 합니다.');
  return text;
}
