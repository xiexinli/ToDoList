import assert from 'node:assert/strict';
import {Parser,Collector,consume} from './client.mjs';
const encoder=new TextEncoder(), id='demo-001';
function event(seq,kind='delta',text='你',code='') {return {request_id:id,seq,kind,text,code};}
function wire(e,sep='\n') {return `id: ${id}:${e.seq}${sep}event: ${e.kind}${sep}data: ${JSON.stringify(e)}${sep}${sep}`;}
function parse(s,chunk=9999) {
  const c=new Collector(id),p=new Parser(f=>c.accept(f)),b=encoder.encode(s);
  for(let i=0;i<b.length;i+=chunk)p.feed(b.slice(i,i+chunk));p.feed(new Uint8Array(),true);return c.finish();
}
let passed=0;
async function test(name,fn) {await fn();passed++;console.log(`PASS ${passed} ${name}`);}
const normal=wire(event(1))+wire(event(2,'delta','好🙂'))+wire(event(3,'done','你好🙂'));
await test('同块多帧与中文emoji',()=>assert.deepEqual(parse(normal),{state:'DONE',text:'你好🙂',seq:3}));
await test('每字节分片含UTF8中间截断',()=>assert.equal(parse(normal,1).text,'你好🙂'));
await test('CRLF分片',()=>assert.equal(parse(wire(event(1),'\r\n')+wire(event(2,'done','你'),'\r\n'),1).state,'DONE'));
await test('单CR分行',()=>assert.equal(parse(wire(event(1),'\r')+wire(event(2,'done','你'),'\r'),1).state,'DONE'));
await test('注释心跳不进入文本',()=>assert.equal(parse(': heartbeat\n\n'+normal,2).text,'你好🙂'));
await test('多data行拼接为换行',()=>{let out;const p=new Parser(f=>out=f.data);p.feed(encoder.encode('data: first\ndata: second\n\n'),true);assert.equal(out,'first\nsecond');});
await test('不完整帧EOF不派发',()=>assert.equal(parse(wire(event(1)).slice(0,-1)).seq,0));
await test('无终帧INCOMPLETE',()=>assert.equal(parse(wire(event(1))).state,'INCOMPLETE'));
await test('重复序号拒绝',()=>assert.throws(()=>parse(wire(event(1))+wire(event(1))),/CONTRACT/));
await test('跳号拒绝',()=>assert.throws(()=>parse(wire(event(2))),/CONTRACT/));
await test('错误来源拒绝',()=>assert.throws(()=>parse(wire({...event(1),request_id:'demo-002'})),/CONTRACT/));
await test('损坏JSON拒绝',()=>assert.throws(()=>parse('event: delta\ndata: {bad\n\n')));
await test('超大未结束行拒绝',()=>assert.throws(()=>parse('data: '+ 'x'.repeat(65537)),/FRAME_TOO_LARGE/));
await test('非法UTF8拒绝',()=>assert.throws(()=>new Parser(()=>{}).feed(new Uint8Array([0xff]),true)));
await test('终帧摘要不匹配拒绝',()=>assert.throws(()=>parse(wire(event(1))+wire(event(2,'done','错'))),/BAD_DONE/));
await test('终帧后数据拒绝',()=>assert.throws(()=>parse(normal+wire(event(4))),/AFTER_TERMINAL/));
await test('业务error保留部分文本',()=>assert.deepEqual(parse(wire(event(1))+wire(event(2,'error','','DEMO_FAILURE'))),{state:'FAILED',text:'你',seq:2}));
const base=process.argv[2];assert.ok(base,'需要测试服务地址');
const body={request_id:id,text:'你好🙂',mode:'normal'};
await test('真实POST流成功且增量早于完成',async()=>{
  const start=performance.now();let first;
  const result=await consume(base,body,{onEvent:c=>{if(c.seq===1)first=performance.now()-start;}});
  const end=performance.now()-start;assert.equal(result.state,'DONE');assert.equal(result.text,body.text);assert.ok(first<end-40);
  console.log(`实测first_delta=${first.toFixed(1)}ms total=${end.toFixed(1)}ms；合成I/O，非模型性能`);
});
await test('真实HTTP422先于流处理',async()=>assert.rejects(()=>consume(base,{...body,text:' '}),/HTTP_422/));
await test('真实200中的业务error',async()=>assert.equal((await consume(base,{...body,mode:'error'})).state,'FAILED'));
await test('真实HTTP结束但缺业务终帧',async()=>assert.equal((await consume(base,{...body,mode:'truncated'})).state,'INCOMPLETE'));
await test('重连请求明确409非自动重发',async()=>{
 const r=await fetch(`${base}/v1/stream`,{method:'POST',headers:{'Content-Type':'application/json','Last-Event-ID':'demo-001:1'},body:JSON.stringify(body)});assert.equal(r.status,409);
});
await test('AbortController取消并观察本地生成器退出',async()=>{
 const before=(await (await fetch(`${base}/health`)).json()).closed_streams;
 const a=new AbortController();
 await assert.rejects(()=>consume(base,{...body,text:'测试取消后不会继续显示这段字符'}, {signal:a.signal,onEvent:c=>{if(c.seq===1)a.abort();}}),e=>e.name==='AbortError');
 let closed=false;
 for(let i=0;i<20;i++) {const n=(await (await fetch(`${base}/health`)).json()).closed_streams;if(n>before){closed=true;break;}await new Promise(r=>setTimeout(r,25));}
 assert.ok(closed);console.log('本fixture closed_streams增长；不证明真实远端模型已停止');
});
console.log(`RESULT ${passed} checks passed; usage=N/A（未调用模型）`);
