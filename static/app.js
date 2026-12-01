"use strict";
const main = document.querySelector("main");
document.querySelector(".skip").addEventListener("click", e => { e.preventDefault(); main.focus(); });
const names = {parking:"Estacionamento",event:"Evento gratuito"};
const stateName = {requested:"Aguardando entrada",active:"Ativa",closed:"Encerrada",issued:"Emitida",checked_in:"Check-in feito"};
const tag = id => "#" + id.slice(0,8).toUpperCase();
const money = x => new Intl.NumberFormat("pt-BR",{style:"currency",currency:"BRL"}).format(x/100);
const dateFmt = new Intl.DateTimeFormat("pt-BR",{hour:"2-digit",minute:"2-digit",second:"2-digit",timeZone:"America/Sao_Paulo"});
const store = {kind:"parking",data:null,card:null,publicQR:false,notice:null,code:"",checked:null,finance:null};
let inFlight = false;
let blobs = [];
let renderVersion = 0;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const urlFor = (path,code) => location.origin + path + "#" + code;
const button = (act,label,cls="secondary",id="",revision=0) => '<button type="button" class="btn '+cls+'" data-act="'+act+'"'+(id?' data-id="'+id+'"':'')+(revision?' data-revision="'+revision+'"':'')+'>'+label+'</button>';
async function api(path,payload,nonce){
  const opt = payload===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)};
  if(nonce) opt.headers["Idempotency-Key"]=nonce;
  const r = await fetch("/api/"+path,opt);
  const d = await r.json();
  if(!r.ok){const err = new Error(d.error || "Não foi possível concluir.");err.status=r.status;err.code=d.code;throw err;}
  return d;
}
const volatileCommands = new Map();
const hex = a => Array.from(a,b=>b.toString(16).padStart(2,"0")).join("");
async function mutate(path,payload){
  const intent = JSON.stringify([path,payload]);
  const safeKey = globalThis.crypto?.subtle
    ? "qrdobr:command:" + hex(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(intent))))
    : null;
  let nonce = volatileCommands.get(intent);
  try{ if(safeKey) nonce ||= sessionStorage.getItem(safeKey); }catch{}
  if(!nonce){
    nonce = hex(crypto.getRandomValues(new Uint8Array(18)));
    volatileCommands.set(intent,nonce);
    try{ if(safeKey) sessionStorage.setItem(safeKey,nonce); }catch{}
  }
  const clear = () => {
    volatileCommands.delete(intent);
    try{ if(safeKey) sessionStorage.removeItem(safeKey); }catch{}
  };
  try{
    const result = await api(path,payload,nonce);
    clear();
    return result;
  }catch(error){
    if(error.status && error.status < 500) clear();
    if(!error.status || error.status >= 500) {
      throw new Error("Não foi possível confirmar o resultado. Tente a mesma ação novamente; ela não será registrada duas vezes.");
    }
    throw error;
  }
}
async function attachQR(){
  const v = ++renderVersion;
  blobs.forEach(x=>URL.revokeObjectURL(x)); blobs = [];
  for(const elem of main.querySelectorAll("img[data-qr]")){
    const value = elem.dataset.qr;
    try{
      const r = await fetch("/api/qr",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({value})});
      if(!r.ok) throw new Error();
      const b = await r.blob();
      if(v!==renderVersion) return;
      elem.src = URL.createObjectURL(b); blobs.push(elem.src);
    }catch{ if(v===renderVersion) elem.alt = "QR indisponível; use o link."; }
  }
}
function qrBlock(path,code,title,note,opens){
  const link = esc(urlFor(path, code));
  return '<div class="qrbox"><img alt="QR '+esc(title)+'" data-qr="'+link+'"><div><strong>'+esc(title)+'</strong><p>'+esc(note)+'</p><div class="actions"><a class="btn secondary" href="'+link+'" target="_blank" rel="noopener noreferrer">'+opens+'</a>'+button("copy","Copiar link","ghost",code)+'</div></div></div>';
}
function showLanding(error){
  main.innerHTML = '<section class="hero"><div class="shell hero-grid"><div><div class="eyebrow">SNELabs / Logística &amp; automação</div><h1>Da leitura do QR<br>ao <em>registro da operação.</em></h1><p>Uma demonstração de credenciais para estacionamentos e eventos gratuitos. Quem chega usa o navegador; quem atende confirma cada etapa pelo painel.</p>'+button("begin","Iniciar demonstração →","main")+(error?'<div class="notice bad" role="alert">'+esc(error)+'</div>':'')+'</div><div class="art" aria-hidden="true"><img src="/marca.svg" alt=""><small>01 / CREDENCIAL DIGITAL</small></div></div></section><section class="shell intro"><div class="eyebrow">Duas operações, uma base</div><h2 class="subhead">O que testar</h2><div class="tiles"><article class="tile"><div class="icon">01</div><div><h3>Estacionamento</h3><p>Solicite entrada, emita o ticket, substitua-o mantendo a sessão e confirme a saída.</p></div></article><article class="tile"><div class="icon">02</div><div><h3>Evento gratuito</h3><p>Emita uma credencial e teste por que a segunda tentativa de check-in é recusada.</p></div></article></div></section>';
}
function setNotice(message,bad=false){store.notice={message,bad};}
function financePanel(){
  const f=store.data.finance;
  if(!f) return "";
  return '<section class="card finance-card" id="finance-summary" tabindex="-1"><div class="eyebrow">Controle financeiro da demo</div><h2>Caixa do estacionamento</h2><div class="finance-totals"><div><span>Recebido</span><strong>'+money(f.received)+'</strong></div><div><span>Pendente</span><strong>'+money(f.pending)+'</strong></div><div><span>Registros</span><strong>'+f.payments+'</strong></div></div><p>Valores fictícios. A confirmação registra um pagamento efetuado fora do QRdoBR.</p></section>';
}
function financeCheckout(){
  const f=store.finance;
  if(!f)return "";
  if(f.paid_at)return '<div class="amount-card"><strong>Recebimento registrado · '+money(f.cents)+'</strong><p>Comprovante #'+esc(f.receipt.slice(3,11))+'</p>'+button("financeSummary","Ver caixa","secondary")+'</div>';
  return '<div class="amount-card"><span>Valor calculado</span><strong>'+money(f.cents)+'</strong><label for="payment-method">Meio usado fora do app</label><select id="payment-method"><option value="">Selecione</option><option value="pix">Pix</option><option value="cartao">Cartão</option><option value="dinheiro">Dinheiro</option></select>'+button("pay","Registrar recebimento","main")+'<p>Demonstração. Nenhum pagamento é processado aqui.</p></div>';
}
function render(){
  if(!store.data) return showLanding();
  const park = store.kind==="parking";
  const items = store.data.operations.filter(o=>o.kind===store.kind);
  const hist = store.data.history.filter(o=>o.kind===store.kind);
  const n = st => items.filter(o=>st.includes(o.state)).length;
  const stats = park ? [[items.filter(o=>o.state==="active"&&!o.plate).length,"Sem veículo"],[n(["active"]),"Ativas"],[n(["closed"]),"Encerradas"]]
                     : [[items.length,"Credenciais"],[n(["issued"]),"Aguardando"],[n(["checked_in"]),"Check-ins"]];
  const itemHTML = items.length? '<ul class="register">'+items.map(o=>{
    const itemBtns = o.state==="requested" ? button("start","Confirmar entrada","main",o.id,o.revision) 
                     : o.state==="active" ? (park?button("vehicle",o.plate?"Editar veículo":"Preencher ticket","main",o.id,o.revision):"")+button("replace","Substituir ticket","ghost",o.id,o.revision) : "";
    return '<li class="ticket-item"><div><strong>'+tag(o.id)+'</strong><small><span class="chip">'+stateName[o.state]+'</span> · v'+o.revision+'</small>'+
      (park&&o.state==="active"?'<p class="vehicle-state">'+(o.plate?esc(o.plate+" · "+o.model):"Ticket em branco")+'</p>':"")+
      '</div><div class="ticket-buttons">'+itemBtns+'</div></li>';
  }).join("")+'</ul>' : '<p class="empty">Ainda não há registros nesta operação.</p>';
  const history = hist.length? '<ul class="register history">'+hist.map(h=>'<li><div><span>'+esc(h.action)+'</span><small>'+tag(h.operation)+' · '+esc(h.actor)+' · v'+h.revision+'</small></div><time datetime="'+esc(h.at)+'">'+dateFmt.format(new Date(h.at))+'</time></li>').join("")+'</ul>'
     : '<p class="empty">O histórico aparece após a primeira ação.</p>';
  const notice = store.notice ? '<p id="feedback" class="notice'+(store.notice.bad?' bad':'')+'" role="'+(store.notice.bad?'alert':'status')+'">'+esc(store.notice.message)+'</p>' : '<p id="feedback" class="notice" role="status" hidden></p>';
  const card = store.card ? qrBlock("/credencial",store.card.code,park?"Ticket da sessão":"Credencial do evento",tag(store.card.id)+" · "+(park?"Apresente ao sair.":"Apresente na entrada."),"Abrir credencial ↗") : "";
  const publicCard = park && store.publicQR ? qrBlock("/entrada",store.data.contexts.parking,"Entrada do estacionamento","Escaneie com o celular ou abra o link. Nenhum dado pessoal é solicitado.","Abrir entrada ↗") : "";
  const check = store.checked ? '<p class="notice">Encontrada '+tag(store.checked.id)+' · '+stateName[store.checked.state]+'</p>' : "";
  const navButton=(kind)=>'<button type="button" data-act="switch" data-id="'+kind+'" aria-pressed="'+(kind===store.kind)+'">'+names[kind]+'</button>';
  main.innerHTML = '<section class="shell workspace"><div class="heading"><div><div class="eyebrow">Ambiente isolado / dados fictícios</div><h1>Painel de operações</h1><p>Registros e confirmações ficam vinculados a esta sessão de demonstração.</p></div>'+button("refresh","↻ Atualizar")+'</div><div class="switch" role="group" aria-label="Operação">'+navButton("parking")+navButton("event")+'</div>'+(store.stale?'<p class="notice" role="status">O histórico pode estar desatualizado. Atualize o painel.</p>':'')+'<div class="stats">'+stats.map(([num,label])=>'<div class="stat"><strong>'+num+'</strong><span>'+label+'</span></div>').join("")+'</div>'+(park?financePanel():"")+'<div class="board"><div class="column"><section class="card"><header><div><h2>1. '+(park?"Entrada e tickets":"Emitir credencial")+'</h2><p>'+(park?"O QR fixo emite o ticket no celular do cliente. Preencha os dados do veículo no ticket que aparecer abaixo.":"Gere um QR individual para um participante fictício, sem conta nem pagamento.")+'</p></div></header><div class="actions">'+(park?button("publicqr",store.publicQR?"Ocultar QR de entrada":"Mostrar QR de entrada","secondary")+button("register","Solicitar entrada assistida","main"):button("register","Emitir credencial de teste","main"))+'</div>'+publicCard+card+(park?'<div class="actions">'+button("goCheckout","Ir para a saída","secondary")+'</div>':"")+'<ul class="register"></ul>'+itemHTML+'</section><section class="card" id="checkout" tabindex="-1"><h2>2. '+(park?"Confirmar saída":"Confirmar check-in")+'</h2>'+(park?'<p>Aponte a câmera para o QR na tela do cliente.</p><div class="actions">'+button("camera","Ler QR do cliente","main")+'</div><details class="manual-input"><summary>Alternativa manual</summary>':'<p>Cole o link ou o código da credencial apresentada.</p>')+'<label class="field" for="code">Link ou código da credencial</label><input class="code" id="code" type="text" autocomplete="off" maxlength="460" spellcheck="false" value="'+esc(store.code)+'" placeholder="Cole a credencial aqui"><div class="actions">'+button("inspect","Consultar")+(park?button("quote","Calcular valor","main")+button("close","Confirmar saída","ghost"):button("checkin","Confirmar check-in","main"))+(store.card?button("use","Usar última emitida","ghost"):"")+'</div>'+(park?'</details>':"")+check+notice+(park?financeCheckout():"")+'</section></div><aside class="card"><header><div><h2>Histórico da operação</h2><p>Ações confirmadas pelo servidor. Horários de Brasília.</p></div><span class="chip">'+hist.length+'</span></header>'+history+'</aside></div><p class="operational-note">Demonstração: a sessão expira em 24 h. Sem processamento de pagamento, cadastro de clientes ou controle de acesso físico.</p></section>';
  attachQR();
}
function parseCode(s){
  const v = s.trim();
  if (v.startsWith("http")) {
    const u = new URL(v);
    if(u.origin!==location.origin || u.pathname!=="/credencial" || u.search) throw new Error("O link não é uma credencial deste QRdoBR.");
    return u.hash.slice(1);
  }
  return v;
}
async function scanExit(trigger) {
  if (document.querySelector(".scan-dialog")) return;
  const dialog=document.createElement("dialog");
  dialog.className="scan-dialog";
  dialog.setAttribute("aria-labelledby","scan-title");
  dialog.innerHTML='<h2 id="scan-title">Ler QR do cliente</h2><p>Enquadre o QR do ticket na tela do cliente.</p><div class="camera-view"><video autoplay muted playsinline aria-label="Prévia da câmera"></video><span aria-hidden="true"></span></div><p role="status" class="scan-status">Abrindo câmera…</p><button type="button" class="btn secondary">Fechar leitor</button>';
  document.body.append(dialog);
  dialog.showModal();
  const status=dialog.querySelector(".scan-status"), video=dialog.querySelector("video");
  const canvas=document.createElement("canvas");
  const ctx=canvas.getContext("2d",{willReadFrequently:true});
  let stream, stopped=false, timer, lastCode="";
  function stop() {
    if(stopped)return;
    stopped=true;
    clearTimeout(timer);
    stream?.getTracks().forEach(t=>t.stop());
    video.srcObject=null;
    window.removeEventListener("pagehide",stop);
    if(dialog.open)dialog.close();
    dialog.remove();
  }
  window.addEventListener("pagehide",stop);
  dialog.addEventListener("close",()=>{stop();if(trigger.isConnected)trigger.focus({preventScroll:true});});
  dialog.querySelector("button").addEventListener("click",()=>dialog.close());
  try {
    if(!navigator.mediaDevices?.getUserMedia)throw new Error("A câmera exige uma conexão HTTPS.");
    if(typeof jsQR!=="function"||!ctx)throw new Error("O leitor de QR não está disponível.");
    stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:"environment"}},audio:false});
    if(stopped){stream.getTracks().forEach(t=>t.stop());return;}
    video.srcObject=stream;
    await video.play();
    if(stopped)return;
    status.textContent="Aguardando o QR do ticket…";
  }catch(err){
    if(stopped)return;
    stream?.getTracks().forEach(t=>t.stop());
    video.srcObject=null;
    status.textContent=(err.name==="NotAllowedError"?"Permita o acesso à câmera no navegador.":(err.name==="Error"?err.message:"Não foi possível abrir a câmera."))+" Se precisar, use a alternativa manual.";
    return;
  }
  async function frame(){
    if(stopped)return;
    if(video.readyState>=2 && video.videoWidth && video.videoHeight){
      const ratio=Math.min(1,640/Math.max(video.videoWidth,video.videoHeight));
      canvas.width=Math.round(video.videoWidth*ratio);canvas.height=Math.round(video.videoHeight*ratio);
      ctx.drawImage(video,0,0,canvas.width,canvas.height);
      const pixels=ctx.getImageData(0,0,canvas.width,canvas.height);
      const found=jsQR(pixels.data,pixels.width,pixels.height,{inversionAttempts:"attemptBoth"})?.data;
      if(!found)lastCode="";
      else if(found!==lastCode){
        lastCode=found;
        try{
          if(!found.startsWith(location.origin+"/credencial#"))throw new Error("Use o ticket do cliente, não o QR de entrada.");
          const code=parseCode(found);
          if(!/^[A-Za-z0-9_-]{24,80}$/.test(code))throw new Error("QR de ticket inválido.");
          status.textContent="QR reconhecido. Calculando o valor…";
          const d=await mutate("operar",{action:"quote",kind:"parking",code});
          if(stopped)return;
          status.textContent="QR lido. Valor calculado.";
          dialog.querySelector(".camera-view").classList.add("scan-ok");
          await new Promise(resolve=>setTimeout(resolve,650));
          if(stopped)return;
          stop();
          store.code=code;store.finance=d.finance;store.checked=null;
          projectConfirmed(d);setNotice("QR lido. Valor da saída calculado.");
          await reconcile();render();
          const amount=document.querySelector("#checkout .amount-card");
          amount?.scrollIntoView({behavior:"smooth",block:"center"});
          document.getElementById("payment-method")?.focus({preventScroll:true});
          return;
        }catch(err){
          if(stopped)return;
          status.textContent=err.message+" Aponte para o ticket válido.";
        }
      }
    }
    timer=setTimeout(frame,140);
  }
  frame();
}
async function compressedPhoto(file) {
  if(!file || file.size>12*1024*1024)throw new Error("Selecione uma foto de até 12 MB.");
  const href=URL.createObjectURL(file);
  try{
    const img=new Image();img.src=href;await img.decode();
    const scale=Math.min(1,640/Math.max(img.naturalWidth,img.naturalHeight));
    const c=document.createElement("canvas");
    c.width=Math.max(1,Math.round(img.naturalWidth*scale));c.height=Math.max(1,Math.round(img.naturalHeight*scale));
    const ctx=c.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,c.width,c.height);ctx.drawImage(img,0,0,c.width,c.height);
    for(const q of [.79,.63,.47]){
      const jpeg=c.toDataURL("image/jpeg",q);
      if(jpeg.length<175000)return jpeg;
    }
    throw new Error("A foto ficou muito grande.");
  }finally{URL.revokeObjectURL(href);}
}
function vehicleEditor(target,id) {
  if(document.querySelector("dialog"))return;
  const row=store.data.operations.find(o=>o.id===id);
  if(!row)return;
  const d=document.createElement("dialog");d.className="scan-dialog vehicle-dialog";
  d.setAttribute("aria-labelledby","vehicle-title");
  d.innerHTML='<h2 id="vehicle-title">Dados do carro · '+tag(id)+'</h2><p>O cliente já tem o ticket. Os dados salvos aparecem no celular dele.</p>'+
    '<label for="plate">Placa</label><input id="plate" autocomplete="off" maxlength="8" placeholder="ABC1D23" value="'+esc(row.plate||"")+'">'+
    '<label for="model">Modelo</label><input id="model" maxlength="50" value="'+esc(row.model||"")+'">'+
    '<label for="color">Cor</label><input id="color" maxlength="50" value="'+esc(row.color||"")+'">'+
    '<label class="vehicle-photo-label" for="vehicle-photo">Foto do carro</label><input id="vehicle-photo" type="file" accept="image/*" capture="environment">'+
    '<img class="vehicle-preview" alt="Prévia da foto" hidden><p role="status" class="vehicle-feedback"></p>'+
    '<div class="actions"><button class="btn main save-vehicle" type="button">Salvar dados e foto</button><button class="btn secondary cancel-vehicle" type="button">Fechar</button></div>';
  document.body.append(d);d.showModal();
  const photo=d.querySelector("#vehicle-photo"), preview=d.querySelector("img"), status=d.querySelector(".vehicle-feedback"), save=d.querySelector(".save-vehicle");
  let jpeg="",busy=false;
  photo.addEventListener("change",async()=>{
    if(!photo.files?.[0])return;
    save.disabled=true;
    try{jpeg=await compressedPhoto(photo.files[0]);preview.src=jpeg;preview.hidden=false;status.textContent="Foto pronta para salvar.";}
    catch(e){jpeg="";preview.hidden=true;status.textContent=e.message||"Não foi possível abrir a foto.";}
    finally{save.disabled=false;}
  });
  d.addEventListener("close",()=>{d.remove();if(target.isConnected)target.focus({preventScroll:true});});
  d.querySelector(".cancel-vehicle").addEventListener("click",()=>{if(!busy)d.close();});
  d.addEventListener("cancel",e=>{if(busy)e.preventDefault();});
  save.addEventListener("click",async()=>{
    if(busy)return;
    const field=k=>d.querySelector("#"+k).value;
    if(!field("plate").trim()||!field("model").trim()||!field("color").trim()||(!row.plate&&!jpeg)){
      status.textContent="Preencha placa, modelo, cor e foto.";return;
    }
    busy=true;save.disabled=true;status.textContent="Salvando…";
    try{
      const result=await mutate("operar",{action:"vehicle",kind:"parking",id,expected_revision:row.revision,
        plate:field("plate"),model:field("model"),color:field("color"),photo:jpeg?jpeg.split(",")[1]:undefined});
      await reconcile();d.close();setNotice(result.message);render();
      main.querySelector('[data-id="'+id+'"][data-act="vehicle"]')?.scrollIntoView({block:"center"});
    }catch(e){status.textContent=e.message;}
    finally{busy=false;save.disabled=false;}
  });
}
function guestShell(title,p,content){
  main.innerHTML = '<section class="shell guest"><div class="eyebrow">QRdoBR / demonstração</div><h1>'+title+'</h1><p>'+p+'</p><div class="card">'+content+'</div></section>';
}
let guestGeneration=0, guestTimer, guestView;
const guestContext = () => ({context:location.hash.slice(1)});
function mobileVisit(visit){
  const state=visit?.state;
  const id=visit ? '<p class="visit-id">Visita '+tag(visit.id)+'</p>' : "";
  const f=visit?.finance, v=visit?.vehicle;
  const vehicle=v?'<section class="vehicle-public"><h2>Seu veículo</h2><p><strong>'+esc(v.plate)+'</strong> · '+esc(v.model)+' · '+esc(v.color)+'</p><img src="data:image/jpeg;base64,'+esc(v.photo)+'" alt="Foto do veículo registrada pelo operador"></section>':'<p class="vehicle-note">O operador ainda vai registrar os dados e a foto do carro. Seu ticket já está válido.</p>';
  const feedback='<p id="guest-feedback" class="notice" role="status" hidden></p>';
  if(state==="requested"){
    guestShell("Aguardando confirmação","Deixe esta tela aberta. O seu ticket aparece aqui assim que o operador confirmar.",
      '<div class="visit-status" role="status"><span aria-hidden="true"></span> Solicitação registrada</div>'+id+feedback);
  }else if(state==="active"){
    guestShell("Seu ticket está pronto","Apresente este QR na saída.",id+
      (visit.code ? (f?'<div class="amount-card"><span>Valor da saída</span><strong>'+money(f.cents)+'</strong><p>O pagamento é feito no local.</p></div>':"")+'<div class="mobile-ticket"><img width="208" height="208" alt="QR do seu ticket" data-qr="'+esc(urlFor("/credencial",visit.code))+'"></div>'
        : '<p role="status">Ticket indisponível. Peça ajuda ao operador.</p>')+vehicle+feedback);
    attachQR();
  }else if(state==="closed"){
    guestShell("Saída confirmada","Esta visita foi encerrada.",id+(f?.paid_at?'<div class="amount-card"><span>Recebimento confirmado</span><strong>'+money(f.cents)+'</strong><p>Comprovante #'+esc(f.receipt.slice(3,11))+'</p></div>':"")+button("guestRequest","Iniciar nova visita","main")+feedback);
  }else{
    guestShell("Entrada do estacionamento","Preparando o seu ticket digital…",
      '<p role="status">Emitindo ticket…</p>'+feedback);
  }
}
async function syncGuest(g){
  if(g!==guestGeneration)return;
  try{
    const p=guestContext();
    let {visit}=await api("visita",p);
    if(g!==guestGeneration)return;
    if(!visit || visit.state==="requested"){
      await mutate("entrar",p);
      if(g!==guestGeneration)return;
      ({visit}=await api("visita",p));
      if(g!==guestGeneration)return;
    }
    const next=JSON.stringify(visit);
    if(guestView!==next){guestView=next;mobileVisit(visit);}
    if(visit?.state==="requested" || visit?.state==="active"){
      const feedback=document.getElementById("guest-feedback");
      if(!feedback.hidden)feedback.hidden=true;
      guestTimer=setTimeout(()=>syncGuest(g), document.hidden?6000:1500);
    }
  }catch(err){
    if(g!==guestGeneration)return;
    if(err.status===400||err.status===404){
      guestShell("Entrada indisponível","Confira o QR com o operador.",'<p class="notice bad" role="alert">'+esc(err.message)+'</p>');
    }else{
      if(guestView===undefined)guestShell("Entrada do estacionamento","Reconectando para verificar sua visita…",'<p role="status">Não foi possível conectar.</p>');
      else counterNotice("Conexão interrompida. A visita será atualizada automaticamente.",true);
      guestTimer=setTimeout(()=>syncGuest(g),3000);
    }
  }
}
function watchGuest(showLoading){
  clearTimeout(guestTimer);
  guestView=undefined;
  if(showLoading)guestShell("Entrada do estacionamento","Verificando se você já tem uma visita.",'<p role="status">Carregando…</p>');
  return syncGuest(++guestGeneration);
}

