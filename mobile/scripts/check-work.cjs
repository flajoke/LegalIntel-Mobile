/* Real repository, transport and store with in-memory storage; no listeners or model. */
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict'),ts=require('typescript');
const root=path.resolve(__dirname,'../src'),cache=new Map(),storage=new Map(),requests=[];
let counter=1,late,waitForResponse=false;
const id=()=>`00000000-0000-4000-8000-${String(counter++).padStart(12,'0')}`;
const oldId=id(),time='2026-12-06T10:00:00Z';
const corpus={version:'test',checked_on:'2026-12-06',documents:32,chunks:32};
const dismissal={version:1,scenario:'dismissal_dispute',description:'Синтетический спор об увольнении',as_of_date:'2026-12-06',
 answers:{jurisdiction:'russia',employment_type:'employment',dismissal_stage:'dismissed',dismissal_basis:'discipline',dismissal_date:'2026-12-01',order_received:'yes',order_received_date:'2026-12-02',explanation_requested:'no',dismissal_goal:'reinstate',case_documents:'contract,order,messages'},
 confirmed:true,status:'complete',question:null,fields:[],progress:{answered:10,total:10},summary:[],notices:[],sources:[],corpus};
const overtime={...dismissal,scenario:'work_conditions',description:'Синтетические переработки',answers:{jurisdiction:'russia',employment_type:'employment',issue_kind:'overtime',overtime_initiative:'employer',time_accounting:'daily',work_time_kind:'regular',hours_period:'ноябрь 2026',scheduled_hours:'160',actual_hours:'184',overtime_consent:'no',overtime_payment:'none',work_goal:'pay',case_documents:'contract,schedule,messages'},progress:{answered:13,total:13}};
const routing={topics:['work_conditions'],description:'Работаю в России, не оплачивают переработки',facts:[{field:'jurisdiction',value:'russia',evidence:'в России'}],requires_new_case:true,outside_scope:false};
const initial={version:3,conversations:[{id:oldId,title:'Увольнение',createdAt:time,updatedAt:time,draft:'',messages:[],scenario:'dismissal_dispute',assistantMode:'ai',workCase:dismissal}],activeId:oldId,newDraft:'',settings:{apiUrl:'',theme:'system'}};
storage.set('@legalintel/chats/v3',JSON.stringify(initial));
function reply(p){
 let value=p.work_state?{...dismissal,...p.work_state}:null,pending=[],nextRouting=null;
 if(p.action.kind==='message') nextRouting=routing;
 else if(p.action.kind==='select_topic'){
   assert.equal(p.work_state,null,'fork must not send the old case');assert.equal(p.salary_state,null);
   value={...overtime,answers:{},confirmed:false,status:'collecting',progress:{answered:0,total:13}};
   pending=[{field:'jurisdiction',value:'russia',evidence:'в России',label:'Страна',display_value:'Россия',previous_value:null}];
 }else if(p.action.kind==='accept')value={...overtime,answers:{jurisdiction:'russia'},confirmed:false,status:'collecting',progress:{answered:1,total:13}};
 return {conversation_id:p.conversation_id,client_message_id:p.client_message_id,mode:'ai',request_id:id(),prompt_version:'test',
  message:{id:id(),role:'assistant',content:'Синтетический ответ',created_at:time},case:null,work_case:value,scenario:value?.scenario??null,routing:nextRouting,candidates:pending,sources:[]};
}
async function request(_base,url,init){
 assert.equal(url,'/api/v1/work/turn');const p=JSON.parse(init.body);requests.push(p);
 const response=reply(p);
 if(waitForResponse){waitForResponse=false;return new Promise(resolve=>{late=()=>resolve(response);});}
 return response;
}
function load(file){
 if(cache.has(file))return cache.get(file).exports;
 const module={exports:{}};cache.set(file,module);
 const source=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,esModuleInterop:true}}).outputText;
 const req=name=>{
  if(name==='react')return {useSyncExternalStore:()=>undefined};
  if(name==='expo-crypto')return {randomUUID:id};
  if(name==='@react-native-async-storage/async-storage')return {getItem:async k=>storage.get(k)??null,setItem:async(k,v)=>storage.set(k,v),multiRemove:async keys=>keys.forEach(k=>storage.delete(k)),removeItem:async k=>storage.delete(k)};
  if(name==='@/services/api')return {defaultApiUrl:()=>'',request,ApiError:Error};
  const base=name.startsWith('@/')?path.join(root,name.slice(2)):path.resolve(path.dirname(file),name);
  return load(base+'.ts');
 };
 vm.runInNewContext(source,{require:req,module,exports:module.exports,Date,JSON,Map,Set,Promise,AbortController,console,setTimeout,clearTimeout},{filename:file});
 return module.exports;
}
(async()=>{
 const {chatStore:store}=load(path.join(root,'state/chatStore.ts'));
 const analysis=load(path.join(root,'domain/analysis.ts')),documents=load(path.join(root,'domain/documents.ts'));
 const {decodeChatData}=load(path.join(root,'data/chatRepository.ts'));
 await store.initialize();const before=analysis.caseFingerprint(dismissal);
 const draft={id:id(),scenario:'dismissal_dispute',template:'employer',templateVersion:'test',title:'Test',text:'Synthetic old document '.repeat(8),details:documents.emptyLetterDetails(),caseFingerprint:before,createdAt:time,updatedAt:time,reviewed:false,warnings:[],sources:[]};
 assert.equal(await store.addDocumentDraft(oldId,draft),true,'work cases must retain documents');
 store.setDraft(routing.description);await store.send();
 assert.equal(store.getSnapshot().data.conversations[0].workCase.scenario,'dismissal_dispute');
 assert.equal(analysis.caseFingerprint(store.getSnapshot().data.conversations[0].workCase),before);
 await store.chooseWorkTopic('work_conditions');
 const state=store.getSnapshot().data,newId=state.activeId,old=state.conversations.find(c=>c.id===oldId),fresh=state.conversations.find(c=>c.id===newId);
 assert.notEqual(newId,oldId);assert.equal(old.workRouting,undefined);assert.equal(old.documentDrafts[0].text,draft.text);
 assert.equal(analysis.caseFingerprint(old.workCase),before,'changing topic must not overwrite the old situation');
 assert.equal(fresh.workCase.scenario,'work_conditions');assert.equal(fresh.workCase.confirmed,false);assert.equal(fresh.aiCandidates.length,1);
 assert.equal(requests[1].action.kind,'select_topic');assert.equal(requests[1].routing.requires_new_case,false);
 await store.sendAIAction('accept','Сохранить сведения');
 let current=store.getSnapshot().data.conversations.find(c=>c.id===newId);
 const messages=JSON.stringify(current.messages),fingerprint=analysis.caseFingerprint(current.workCase);
 assert.equal(await store.saveWorkRefinement(newId,fingerprint,overtime),true);
 current=store.getSnapshot().data.conversations.find(c=>c.id===newId);
 assert.equal(JSON.stringify(current.messages),messages,'native refinements must not append chat messages');
 assert.equal(await store.saveWorkRefinement(newId,fingerprint,overtime),false,'stale refinements must be rejected');
 const restored=decodeChatData(storage.get('@legalintel/chats/v3'));
 assert.equal(restored.conversations.find(c=>c.id===oldId).workCase.scenario,'dismissal_dispute');
 assert.equal(restored.conversations.find(c=>c.id===newId).workCase.answers.actual_hours,'184');
 assert.notEqual(analysis.caseFingerprint({...overtime,scenario:'dismissal_dispute'}),analysis.caseFingerprint(overtime),'case identity must include the segment');
 waitForResponse=true;store.setDraft('Новая тема');const running=store.send();
 for(let i=0;i<30&&!late;i++)await new Promise(resolve=>setTimeout(resolve,1));
 assert.ok(late);await store.bindAccount(id());late();await running;
 assert.equal(store.getSnapshot().data.conversations.length,0,'a late response must not enter another account');
 console.log('Offline work checks: PASS (topic fork, original facts/documents preserved, acceptance, silent refinement, reload, stale and cross-account protection)');
})().catch(e=>{console.error(e);process.exitCode=1;});
