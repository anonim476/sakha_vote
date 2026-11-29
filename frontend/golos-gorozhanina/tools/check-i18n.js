// node tools/check-i18n.js — какие ключи ещё не переведены на саха и нет ли лишних.
const fs=require('fs'),vm=require('vm');
const load=f=>{const w={};vm.runInNewContext(fs.readFileSync(__dirname+'/../i18n/'+f,'utf8'),{window:w});return w.I18N};
const ru=load('ru.js').ru, sah=load('sah.js').sah;
const empty=Object.keys(ru).filter(k=>!sah[k]);
const extra=Object.keys(sah).filter(k=>!(k in ru));
console.log(`Переведено: ${Object.keys(ru).length-empty.length} из ${Object.keys(ru).length}`);
if(empty.length){console.log('\nНе переведено:');empty.forEach(k=>console.log('  '+k+'  —  '+ru[k]))}
if(extra.length){console.log('\nЛишние ключи (нет в ru.js):',extra.join(', '))}
