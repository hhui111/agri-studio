const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');

const sourcePath = path.join(__dirname, '..', 'src', 'titleWrap.ts');
const source = fs.readFileSync(sourcePath, 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020},
}).outputText;
const moduleShim = {exports: {}};
new Function('module', 'exports', compiled)(moduleShim, moduleShim.exports);
const {smartWrapTitle} = moduleShim.exports;

const screenshotCase = smartWrapTitle('20年买的宅基地被原房主收回？避坑速看');
if (screenshotCase.lines.join('|') !== '20年买的宅基地|被原房主收回？|避坑速看') {
  throw new Error(`截图标题断行不符合预期: ${screenshotCase.lines.join('|')}`);
}
for (const line of screenshotCase.lines) {
  if (Array.from(line).length === 1) throw new Error(`不允许单字孤行: ${line}`);
}

const punctuationCase = smartWrapTitle('宅基地确权怎么办？这三个材料必须准备好');
if (punctuationCase.lines.some((line) => /^[，。！？；：、]/.test(line))) {
  throw new Error(`标点不能出现在行首: ${punctuationCase.lines.join('|')}`);
}

const manualCase = smartWrapTitle('第一行\n第二行');
if (manualCase.lines.join('|') !== '第一行|第二行') {
  throw new Error(`人工换行必须保留: ${manualCase.lines.join('|')}`);
}

console.log(`OK: ${screenshotCase.lines.join(' / ')}`);
