const vscode = require('vscode');
const {complete} = require('./local');

exports.activate = context => {
  const {commands, workspace, languages, window} = vscode;
  const register = (cmd, fn) => context.subscriptions.push(commands.registerCommand(cmd,fn));
  register('devopsRag.queue', () => vscode.env.openExternal(vscode.Uri.parse('http://127.0.0.1:8001')));
  const supported = ['python','javascript','typescript','typescriptreact'];
  let pending;
  register('devopsRag.suggest', () => {
    const editor = window.activeTextEditor;
    if (!editor || !workspace.isTrusted || !supported.includes(editor.document.languageId))
      return window.showInformationMessage('Open Python, JavaScript, TypeScript or TSX in a trusted workspace.');
    pending = {doc:editor.document, position:editor.selection.active, version:editor.document.version};
    return commands.executeCommand('editor.action.inlineSuggest.trigger');
  });
  context.subscriptions.push(languages.registerInlineCompletionItemProvider(supported, {
    async provideInlineCompletionItems(doc,pos,ctx,token) {
      if (!pending || pending.doc !== doc || pending.version !== doc.version ||
          !pending.position.isEqual(pos) || ctx.triggerKind !== vscode.InlineCompletionTriggerKind.Invoke) return [];
      pending = undefined;
      const controller = new AbortController();
      const cancel = token.onCancellationRequested(()=>controller.abort());
      try {
        const text = doc.getText();
        const offset = doc.offsetAt(pos);
        const version = doc.version;
        const suggestion = await complete(workspace.getConfiguration('devopsRag').get('model','qwen3:8b'),
          doc.languageId,text.slice(Math.max(0,offset-3500),offset),text.slice(offset,offset+600),controller.signal);
        return !suggestion || token.isCancellationRequested || doc.version!==version ? [] :
          [new vscode.InlineCompletionItem(suggestion,new vscode.Range(pos,pos))];
      } catch(e) {
        if (!token.isCancellationRequested) window.showErrorMessage(`Check local Ollama and model availability. ${e.message}`);
        return [];
      } finally { cancel.dispose(); }
    }
  }));
};
