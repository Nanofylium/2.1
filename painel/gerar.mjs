// Gera app/web/painel-bi.js, copia o driver.js dos guias e junta as licenças. Uso: npm ci && node gerar.mjs
import {build} from 'esbuild';
import {copyFileSync, readFileSync, readdirSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';

const GW = 'node_modules/@kanaries/graphic-walker/dist/';
const trocar = (texto, de, para) => {
  if (!texto.includes(de)) throw new Error('O Graphic Walker mudou. Revise as trocas em gerar.mjs: ' + de.slice(0, 60));
  return texto.replace(de, () => para);
};
const usados = new Set();
const anotar = m => Object.keys(m.inputs).forEach(a => usados.add(a));

// Trocas feitas no Graphic Walker, todas neste arquivo:
// 1. sem mapas: a biblioteca deles (react-leaflet) tem licença que não é de código aberto, e o programa não usa mapas
// 2. sem endereços externos
// 3. palavras em português nos gráficos
const feitas = new Set();  // cada troca tem de acontecer, também no Windows, onde o caminho usa barra invertida
const adaptar = {
  name: 'adaptar',
  setup(b) {
    b.onResolve({filter: /leafletRenderer(\/geoConfigPanel)?$/}, () => ({path: 'mapa', namespace: 'vazio'}));
    b.onLoad({filter: /.*/, namespace: 'vazio'}, () => ({contents: 'export const LEAFLET_DEFAULT_WIDTH = 800, LEAFLET_DEFAULT_HEIGHT = 600; export default () => null;'}));

    b.onResolve({filter: /\?worker&inline$/}, a => ({path: join(a.resolveDir, a.path.replace(/\?.*/, '.js')), namespace: 'worker'}));
    b.onLoad({filter: /.*/, namespace: 'worker'}, async a => {
      const r = await build({entryPoints: [a.path], bundle: true, minify: true, write: false, format: 'iife', target: 'es2022', metafile: true, legalComments: 'none'});
      anotar(r.metafile);
      const url = 'data:application/javascript;base64,' + Buffer.from(r.outputFiles[0].contents).toString('base64');
      return {contents: `export default class extends Worker { constructor() { super(${JSON.stringify(url)}); } }`};
    });

    b.onResolve({filter: /(empty_sheet\.css|kanaries\.png)$/}, () => ({path: 'nada', namespace: 'nada'}));
    b.onLoad({filter: /.*/, namespace: 'nada'}, () => ({contents: 'export default ""'}));

    // O estilo já montado só existe no arquivo único do pacote
    b.onResolve({filter: /\.css\?inline$/}, a => ({path: a.path, namespace: 'estilo'}));
    b.onLoad({filter: /.*/, namespace: 'estilo'}, a => {
      const inicio = a.path.includes('tailwind') ? /^const \w+ = (`\*,:before,:after\{box-sizing[\s\S]*?[^\\]`)/m : /^`, \w+ = (`code\{font-family[\s\S]*?[^\\]`)/m;
      const css = readFileSync(GW + 'graphic-walker.es.js', 'utf8').match(inicio);
      if (!css) throw new Error('Não achei o estilo do Graphic Walker.');
      return {contents: 'export default ' + css[1]};
    });

    b.onLoad({filter: /graphic-walker[\\/]dist[\\/]shadow-dom\.js$/}, a => ({contents: (feitas.add('fora'), readFileSync(a.path, 'utf8')).replace(/, _jsx\("link", \{ rel: "stylesheet", href: "https:\/\/unpkg[^}]*\}\)/, () => ''), loader: 'js'}));
    b.onLoad({filter: /filterPill\.js$/}, a => ({loader: 'js', contents: trocar(trocar((feitas.add('filtros'), readFileSync(a.path, 'utf8')), '"oneOf: ["', '"só ["'), '"notIn: ["', '"menos ["')}));
    const calculo = "({ sum: '', mean: 'Média de ', median: 'Mediana de ', min: 'Menor ', max: 'Maior ', count: 'Contagem de ' })";
    b.onLoad({filter: /renderer[\\/]native[\\/]adapter\.js$/}, a => ({loader: 'js', contents: trocar((feitas.add('nomes'), readFileSync(a.path, 'utf8')), 'label: `${aggregate}(${f.name})`',
      `label: aggregate in ${calculo} ? ${calculo}[aggregate] + f.name : aggregate + ' de ' + f.name`)}));
    b.onLoad({filter: /renderer[\\/]native[\\/]formats\.js$/}, a => ({loader: 'js', contents: trocar((feitas.add('palavras'), readFileSync(a.path, 'utf8')), 'const words = {',
      `const words = { pt: { share: 'parte', upperWhisker: 'limite de cima', upperQuartile: '3º quartil', median: 'mediana', lowerQuartile: '1º quartil', lowerWhisker: 'limite de baixo', records: 'lançamentos', more: n => 'mais ' + n, empty: 'Nada para mostrar' },`)}));
  },
};

// Licença de cada pacote que entrou no arquivo. Uma licença fora da lista interrompe a geração.
const ACEITAS = new Set(['MIT', 'ISC', '0BSD', 'BSD-2-Clause', 'BSD-3-Clause', 'Apache-2.0', 'Zlib', 'zlib', 'SGI-B-2.0', 'CC0-1.0', 'Unlicense']);
function licencas() {
  const pastas = new Set([...usados].map(a => a.match(/^(?:.*:)?(.*node_modules\/(?:@[^/]+\/)?[^/]+)\//)?.[1]).filter(Boolean));
  const textos = [], recusadas = [];
  for (const pasta of pastas) {
    const p = JSON.parse(readFileSync(join(pasta, 'package.json'), 'utf8'));
    const lic = String(p.license?.type || p.license || p.licenses?.map(l => l.type).join(' OR ') || '');
    if (!lic.replace(/[()]/g, '').split(' OR ').some(l => ACEITAS.has(l))) recusadas.push(`${p.name} ${p.version}: ${lic || 'sem licença'}`);
    const arquivos = readdirSync(pasta).filter(f => /^(licen[cs]e|notice|copying)/i.test(f));
    textos.push([p.name, `${'='.repeat(70)}\n${p.name} ${p.version}\nLicença: ${lic}\n\n` + arquivos.map(f => readFileSync(join(pasta, f), 'utf8')).join('\n\n')]);
  }
  if (recusadas.length) throw new Error('Licenças a revisar:\n' + recusadas.join('\n'));
  textos.sort((a, b) => (a[0] < b[0] ? -1 : 1));
  writeFileSync('../app/web/painel-licencas.txt', textos.map(t => t[1]).join('\n\n'));
  return textos.length;
}

const r = await build({
  entryPoints: ['entrada.jsx'], outfile: '../app/web/painel-bi.js', bundle: true, minify: true, format: 'iife', target: 'es2022',
  jsx: 'automatic', define: {'process.env.NODE_ENV': '"production"', 'import.meta.env.DEV': 'false'}, plugins: [adaptar], metafile: true,
  legalComments: 'none', charset: 'utf8', alias: {'@kanaries/graphic-walker': './' + GW + 'index.js'},
});
anotar(r.metafile);
// Os guias de Aprender usam o driver.js como veio
copyFileSync('node_modules/driver.js/dist/driver.js.iife.js', '../app/web/guia-driver.js');
copyFileSync('node_modules/driver.js/dist/driver.css', '../app/web/guia-driver.css');
usados.add('node_modules/driver.js/dist/driver.js.iife.js');
if (feitas.size !== 4) throw new Error('Só foram feitas as trocas: ' + [...feitas]);
console.log((Object.values(r.metafile.outputs)[0].bytes / 1e6).toFixed(1), 'MB,', licencas(), 'pacotes com licença');
