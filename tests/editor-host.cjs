const vscode = require('vscode');
const assert = require('node:assert/strict');
const fs = require('node:fs');
exports.run = async () => {
  const extension = vscode.extensions.getExtension('MasterManoj9.devops-rag-review');
  assert.ok(extension);
  await extension.activate();
  assert.ok((await vscode.commands.getCommands()).includes('devopsRag.suggest'));
  const doc=await vscode.workspace.openTextDocument({language:'python',content:'def add(a, b):\n    '});
  const editor=await vscode.window.showTextDocument(doc);
  const pos=doc.positionAt(doc.getText().length);
  editor.selection=new vscode.Selection(pos,pos);
  const previous=global.fetch;
  let called=false;
  global.fetch=async url=>{called=url==='http://127.0.0.1:11434/api/chat';return {ok:true,json:async()=>({message:{content:'return a + b'}})}};
  try{
    await vscode.commands.executeCommand('devopsRag.suggest');
    for(let i=0;i<30&&!called;i++)await new Promise(resolve=>setTimeout(resolve,200));
    assert.ok(called);
    await new Promise(resolve=>setTimeout(resolve,600));
    await vscode.commands.executeCommand('editor.action.inlineSuggest.commit');
    assert.ok(doc.getText().includes('return a + b'));
    fs.writeFileSync(process.env.RESULT_FILE,'Inline command and acceptance passed');
    await vscode.commands.executeCommand('workbench.action.revertAndCloseActiveEditor');
  }finally{global.fetch=previous}
};
