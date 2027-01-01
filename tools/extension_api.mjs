import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const script=fileURLToPath(new URL('./extension_tools.py',import.meta.url));
const str={type:'string'};
export function metadata(ctx,cfg,root,ok){
 const send=(args,signal)=>new Promise((resolve,reject)=>{
  const p=spawn(cfg.python,['-I','-X','utf8','-B',script],{cwd:root,windowsHide:true,signal});
  let data='';
  p.stdout.setEncoding('utf8').on('data',x=>data+=x);
  p.stderr.resume();p.on('error',reject);p.stdin.on('error',reject);
  p.on('close',n=>{try{if(n)throw Error('metadata worker '+n);resolve(JSON.parse(data))}catch(e){reject(e)}});
  p.stdin.end(JSON.stringify(args));
 });
 const api={
  work1c_form:['Штатные form-info и form-edit Work1C для активного Ext/Form.xml. info — структура, sha256 и revision. preview и apply требуют base_sha256 и revision из info. apply проверяет изменения на временном файле перед записью. Добавление без передачи XML. elements: [{input:"Имя",path:"Объект.Поле"}], attributes: [{name:"Имя",type:"string"}], commands: [{name:"Имя",action:"Обработчик"}], formEvents: [{name:"OnOpen",handler:"Имя"}], elementEvents: [{element:"Имя",name:"OnChange",handler:"Имя"}]. into и after задают размещение.',{action:{type:'string',enum:['info','preview','apply']},base_sha256:str,revision:str,into:str,after:str,...Object.fromEntries(['elements','attributes','commands','formEvents','elementEvents'].map(k=>[k,{type:'array',items:{type:'object',additionalProperties:true}}]))},['action']],
  work1c_extension:['Метаданные расширения. list — состав расширения и основной конфигурации, read — дескриптор MDClasses по path с offset. Содержимое управляемой формы Ext/Form.xml находится отдельно в harness-drafts/Form.xml (xcf/logform), validate — раздельная проверка дескрипторов и черновика Form.xml без запуска приложения. Возвращает revision.',{action:{type:'string',enum:['list','read','validate']},path:str,offset:{type:'integer',minimum:0}},['action']],
  work1c_borrow:['Штатный cfe-borrow Work1C. object — Document.Имя, Catalog.Имя, Enum.Имя, CommonModule.Имя, InformationRegister.Имя, AccumulationRegister.Имя или Document.Имя.Form.ИмяФормы. mode ModuleOnly — оболочка, Form — реквизиты привязок формы, All — все реквизиты и табличные части с зависимостями. Для Form и All укажи причину. preview без записи, borrow меняет состав расширения. create_form создаёт Form.xml при отсутствии, существующий файл сохраняется. revision из work1c_extension.',{action:{type:'string',enum:['preview','borrow']},object:str,mode:{type:'string',enum:['ModuleOnly','Form','All']},reason:str,revision:str,create_form:{type:'boolean'}},['action','object','mode','revision']],
  work1c_metadata_patch:['Точная замена фрагмента XML дескриптора по пути из work1c_extension. UUID и идентичность объекта защищены. Формы и BSL через work1c_patch.',{path:str,revision:str,old_text:str,new_text:str},['path','revision','old_text','new_text']],
  work1c_metadata_revert:['Вернуть состав XML к сохранённой версии target. Не меняет черновики BSL, Form.xml или базу.',{revision:str,target:str},['revision','target']]
 };
 for(const [name,[description,properties,required]] of Object.entries(api)){
  ctx.tools.register({name,description,parameters:{type:'object',properties,required,additionalProperties:false},
   output:{schema:{type:'object',additionalProperties:true},render:(_,r)=>[{type:'text',text:JSON.stringify(r)}]},
   async execute(args,e){
    if(!await ok(e.agent,e.agent.model.current(),e.signal))throw Error('workspace');
    const action=name==='work1c_metadata_patch'?'patch':name==='work1c_metadata_revert'?'revert':args.action;
    if(![...properties.action?.enum||[],'patch','revert'].includes(action)||action==='snapshot')throw Error('action');
    if(name==='work1c_form'){
     if(!properties.action.enum.includes(action))throw Error('form action');
     return send({...args,action:'structured_form',operation:action},e.signal);
    }
    return send({...args,action},e.signal);
   }},{when:({agent,modelSelection,signal})=>ok(agent,modelSelection,signal)});
 }
 return async(id,signal)=>{
  const r=await send({action:'snapshot',id},signal);
  if(!r.revision)throw Error(r.error||'snapshot failed');
  return r.revision;
 };
}
