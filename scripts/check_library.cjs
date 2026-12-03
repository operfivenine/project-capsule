const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync(require('path').join(__dirname,'../examples/Lumen-Desk/LIBRARY.html'),'utf8');
const data=html.match(/<script id="data" type="application\/json">([\s\S]*?)<\/script>/)[1];
const source=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)][0][1];
const elements=new Map(),events={},saved=new Map();
const payload=JSON.parse(data);payload.project.language='ru';
function el(id){if(!elements.has(id))elements.set(id,{innerHTML:'',textContent:'',value:'',hidden:false,dataset:{},classList:{toggle(){},contains(){return false}},setAttribute(){},addEventListener(k,f){this[k]=f},focus(){},scrollTop:0});return elements.get(id)}
el('data').textContent=JSON.stringify(payload);
const document={getElementById:el,querySelector:el,querySelectorAll:()=>[],addEventListener:(k,f)=>events[k]=f};
vm.runInNewContext(source,{document,localStorage:{getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)},console});
function click(attr,value){events.click({preventDefault(){},target:{closest(sel){return sel==='['+attr+']'?{dataset:{[attr.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]:value},closest(){return {open:false}}}:null}}})}
assert.match(el('cards').innerHTML,/Разделы проекта/);assert.match(el('nav').innerHTML,/Обзор проекта/);assert(!el('nav').innerHTML.includes('Импортированные архивы'));
click('data-mode','builds');assert.match(el('cards').innerHTML,/card-description/);
const key=el('cards').innerHTML.match(/data-select="([^"]+)"/)[1];click('data-select',key);assert.match(el('cards').innerHTML,/Функциональные тесты/);assert.match(el('cards').innerHTML,/file-row/);assert.match(el('cards').innerHTML,/Происхождение/);
click('data-back','');assert.match(el('cards').innerHTML,/card-main/);
click('data-mode','ai');assert.match(el('cards').innerHTML,/SKILL.md/);assert.match(el('cards').innerHTML,/Границы автоматизации/);
click('data-mode','all');assert.match(el('counter').textContent,/15 из 15/);
click('data-star',key);click('data-mode','favorites');assert.match(el('cards').innerHTML,/card-main/);
click('data-mode','all');el('search').value='zzzz-no-such-file';el('search').input();assert.match(el('cards').innerHTML,/Ничего не найдено/);
click('data-mode','overview');el('search').value='Lumen';el('search').input();assert.match(el('heading').textContent,/Все материалы/);assert(!el('cards').innerHTML.includes('Разделы проекта'));
click('data-mode','overview');click('data-folder','presets');assert.match(el('heading').textContent,/presets/);assert.match(el('cards').innerHTML,/card-main/);
console.log('PASS: overview, navigation exclusion, build cards, detail files/status/provenance, back, AI, pagination, favorites, search, search from overview, folders');
