exports.complete = async (model,language,before,after,signal) => {
  const response = await fetch('http://127.0.0.1:11434/api/chat',{
    method:'POST', headers:{'Content-Type':'application/json'},
    signal:AbortSignal.any([signal,AbortSignal.timeout(90000)]),
    body:JSON.stringify({model,stream:false,think:false,options:{temperature:0,num_predict:128},
      messages:[{role:'system',content:'Return only the missing code at <CURSOR>. Preserve indentation. No fences or explanation.'},
                {role:'user',content:`${language}\n${before}<CURSOR>${after}`}]})
  });
  if (!response.ok) throw Error(`HTTP ${response.status}`);
  return (await response.json()).message.content.replace(/^\x60{3}\w*\n?|\n?\x60{3}\s*$/g,'').trimEnd();
};