function presentGuest(){
  const token=location.hash.slice(1);
  if(location.pathname==="/entrada"){
    watchGuest(true);
    return;
  }
  guestShell("Sua credencial","Apresente este QR ao operador da demonstração.",'<p role="status">Verificando a credencial…</p>');
  api("credencial",{code:token}).then(d=>{
    if(location.hash.slice(1)!==token) return;
    guestShell("Sua credencial",esc(names[d.kind])+" · "+esc(stateName[d.state]),qrBlock("/credencial",token,"Credencial "+tag(d.id),"O QR não contém placa, nome ou pagamento.","Abrir ↗")+
      '<div class="actions">'+button("guestRefresh","Atualizar estado","ghost")+'</div><p id="guest-feedback" class="notice" role="status" hidden></p>');attachQR();
  }).catch(e=>{if(location.hash.slice(1)===token) guestShell("Credencial indisponível","Peça ajuda ao operador da demonstração.",'<p class="notice bad" role="alert">'+esc(e.message)+'</p>');});
}
async function copyLink(link){
  try{if(navigator.clipboard){await navigator.clipboard.writeText(link);return true;}}catch{}
  const t=document.createElement("textarea");t.value=link;t.setAttribute("readonly","");document.body.append(t);t.select();const ok=document.execCommand("copy");t.remove();return ok;
}
function counterNotice(msg,bad=false){
  const n = document.getElementById("guest-feedback") || document.getElementById("feedback");
  if(n){n.hidden=false;n.className="notice"+(bad?" bad":"");n.textContent=msg;}
}
async function load(){store.data=await api("painel");store.stale=false;}
function projectConfirmed(d){
  // The state comes from the committed command, never from the button click.
  const old=store.data.operations.find(o=>o.id===d.id);
  if(old && old.revision>d.revision) return false;
  const result={...old,id:d.id,kind:d.kind,state:d.state,revision:d.revision};
  store.data.operations=[result,...store.data.operations.filter(o=>o.id!==d.id)];
  return true;
}
async function reconcile(){
  try{await load();}catch{store.stale=true;}
}
main.addEventListener("input",e=>{if(e.target.id==="code"){store.code=e.target.value;store.checked=null;store.finance=null;
  const box=document.querySelector("#checkout .amount-card");if(box)box.remove();}});
