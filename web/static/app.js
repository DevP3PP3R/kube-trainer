'use strict';
const $ = id => document.getElementById(id);
const all = q => document.querySelectorAll(q);
const text = (tag, value, cls='') => {
  const node = document.createElement(tag);
  node.textContent = value; node.className = cls; return node;
};
const token = location.hash.slice(1) || sessionStorage.getItem('kt.key');
if (token) sessionStorage.setItem('kt.key', token);
history.replaceState(null, '', '/');
let info, course, current, busy=false, tab='shell', term, fit, socket;
let snapshot='';
const historyKey='kt.v02.records';
const records=JSON.parse(localStorage.getItem(historyKey)||'{}');
const record=()=>records[current.id] ||= {tries:0,hints:0};
function persist(){
  localStorage.setItem(historyKey,JSON.stringify(records));
  const count=course.filter(l=>records[l.id]?.done).length;
  $('count').textContent=count+' / '+course.length+' 완료';
  $('progress').value=count;
  const r=record();
  $('record').textContent=(r.done?'✓ 완료 · '+new Date(r.done).toLocaleDateString()+' · ':'')+
    '결과 확인 '+r.tries+'회 · 힌트 '+r.hints+'단계'+(r.done?' · '+(r.help?'도움 사용':'힌트 없이 완료'):'');
}
async function api(path,data){
  const init={headers:{'X-KT':token||''}};
  if(data!==undefined) {
    init.method='POST';init.headers['Content-Type']='application/json';init.body=JSON.stringify(data);
  }
  const res=await fetch('/api/'+path,init);
  if(!res.ok) throw Error((await res.json().catch(()=>({}))).error||'작업이 중단됐어요. 실습 환경을 다시 확인하세요.');
  return res.json();
}
function report(msg,cls=''){
  $('result').replaceChildren(text('div',msg,cls));$('result').scrollTop=0;
}
function failed(e){
  report(e.message,'warn');
  if(!$('setup').hidden) $('message').textContent=e.message;
}
async function task(label,action){
  if(busy) return;
  busy=true; report(label);
  const controls=all('#coach,#check,#reset,#save,#reload,#newfile,#files,#refresh,#ns,#next,#prev,#menu,#hint');
  controls.forEach(el=>el.disabled=true);
  try{await action()}catch(e){failed(e)}
  finally{
    busy=false; controls.forEach(el=>el.disabled=false);
    $('prev').disabled=current===course[0];
    $('reset').disabled=!info?.ready||!info.labs[current.id].length;
  }
}
const hints={
  '1':['입력했던 글자 아래에서 새로 나타난 줄을 찾아보세요.','pwd를 입력하고 Enter를 누르세요. /로 시작하는 경로를 찾으세요.'],
  '2':['노드와 그 위에 배치되는 Pod를 나눠서 생각하세요.','한 노드 안에 여러 Pod를 배치할 수 있어요.'],
  '3':['solo가 준비되면 삭제하기 전에 결과를 확인하세요.','kubectl get pod solo -n practice -o wide 로 READY를 확인하세요.'],
  '4':['Deployment는 그대로 두고 그 아래 Pod만 지워 보세요.','kubectl get pods -l app=exam-web -n practice 에서 실제 이름을 찾으세요.'],
  '5':['이미 있는 Deployment의 목표 수만 바꿔요.','kubectl scale deployment exam-web --replicas=3 -n practice'],
  '6':['기존 Deployment 이름과 새 Service 이름을 각각 적어 보세요.','studio의 player는 80에서 듣고, music에 접속하는 쪽은 8080을 써요.','kubectl expose deployment player --name=music --port=8080 --target-port=80 -n studio'],
  '7':['파일에 저장한 것과 서버에 제출한 것을 구별해 보세요.','-f 뒤에 적용할 파일명을 써요.'],
  '7A':['따옴표가 있을 때 값의 타입에 주목하세요.','kubectl explain deployment.spec.replicas 로 필드 이름과 자료형을 확인하세요.'],
  '7B':['pwd로 yaml-lab에 있는지 확인하세요.','draft-web은 2개, draft-svc의 포트는 8080이에요.'],
  '7C':['파일 저장 뒤에는 적용하고 클러스터 상태를 다시 확인해요.','Service의 selector와 웹 Pod 라벨을 비교하세요. replicas의 최종 값은 2예요.'],
  '7D':['먼저 파일과 실제 상태를 모두 3개로 바꾸고 결과를 확인하세요.','edit 후에는 원본 백업으로 파일도 2개로 되돌리고 diff로 비교하세요.'],
  '7E':['설정의 위치와 자료형을 각각 확인해 보세요.','kubectl apply --dry-run=server --validate=strict -f check.yaml'],
  '7F':['두 파일 모두 namespace가 ink인지 확인하세요.','처음에는 2개를 확인한 뒤 3개로 바꾸세요. selector와 Pod 라벨이 같아야 해요.'],
  '8':['scale the existing은 기존 대상의 크기를 조절하라는 뜻이에요.','dock은 유지하고 dock-internal을 추가하세요. 두 포트의 역할에 주목하세요.']
};
function lesson(item){
  if(!item||busy)return;
  snapshot='';$('coach').hidden=true;current=item;localStorage.setItem('kt.last',item.id);
  $('heading').textContent=item.title;
  $('part').textContent='LESSON '+item.id.padStart(2,'0')+'  /  '+item.short;
  const article=document.querySelector('article');
  article.innerHTML=item.html; // Only trusted, bundled lesson HTML.
  if(['5','6','7D','7E'].includes(item.id)){
    const tip=text('p','이 수업부터 시작하나요? 실습 초기화로 이전 단계의 환경을 준비할 수 있어요. 이어서 진행 중이면 그대로 두세요.','tip');
    article.prepend(tip);
  }
  article.querySelectorAll('pre.sh, pre.yaml').forEach(pre=>{
    const code=pre.textContent;
    const b=text('button','복사','copy');
    b.onclick=async()=>{
      try{await navigator.clipboard.writeText(code);b.textContent='복사됨'}
      catch{b.textContent='직접 선택해 복사하세요'}
      setTimeout(()=>b.textContent='복사',1800);
    };
    pre.prepend(b);
  });
  const spaces=info.labs[item.id], q=info.quiz[item.id];
  $('space').textContent=spaces.join(' · ')||'training';
  $('ns').value=spaces[0]||'practice';
  $('quiz').hidden=!q;
  $('quiz').replaceChildren();
  if(q){
    $('quiz').append(text('legend',q[0]));
    q[1].forEach((choice,i)=>{
      const field=document.createElement('input');
      field.type='radio';field.name='answer';field.value=i;
      const label=text('label',choice);label.prepend(field);$('quiz').append(label);
    });
  }
  $('prev').disabled=item===course[0];
  $('next').textContent=item===course.at(-1)?'학습 기록 →':'다음 수업 →';
  $('reset').disabled=!spaces.length||!info.ready;
  $('reading').scrollTop=0;
  report(q?'수업 끝의 확인 질문에 답해 보세요.':'작업 후 결과 확인을 누르세요. 중간 상태가 필요하면 본문에서 안내해요.');
  persist();
  if(tab==='overview'&&info.ready) refreshMap();
}
function drawer(){
  $('list').replaceChildren();
  for(const l of course){
    const b=text('button','',l===current?'chosen':'');
    b.append(text('b',l.id.padStart(2,'0')),l.short);
    const r=records[l.id];
    if(r?.done)b.append(text('small',r.help?'✓ 도움 사용':'✓ 완료'));
    b.onclick=()=>{$('drawer').close();lesson(l)};
    $('list').append(b);
  }
  $('drawer').showModal();
}
$('menu').onclick=drawer;
$('close').onclick=()=>$('drawer').close();
$('prev').onclick=()=>lesson(course[course.indexOf(current)-1]);
$('next').onclick=()=>current===course.at(-1)?drawer():lesson(course[course.indexOf(current)+1]);
$('hint').onclick=()=>{
  const h=hints[current.id],r=record();
  r.hints=Math.min(r.hints+1,h.length);
  report(h.slice(0,r.hints).map((s,i)=>(i+1)+'. '+s).join('\n'),'warn');persist();
};
$('check').onclick=()=>task('실제 상태 확인 중…',async()=>{
  const answer=document.querySelector('input[name=answer]:checked');
  if(info.quiz[current.id]&&!answer){
    $('quiz').scrollIntoView({block:'nearest'});report('확인 질문에서 답을 하나 골라 주세요.');return;
  }
  const value=await api('check',{step:current.id,answer:answer?+answer.value:null});
  snapshot=value.snapshot||'';$('coach').hidden=!snapshot;
  const r=record();r.tries++;
  if(value.passed&&!r.done){r.done=Date.now();r.help=r.hints>0||!!r.ai}
  persist();
  report(value.note||(value.passed?'완료했어요. 다음 수업으로 넘어가세요.':'아래에서 아직 충족하지 못한 조건을 확인하세요.'),value.passed?'good':'warn');
  for(const c of value.checks)$('result').append(text('div',(c.ok?'✓  ':'○  ')+c.label,c.ok?'good':'warn'));
});
$('coach').onclick=()=>{
  if(!snapshot||!confirm('마지막 검사 요약을 로그인한 Codex CLI로 보낼까요? 계정 사용량이 차감될 수 있어요.\n\n'+snapshot))return;
  task('지난 검사 결과를 바탕으로 힌트를 작성 중…',async()=>{
    const response=await api('coach',{step:current.id,snapshot});
    record().ai=true;persist();report('AI 힌트 · 검사 시점 기준\n'+response.hint);
  });
};
$('reset').onclick=()=>{
  const spaces=info.labs[current.id];
  if(!confirm(spaces.join(', ')+' 안의 모든 리소스를 지우고 이번 수업의 시작 상태를 만들까요? '+
      (spaces.includes('paper')?'pod.yaml, deployment.yaml, service.yaml도 덮어써요. ':'')+
      '진도는 유지돼요.'))return;
  task('실습 공간을 다시 만드는 중…',async()=>{
    await api('reset',{step:current.id});snapshot='';$('coach').hidden=true;report('초기화 완료. 터미널에서 cd ~ 로 홈에 돌아오세요.','good');
    if(tab==='overview')await draw();
    if(tab==='editor'&&!dirty)await files();
  });
};
function fitTerminal(){
  // The unpadded terminal parent always has the real drawable dimensions.
  const root=$('term');
  if(!fit||tab!=='shell'||!$('setup').hidden||!root.clientWidth||!root.clientHeight)return;
  const dims=fit.proposeDimensions();
  if(!dims||!Number.isFinite(dims.cols)||!Number.isFinite(dims.rows))return;
  const cols=Math.max(8,Math.min(500,dims.cols)),rows=Math.max(2,Math.min(200,dims.rows));
  if(cols===dims.cols&&rows===dims.rows)fit.fit();
  else if(cols!==term.cols||rows!==term.rows)term.resize(cols,rows);
}
let fitFrame=0,shellHandshake=false;
function scheduleFit(){
  cancelAnimationFrame(fitFrame);
  fitFrame=requestAnimationFrame(fitTerminal);
}
function connect(){
  if(!info.ready)return;
  if(!window.Terminal||!window.FitAddon){report('터미널 패키지 설치를 확인하세요. Start.command로 다시 실행해 주세요.','warn');return}
  if(!term){
    term=new Terminal({fontSize:14,fontFamily:'Menlo, Consolas, monospace',cursorBlink:true,
      scrollback:5000,theme:{background:'#101c28',foreground:'#e6eff6',cursor:'#8de4be',selectionBackground:'#355969'}});
    fit=new FitAddon.FitAddon();term.loadAddon(fit);term.open($('term'));
    term.onData(input=>{if(shellHandshake)send({input})});
    term.onResize(({rows,cols})=>{if(shellHandshake)send({type:'resize',rows,cols})});
    new ResizeObserver(scheduleFit).observe($('term'));
    document.fonts?.ready.then(scheduleFit);
  }
  shellHandshake=false;socket?.close();fitTerminal();
  $('connection').textContent='연결 중…';
  const ws=new WebSocket('ws://'+location.host+'/shell');socket=ws;ws.binaryType='arraybuffer';
  ws.onopen=()=>{
    if(ws!==socket)return;
    term.reset();
    fitTerminal();
    send({token,rows:term.rows,cols:term.cols});
    shellHandshake=true;
    term.focus();
  };
  ws.onmessage=e=>{
    if(ws!==socket)return;
    $('connection').textContent='● Linux · '+info.name;
    term.write(new Uint8Array(e.data));
  };
  ws.onclose=()=>{if(ws===socket){shellHandshake=false;$('connection').textContent='연결 종료 · 재연결하면 새 셸이 열려요.'}};
}
function send(msg){if(socket?.readyState===1)socket.send(JSON.stringify(msg))}
$('retry').onclick=connect;
for(const [id,by] of [['smaller',-1],['larger',1]])$(id).onclick=()=>{
  if(term){term.options.fontSize=Math.min(24,Math.max(11,term.options.fontSize+by));fitTerminal()}
};
let dirty=false,path='',previous=null;
function lines(){
  const source=$('source'),rows=source.value.split('\n');
  $('gutter').textContent=rows.map((_,i)=>i+1).join('\n');
  $('gutter').scrollTop=source.scrollTop;
  const row=source.value.slice(0,source.selectionStart).split('\n').length;
  const indent=rows[row-1].match(/^[ \t]*/)[0];
  $('indent').textContent=row+'행 · '+(indent.includes('\t')?'탭을 공백으로 바꾸세요.':'앞 공백 '+indent.length+'칸  '+('·'.repeat(Math.min(indent.length,32))));
}
$('source').onscroll=()=>{$('gutter').scrollTop=$('source').scrollTop};
$('source').onkeyup=$('source').onclick=lines;
function opened(name,body,old){
  path=name;previous=old;dirty=false;
  $('files').value=name;$('source').value=body;$('source').setSelectionRange(0,0);lines();
  $('filemsg').textContent='~/'+name+' · 적용은 터미널에서 직접 하세요.';
}
async function openFile(name){
  if(!name)return;
  const data=await api('file?path='+encodeURIComponent(name));opened(name,data.body,data.body);
}
async function files(){
  const list=await api('files');
  $('files').replaceChildren(...list.map(n=>new Option(n,n)));
  if(!list.length){opened('','',null);return}
  await openFile(list.includes(path)?path:list[0]);
}
function discard(){return !dirty||confirm('저장하지 않은 편집 내용을 버릴까요?')}
$('files').onchange=()=>{
  const name=$('files').value;$('files').value=path;
  if(discard()) task('파일 여는 중…',async()=>{await openFile(name);report('파일을 열었어요.')});
};
$('reload').onclick=()=>{if(discard())task('파일 목록 확인 중…',async()=>{await files();report('터미널의 파일을 다시 읽었어요.')})};
$('newfile').onclick=()=>{
  if(!discard())return;
  const name=prompt('홈 기준 파일명 (예: poster.yaml 또는 yaml-lab/first.yaml)');
  if(!name)return;
  if(!/^(yaml-lab\/)?[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,60}\.ya?ml$/.test(name)){report('올바른 YAML 파일명을 입력하세요.','warn');return}
  if([...$('files').options].some(o=>o.value===name)){report('목록에서 기존 파일을 열어 주세요.','warn');return}
  $('files').add(new Option(name,name));opened(name,'',null);dirty=true;$('source').focus();
};
$('source').oninput=()=>{lines();dirty=true;$('filemsg').textContent='~/'+path+' · 변경 사항을 저장하세요.'};
$('source').onkeydown=e=>{
  if(e.key==='Tab'&&!e.shiftKey){
    e.preventDefault();e.target.setRangeText('  ',e.target.selectionStart,e.target.selectionEnd,'end');e.target.oninput();
  }
  if((e.metaKey||e.ctrlKey)&&e.key==='s'){e.preventDefault();$('save').click()}
};
$('save').onclick=()=>task('저장 중…',async()=>{
  if(!path)throw Error('먼저 파일을 선택하세요.');
  const body=$('source').value;
  await api('file',{path,body,previous});previous=body;dirty=body!==$('source').value;
  if(!dirty)$('filemsg').textContent='~/'+path+' · 저장 완료';
  report('저장한 파일을 먼저 검사하세요.\nkubectl apply --dry-run=server -f ~/'+path,'good');
});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
async function draw(){
  const ns=$('ns').value;
  const map=await api('map?ns='+ns);
  const root=$('graph');root.replaceChildren();
  for(const [title,items] of [
    ['실행 장소 · Node',map.nodes],
    ['Pod · 이름 / 컨테이너 수 / 배치 노드',map.pods.map(p=>(p.ready?'✓ ':'○ ')+p.name+' · '+p.containers+'개 · '+p.node)],
    ['Deployment · 가용 / 목표',map.deployments.map(d=>d.name+' · '+d.available+' / '+d.goal)],
    ['Service · 접속 포트 → 대상 포트',map.services.map(s=>s.name+' · '+s.ports.join(', '))]
  ]){
    root.append(text('h3',title));
    for(const line of items.length?items:['아직 없어요.'])root.append(text('p',line));
  }
  report(ns+' · '+new Date().toLocaleTimeString()+' 조회 결과예요. 변경 후 새로고침하세요.');
}
function refreshMap(){task('클러스터 조회 중…',draw)}
$('refresh').onclick=$('ns').onchange=refreshMap;
function selectTab(name){
  if(busy||!info?.ready)return;
  tab=name;
  all('nav button').forEach(b=>b.classList.toggle('on',b.dataset.tab===tab));
  all('.panel').forEach(p=>p.hidden=p.id!==tab);
  if(tab==='shell'){fitTerminal();term?.focus()}
  if(tab==='editor'&&!dirty)task('홈 폴더 읽는 중…',async()=>{await files();report('파일을 편집한 뒤 저장하세요.')});
  if(tab==='overview')refreshMap();
}
all('nav button').forEach(b=>b.onclick=()=>selectTab(b.dataset.tab));
function width(value){document.documentElement.style.setProperty('--left',Math.min(63,Math.max(30,value))+'%')}
$('handle').onpointerdown=e=>e.target.setPointerCapture(e.pointerId);
$('handle').onpointermove=e=>{if(e.target.hasPointerCapture(e.pointerId))width(e.clientX/innerWidth*100)};
$('handle').onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key))width(e.target.offsetLeft/innerWidth*100+(e.key==='ArrowLeft'?-3:3))};
async function status(setup=false){
  info=await api(setup?'setup':'status',setup?{}:undefined);
  $('health').classList.toggle('online',info.ready);
  $('health').querySelector('span').textContent=info.ready?'실습실 준비됨':info.busy?'준비 중':'환경 준비';
  $('setup').hidden=info.ready;
  all('nav button').forEach(b=>b.disabled=!info.ready);
  $('message').textContent=info.message;$('prepare').disabled=info.busy;
  $('prepare').textContent=info.busy?'준비 중…':'실습 환경 준비';
  if(info.busy)setTimeout(()=>status().catch(failed),1800);
  if(info.ready){
    $('reset').disabled=!info.labs[current?.id||'1'].length;
    requestAnimationFrame(connect);
  }
}
$('prepare').onclick=()=>{$('prepare').disabled=true;status(true).catch(e=>{failed(e);$('prepare').disabled=false})};
$('health').onclick=()=>{
  if(info?.ready){selectTab('shell');if(!socket||socket.readyState>1)connect()}
  else $('prepare').focus();
};
(async()=>{
  course=await (await fetch('/assets/lessons.json')).json();
  await status();
  $('ns').replaceChildren(...[...new Set(Object.values(info.labs).flat())].map(n=>new Option(n,n)));
  lesson(course.find(l=>l.id===localStorage.getItem('kt.last'))||course[0]);
})().catch(failed);
