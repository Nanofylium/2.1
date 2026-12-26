// Ponte entre o Caixa AJ e o Graphic Walker (Kanaries, Apache-2.0).
// Recebe os dados e os gráficos prontos e só desenha: nada volta para o livro-caixa.
import {createRoot} from 'react-dom/client';
import {GraphicRenderer, GraphicWalker, normalize} from '@kanaries/graphic-walker';
import {formatDefaultLocale} from 'd3-format';
import pt from './pt-BR.json';

formatDefaultLocale({decimal: ',', thousands: '.', grouping: [3], currency: ['R$ ', '']});

// Cores conferidas para daltonismo sobre o fundo escuro. Em ordem alfabética, Compra é vermelha e Entrada é azul.
const VERMELHO = '#E0483C', PALETA = [VERMELHO, '#3987e5', '#c98500', '#199e70'];
const tema = {
  font: 'Barlow, Arial, sans-serif', background: 'transparent', range: {category: PALETA}, view: {stroke: 'transparent'}, bar: {cornerRadiusEnd: 4, fill: VERMELHO},
  axis: {labelColor: '#BDB7B2', titleColor: '#BDB7B2', gridColor: '#343130', domainColor: '#6b6461', tickColor: '#6b6461'}, header: {labelColor: '#ffffff', titleColor: '#BDB7B2'},
  legend: {labelColor: '#ffffff', titleColor: '#BDB7B2'},
};
const cores = {
  background: '#1A1A1A', foreground: '#ffffff', card: '#1A1A1A', 'card-foreground': '#ffffff', popover: '#262322', 'popover-foreground': '#ffffff',
  primary: '#CC2218', 'primary-foreground': '#ffffff', muted: '#262322', 'muted-foreground': '#BDB7B2', border: '#343130', ring: '#ffffff',
  secondary: '#262322', 'secondary-foreground': '#ffffff', accent: '#343130', 'accent-foreground': '#ffffff',
};
const comum = {
  appearance: 'dark', i18nLang: 'pt-BR', i18nResources: {'pt-BR': pt}, uiTheme: {light: cores, dark: cores},
  vizThemeConfig: {light: tema, dark: tema}, defaultRenderer: 'native', enhanceAPI: {features: {askviz: false, vlChat: false}},
};
const FORA = ['kanaries', 'debug', 'coord_system', 'geojson', 'export_code', 'painter', 'csv', 'export_chart'];

const raizes = new Map();
const raiz = el => {
  if (!raizes.has(el)) raizes.set(el, createRoot(el));
  return raizes.get(el);
};
const completo = (g, campos) => {
  const {titulo, id, ...spec} = g;
  return normalize({...spec, name: titulo, layout: {primaryColor: VERMELHO, ...spec.layout}}, campos);
};

window.PainelBI = {
  // Um gráfico pronto, só para ler
  grafico(el, {filters = [], ...g}, campos, dados) {
    const fid = n => campos.find(c => c.name === n).fid;
    dados = dados.filter(d => filters.every(f => f.oneOf.includes(d[fid(f.field)])));
    raiz(el).render(<GraphicRenderer {...comum} key={JSON.stringify([g, dados.length])} fields={campos} data={dados} chart={[completo(g, campos)]} containerStyle={{height: 320, width: '100%'}} overrideSize={{mode: 'full', width: 0, height: 0}} />);
  },
  // O Graphic Walker inteiro, para os sócios montarem as próprias análises
  explorar(el, graficos, campos, dados) {
    raiz(el).render(<GraphicWalker {...comum} key={JSON.stringify([graficos, dados.length])} fields={campos} data={dados}
      chart={graficos.map(g => completo(g, campos))} toolbar={{exclude: FORA}} defaultUIConfig={{panels: {autoViz: {expanded: false}}}} />);
  },
  limpar(el) {
    raizes.get(el)?.unmount();
    raizes.delete(el);
  },
};