main.addEventListener("click",async e=>{
  const target = e.target.closest("button[data-act]");
  if(!target||inFlight) return;
  const act=target.dataset.act, id=target.dataset.id;
  if(act==="guestRefresh"){presentGuest();return;}
  if(act==="copy"){
    const path=id===store.data?.contexts?.parking?"/entrada":"/credencial";
    const link=urlFor(path,id);
    const ok=await copyLink(link);counterNotice(ok?"Link copiado.":"Não copiou. Abra o link e copie o endereço.");return;
  }
  if(act==="switch"){
    store.kind=id;store.card=null;store.code="";store.checked=null;store.finance=null;store.notice=null;render();
    main.querySelector('button[data-act="switch"][data-id="'+id+'"]')?.focus();return;
  }
  if(act==="publicqr"){store.publicQR=!store.publicQR;render();return;}
  if(act==="vehicle"){vehicleEditor(target,id);return;}
  if(act==="camera"){scanExit(target);return;}
  if(act==="financeSummary"){document.getElementById("finance-summary")?.scrollIntoView({behavior:"smooth"});return;}
  if(act==="goCheckout"){
    document.getElementById("checkout")?.scrollIntoView({behavior:"smooth"});return;
  }
  if(act==="use"){
    store.code=urlFor("/credencial",store.card.code);store.checked=null;store.finance=null;
    const field=document.getElementById("code");field.value=store.code;field.focus();return;
  }
  inFlight=true;target.disabled=true;
  try{
    if(act==="guestRequest"){
      const slug=location.hash;
      try {
        await mutate("entrar",guestContext());
        if(location.hash===slug) await watchGuest(false);
      } catch(err) {
        if(location.hash!==slug)return;
        counterNotice(err.message,true);
        // The server may have committed even if the browser lost the reply.
        if(!err.status || err.status===401) {
          clearTimeout(guestTimer);
          guestTimer=setTimeout(()=>syncGuest(guestGeneration),1200);
        }
      }
      return;
    }
    if(act==="begin"){store.data=await api("sessao",{});render();main.focus();return;}
    if(act==="refresh"){await load();setNotice("Painel atualizado.");render();return;}
    if(act==="register"){
      const d=await mutate("registrar",{kind:store.kind});
      projectConfirmed(d);
      if(d.code) store.card=d;
      setNotice(d.code?"Credencial emitida.":"Entrada solicitada. Confirme no registro abaixo.");
    }else{
      const code=["inspect","checkin","close","quote","pay"].includes(act)?parseCode(store.code):undefined;
      const expected_revision=target.dataset.revision ? Number(target.dataset.revision) : store.checked?.revision;
      const request={action:act,id,kind:store.kind,code,expected_revision};
      if(act==="pay"){
        request.method=document.getElementById("payment-method").value;
        request.cents=store.finance?.cents;
        if(!request.method)throw new Error("Selecione o meio usado antes de registrar o recebimento.");
      }
      const d=act==="inspect" ? await api("operar",request) : await mutate("operar",request);
      if(d.finance)store.finance=d.finance;
      if(act==="inspect")store.checked=d;
      else {const current=projectConfirmed(d);store.checked=null;setNotice(current?d.message:"Comando recuperado; o registro já tem uma revisão mais recente.");if(current && d.code)store.card=d;}
    }
    await reconcile();render();
    if(act==="quote"||act==="pay")document.querySelector("#checkout .amount-card")?.scrollIntoView({behavior:"smooth",block:"center"});
    if(["inspect","checkin","close"].includes(act)){
      const details=document.querySelector("#checkout details");if(details)details.open=true;
      document.getElementById("code")?.focus();
    }
  }catch(err){
    if(act==="begin")showLanding(err.message);
    else if(act==="guestRequest")counterNotice(err.message,true);
    else if(err.status===401){store.data=null;showLanding("Sua sessão expirou. Inicie uma nova demonstração.");}
    else {
      store.checked=null;
      if(err.code==="stale_revision") try{await load();}catch{}
      setNotice(err.message,true);render();document.getElementById("code")?.focus();
    }
  }finally{
    inFlight=false; if(target.isConnected) target.disabled=false;
  }
});
if(location.pathname==="/"){
  showLanding();
  api("painel").then(d=>{if(!inFlight&&!store.data){store.data=d;render();}}).catch(()=>{});
  setInterval(async()=>{
    if(!store.data || store.kind!=="parking" || inFlight || store.code || document.hidden || document.querySelector("dialog"))return;
    try{
      const next=await api("painel");
      if(inFlight||store.kind!=="parking"||store.code||document.querySelector("dialog"))return;
      if(JSON.stringify(next.operations)!==JSON.stringify(store.data.operations)){
        const y=window.scrollY;store.data=next;render();window.scrollTo(0,y);
      }
    }catch{}
  },1300);
}else {
  presentGuest();
  window.addEventListener("hashchange", presentGuest);
  if(location.pathname==="/entrada") {
    document.addEventListener("visibilitychange",()=>{
      if(!document.hidden && !inFlight){clearTimeout(guestTimer);syncGuest(++guestGeneration);}
    });
    window.addEventListener("pageshow", e=>{if(e.persisted&&!inFlight){clearTimeout(guestTimer);syncGuest(++guestGeneration);}});
  }
}
