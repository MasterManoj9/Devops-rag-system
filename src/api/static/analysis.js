function renderAnalysis(parent, review) {
 const evidence = review.analysis;
 if (!evidence) {
  const tip=node('details');
  tip.append(node('summary','Additional checks were not run'),node('p','Regenerate this draft with --checks for tests and coverage, --audit for pinned dependency advisories, and --agents for specialist reviews.'));
  parent.append(tip);
  return;
 }
 const section=node('section',null,'analysis');
 const header=node('div',null,'row');
 const checks=evidence.checks||[];
 const graph=evidence.architecture;
 const deps=evidence.dependencies;
 const passed=checks.filter(c=>c.status==='passed').length;
 header.append(node('h3','Review evidence'),node('small',checks.length?`${passed} of ${checks.length} checks passed`:'Tests not requested'));
 section.append(header);
 const tabs=node('div',null,'tabs');
 const content=node('div');
 section.append(tabs,content);
 const views={};
 function add(label){
  const panel=node('div',null,'view');
  const button=node('button',label);
  panel.hidden=Object.keys(views).length!==0;
  button.setAttribute('aria-pressed',String(!panel.hidden));
  button.onclick=()=>{
   for(const [btn,i] of Array.from(tabs.children).map((b,i)=>[b,i])){
    btn.setAttribute('aria-pressed',String(btn===button));
    content.children[i].hidden=btn!==button;
   }
  };
  tabs.append(button);content.append(panel);views[label]=panel;
  return panel;
 }
 const tests=add('Checks');
 for(const check of checks){
  const detail=node('details');
  const summary=node('summary');
  summary.append(node('span',check.name),badge(check.status==='passed'?'LOW':check.status==='failed'?'CRITICAL':'UNKNOWN'));
  summary.lastChild.textContent=check.status;
  detail.append(summary,node('pre',check.output||'No diagnostics returned.'));
  tests.append(detail);
  if(Number.isFinite(check.coverage)){
   const bar=node('progress');
   bar.max=100;bar.value=check.coverage;bar.setAttribute('aria-label',`${check.name} coverage`);
   tests.append(node('small',`${check.coverage}% line coverage`),bar);
  }
 }
 if(!checks.length)tests.append(node('p','Use --checks with the Docker check image to run repository tests.'));
 tests.append(node('h4','Dependency advisories'),node('p',`${deps.status} · ${deps.packages} exact pins · ${deps.skipped} unresolved entries`));
 const alerts=node('details');
 if(deps.findings.length){alerts.append(node('summary',`View ${deps.findings.length} advisories`)); tests.append(alerts)}
 for(const finding of deps.findings){
  const link=node('a',`${finding.package} ${finding.version} · ${finding.advisory}`);
  link.href=`https://osv.dev/vulnerability/${encodeURIComponent(finding.advisory)}`;
  link.target='_blank';link.rel='noopener';alerts.append(link,node('br'));
 }
 const modules=add('Architecture');
 modules.append(node('p',`${graph.edges.length} imports · ${graph.cycles.length} cycles · ${graph.violations.length} policy violations`));
 for(const path of graph.cycles)modules.append(node('p',`Cycle · ${path.join(' → ')}`,'error'));
 for(const [title,items] of [['Restricted imports',graph.violations],['Public API changes',graph.api_changes],['Code observations',graph.warnings]]){
  if(items.length){
   const group=node('details');
   group.append(node('summary',`${title} (${items.length})`));
   for(const row of items)group.append(node('p',`${row.file} · ${row.issue}`));
   modules.append(group);
  }
 }
 const choose=node('select');
 const diagram=node('div',null,'map');
 choose.setAttribute('aria-label','Select module');
 const names=[...new Set(graph.edges.flat())].sort();
 for(const name of names)choose.append(new Option(name,name));
 choose.onchange=()=>{
  const name=choose.value;
  diagram.replaceChildren();
  for(const [title,items] of [
   ['Imported by',graph.edges.filter(e=>e[1]===name).map(e=>e[0])],
   ['Selected module',[name]],
   ['Imports',graph.edges.filter(e=>e[0]===name).map(e=>e[1])]]){
    const col=node('div');
    col.append(node('small',title));
    for(const item of items){
     const button=node('button',item);
     button.onclick=()=>{choose.value=item;choose.onchange()};
     col.append(button);
    }
    if(!items.length)col.append(node('p','None'));
    diagram.append(col);
  }
 };
 if(names.length){modules.append(choose,diagram);choose.onchange()}
 if(review.agents?.length){
  const agents=add('Specialists');
  for(const agent of review.agents)agents.append(node('h4',agent.role),node('p',agent.summary));
 }
 if(evidence.patch){
  const patches=add('Fix preview');
  patches.append(node('p','Inspect the changes before applying them to a matching checkout. A senior token is required.'),node('pre',evidence.patch));
  const save=node('button','Download patch');
  save.onclick=()=>{
    const link=node('a');
    link.download=`pr_${review.pr_number}.patch`;
    link.href=URL.createObjectURL(new Blob([evidence.patch],{type:'text/plain'}));
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),2000);
  };
  patches.append(save);
 }
 section.append(node('small',`PR revision ${evidence.head.slice(0,10)}`));
 parent.append(section);
}
