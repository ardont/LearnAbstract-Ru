async function submitQuizAnswer(lesson, option, box) {
 const buttons = box.querySelectorAll('button')
 buttons.forEach(b=>b.disabled=true)
 try {
 const res=await api('/api/cabinet/'+profile+'/answer/'+lesson.quiz.id+'/'+option,{})
 if ((res.status === 'ok' && res.is_correct === true) || (res.status === 'ok' && res.is_correct === false)) {
 lesson.result={ok:res.is_correct,correct:res.correct_option_index,selected:option}
 historyData.active=null
 historyData.total++;if(res.is_correct)historyData.correct++
 showProgress()
 renderQuiz(lesson,box)
 } else {box.append(el('p','muted',res.message || 'Тест уже сдан.'))}
 } catch(e){notify(e.message);buttons.forEach(b=>b.disabled=false)}
}
function formatExplanation(text) {
 const node=el('div','markdown')
 const md=window.markdownit({html:false,linkify:false,breaks:true}).disable(['image','link','autolink'])
 const formulas=[]
 const safe=String(text).replace(/\\\[[\s\S]*?\\\]|\\\([^\n]*?\\\)|\$\$[\s\S]*?\$\$|\$[^$\n]+\$/g,match=>{
 formulas.push(match);return 'LAEQ'+(formulas.length-1)+'END'
 })
 node.innerHTML=md.render(safe)
 const walker=document.createTreeWalker(node,NodeFilter.SHOW_TEXT)
 while(walker.nextNode()){
 const t=walker.currentNode
 t.nodeValue=t.nodeValue.replace(/LAEQ(\d+)END/g,(full,i)=>formulas[i]||full)
 }
 if(window.renderMathInElement)renderMathInElement(node,{trust:false,throwOnError:false,maxExpand:150,maxSize:10,strict:'ignore',delimiters:[
 {left:'$$',right:'$$',display:true},{left:'\\[',right:'\\]',display:true},{left:'\\(',right:'\\)',display:false},{left:'$',right:'$',display:false}
 ]})
 return node
}
