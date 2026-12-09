import * as api from './api.mjs?v=20261209-cream-rose-1';
import {safeMedia} from './book-adapter.mjs?v=20261209-cream-rose-1';
const $=id=>document.getElementById(id);
export function savedDate(value){
  if(typeof value!=='string'||!value.trim())return '';
  const date=new Date(value);
  return Number.isNaN(date.getTime())?'':new Intl.DateTimeFormat('ko-KR',{year:'numeric',month:'2-digit',day:'2-digit'}).format(date);
}
export class SavedLibrary{
  constructor({onOpen,onCreate,onNotice}){
    this.onOpen=onOpen;this.onCreate=onCreate;this.onNotice=onNotice;this.items=[];
    this.versions={home:0,library:0};this.openVersion=0;this.selected=null;this.deleting=false;
    $('library-search').addEventListener('input',()=>this.render('library'));
    $('library-refresh').onclick=$('library-retry').onclick=()=>this.load('library');
    $('cancel-delete-story').onclick=()=>this.closeDelete();
    $('confirm-delete-story').onclick=()=>this.confirmDelete();
    $('delete-story-dialog').addEventListener('cancel',e=>{if(this.deleting)e.preventDefault();else this.selected=null;});
  }
  cancelOpen(){this.openVersion++;}
  state(surface,text){const prefix=surface==='home'?'home-saved':'library';const node=$(prefix+'-state');node.replaceChildren();node.textContent=text;node.hidden=false;$(prefix+'-grid').hidden=true;}
  async load(surface='library'){
    const own=++this.versions[surface];this.cancelOpen();
    this.state(surface,'저장된 동화를 불러오고 있어요.');
    if(surface==='library'){$('library-retry').hidden=true;$('library-detail-status').hidden=true;}
    try{
      const list=await api.listSavedStories();
      if(own!==this.versions[surface])return;
      this.items=list.filter(x=>x&&typeof x.id==='string'&&x.id.trim());
      this.render(surface);
    }catch(error){
      if(own!==this.versions[surface])return;
      this.state(surface,'저장된 동화를 불러오지 못했어요.');
      if(surface==='library'){$('library-retry').hidden=false;$('library-count').textContent='';}
      else{const b=document.createElement('button');b.type='button';b.className='text-button';b.textContent='새로고침';b.onclick=()=>this.load('home');$('home-saved-state').append(b);}
    }
  }
  render(surface){
    const home=surface==='home',prefix=home?'home-saved':'library';
    const query=home?'':$('library-search').value.trim().toLocaleLowerCase('ko-KR');
    const filtered=this.items.filter(x=>!query||String(x.title||'제목 없는 동화').toLocaleLowerCase('ko-KR').includes(query));
    if(!home)$('library-count').textContent=filtered.length.toLocaleString()+'편';
    if(!filtered.length){
      this.state(surface,query?'검색 결과가 없어요.':'아직 저장된 동화가 없어요.');
      if(!query){const b=document.createElement('button');b.className='text-button';b.type='button';b.textContent='동화 만들기';b.onclick=this.onCreate;$(prefix+'-state').append(b);}
      if(query){const b=document.createElement('button');b.className='text-button';b.type='button';b.textContent='검색어 지우기';b.onclick=()=>{$('library-search').value='';this.render(surface);$('library-search').focus();};$(prefix+'-state').append(b);}
      return;
    }
    $(prefix+'-state').hidden=true;const grid=$(prefix+'-grid');grid.hidden=false;
    grid.replaceChildren(...(home?filtered.slice(0,3):filtered).map(item=>this.card(item)));
  }
  card(item){
    const title=typeof item.title==='string'&&item.title.trim()?item.title:'제목 없는 동화';
    const article=document.createElement('article');article.className='saved-card';
    const cover=document.createElement('button');cover.type='button';cover.className='saved-cover';cover.setAttribute('aria-label',title+' 읽기');
    const fallback=()=>{cover.replaceChildren();const label=document.createElement('span');label.className='cover-fallback';label.textContent=title;cover.append(label);};
    const src=safeMedia(item.cover_image_url);
    if(src){const img=document.createElement('img');img.src=src;img.alt=title+' 표지';img.loading='lazy';img.onerror=fallback;cover.append(img);}else fallback();
    cover.onclick=()=>this.open(item.id);
    const body=document.createElement('div');body.className='saved-card-body';
    const dateText=savedDate(item.created_at);if(dateText){const date=document.createElement('time');date.dateTime=item.created_at;date.textContent=dateText;body.append(date);}
    const heading=document.createElement('h2');const titleButton=document.createElement('button');titleButton.type='button';titleButton.textContent=title;titleButton.onclick=()=>this.open(item.id);heading.append(titleButton);body.append(heading);
    const actions=document.createElement('div');actions.className='saved-card-actions';const read=document.createElement('button');read.type='button';read.className='primary';read.textContent='동화 읽기';read.onclick=()=>this.open(item.id);actions.append(read);
    const del=document.createElement('button');del.type='button';del.className='text-button';del.textContent='삭제';del.setAttribute('aria-label',title+' 삭제');del.onclick=()=>this.showDelete(item,del);actions.append(del);body.append(actions);article.append(cover,body);return article;
  }
  async open(id){
    const own=++this.openVersion;
    $('library-detail-status').textContent='동화를 펼치고 있어요.';$('library-detail-status').hidden=false;
    try{const detail=await api.getSavedStory(id);if(own!==this.openVersion)return;await this.onOpen(detail);$('library-detail-status').hidden=true;}
    catch(error){if(own!==this.openVersion)return;const message=error.status===404?'이 동화는 삭제되었거나 찾을 수 없어요.':'동화를 불러오지 못했어요.';const node=$('library-detail-status');node.replaceChildren();node.textContent=message;const retry=document.createElement('button');retry.type='button';retry.className='text-button';retry.textContent=error.status===404?'목록 새로고침':'다시 시도';retry.onclick=()=>error.status===404?this.load('library'):this.open(id);node.append(retry);}
  }
  showDelete(item,button){this.selected=item;this.returnFocus=button;$('delete-story-name').textContent=item.title||'제목 없는 동화';$('delete-story-error').hidden=true;$('delete-story-dialog').showModal();}
  closeDelete(){if(this.deleting)return;$('delete-story-dialog').close();this.selected=null;this.returnFocus?.focus();}
  async confirmDelete(){
    if(!this.selected||this.deleting)return;const id=this.selected.id;
    $('delete-story-error').hidden=true;this.deleting=true;$('confirm-delete-story').disabled=$('cancel-delete-story').disabled=true;$('confirm-delete-story').textContent='삭제 중…';
    try{
      try{await api.deleteSavedStory(id);}catch(error){if(error.status!==404)throw error;}
      this.versions.home++;this.versions.library++;this.cancelOpen();this.items=this.items.filter(x=>x.id!==id);
      $('delete-story-dialog').close();this.selected=null;this.render('home');this.render('library');
      $('library-title').focus();this.onNotice('동화를 삭제했어요.');
      // 삭제 성공 후 서버 목록을 다시 받아 다른 접속자의 변경도 반영합니다.
      await this.load('library');
    }catch(error){$('delete-story-error').textContent='삭제되지 않았어요. 다시 시도해주세요.';$('delete-story-error').hidden=false;}
    finally{this.deleting=false;$('confirm-delete-story').disabled=$('cancel-delete-story').disabled=false;$('confirm-delete-story').textContent=$('delete-story-error').hidden?'동화 삭제':'다시 삭제';}
  }
}
