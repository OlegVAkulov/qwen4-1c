// Detect stalls only. XML and receipt comparisons always use original bytes.
export function stableCode(text){
 const literals=[];
 if(text.includes('\0'))return text;
 let broken=false;
 const src=text.replace(/"(?:[^"]|"")*"|\/\/[^\r\n]*|"/g,s=>{
  if(s==='"')broken=true;
  if(s.startsWith('//')&&!/^\/\/\s*(?:#|@|bslls|bsl-language-server|NOSONAR)/iu.test(s))return '';
  literals.push(s);
  return '\0';
 });
 if(broken)return text;
 return JSON.stringify([src.split(/\r?\n/).map(l=>l.trimEnd()).filter(Boolean),literals]);
}
export function versionKey(files, args){
 return JSON.stringify([Object.entries(files).sort(([a],[b])=>a.localeCompare(b)).map(([k,v])=>[k,k.endsWith('.xml')?v:stableCode(v)]),args]);
}
export class Failures {
 #failed=new Map();
 #seen=new Set();
 repeated(k){return this.#seen.has(k)}
 get(k){const r=this.#failed.get(k);if(r)return {...r,duplicate:true,executed:false}}
 store(k,r,semantic=k){
  if(r.accepted===false && r.errors?.length)this.#seen.add(semantic);
  if(r.accepted===true){this.#failed.clear();this.#seen.clear();}
  else if(r.accepted===false && ['gate','LOCAL','LOCAL import'].includes(r.stage) && r.errors?.length)
   this.#failed.set(k,r);
  return r;
 }
}
