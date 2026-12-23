import { cpSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
// The production publisher and Nginx serve top-level .mjs files.
const licenses = ['vue', 'pinia', 'vue-router'].map(name =>
  '/*! ' + name + '\n' + readFileSync('web/vendor/' + name + '.LICENSE.txt', 'utf8').trim() + '\n*/'
).join('\n');
writeFileSync('web/framework.mjs', licenses + '\n' + readFileSync('.vite/framework/framework.mjs', 'utf8'));
for (const file of readdirSync('web')) {
  if (/\.(html|webp|json|css|mjs)$/.test(file) || ['vendor','situation'].includes(file))
    cpSync('web/' + file, 'dist/' + file, { recursive: true });
}
