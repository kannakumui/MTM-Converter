// A named, evidence-bound grammar. Source values are JSON escaped twice
// (JSON string inside a grammar literal), never interpolated as grammar rules.
export function compileGrammar(schema,hints=[]){
  const slots=Object.keys(schema.properties.actions.properties);
  if(!slots.every((s,i)=>s==='s'+(i+1)))throw Error('字段顺序无效');
  const lit=s=>JSON.stringify(s);
  const event=schema.$defs.event;
  function definition(hint){
    const fields=[];
    for(const [name,f] of Object.entries(event.properties)){
      let choices=f.enum;
      if(hint){
        if(name==='变化'&&!hint.tool)choices=choices.filter(x=>x!=='使用工具');
        if(name==='关系'&&!hint.parallel)choices=choices.filter(x=>x!=='同时');
        if(hint.grouped){
          if(name==='关系'){
            if(!hint.companion)choices=choices.filter(x=>x!=='附带');
            if(!hint.interrupted)choices=choices.filter(x=>x!=='中断');
          }
          if(name==='去向'&&!hint.destination)continue;
        }
        if((name==='工具'&&!hint.tool)||(name==='状态'&&!hint.uncertain))continue;
        if(name==='数量'){
          choices=hint.quantities.filter(q=>q.length<=10);
          if(!choices.length)continue;
        }
      }
      const value=choices?'('+choices.map(v=>lit(JSON.stringify(v))).join(' | ')+')':
        (f.maxLength?'short':'value');
      const entry=lit((fields.length?',':'')+JSON.stringify(name)+':')+' '+value;
      fields.push(event.required.includes(name)?entry:'('+entry+')?');
    }
    return fields.join(' ');
  }
  const unique=new Map(),defs=[];
  const keys=slots.map((k,i)=>{
    const item=definition(hints[i]);
    const opt=hints[i]?.respond?'':'?';
    const key=opt+item;
    if(!unique.has(key)){
      const n=unique.size;
      unique.set(key,n);
      defs.push('group'+n+' ::= "[" (item'+n+' ("," item'+n+')*)'+opt+' "]"',
                'item'+n+' ::= "{" '+item+' "}"');
    }
    return lit(JSON.stringify(k)+':')+' group'+unique.get(key);
  }).join(' "," ');
  return [
    'root ::= '+lit('{"actions":{')+' '+keys+' "}}"',...defs,
    'value ::= '+lit('"')+' char{0,48} '+lit('"'),
    'short ::= '+lit('"')+' char{0,10} '+lit('"'),
    'char ::= [^"\\\\\\x00-\\x1f]'
  ].join('\n');
}
