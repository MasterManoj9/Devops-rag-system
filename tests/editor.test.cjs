const {test}=require('node:test');
const assert=require('node:assert/strict');
const {complete}=require('../editor/local');
test('only sends to localhost, trims code fences and handles offline errors', async()=>{
  global.fetch=async (url,opts)=>{
    assert.equal(url,'http://127.0.0.1:11434/api/chat');
    assert.ok(JSON.parse(opts.body).messages[1].content.includes('a<CURSOR>b'));
    return {ok:true,json:async()=>({message:{content:'\x60\x60\x60python\n    return a\n\x60\x60\x60'}})};
  };
  const args=['model','python','a','b',new AbortController().signal];
  assert.equal(await complete(...args),'    return a');
  global.fetch=async()=>({ok:false,status:503});
  await assert.rejects(complete(...args),/503/);
});
