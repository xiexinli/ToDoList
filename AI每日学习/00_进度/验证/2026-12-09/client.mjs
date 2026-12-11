// 无依赖教学子集；fetch/TextDecoder可用于现代浏览器，实测环境为Node。
export class Parser {
  constructor(onFrame) {
    this.onFrame=onFrame; this.decoder=new TextDecoder('utf-8',{fatal:true});
    this.buffer=''; this.data=[]; this.event=''; this.id=''; this.size=0;
  }
  line(s) {
    if(s==='') {
      if(this.data.length) this.onFrame({event:this.event||'message',id:this.id,data:this.data.join('\n')});
      this.data=[]; this.event=''; this.id=''; this.size=0; return;
    }
    this.size+=s.length;
    if(this.size>65536) throw Error('FRAME_TOO_LARGE');
    if(s.startsWith(':')) return;
    const p=s.indexOf(':'); const k=p<0?s:s.slice(0,p);
    let v=p<0?'':s.slice(p+1); if(v.startsWith(' '))v=v.slice(1);
    if(k==='data')this.data.push(v);
    else if(k==='event')this.event=v;
    else if(k==='id') {if(v.includes('\0'))throw Error('BAD_ID');this.id=v;}
    // retry与其他字段不用于本协议；本客户端不自动重连。
  }
  feed(bytes, final=false) {
    this.buffer+=this.decoder.decode(bytes,{stream:!final});
    while(true) {
      const m=/\r\n|\r|\n/.exec(this.buffer);
      if(!m)break;
      if(m[0]==='\r' && m.index===this.buffer.length-1 && !final)break;
      const line=this.buffer.slice(0,m.index); this.buffer=this.buffer.slice(m.index+m[0].length);
      this.line(line);
    }
    if(this.buffer.length+this.size>65536)throw Error('FRAME_TOO_LARGE');
    // EOF的未终结行或未遇空行事件不派发。HTTP EOF不等于业务done。
  }
}
export class Collector {
  constructor(requestId) {this.id=requestId;this.seq=0;this.text='';this.state='STREAMING';}
  accept(f) {
    if(this.state!=='STREAMING')throw Error('AFTER_TERMINAL');
    const e=JSON.parse(f.data);
    const keys=['request_id','seq','kind','text','code'];
    if(Object.keys(e).length!==5 || !keys.every(k=>Object.hasOwn(e,k)) ||
       typeof e.text!=='string' || typeof e.code!=='string' ||
       e.request_id!==this.id || !Number.isSafeInteger(e.seq) || e.seq!==this.seq+1 ||
       !['delta','done','error'].includes(e.kind) || f.event!==e.kind || f.id!==`${this.id}:${e.seq}`)
      throw Error('CONTRACT_MISMATCH');
    if(e.kind==='delta') {
      if(!e.text || e.code)throw Error('BAD_DELTA'); this.text+=e.text;
      if(this.text.length>4096)throw Error('RESULT_TOO_LARGE');
    } else if(e.kind==='done') {
      if(e.text!==this.text || e.code)throw Error('BAD_DONE'); this.state='DONE';
    } else {
      if(!e.code || e.text)throw Error('BAD_ERROR');this.state='FAILED';
    }
    this.seq=e.seq;
  }
  finish() {return {state:this.state==='STREAMING'?'INCOMPLETE':this.state,text:this.text,seq:this.seq};}
}
export async function consume(base, body, {signal,onEvent=()=>{}}={}) {
  const r=await fetch(`${base}/v1/stream`,{method:'POST',headers:{'Content-Type':'application/json'},
                                            body:JSON.stringify(body),signal});
  if(!r.ok)throw Error(`HTTP_${r.status}`);
  if(!r.headers.get('content-type')?.startsWith('text/event-stream'))throw Error('CONTENT_TYPE');
  const c=new Collector(body.request_id), p=new Parser(f=>{c.accept(f);onEvent(c);});
  const reader=r.body.getReader();
  try {
    while(true) {const {value,done}=await reader.read(); if(done){p.feed(new Uint8Array(),true);break;}p.feed(value);}
    return c.finish();
  } finally {try{await reader.cancel();}finally{reader.releaseLock();}}
}
