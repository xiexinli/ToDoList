import {consume} from './client.mjs';
const base=process.argv[2]||'http://127.0.0.1:8769';
try {
  const result=await consume(base,{request_id:'demo-001',text:'你好，SSE🙂',mode:'normal'},
    {signal:AbortSignal.timeout(5000),onEvent:c=>console.log(c.seq,c.state,c.text)});
  console.log('最终状态',result);
} catch(e) {
  console.error(e.name,e.message,'；不自动重试，不将部分文本标成成功');process.exitCode=1;
}
