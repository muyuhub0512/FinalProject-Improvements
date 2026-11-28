const $ = id => document.getElementById(id);
let model = {loaded:false}, busy = false, playing = false, timer = null, zeroOpen = false, toastTimer = null;
let editorModel = null, editorDrafts = null, editorMode = null;
const registers = ['rax','rcx','rdx','rbx','rsp','rbp','rsi','rdi','r8','r9','r10','r11','r12','r13','r14'];
const flows = ['Sequential Execution','Unconditional Jump','Conditional Branch — Taken','Conditional Branch — Not Taken','Function Call (CALL)','Function Return (RET)','Program Halted','Execution Exception'];
const states = {1:'AOK',2:'HLT',3:'ADR',4:'INS'};
const address = (n, width=3) => '0x'+BigInt(n).toString(16).padStart(width,'0');
const td = (row, value) => {const cell = row.insertCell();cell.textContent=value;return cell;};
function notice(text,success=false){$('message').classList.toggle('success-toast',success);$('message').textContent=text;$('message').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('message').hidden=true,8000);}
function pause(){playing=false;clearTimeout(timer);timer=null;controls();}
async function request(action, body={}){
    const response=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const data=await response.json();
    if(!response.ok){if(data.loaded===false){model={loaded:false};closeEditor();render();}throw Error(data.error||'Request failed');}
    return data;
}
async function act(action,body={}){
    if(busy)return false;
    busy=true;controls();
    try{model=await request(action,body);render();return true;}
    catch(e){pause();notice(e.message);return false;}
    finally{busy=false;controls();}
}
function controls(){
    const loaded=model.loaded, n=model.step||0, count=model.count||0;
    const forward=loaded&&(n<count||model.live_stat===1);
    const stopped=loaded&&model.state.stat!==1;
    const editing=editorModel!==null;
    $('start').disabled=editing||busy||!loaded||n===0;
    $('previous').disabled=editing||busy||!loaded||n===0;
    $('next').disabled=editing||busy||!forward||playing;
    $('end').disabled=editing||busy||!forward||playing;
    $('play').disabled=editing||busy||!forward||playing;
    $('pause').disabled=!playing;
    $('rewind').disabled=editing||busy||!loaded||stopped||playing;
    $('edit').disabled=editing||busy||!loaded||playing;
    $('stepInput').disabled=editing||busy||!loaded||playing;
    $('upload').disabled=editing||busy;
    $('emptyUpload').disabled=editing||busy;
    $('interval').disabled=playing||editing;
    $('cancelEditor').disabled=busy;
    $('applyEditor').disabled=busy;
    $('editMode').disabled=busy;
    document.querySelectorAll('.line-edit').forEach(input=>input.readOnly=busy);
    $('status').className='status'+(playing?' running':loaded&&model.state.stat>2?' error':'');
    $('statusText').textContent=busy?'Processing…':!loaded?'No program loaded':editing?'Editing program':playing?'Auto run active':model.pending_edit?'Edit staged · Ready to execute':model.state.stat===2?'Program halted':model.state.stat>2?'Execution exception':'Execution paused';
}
function rowFor(pc,rows){if(pc===undefined||pc===null)return -1;const n=BigInt(pc);const exact=rows.findIndex(r=>r.machine&&r.kind!=='data'&&BigInt(r.address)===n);return exact>=0?exact:rows.findIndex(r=>r.machine&&BigInt(r.address)<=n&&n<BigInt(r.address)+BigInt(r.machine.length/2));}
function render(){
    $('empty').hidden=model.loaded;$('listing').hidden=!model.loaded;$('editorForm').hidden=editorModel===null;
    $('fileName').textContent=model.loaded?model.name:'Program';
    const s=model.loaded?model.state:null,p=model.previous,rows=model.rows||[];
    $('stepInput').value=model.step||0;$('stepInput').max=model.count||0;$('stepTotal').textContent='/ '+(model.count||0);
    $('pc').textContent=s?address(s.pc):'—';$('pc').classList.toggle('changed',!!(p&&s.pc!==p.pc));
    $('stat').textContent=s?states[s.stat]||s.stat:'—';$('stat').className='stat'+(s&&s.stat===2?' stopped':s&&s.stat>2?' fault':'');
    for(const cc of ['zf','sf','of']){$(cc).textContent=s?s.cc[cc]:'—';$(cc).classList.toggle('changed',!!(p&&s.cc[cc]!==p.cc[cc]));}
    const active=s&&s.stat===1?rowFor(s.pc,rows):-1;
    $('codeRows').replaceChildren();
    rows.forEach((r,i)=>{const tr=$('codeRows').insertRow();td(tr,String(i+1).padStart(2,'0'));td(tr,r.address===null?'':address(r.address));td(tr,r.machine);const sourceCell=td(tr,r.assembly);sourceCell.ondblclick=()=>{if(!$('edit').disabled)openEditor(i);};sourceCell.title='Double-click to edit program';if(i===active)tr.classList.add('active');if(r.address===null)tr.classList.add('comment');});
    if(active>=0){const tr=$('codeRows').rows[active],box=$('codeScroll');if(tr.offsetTop<box.scrollTop+35||tr.offsetTop+tr.offsetHeight>box.scrollTop+box.clientHeight){box.scrollTop=Math.max(0,tr.offsetTop-box.clientHeight/2);}}
    const f=model.flow;
    $('flowFrom').textContent=f?address(f.pc_before):'—';$('flowTo').textContent=f?address(f.pc_after):'—';$('flowType').textContent=f?flows[f.flow_type]||'Unknown':s?'Ready for execution':'—';
    const from=f?rowFor(f.pc_before,rows):-1,to=f?rowFor(f.pc_after,rows):-1;
    $('fromLine').textContent=from>=0?'Line '+(from+1):'';$('toLine').textContent=to>=0?'Line '+(to+1):'';
    $('registerRows').replaceChildren();$('zeroRows').replaceChildren();let nonzero=0;
    if(s)registers.forEach((name,i)=>{const nz=BigInt(s.reg[i])!==0n;if(nz)nonzero++;const tr=$(nz?'registerRows':'zeroRows').insertRow();td(tr,'%'+name);td(tr,s.reg[i]);if(p&&s.reg[i]!==p.reg[i])tr.classList.add('changed');});
    $('regCount').textContent=s?nonzero+' non-zero':'—';$('zeros').hidden=!s||nonzero===15;$('zeroCount').textContent=(15-nonzero)+' zero-value registers';$('zeroTable').hidden=!s||!zeroOpen;$('zeros').setAttribute('aria-expanded',String(zeroOpen));
    $('memoryRows').replaceChildren();
    if(s){const words=new Map();for(const [a,b] of Object.entries(s.memory)){const i=Number(a),base=i-i%8;words.set(base,(words.get(base)||0n)|(BigInt(b)<<BigInt((i-base)*8)));}for(const [base,val] of [...words.entries()].sort((a,b)=>a[0]-b[0])){if(val===0n)continue;const tr=$('memoryRows').insertRow();td(tr,address(base,4));td(tr,address(val,16));if(p&&Array.from({length:8},(_,j)=>(s.memory[base+j]||0)!==(p.memory[base+j]||0)).some(Boolean))tr.classList.add('changed');}}
    if(!s){for(const id of ['registerRows','memoryRows']){const c=td($(id).insertRow(),'No program loaded');c.colSpan=2;c.className='placeholder';}}
    controls();
}
async function tick(){if(!playing)return;const ok=await act('next');if(!ok||!playing||!(model.step<model.count||model.live_stat===1)){pause();return;}timer=setTimeout(tick,Number($('interval').value)*1000);}
$('play').onclick=()=>{const interval=Number($('interval').value);if(!Number.isFinite(interval)||interval<0.05||interval>60){notice('Enter an interval between 0.05 and 60 seconds.');return;}playing=true;controls();tick();};
$('pause').onclick=pause;
$('start').onclick=()=>{pause();act('view',{step:0});};
$('previous').onclick=()=>{pause();act('view',{step:model.step-1});};
$('next').onclick=()=>act('next');$('end').onclick=()=>act('end');$('rewind').onclick=()=>act('rewind');
$('stepInput').addEventListener('keydown',e=>{if(e.key==='Enter'){const value=Number(e.target.value);if(e.target.value===''||!Number.isInteger(value)||value<0||value>model.count){notice('Enter a recorded step.');e.target.value=model.step;return;}act('view',{step:value});e.target.blur();}});
$('stepInput').addEventListener('change',()=>{if(!busy&&model.loaded){const value=Number($('stepInput').value);if($('stepInput').value!==''&&Number.isInteger(value)&&value>=0&&value<=model.count&&value!==model.step)act('view',{step:value});else $('stepInput').value=model.step;}});
$('zeros').onclick=()=>{zeroOpen=!zeroOpen;$('zeroTable').hidden=!zeroOpen;$('zeros').setAttribute('aria-expanded',String(zeroOpen));};
$('upload').onclick=$('emptyUpload').onclick=()=>{pause();$('fileInput').click();};
$('fileInput').onchange=async e=>{
    const file=e.target.files[0];e.target.value='';
    if(!file||busy||editorModel!==null)return;
    pause();busy=true;controls();
    try{
        model=await request('load',{name:file.name,text:await file.text()});
        zeroOpen=false;$('codeScroll').scrollTop=0;$('codeScroll').scrollLeft=0;
        clearTimeout(toastTimer);$('message').hidden=true;
        render();
    }catch(err){notice(err.message);}
    finally{busy=false;controls();}
};
function setEditError(text){$('editError').textContent=text;$('editError').hidden=!text;}
let draftRows=[], editWidths=null;
function makeDraft(){return editorModel.rows.map(r=>({address:r.address===null?'':address(r.address),machine:r.machine,assembly:r.assembly,original:r.assembly}));}
function blankRow(source=''){return {address:'',machine:'',assembly:source,original:null};}
function focusRow(index,column='assembly',offset=0){const input=$('codeRows').rows[index]?.querySelector(`[data-column="${column}"]`);if(input){input.focus({preventScroll:true});input.setSelectionRange(offset,offset);input.scrollIntoView({block:'nearest',inline:'nearest'});}}
function refreshEditor(index=null,column='assembly',offset=0){
    const table=$('codeRows');const scroll=$('codeScroll');const top=scroll.scrollTop,left=scroll.scrollLeft;
    table.replaceChildren();
    draftRows.forEach((r,i)=>{
        const tr=table.insertRow();td(tr,String(i+1).padStart(2,'0'));
        for(const key of ['address','machine','assembly']){
            const cell=td(tr,'');
            if(key!=='assembly'&&editorMode==='assembly'){cell.textContent=r[key];if(r.assembly!==r.original)cell.classList.add('stale-code');continue;}
            const input=document.createElement('input');input.type='text';input.className='line-edit';input.value=r[key];input.spellcheck=false;input.autocomplete='off';input.dataset.column=key;input.setAttribute('aria-label',`Line ${i+1} ${key}`);cell.append(input);
            input.oninput=()=>{r[key]=input.value;if(key==='assembly'&&editorMode==='assembly'){tr.cells[1].classList.toggle('stale-code',r.assembly!==r.original);tr.cells[2].classList.toggle('stale-code',r.assembly!==r.original);}};
            input.onkeydown=e=>{
                if(e.key==='Escape'){e.preventDefault();if(!busy){closeEditor();render();}return;}
                if(busy||key!=='assembly')return;
                const start=input.selectionStart,end=input.selectionEnd;
                if(e.key==='Enter'){e.preventDefault();if(editorMode==='assembly'){const rest=r.assembly.slice(end);r.assembly=r.assembly.slice(0,start);draftRows.splice(i+1,0,blankRow(rest));}else draftRows.splice(i+1,0,blankRow());refreshEditor(i+1);}
                else if(e.key==='Backspace'&&!e.ctrlKey&&!e.metaKey&&start===0&&end===0&&i>0&&editorMode==='assembly'){e.preventDefault();const prev=draftRows[i-1],len=prev.assembly.length;prev.assembly+=r.assembly;draftRows.splice(i,1);refreshEditor(i-1,'assembly',len);}
                else if(e.key==='Delete'&&start===r.assembly.length&&end===start&&i+1<draftRows.length&&editorMode==='assembly'){e.preventDefault();r.assembly+=draftRows[i+1].assembly;draftRows.splice(i+1,1);refreshEditor(i,'assembly',start);}
                else if((e.ctrlKey||e.metaKey)&&e.key==='Backspace'){e.preventDefault();draftRows.splice(i,1);if(!draftRows.length)draftRows.push(blankRow());refreshEditor(Math.min(i,draftRows.length-1));}
                else if(e.key==='ArrowUp'||e.key==='ArrowDown'){const j=i+(e.key==='ArrowUp'?-1:1);if(j>=0&&j<draftRows.length){e.preventDefault();focusRow(j,'assembly',Math.min(start,draftRows[j].assembly.length));}}
            };
            input.onpaste=e=>{if(key!=='assembly'||editorMode!=='assembly')return;const text=e.clipboardData.getData('text').replace(/\r\n?/g,'\n');if(!text.includes('\n'))return;e.preventDefault();const lines=text.split('\n'),before=r.assembly.slice(0,input.selectionStart),after=r.assembly.slice(input.selectionEnd);r.assembly=before+lines[0];const rest=lines.slice(1).map(blankRow);rest[rest.length-1].assembly+=after;draftRows.splice(i+1,0,...rest);refreshEditor(i+rest.length,'assembly',lines.at(-1).length);};
        }
        if(/^0x[0-9a-f]+$/i.test(r.address)&&editorModel.state.stat===1&&BigInt(r.address)===BigInt(editorModel.state.pc)&&r.machine)tr.classList.add('active');
    });
    scroll.scrollTop=top;scroll.scrollLeft=left;if(index!==null)focusRow(index,column,offset);controls();
}
function openEditor(line=null){
    if(busy||!model.loaded||playing||editorModel)return;
    pause();editorModel=model;editorMode=model.assembly_editable?'assembly':'object';
    editorDrafts={assembly:null,object:null};draftRows=makeDraft();
    $('editMode').value=editorMode;$('editMode').options[0].disabled=!model.assembly_editable;
    const table=$('codeRows').closest('table');editWidths=Array.from(table.tHead.rows[0].cells,c=>c.getBoundingClientRect().width);table.style.width=editWidths.reduce((a,b)=>a+b,0)+'px';table.style.tableLayout='fixed';
    Array.from(table.tHead.rows[0].cells).forEach((c,i)=>c.style.width=editWidths[i]+'px');
    $('codeArea').classList.add('editing');setEditError('');$('codeLegend').hidden=true;$('editorForm').hidden=false;
    if(line===null)line=Math.max(0,rowFor(model.state.pc,model.rows));refreshEditor(line);
}
function closeEditor(){
    editorModel=null;editorDrafts=null;editorMode=null;draftRows=[];
    const table=$('codeRows').closest('table');table.style.width='';table.style.tableLayout='';Array.from(table.tHead.rows[0].cells).forEach(c=>c.style.width='');
    $('codeArea').classList.remove('editing');$('editorForm').hidden=true;$('codeLegend').hidden=false;$('listing').hidden=!model.loaded;setEditError('');controls();
}
$('edit').onclick=()=>openEditor();
$('editMode').onchange=()=>{
    editorDrafts[editorMode]=draftRows;editorMode=$('editMode').value;draftRows=editorDrafts[editorMode]||makeDraft();setEditError('');refreshEditor(0);
};
$('cancelEditor').onclick=()=>{closeEditor();render();};
$('editorForm').addEventListener('keydown',e=>{if(e.key==='Escape'&&!busy){e.preventDefault();closeEditor();render();}});
$('editorForm').onsubmit=async e=>{
    e.preventDefault();if(busy||!editorModel)return;
    busy=true;controls();setEditError('');
    const text=draftRows.map(r=>editorMode==='assembly'?r.assembly:(r.address?r.address+': ':'')+r.machine+' | '+r.assembly).join('\n');
    try{model=await request('patch',{mode:editorMode,text});closeEditor();render();if(model.last_edit)notice('Restored step '+model.last_edit.target+'. Old future history discarded. Ready to execute.',true);}
    catch(err){if(editorModel)setEditError(err.message);else notice(err.message);}
    finally{busy=false;controls();}
};
render();act('status');
