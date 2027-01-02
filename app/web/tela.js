'use strict';
const $ = i => document.getElementById(i);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt() + ';');
const R = c => (c / 100).toLocaleString('pt-BR', {style: 'currency', currency: 'BRL'});
const D = d => d.split('-').reverse().join('/');
const quando = iso => new Date(iso).toLocaleString('pt-BR', {dateStyle: 'short', timeStyle: 'short'});
const hoje = () => {
  const d = new Date();
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
};
const mesPassado = () => {
  const d = new Date();
  d.setDate(0);
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
};
const nomeMes = m => m.split('-').reverse().join('/');
// "1.234,56", "1234,56" e "1234.56" viram centavos; qualquer outra coisa é inválida
const cent = t => {
  t = t.replace(/R\$|\s/g, '');
  if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
  else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, '');
  return /^\d+(\.\d{1,2})?$/.test(t) ? Math.round(t * 100) : NaN;
};
const emTexto = c => (c / 100).toLocaleString('pt-BR', {minimumFractionDigits: 2});

let P = null, socios = [], alvo = null, nota = '', leitura = 0, lendo = false;

async function api(nome, ...a) {
  const r = await window.pywebview.api[nome](...a);
  if (!r.ok) throw new Error(r.erro);
  return r.dados;
}

let tt;
function toast(m) {
  $('toast').textContent = m;
  $('toast').hidden = false;
  clearTimeout(tt);
  tt = setTimeout(() => { $('toast').hidden = true; }, 5000);
}

// Uma ação por vez: evita declarar duas vezes com clique duplo
let ocupado = false;
async function agir(f, err) {
  if (ocupado) return;
  ocupado = true;
  document.querySelectorAll('button').forEach(b => { b.disabled = true; });
  if (err) $(err).textContent = '';
  try { await f(); }
  catch (e) { err ? $(err).textContent = e.message : toast(e.message); }
  finally {
    ocupado = false;
    document.querySelectorAll('button').forEach(b => { b.disabled = false; });
  }
}

/* ---------- porta ---------- */
async function porta(criar) {
  const i = await api('inicio');
  socios = i.socios;
  if (i.treino && !TREINO) ligaTreino();
  $('c-categoria').innerHTML = i.categorias.map(c => `<option>${esc(c)}</option>`).join('');
  if (i.treino) {  // já entra, sem senha
    await abrir();
    location.hash = 'aprender';
    if (i.guia) await comecaGuia(i.guia);
    return;
  }
  $('app').hidden = true;
  $('porta').hidden = false;
  criar = criar || !socios.length;
  $('p-entrar').hidden = criar;
  $('p-criar').hidden = !criar;
  $('k-volta').hidden = !socios.length;
  $('k-titulo').textContent = socios.length ? 'Segundo sócio' : 'Criar o caixa';
  $('p-novo').hidden = criar || !i.podeCriar;
  $('p-dica').textContent = socios.length ? 'Recebeu o arquivo do outro sócio?' : 'O outro sócio já usa o programa? Peça o arquivo dele e abra aqui antes de criar o seu acesso.';
  $('l-socio').innerHTML = socios.map(s => `<option value="${esc(s.id)}">${esc(s.nome)}</option>`).join('');
  document.body.dataset.pronto = 'login';
}
async function abrir() {
  $('porta').hidden = true;
  $('app').hidden = false;
  document.body.dataset.pronto = 'caixa';
  location.hash = 'caixa';
  await pinta();
  await aprender();
  if (voltar && voltar === (await api('inicio')).eu) location.hash = 'auto';
  voltar = '';
  await enviar(true);
  carimbar();
}
$('f-entrar').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    const s = $('l-senha').value;
    $('l-senha').value = '';
    await api('entrar', $('l-socio').value, s);
    await abrir();
  }, 'l-err');
});
$('f-criar').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    if ($('k-senha').value !== $('k-senha2').value) throw new Error('As senhas não são iguais.');
    await api('criar_socio', $('k-nome').value, $('k-senha').value, $('k-aceite').checked);
    e.target.reset();
    await abrir();
  }, 'k-err');
});
$('p-novo').addEventListener('click', () => porta(true));
$('k-volta').addEventListener('click', () => porta());
async function sair() {
  if (TREINO) return api('fechar_treino');
  await api('sair');
  P = null;
  todosAlertas = false;
  vistos = null;
  limpaGraficos();
  CONTAS = null;
  $('t-res').innerHTML = $('z-lista').innerHTML = $('o-linhas').innerHTML = $('o-meses').innerHTML = '';
  $('o-img').removeAttribute('src');
  clearTimeout(olhando);
  RAS = null;
  rodava = '';
  ['fe', 'fc', 'fd', 'fj', 'fn', 'fk', 'ft', 'fp', 'fz', 'fo'].forEach(f => $(f).reset());
  document.querySelectorAll('dialog[open]').forEach(d => d.close());
  limpaNota();
  await porta();
}
$('b-sair').addEventListener('click', () => agir(sair));
// Sai sozinho depois de 10 minutos parado
let parado = Date.now(), voltar = '';  // quem deixou o Auto lendo volta direto para ele
['pointerdown', 'keydown'].forEach(n => addEventListener(n, () => { parado = Date.now(); }));
setInterval(() => { if (P && !TREINO && !ocupado && Date.now() - parado > 6e5) agir(async () => { voltar = location.hash === '#auto' ? (await api('inicio')).eu : ''; await sair(); }); }, 15000);

/* ---------- telas ---------- */
const VISTAS = ['caixa', 'auto', 'painel', 'entrada', 'compra', 'historico', 'banco', 'livro', 'relatorios', 'socios', 'aprender'];
function rota() {
  const h = VISTAS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'caixa';
  VISTAS.forEach(v => { $('v-' + v).hidden = v !== h; });
  document.querySelectorAll('nav a').forEach(a => {
    const on = a.hash === '#' + h;
    a.classList.toggle('on', on);
    on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current');
  });
  if (!$('r-mes').value) $('r-mes').value = hoje().slice(0, 7);
  if (!$('z-mes').value) $('z-mes').value = mesPassado();
  for (const i of ['e-data', 'c-data']) if (!$(i).value) $(i).value = hoje();
  scrollTo(0, 0);
  if (P) (h === 'painel' ? graficos() : h === 'livro' ? contas() : h === 'auto' ? auto() : h === 'relatorios' ? relatorios() : h === 'aprender' ? aprender() : Promise.resolve()).catch(e => toast(e.message));
}
addEventListener('hashchange', rota);

function linha(x, completa) {
  const c = x.tipo === 'correcao', mudou = !c && x.atual !== x.valor;
  const sinal = c ? '' : x.tipo === 'entrada' ? '+ ' : '− ';
  const titulo = c ? `Correção do lançamento ${x.ref_num ?? '?'}${x.ref_quem ? ', ' + esc(x.ref_quem) : ''}` : esc(x.quem);
  const det = [c ? '' : D(x.data), esc(x.socio), esc(x.obra), esc(x.forma)].filter(Boolean).join(', ');
  let h = `<div class="row"><b>${titulo}</b><span class="v">${mudou ? `<s>${R(x.valor)}</s> ` : ''}${sinal}${R(c ? x.valor : x.atual)}</span><small>${det}</small>`;
  if (completa) {
    const desc = c ? 'Motivo: ' + x.motivo : [x.categoria, x.desc, x.doc && 'nota ' + x.doc, x.cnpj && 'CPF/CNPJ ' + x.cnpj].filter(Boolean).join(', ');
    h += `<small style="text-align:right">nº ${x.num}</small>${desc ? `<small class="full">${esc(desc)}</small>` : ''}` +
      `<span class="code">Registrado em ${quando(x.em)}, selo ${x.hash.slice(0, 12)}</span>` +
      (c ? '' : `<span class="acoes">${x.nota ? `<button data-f="${x.nota}">Ver nota</button>` : ''}${x.manuscrito ? `<button data-f="${x.manuscrito}">Ver manuscrito</button>` : ''}<button data-c="${x.hash}" aria-label="Corrigir lançamento ${x.num}">Corrigir</button></span>`);
  }
  return h + '</div>';
}

let todosAlertas = false;
$('al-todos').addEventListener('click', () => agir(async () => { todosAlertas = true; await pinta(); }));
async function pinta() {
  P = await api('painel');
  const i = await api('inicio');
  socios = i.socios;
  const L = P.lancamentos, m = Math.max(P.entrou, P.saiu, 1);
  $('nome').textContent = socios.find(s => s.id === i.eu)?.nome ?? '';
  $('saldo').textContent = R(P.entrou - P.saiu);
  $('flow').innerHTML = [['Entrou', P.entrou, ''], ['Saiu em compras', P.saiu, 'out']].map(x =>
    `<span><div><span>${x[0]}</span><span>${R(x[1])}</span></div><i class="${x[2]}" style="width:${x[1] / m * 100}%"></i></span>`).join('');
  $('ult').innerHTML = L.slice(-6).reverse().map(x => linha(x)).join('') || '<p class="soft">Nenhum lançamento ainda. Comece registrando uma entrada.</p>';
  $('alertas').innerHTML = P.alertas.slice(0, todosAlertas ? undefined : 8).map(a =>
    `<div class="warn"><b>${esc(a.titulo)}</b>${a.num ? `Lançamento ${a.num}, ${esc(a.quem)}, ${R(a.valor)}, ${esc(a.socio)}. ` : ''}${esc(a.texto)}</div>`).join('') || '<p class="soft">Nada para conferir.</p>';
  $('al-todos').hidden = todosAlertas || P.alertas.length <= 8;
  $('al-todos').textContent = `Ver os ${P.alertas.length} pontos`;
  $('porsocio').innerHTML = P.porSocio.map(s => `<div class="row"><b>${esc(s.nome)}</b><span class="v">${R(s.valor)}</span></div>`).join('');
  const f = P.falhas.length;
  $('faixa-falha').hidden = !f;
  $('faixa-falha').textContent = f ? 'O histórico deste computador foi adulterado. Veja os detalhes em Histórico.' : '';
  $('integ').innerHTML = f ? `<div class="bad"><b>Histórico adulterado.</b><br>${P.falhas.slice(0, 10).map(esc).join('<br>')}</div>`
    : '<p class="ok"><b>Histórico íntegro.</b> Todos os registros conferem com os selos e as assinaturas.</p>';
  const sel = $('h-s').value;
  $('h-s').innerHTML = '<option value="">Os dois</option>' + socios.map(s => `<option value="${esc(s.id)}">${esc(s.nome)}</option>`).join('');
  $('h-s').value = sel;
  $('s-lista').innerHTML = socios.map(s => `<div class="row"><b>${esc(s.nome)}${s.id === i.eu ? ' (você)' : ''}</b><span class="lista-codigo">${esc(s.codigo)}</span></div>`).join('') +
    (socios.length < 2 ? P.nuvem ? '<p class="soft" style="margin-top:14px">Falta o segundo sócio. Copie o código abaixo, mande para ele e peça que clique em "Usar código de conexão".</p>' : '<p class="soft" style="margin-top:14px">Falta o segundo sócio. Envie o arquivo do caixa para ele, peça que crie o acesso dele e abra aqui o arquivo que ele devolver.</p>' : '');
  $('s-pasta').textContent = P.pasta ? `Em uso: ${P.pasta}` : 'Se vocês usam a mesma pasta do Google Drive, OneDrive ou rede, escolha-a aqui. O programa troca os lançamentos ao entrar e a cada registro.';
  $('b-sinc').hidden = !P.pasta;
  $('n-ligado').hidden = !P.nuvem;
  $('n-desligado').hidden = P.nuvem;
  estadoNuvem();
  $('s-inc').innerHTML = P.incidentes.map(x => `<div class="warn">${quando(x.em)}: ${esc(x.texto)}</div>`).join('') || '<p class="soft">Nenhuma ocorrência.</p>';
  const op = (id, v) => { $(id).innerHTML = [...new Set(v.filter(Boolean))].map(x => `<option value="${esc(x)}">`).join(''); };
  op('empresas', L.filter(x => x.tipo === 'entrada').map(x => x.quem));
  op('forn', L.filter(x => x.tipo === 'compra').map(x => x.quem));
  op('obras', L.map(x => x.obra));
  if (document.activeElement?.form?.id !== 'fr') { $('r-razao').value = P.razao; $('r-cnpj').value = P.cnpj; }
  banco();
  lista();
  depois();
  analise();
  if (!$('v-livro').hidden) await contas();
  if (!$('v-relatorios').hidden) await relatorios();
}
function lista() {
  if (!P) return;
  const q = $('h-q').value.toLowerCase(), t = $('h-t').value, s = $('h-s').value;
  const f = P.lancamentos.filter(x => (!t || x.tipo === t) && (!s || x.socio_id === s) &&
    [x.quem, x.obra, x.desc, x.motivo, x.ref_quem].join(' ').toLowerCase().includes(q));
  $('lista').innerHTML = f.reverse().map(x => linha(x, true)).join('') || '<p class="soft">Nenhum lançamento encontrado.</p>';
}
for (const i of ['h-q', 'h-t', 'h-s']) $(i).addEventListener('input', lista);
function depois() {
  if (!P) return;
  const v = cent($('c-valor').value), s = P.entrou - P.saiu;
  $('c-depois').textContent = v > 0 ? `Saldo depois da compra: ${R(s - v)}` : `Saldo atual: ${R(s)}`;
}
$('c-valor').addEventListener('input', depois);

/* ---------- registros ---------- */
function valor(id) {
  const v = cent($(id).value);
  if (!(v >= 0)) throw new Error('Informe um valor como 1.250,00.');
  return v;
}
const campos = (p, nomes) => Object.fromEntries(nomes.map(n => [n, $(p + '-' + n).value]));
async function registrado(msg) {
  await pinta();
  location.hash = 'caixa';
  toast(msg);
  await enviar();
}
$('fe').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    await api('registrar', 'entrada', {valor: valor('e-valor'), ...campos('e', ['quem', 'data', 'obra', 'forma', 'doc', 'cnpj'])});
    e.target.reset();
    await registrado('Entrada registrada. O valor somou no saldo.');
  }, 'e-err');
});
$('fc').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    if (lendo) throw new Error('Aguarde a leitura da nota terminar.');
    if ($('c-nota').files.length && !nota) throw new Error('A foto da nota não foi aceita. Escolha outra ou remova.');
    await api('registrar', 'compra', {valor: valor('c-valor'), nota, ...campos('c', ['quem', 'data', 'obra', 'forma', 'doc', 'cnpj', 'categoria', 'desc'])});
    e.target.reset();
    limpaNota();
    await registrado('Compra declarada. O valor foi baixado do saldo.');
  }, 'c-err');
});

const DICA = $('c-lido').textContent;
function limpaNota() {
  leitura++;
  lendo = false;
  nota = '';
  if ($('c-prev').src) URL.revokeObjectURL($('c-prev').src);
  $('c-prev').removeAttribute('src');
  $('c-prev').hidden = true;
  $('c-lido').textContent = DICA;
}
$('c-nota').addEventListener('change', async e => {
  const f = e.target.files[0];
  limpaNota();
  if (!f) return;
  const minha = leitura;
  lendo = true;
  $('c-prev').src = URL.createObjectURL(f);
  $('c-prev').hidden = false;
  $('c-lido').textContent = 'Lendo a nota neste computador...';
  try {
    const url = await new Promise((ok, no) => {
      const r = new FileReader();
      r.onload = () => ok(r.result);
      r.onerror = () => no(new Error('Não consegui abrir a foto.'));
      r.readAsDataURL(f);
    });
    const l = await api('ler_foto', url.slice(url.indexOf(',') + 1));
    if (minha !== leitura) return;
    nota = l.nota;
    const lidos = [];
    if (l.total) {
      lidos.push(`valor ${R(l.total)}`);
      if (!$('c-valor').value) { $('c-valor').value = emTexto(l.total); depois(); }
    }
    if (l.data) {
      lidos.push(`data ${D(l.data)}`);
      if ($('c-data').value === hoje()) $('c-data').value = l.data;
    }
    if (l.cnpj) {
      const f = l.cnpj.replace(/(..)(...)(...)(....)(..)/, '$1.$2.$3/$4-$5');
      lidos.push(`CNPJ ${f}`);
      if (!$('c-cnpj').value) $('c-cnpj').value = f;
    }
    if (l.numero) {
      lidos.push(`nota ${l.numero}`);
      if (!$('c-doc').value) $('c-doc').value = l.numero;
    }
    $('c-lido').textContent = lidos.length ? `Li na nota: ${lidos.join(', ')}. Confira antes de declarar.` : 'Foto anexada, mas não consegui ler os dados. Preencha à mão.';
  } catch (x) {
    if (minha === leitura) $('c-lido').textContent = x.message;
  } finally {
    if (minha === leitura) lendo = false;
  }
});

$('lista').addEventListener('click', e => {
  const c = e.target.closest('[data-c]'), f = e.target.closest('[data-f]');
  if (c) {
    alvo = P.lancamentos.find(x => x.hash === c.dataset.c);
    $('d-info').textContent = `Lançamento ${alvo.num}: ${alvo.quem}, ${R(alvo.atual)}`;
    $('fd').reset();
    $('d-err').textContent = '';
    $('dlg').showModal();
  }
  if (f) agir(async () => { $('df-img').src = await api('foto', f.dataset.f); $('df').showModal(); });
});
$('d-x').addEventListener('click', () => $('dlg').close());
$('df-x').addEventListener('click', () => $('df').close());
$('fd').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    await api('registrar', 'correcao', {ref: alvo.hash, valor: valor('d-valor'), motivo: $('d-motivo').value});
    $('dlg').close();
    await pinta();
    toast('Correção registrada. O original continua no histórico.');
    await enviar();
  }, 'd-err');
});
$('b-ver').addEventListener('click', () => agir(async () => { await pinta(); toast('Verificação concluída.'); }));

/* ---------- auto: do manuscrito ao relatório ---------- */
let parou = false, RAS = null, olhando = 0, rodava = '', salvando = 0, fotoAtual = '';
const GB = b => (b / 1e9).toLocaleString('pt-BR', {maximumFractionDigits: 1}) + ' GB';
const FORMAS = ['Não informada', 'Pix', 'Débito em conta', 'Transferência', 'Boleto', 'Dinheiro', 'Cheque', 'Cartão de débito', 'Cartão de crédito'];
async function auto() {
  clearTimeout(olhando);
  const e = await api('auto_estado');
  if (!P) return;
  if (rodava && !e.etapa) {
    $('o-err').textContent = e.erro;
    if (!e.erro) toast(rodava === 'lendo' ? 'Manuscrito lido. Confira o rascunho.' : 'A IA está pronta. Escolha a foto.');
    if (rodava === 'lendo') RAS = null;
  }
  rodava = e.etapa;
  const r = e.etapa ? null : RAS || await api('auto_rascunho'), fila = r?.folhas.some(f => f.estado === 'fila');
  if (fila && e.pronta && !e.erro && !parou) { await api('auto_continuar'); RAS = null; return auto(); }
  $('o-baixa').hidden = e.pronta || !!e.etapa || (!!r && !fila);
  $('o-pede').hidden = !e.pronta || !!e.etapa || !!r;
  $('o-anda').hidden = !e.etapa;
  $('fo').hidden = !r;
  $('o-tam').textContent = GB(e.total);
  $('o-vem').textContent = e.dentro ? 'Ela já veio dentro do programa e só precisa ser guardada neste computador, uma vez e sem internet:' : 'Ela precisa ser baixada uma vez:';
  $('o-baixar').textContent = e.dentro ? 'Guardar a IA' : e.feito && !e.pronta ? 'Continuar o download' : 'Baixar a IA';
  if (e.etapa) {
    const baixa = e.etapa !== 'lendo';
    $('o-que').textContent = e.etapa === 'baixando' ? 'Baixando a IA' : baixa ? 'Guardando a IA neste computador' : 'Lendo o manuscrito';
    $('o-barra').className = baixa ? '' : 'vai';
    $('o-barra').style.width = baixa ? e.feito / e.total * 100 + '%' : '';
    $('o-det').textContent = baixa ? `${GB(e.feito)} de ${GB(e.total)}${e.etapa === 'guardando' ? '. Acontece uma vez só. Se o programa está no pendrive, não o retire ainda.' : ''}` : `${e.foto[1] > 1 ? `Foto ${e.foto[0] || 1} de ${e.foto[1]}. ` : ''}${faltam(e)} Cada foto lida já fica guardada. Se o programa for fechado, a leitura continua de onde parou. Depois de 10 minutos parado o programa pede a senha, mas a leitura não para.`;
    olhando = setTimeout(() => { if (P) auto().catch(x => toast(x.message)); }, 1500);
  } else if (r && !RAS) {
    RAS = r;
    $('o-obra').value = r.obra || (P.lancamentos.filter(x => x.obra).at(-1)?.obra ?? '');
    fotoAtual = '';
    await mostraFoto((r.itens[0] || r.folhas.find(f => !f.foto.startsWith('ruim-')) || {}).foto);
    pintaLinhas();
    await guardaRascunho();
  }
}
// Pelo tempo das fotos já lidas; na primeira ainda não dá para saber
function faltam(e) {
  const [n, de] = e.foto, feitas = n - 1;
  if (feitas < 1) return 'Leva alguns minutos por foto, conforme o computador.';
  const min = Math.max(1, Math.round(e.segundos / n * (de - feitas) / 60));
  return `Faltam cerca de ${min} ${min === 1 ? 'minuto' : 'minutos'}.`;
}
const qualFoto = h => { const n = RAS.folhas.findIndex(f => f.foto === h) + 1; return n ? 'Foto ' + n : ''; };
async function mostraFoto(h) {
  if (!h || h === fotoAtual || h.startsWith('ruim-')) return;
  fotoAtual = h;
  $('o-qual').textContent = qualFoto(h) + '.';
  const d = await api('auto_foto', h);
  if (fotoAtual === h) $('o-img').src = d;
}
const opcoes = (l, v) => l.map(o => `<option${o === v ? ' selected' : ''}>${esc(o)}</option>`).join('');
const ESTADOS = {fila: 'na fila para ler', nota: 'nota fiscal', repetida: 'folha repetida', usada: 'já está no caixa', ruim: 'não foi lida'};
function pintaFolhas() {
  $('o-folhas').innerHTML = RAS.folhas.map((f, i) => {
    const n = RAS.itens.filter(x => x.foto === f.foto || x.foto2 === f.foto).length, b = (a, nome) => `<button type="button" data-h="${f.foto}" data-o="${a}">${nome}</button>`;
    const estado = f.estado === 'lida' ? `${n} ${n === 1 ? 'linha' : 'linhas'}` : ESTADOS[f.estado], aviso = f.aviso || RAS.totais[f.foto];
    return `<div class="row"><b>Foto ${i + 1}${f.nome ? ', ' + esc(f.nome) : ''}</b><span>${estado}</span>${aviso ? `<p class="rep">${esc(aviso)}</p>` : ''}<span class="acoes">` +
      (f.foto.startsWith('ruim-') ? '' : b('ver', 'Ver')) + (f.estado === 'repetida' ? b('separar', 'São folhas diferentes') : '') +
      (['ruim', 'usada'].includes(f.estado) && !f.foto.startsWith('ruim-') ? b('girar', 'Girar') + b('reler', 'Ler de novo') : '') + b('tirar', 'Tirar foto') + '</span></div>';
  }).join('');
  const s = RAS.inicial;
  $('o-saldos').innerHTML = (RAS.saldos ? `<p class="rep" style="margin-top:14px">${esc(RAS.saldos)}</p>` : '') + (s ? `<div class="row"><p>O papel diz que havia ${R(s.valor)} no caixa em ${D(s.data)}, e o programa ainda não tem nenhuma entrada até esse dia.</p><span class="acoes"><button type="button" id="o-inicial">Lançar como saldo inicial</button></span></div>` : '');
  $('o-segue').hidden = !RAS.folhas.some(f => f.estado === 'fila');
}
function pintaLinhas() {
  pintaFolhas();
  const cats = [...$('c-categoria').options].map(o => o.value), vista = x => x.foto2 ? `${qualFoto(x.foto2)} e ${qualFoto(x.foto).toLowerCase()}` : qualFoto(x.foto);
  const mostra = o => o.campo === 'valor' ? R(o.valor) : o.valor ? D(o.valor) : 'sem data';
  let semData = false;
  $('o-linhas').innerHTML = RAS.itens.map((x, i) => {
    const c = (k, nome, campo, cl = '') => `<label class="${cl}${(x.duvidas || []).includes(k) ? ' duv' : ''}">${nome}${campo}</label>`;
    const t = (k, v, mais = '') => `<input data-k="${k}" value="${esc(v)}" maxlength="200" ${mais}>`;
    const titulo = !x.data && !semData ? '<h3 class="sd">Sem data: informe o dia de cada uma</h3>' : '';
    semData ||= !x.data;
    return titulo + `<div class="lin" data-i="${i}">${x.escrito ? `<p class="lido t"><b>Linha ${i + 1}, ${x.tarifa ? 'taxa do banco' : vista(x).toLowerCase()}.</b> ${x.so_nota ? 'Nota fiscal' : (x.tarifa ? 'Lido no extrato: ' : 'Lido no papel: ') + esc(x.escrito)}${x.nota && !x.so_nota ? `. Ligada à nota fiscal da ${qualFoto(x.nota).toLowerCase()}, contada uma vez só` : ''}</p>` : ''}` +
      (x.repetido ? `<div class="rep t"><p>${esc(x.repetido)} É o mesmo ou são dois?</p><span class="acoes"><button type="button" data-a="tira">É o mesmo, contar uma vez</button><button type="button" data-a="dois">São dois, manter</button></span></div>` : '') +
      (x.outra ? `<div class="rep t"><p>Na ${qualFoto(x.outra.foto).toLowerCase()} está ${mostra(x.outra)}. Qual está certo?</p><span class="acoes"><button type="button" data-a="outra">Usar ${mostra(x.outra)}</button></span></div>` : '') +
      c('tipo', 'Tipo', `<select data-k="tipo"><option value="entrada"${x.tipo === 'entrada' ? ' selected' : ''}>Entrada</option><option value="compra"${x.tipo === 'compra' ? ' selected' : ''}>Compra</option></select>`) +
      c('data', 'Data', `<input type="date" data-k="data" value="${esc(x.data)}">`) + c('valor', 'Valor (R$)', t('valor', x.texto ?? (x.valor ? emTexto(x.valor) : ''), 'inputmode="decimal"')) +
      c('quem', x.tipo === 'entrada' ? 'Quem pagou' : 'Fornecedor', t('quem', x.quem), 'm') + (x.tipo === 'entrada' ? '' : c('desc', 'O que foi comprado', t('desc', x.desc), 'm')) +
      c('obra', 'Obra', t('obra', x.obra, `list="obras" placeholder="${esc($('o-obra').value)}"`), x.tipo === 'entrada' ? 'm' : '') + c('forma', 'Forma', `<select data-k="forma">${opcoes(FORMAS, x.forma)}</select>`) +
      (x.tipo === 'entrada' ? '' : c('categoria', 'Tipo de gasto', `<select data-k="categoria">${opcoes(cats, x.categoria)}</select>`)) +
      `<span class="acoes t">${(x.duvidas || []).length ? '<button type="button" data-a="certo">Conferi, está certo</button>' : ''}<button type="button" data-a="tira" aria-label="Tirar a linha ${i + 1}">Tirar</button></span></div>`;
  }).join('');
  contaDuvidas();
}
function contaDuvidas() {
  const n = RAS.itens.filter(x => (x.duvidas || []).length).length;
  const q = RAS.itens.filter(x => x.repetido).length;
  $('o-falta').textContent = !RAS.itens.length ? 'Ainda não há linhas. Veja o aviso de cada foto.' : `${RAS.itens.length} ${RAS.itens.length === 1 ? 'linha' : 'linhas'}, em ordem de data. ` + (n ? `A IA ficou em dúvida em ${n}: os campos em amarelo. Compare todas as linhas com a foto, porque ela também pode errar sem avisar.` : 'Compare cada linha com a foto antes de confirmar.') + (q ? ` Há ${q} ${q === 1 ? 'pergunta' : 'perguntas'} sobre linha repetida.` : '');
}
// A obra geral vale para as linhas que não têm uma própria
const paraGravar = () => RAS.itens.map(({texto, repetido, ...x}) => ({...x, obra: x.obra || $('o-obra').value.trim()}));
async function guardaRascunho() {
  const vez = ++salvando, r = await api('auto_salvar', RAS.itens.map(({repetido, ...x}) => x), $('o-obra').value.trim());
  if (vez !== salvando || !RAS) return;
  Object.assign(RAS, {totais: r.totais, saldos: r.saldos, inicial: r.inicial});
  $('o-err2').textContent = '';
  if (RAS.itens.some((x, i) => x.repetido !== r.repetidos[i])) { RAS.itens.forEach((x, i) => { x.repetido = r.repetidos[i]; }); pintaLinhas(); } else pintaFolhas();
  $('o-fora').textContent = r.fora ? `${r.fora} ${r.fora === 1 ? 'linha ainda não entrou' : 'linhas ainda não entraram'} na conta: falta a data ou o valor.` : 'Já conta o que estava no caixa. Muda enquanto você corrige.';
  $('o-meses').innerHTML = r.meses.map(m => `<div class="rel"><b>${nomeMes(m.mes)}</b><p>${m.novos} ${m.novos === 1 ? 'lançamento novo' : 'lançamentos novos'}. Saldo anterior ${R(m.anterior)}, entrou ${R(m.entrou)}, saiu ${R(m.saiu)}, <b>saldo final ${R(m.final)}</b>.${m.encerrado ? '' : ' O mês ainda não terminou, então o relatório não será enviado agora.'}</p><div class="act" style="margin:0"><button type="button" data-m="${m.mes}">Salvar rascunho em PDF</button></div></div>`).join('');
}
const daLinha = e => { const l = e.target.closest('.lin'); return l ? RAS?.itens[l.dataset.i] : null; };
$('o-linhas').addEventListener('input', e => {
  const x = daLinha(e), k = e.target.dataset.k;
  if (!x || !k) return;
  if (x.outra?.campo === k) { delete x.outra; e.target.closest('.lin').querySelector('[data-a=outra]')?.closest('.rep').remove(); }
  if (k === 'valor') { const v = cent(e.target.value); x.valor = v > 0 ? v : 0; x.texto = e.target.value; }
  else x[k] = e.target.value;
  x.duvidas = (x.duvidas || []).filter(d => d !== k);
  e.target.closest('label').classList.remove('duv');
  contaDuvidas();
});
$('o-linhas').addEventListener('change', e => {
  const x = daLinha(e), k = e.target.dataset.k;
  if (!x) return;
  if (k === 'valor' && x.valor) delete x.texto;
  if (k === 'data') RAS.itens = RAS.itens.map((y, i) => [y, i]).sort(([a, i], [b, j]) => (a.data || '9999').localeCompare(b.data || '9999') || i - j).map(y => y[0]);
  if (['data', 'tipo', 'valor'].includes(k)) {
    pintaLinhas();
    if (k !== 'valor') $('o-linhas').querySelector(`[data-i="${RAS.itens.indexOf(x)}"] [data-k="${k}"]`)?.focus();
  }
  guardaRascunho().catch(y => toast(y.message));
});
$('o-linhas').addEventListener('focusin', e => { const x = daLinha(e); if (x) mostraFoto(x.foto).catch(y => toast(y.message)); });
$('o-linhas').addEventListener('click', e => {
  const x = daLinha(e), a = e.target.dataset.a;
  if (!x || !a) return;
  if (a === 'tira') RAS.itens.splice(RAS.itens.indexOf(x), 1);
  else if (a === 'dois') x.distinto = true;
  else if (a === 'outra') {
    x[x.outra.campo] = x.outra.valor;
    delete x.texto;
    x.duvidas = x.duvidas.filter(d => d !== x.outra.campo);
    delete x.outra;
  } else { x.duvidas = []; delete x.outra; }
  pintaLinhas();
  guardaRascunho().catch(y => toast(y.message));
});
$('o-obra').addEventListener('change', () => { if (RAS) { pintaLinhas(); guardaRascunho().catch(y => toast(y.message)); } });
$('o-mais').addEventListener('click', () => {
  RAS.itens.push({foto: fotoAtual, escrito: '', tipo: 'compra', data: '', valor: 0, quem: '', desc: '', obra: '', categoria: 'Material', forma: FORMAS[0], duvidas: []});
  pintaLinhas();
  $('o-linhas').lastElementChild.querySelector('input').focus();
});
$('o-zoom').addEventListener('click', () => { $('df-img').src = $('o-img').src; $('df').showModal(); });
$('o-meses').addEventListener('click', e => {
  const m = e.target.dataset.m;
  if (m) agir(async () => { if (await api('auto_pdf', m, paraGravar())) toast('Rascunho salvo.'); }, 'o-err2');
});
$('b-auto').addEventListener('click', () => { location.hash = 'auto'; agir(async () => { const e = await api('auto_estado'); if (e.pronta && !e.etapa && !await api('auto_rascunho')) $('o-fotos').click(); }); });
const taxas = n => `${n} ${n === 1 ? 'taxa avulsa' : 'taxas avulsas'}`;
$('o-taxas').addEventListener('click', () => agir(async () => {
  await guardaRascunho();
  const r = await api('auto_taxas');
  if (!r) return;
  RAS = null;
  await auto();
  toast(!r.achadas ? 'Este extrato não tem taxas avulsas.' : (r.postas ? `${taxas(r.postas)} no rascunho, ${R(r.soma)}.` : 'Nenhuma taxa nova para esta folha.') +
    (r.usadas ? ` ${r.usadas} já em outro relatório.` : '') + (r.outras ? ` ${r.outras} de outras datas, fora deste.` : ''));
}, 'o-err'));
$('o-outra').addEventListener('click', () => $('o-fotos').click());
$('o-segue').addEventListener('click', () => agir(async () => { parou = false; await guardaRascunho(); await api('auto_continuar'); RAS = null; await auto(); }, 'o-err'));
let certeza = '';
$('o-saldos').addEventListener('click', e => {
  if (e.target.id !== 'o-inicial') return;
  const s = RAS.inicial;
  RAS.itens.unshift({foto: RAS.folhas.find(f => f.estado === 'lida').foto, escrito: 'saldo que o papel diz haver no caixa', tipo: 'entrada', data: s.data, valor: s.valor, quem: 'Saldo inicial do caixa', desc: '', obra: 'Saldo inicial', categoria: 'Outros', forma: FORMAS[0], duvidas: ['valor'], inicial: true});
  RAS.itens.sort((a, b) => (a.data || '9999').localeCompare(b.data || '9999'));
  RAS.inicial = null;
  pintaLinhas();
  guardaRascunho().catch(y => toast(y.message));
});
$('o-folhas').addEventListener('click', e => {
  const {h, o} = e.target.dataset;
  if (!o) return;
  if (o === 'ver') return mostraFoto(h).then(() => $('o-zoom').click(), x => toast(x.message));
  const n = RAS.itens.filter(x => x.foto === h).length;
  if (o === 'tirar' && n && certeza !== h) { certeza = h; e.target.textContent = `Tirar a foto e ${n === 1 ? 'a linha dela' : `as ${n} linhas dela`}?`; return; }
  certeza = '';
  agir(async () => { await guardaRascunho(); await api('auto_folha', h, o); RAS = null; await auto(); }, 'o-err');
});
$('o-foto').addEventListener('click', () => $('o-fotos').click());
$('o-baixar').addEventListener('click', () => agir(async () => { await api('auto_baixar'); await auto(); }, 'o-err'));
$('o-para').addEventListener('click', () => agir(async () => { parou = true; await api('auto_cancelar'); }, 'o-err'));
$('o-fotos').addEventListener('change', e => agir(async () => {
  const fs = [...e.target.files];
  if (!fs.length) return;
  const ler = f => new Promise((ok, no) => {
    const r = new FileReader();
    r.onload = () => ok({nome: f.name, dados: r.result.slice(r.result.indexOf(',') + 1)});
    r.onerror = () => no(new Error('Não consegui abrir a foto.'));
    r.readAsDataURL(f);
  });
  let ja = 0;
  try {
    if (RAS) await guardaRascunho();
    parou = false;
    ja = await api('auto_ler', await Promise.all(fs.map(ler)));
  } finally { e.target.value = ''; RAS = null; await auto(); }
  if (ja) toast(ja === 1 ? 'Uma foto já estava no rascunho e foi ignorada.' : `${ja} fotos já estavam no rascunho e foram ignoradas.`);
}, 'o-err'));
$('o-joga').addEventListener('click', () => agir(async () => { await api('auto_descartar'); RAS = null; $('o-obra').value = ''; await auto(); toast('Rascunho descartado. Nada foi gravado.'); }));
$('fo').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    const r = await api('auto_gravar', paraGravar(), $('o-enviar').checked);
    RAS = null;
    $('o-obra').value = '';
    await pinta();
    location.hash = r.emitidos.length ? 'relatorios' : 'historico';
    toast(`${r.gravados} ${r.gravados === 1 ? 'lançamento gravado' : 'lançamentos gravados'}.` + (r.emitidos.length ? ` ${r.emitidos.length === 1 ? 'Relatório criado' : 'Relatórios criados'}: ${r.emitidos.map(nomeMes).join(', ')}.` : ''));
    await enviar();
  }, 'o-err2');
});

/* ---------- banco ---------- */
let mov = null;
const movimento = (m, i) => `<div class="row"><b>${esc(m.texto || 'Movimento sem descrição')}</b><span class="v">${m.valor > 0 ? '+ ' : '− '}${R(Math.abs(m.valor))}</span>` +
  `<small>${D(m.data)}${m.conta ? ', conta final ' + esc(m.conta) : ''}</small>` + (m.motivo ? `<small class="full">${esc(m.motivo.motivo)}, por ${esc(m.motivo.socio)}</small>` :
  `<span class="acoes">${m.tarifa ? '' : `<button data-d="${i}">${m.valor > 0 ? 'Registrar entrada' : 'Declarar'}</button>`}<button data-j="${i}">Justificar</button></span>`) + '</div>';
function banco() {
  const b = P.banco;
  $('bk-res').innerHTML = b ? `<p class="${b.pendentes.length ? 'bad' : 'ok'}"><b>${b.conferidos} de ${b.total} movimentos conferem.</b> ${b.pendentes.length ? b.pendentes.length + ' sem declaração.' : 'Nada pendente.'}${b.semBanco.length ? ' Lançamentos que não aparecem no extrato: ' + b.semBanco.join(', ') + '.' : ''}</p>` : '';
  $('bk-pend').innerHTML = b?.pendentes.slice(0, 200).map(movimento).join('') || `<p class="soft">${b ? 'Tudo declarado ou justificado.' : 'Importe um extrato para comparar.'}</p>`;
  const meses = {};
  P.taxas.forEach(t => (meses[t.dia.slice(0, 7)] ||= []).push(t));
  $('bk-taxas').innerHTML = Object.keys(meses).length ? '<h2>Taxas avulsas</h2><p class="soft">Cada taxa entra no relatório do dia da operação que a gerou, uma vez só. Se o mês já foi assinado, entra no dia da cobrança.</p>' + Object.entries(meses).map(([m, l]) =>
    `<div class="rel"><b>${nomeMes(m)}</b><p>${taxas(l.length)}, ${R(l.reduce((s, t) => s + t.valor, 0))}: ${l.map(t => `${R(t.valor)} em ${D(t.dia)}${t.certo ? '' : ' (dia provável)'}`).join(', ')}.</p><div class="act" style="margin:0"><button data-t="${m}">Pôr no relatório de ${nomeMes(m).toLowerCase()}</button></div></div>`).join('') : '';
  $('bk-just').innerHTML = b?.justificados.map(movimento).join('') || '<p class="soft">Nenhum.</p>';
  $('bk-ext').innerHTML = P.extratos.map(e => `<div class="row"><b>${D(e.inicio)} a ${D(e.fim)}</b><span></span><small>${[e.banco && 'banco ' + esc(e.banco), e.conta && 'conta final ' + esc(e.conta), 'importado por ' + esc(e.socio) + ' em ' + quando(e.em)].filter(Boolean).join(', ')}</small></div>`).join('') || '<p class="soft">Nenhum.</p>';
}
async function enviar(entrando) {
  const falha = x => toast((entrando ? '' : 'Registrado aqui, mas não enviado: ') + x.message);
  if (P.nuvem) await nuvem().catch(falha);
  if (P?.pasta) await sincronizar().catch(falha);
}
$('b-ofx').addEventListener('click', () => agir(async () => {
  const n = await api('importar_extrato');
  if (!n) return;
  await pinta();
  toast(`${n} movimentos importados.`);
  await enviar();
}));
$('bk-taxas').addEventListener('click', e => {
  const m = e.target.dataset.t;
  if (m) agir(async () => { const n = await api('lancar_taxas', m); await pinta(); toast(`${taxas(n)} no relatório de ${nomeMes(m).toLowerCase()}.`); await enviar(); });
});
$('bk-pend').addEventListener('click', e => {
  const j = e.target.closest('[data-j]'), d = e.target.closest('[data-d]');
  if (j) {
    mov = P.banco.pendentes[j.dataset.j];
    $('j-info').textContent = `${D(mov.data)}, ${mov.texto}, ${R(Math.abs(mov.valor))}`;
    $('fj').reset();
    $('j-err').textContent = '';
    $('dj').showModal();
  }
  if (d) {
    const m = P.banco.pendentes[d.dataset.d], p = m.valor > 0 ? 'e' : 'c';
    $(p + '-valor').value = emTexto(Math.abs(m.valor));
    $(p + '-data').value = m.data;
    location.hash = p === 'e' ? 'entrada' : 'compra';
    depois();
  }
});
$('j-x').addEventListener('click', () => $('dj').close());
$('fj').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    await api('registrar', 'justificativa', {ref: mov.ref, item: mov.item, motivo: $('j-motivo').value});
    $('dj').close();
    await pinta();
    toast('Justificativa registrada.');
    await enviar();
  }, 'j-err');
});

/* ---------- painel e análise ---------- */
const NIVEL = {urgente: 'Urgente', atencao: 'Atenção', info: 'Para saber'};
let vistos = null, desenhado = '', carregando = null;
function analise() {
  const a = P.analise;
  $('a-resumo').textContent = a.resumo;
  $('a-achados').innerHTML = a.achados.map((x, i) => `<div class="achado"><b><span class="nivel ${x.nivel}">${NIVEL[x.nivel]}</span> ${esc(x.titulo)}</b><p>${esc(x.texto)}</p><small>Como foi calculado: ${esc(x.conta)}</small>` +
    `${x.grafico ? `<button data-g="${i}" aria-label="Ver no gráfico: ${esc(x.titulo)}">Ver no gráfico</button>` : ''}</div>`).join('') || '<p class="soft">Nada fora do comum. A análise fica mais útil com mais lançamentos.</p>';
  const s = a.achados.filter(x => x.nivel !== 'info').slice(0, 3);
  $('cx-analise').innerHTML = s.length ? '<h2>Análise automática</h2>' + s.map(x => `<div class="warn"><b>${esc(x.titulo)}</b>${esc(x.texto)}</div>`).join('') + '<p style="margin:0 0 30px"><a class="btn" href="#painel">Abrir painel</a></p>' : '';
  // Avisa só do que é novo e urgente desde que o sócio entrou
  const ids = a.achados.filter(x => x.nivel === 'urgente').map(x => x.id);
  const novo = vistos && a.achados.find(x => ids.includes(x.id) && !vistos.has(x.id));
  vistos = new Set(ids);
  if (novo) setTimeout(() => toast(`${novo.titulo}. ${novo.texto}`), 1500);
  if (!$('v-painel').hidden) graficos().catch(e => toast(e.message));
}
// O painel é grande: só é carregado na primeira vez que alguém abre
const carregaPainel = () => carregando ||= new Promise((ok, no) => {
  const s = document.createElement('script');
  s.src = 'painel-bi.js';
  s.onload = ok;
  s.onerror = () => { carregando = null; no(new Error('O painel só existe no .exe gerado.')); };
  document.head.append(s);
});
function limpaGraficos() {
  document.querySelectorAll('#a-grafs .tela, #de-gw').forEach(e => window.PainelBI?.limpar(e));
  $('a-grafs').innerHTML = '';
  desenhado = '';
}
async function graficos() {
  const a = P.analise, chave = JSON.stringify([a.dados, a.graficos]);
  $('a-explorar').hidden = !a.dados.length;
  if (chave === desenhado) return;
  await carregaPainel();
  if (!P) return;
  limpaGraficos();
  desenhado = chave;
  $('a-grafs').innerHTML = a.graficos.map((g, i) => `<div class="graf"><h2>${esc(g.titulo)}</h2><div class="tela" data-i="${i}"></div></div>`).join('');
  document.querySelectorAll('#a-grafs .tela').forEach(e => PainelBI.grafico(e, a.graficos[e.dataset.i], a.campos, a.dados));
}
async function explorar(foco) {
  await carregaPainel();
  const a = P.analise, nome = foco && a.campos.find(c => c.fid === foco.campo).name;
  // Com foco, abre primeiro o que a análise encontrou, mês a mês
  const g = foco ? [{id: 'foco', titulo: foco.valor, mark: 'bar', x: ['Mês', 'Movimento'], y: {field: 'Valor (R$)', aggregate: 'sum'}, color: 'Movimento', stack: 'none',
    filters: [{field: nome, oneOf: [foco.valor]}]}, ...a.graficos] : a.graficos;
  $('de').showModal();
  PainelBI.explorar($('de-gw'), g, a.campos, a.dados);
}
$('a-explorar').addEventListener('click', () => agir(() => explorar()));
$('a-achados').addEventListener('click', e => {
  const b = e.target.closest('[data-g]');
  if (b) agir(() => explorar(P.analise.achados[b.dataset.g].grafico));
});
$('de-x').addEventListener('click', () => $('de').close());
$('de').addEventListener('close', () => window.PainelBI?.limpar($('de-gw')));

/* ---------- prestação de contas ---------- */
let CONTAS = null;
async function contas() {
  const mes = $('r-mes').value;
  CONTAS = null;
  $('t-sim').disabled = $('t-nao').disabled = true;
  if (!mes) { $('t-res').innerHTML = '<p class="soft">Escolha o mês.</p>'; return; }
  const c = await api('contas', mes);
  if (!P || mes !== $('r-mes').value) return;
  CONTAS = {mes, ...c};
  const linhaR = (n, v) => `<div class="row"><b>${n}</b><span class="v">${R(v)}</span></div>`;
  $('t-res').innerHTML = linhaR('Saldo anterior', c.anterior) + linhaR('Entrou', c.entrou) + linhaR('Saiu', c.saiu) + linhaR('Saldo final', c.final) + c.socios.map(s => {
    const a = s.assinatura;
    return `<div class="row"><b>${esc(s.nome)}${s.eu ? ' (você)' : ''}</b><span>${!a ? 'Não assinou' : !a.vale ? 'Precisa assinar de novo' : a.acordo ? 'De acordo' : 'Com ressalva'}</span>` +
      (a ? `<small class="full">Assinado em ${quando(a.em)}.${a.motivo ? ' Ressalva: ' + esc(a.motivo) + '.' : ''}${a.vale ? '' : ` O mês mudou depois: o saldo era ${R(a.saldo)}.`}</small>` : '') + '</div>';
  }).join('') + (c.encerrado ? '' : '<p class="soft" style="margin-top:14px">Este mês ainda não terminou. A assinatura abre no dia 1º.</p>');
  const eu = c.socios.find(s => s.eu)?.assinatura;
  $('t-sim').parentElement.hidden = !c.encerrado || !!eu?.vale;
  $('t-sim').disabled = $('t-nao').disabled = false;
}
$('r-mes').addEventListener('change', () => contas().catch(e => toast(e.message)));
async function assinar(acordo, motivo) {
  if (!CONTAS) throw new Error('Escolha o mês.');
  const saiu = await api('assinar_contas', CONTAS.mes, CONTAS.selo, acordo, motivo);
  await pinta();
  toast(saiu ? 'Os dois assinaram. O relatório final foi gerado e está em Relatórios.' : 'Mês assinado. O outro sócio vai ver a sua assinatura.');
  await enviar();
  if (saiu) carimbar();
}
$('t-sim').addEventListener('click', () => agir(() => assinar(true, '')));
$('t-nao').addEventListener('click', () => { $('ft').reset(); $('t-err').textContent = ''; $('dt').showModal(); });
$('t-x').addEventListener('click', () => $('dt').close());
$('ft').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => { await assinar(false, $('t-motivo').value); $('dt').close(); }, 't-err');
});

/* ---------- relatórios ---------- */
let refPdf = null;
const FEITO = {programa: 'Relatório do programa', certificado: 'Assinado com certificado digital', anexado: 'Assinado fora do programa e anexado'};
function blocoTxt(c, usa) {
  if (!c) return usa ? 'Blockchain: ainda não registrado. O programa tenta sozinho quando há internet.' : 'Blockchain: desligada.';
  return c.bloco ? `Blockchain: confirmado no bloco ${c.bloco.toLocaleString('pt-BR')} do Bitcoin, em ${quando(c.quando)}.` : `Blockchain: enviado em ${quando(c.em)}, esperando o bloco. Costuma levar algumas horas.`;
}
async function relatorios() {
  const r = await api('relatorios');
  if (!P) return;
  $('z-bc').checked = r.blockchain;
  $('z-canal').textContent = P.nuvem ? 'Chega ao outro sócio cifrado, pelo envio automático.' : P.pasta ? 'Vai pela pasta compartilhada de vocês. Quem tem acesso à pasta consegue ler.' : 'O envio sozinho precisa do servidor ou da pasta compartilhada. Ligue em Sócios. Sem isso, o relatório vai no arquivo do caixa.';
  $('z-lista').innerHTML = r.lista.map(x => `<div class="rel"><b>${nomeMes(x.mes)}, ${FEITO[x.origem].toLowerCase()}</b><p>${x.meu ? 'Enviado por você' : 'Recebido de ' + esc(x.socio)} em ${quando(x.em)}.${x.atual ? '' : ' <b class="nivel atencao">O mês mudou depois deste relatório.</b>'}</p>` +
    (x.copia ? '' : '<p class="nivel atencao">Este arquivo não é uma cópia exata do relatório original. Confira os valores.</p>') +
    x.assinado.map(a => `<p>${a.integra ? 'Assinatura' : 'Assinatura inválida'}: ${esc(a.nome)}${a.quando ? ', em ' + quando(a.quando) : ''}.${a.integra && a.icp ? ' O certificado informa ICP-Brasil.' : ''}</p>`).join('') +
    `<p class="soft">${x.aberto.length ? x.aberto.map(a => `Aberto por ${esc(a.socio)} em ${quando(a.em)}.`).join(' ') : x.meu ? 'O outro sócio ainda não abriu.' : 'Você ainda não abriu. Ao salvar o PDF, o outro sócio recebe a confirmação.'}</p><p class="soft">${blocoTxt(x.carimbo, r.blockchain)}</p>` +
    `<div class="act"><button data-z="pdf" data-r="${x.hash}">Salvar PDF</button>${x.carimbo ? `<button data-z="ots" data-r="${x.hash}">Salvar prova</button>` : ''}${x.carimbo?.bloco ? `<button data-z="ver" data-r="${x.hash}">Conferir bloco</button>` : ''}<button data-z="icp" data-r="${x.hash}">Assinar com certificado</button><button data-z="anexo" data-r="${x.hash}">Anexar PDF assinado</button></div></div>`).join('') ||
    '<p class="soft">Nenhum relatório ainda.</p>';
}
async function aposRelatorio(msg) {
  await pinta();
  toast(msg);
  await enviar();
  carimbar();
}
// Roda por fora das outras ações: os sites da blockchain podem demorar
async function carimbar() {
  if (!P) return;
  const n = await api('carimbar').catch(() => 0);
  if (n && P && !ocupado) { await pinta(); await enviar(true); }
}
setInterval(carimbar, 300000);
$('fz').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => { await api('enviar_relatorio', $('z-mes').value); await aposRelatorio(P.nuvem || P.pasta ? 'Relatório enviado.' : 'Relatório gerado. Falta ligar o envio em Sócios.'); }, 'z-err');
});
$('z-lista').addEventListener('click', e => {
  const b = e.target.closest('[data-z]');
  if (!b) return;
  const ref = b.dataset.r;
  if (b.dataset.z === 'icp') { refPdf = ref; $('fp').reset(); $('p-err').textContent = ''; $('dp').showModal(); return; }
  agir(async () => {
    if (b.dataset.z === 'pdf' && await api('salvar_relatorio', ref, false)) { await pinta(); toast('Relatório salvo.'); await enviar(); }
    if (b.dataset.z === 'ots' && await api('salvar_relatorio', ref, true)) toast('Prova salva. Guarde junto com o PDF. Ela pode ser conferida em opentimestamps.org.');
    if (b.dataset.z === 'ver') { const c = await api('conferir_carimbo', ref); toast(`A prova confere: bloco ${c.bloco}, ${quando(c.quando)}.`); }
    if (b.dataset.z === 'anexo' && await api('anexar_assinado', ref)) await aposRelatorio('PDF assinado anexado.');
  });
});
$('p-x').addEventListener('click', () => $('dp').close());
$('fp').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    const s = $('p-senha').value;
    $('p-senha').value = '';
    if (!await api('assinar_relatorio', refPdf, s)) return;
    $('dp').close();
    await aposRelatorio('PDF assinado com o certificado.');
  }, 'p-err');
});
$('z-bc').addEventListener('change', () => agir(async () => { await api('usar_blockchain', $('z-bc').checked); await relatorios(); carimbar(); }));

/* ---------- livro-caixa ---------- */
const livro = formato => agir(async () => {
  if (await api('livro_caixa', $('r-mes').value, formato)) toast('Livro-caixa salvo.');
}, 'r-err');
$('fl').addEventListener('submit', e => { e.preventDefault(); livro('pdf'); });
$('r-csv').addEventListener('click', () => livro('csv'));
$('fr').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => { await api('dados_empresa', $('r-razao').value, $('r-cnpj').value); toast('Dados da empresa salvos. Valem para os dois sócios.'); await enviar(); }, 'r2-err');
});

/* ---------- troca entre sócios ---------- */
let aoConfirmar = null;
function pedeConfirmacao(lista, depoisDe) {
  aoConfirmar = depoisDe;
  $('dc-lista').innerHTML = lista.map(s => `<p><b>${esc(s.nome)}</b><br><span class="lista-codigo">${esc(s.codigo)}</span></p>`).join('');
  $('dc').showModal();
}
const resumo = r => [r.novos ? `${r.novos} lançamentos novos recebidos.` : 'Nenhum lançamento novo.', ...(r.avisos || []), ...(r.erros || [])].join(' ');
async function recebido(r) {
  if (P) await pinta(); else await porta();
  toast(resumo(r));
}
$('dc-ok').addEventListener('click', () => agir(async () => {
  $('dc').close();
  if (aoConfirmar) return aoConfirmar(await api('confirmar_importacao'));
  await nuvem(true);
  if (!P) await porta();
}));
$('dc-x').addEventListener('click', () => $('dc').close());
const receber = () => agir(async () => {
  const r = await api('importar');
  if (!r) return;
  if (r.precisaCodigo) return pedeCodigo(async c => tratar(await api('importar_com_codigo', c)));
  await tratar(r);
});
const tratar = async r => {
  r.confirmar ? pedeConfirmacao(r.confirmar, recebido) : await recebido(r);
};
$('p-imp').addEventListener('click', receber);
$('b-imp').addEventListener('click', receber);
$('b-exp').addEventListener('click', () => agir(async () => { if (await api('exportar')) toast('Arquivo salvo. Envie-o ao outro sócio.'); }));
async function sincronizar(avisar) {
  const r = await api('sincronizar');
  if (r.confirmar) return pedeConfirmacao(r.confirmar, async () => { await sincronizar(true); });
  await pinta();
  if (avisar || r.novos || r.erros?.length) toast(resumo(r));
}
$('b-sinc').addEventListener('click', () => agir(() => sincronizar(true)));
$('b-pasta').addEventListener('click', () => agir(async () => { if (await api('escolher_pasta')) { await pinta(); await sincronizar(true); } }));

$('b-lic').addEventListener('click', () => agir(async () => { $('dl-t').textContent = await api('licencas'); $('dl').showModal(); }));
$('dl-x').addEventListener('click', () => $('dl').close());

/* ---------- envio automático ---------- */
let ultimoEnvio = null, falhaNuvem = '';
function copia(s) {
  const c = s.correio;
  if (!s.usaCorreio) return 'Desligada. Os registros só chegam ao outro sócio quando os dois computadores estiverem ligados, e não há cópia fora deles.';
  if (!c?.ligado) return 'Ainda não alcancei a rede. Os registros estão guardados neste computador.';
  return c.guardados < c.total ? `${c.guardados} de ${c.total} registros guardados. O envio continua.` : `Todos os ${c.total} registros estão guardados na rede.`;
}
const naRede = s => !s?.usaCorreio || !!s.correio?.ligado && s.correio.guardados >= s.correio.total;
function estadoNuvem() {
  $('n-correio').checked = !!P.servidor?.usaCorreio;
  $('n-correio-area').hidden = !P.servidor;
  $('n-copia').textContent = P.servidor ? copia(P.servidor) : '';
  $('n-ficha-t').textContent = P.ficha ? 'A ficha já foi salva. Guarde uma cópia impressa fora do computador.' : 'Falta salvar a ficha. Sem ela, se os dois computadores se perderem, não há como ler a cópia da rede.';
  const s = P.servidor, troca = ultimoEnvio ? ` Última troca às ${ultimoEnvio.toLocaleTimeString('pt-BR')}.` : '';
  $('n-estado').textContent = !P.nuvem ? 'Cada computador guarda tudo, e os dois trocam os registros direto, cifrados. Não há computador principal nem servidor para alugar.'
    : s ? (falhaNuvem || (!s.ligado ? 'O banco de dados deste computador está abrindo.' : s.par ? 'Ligado direto ao computador do outro sócio. Os dois estão iguais.'
      : s.conhece ? 'O computador do outro sócio não está ligado agora.' + (s.usaCorreio ? ' Ele recebe pela cópia na rede quando abrir o programa.' : '') : 'Ligado. Falta o outro sócio usar o código.'))
      + ' A troca continua com o programa fechado e liga junto com o Windows.'
    : (falhaNuvem || 'Ligado.') + troca;
}
const NOMES = {entrada: 'registrou uma entrada de', compra: 'declarou uma compra de', correcao: 'corrigiu um lançamento para'};
function novidade(l) {
  const x = l[l.length - 1];
  if (x.tipo === 'ciencia') return `${x.socio} assinou a prestação de contas de ${nomeMes(x.mes)}.`;
  if (x.tipo === 'relatorio') return `${x.socio} enviou o relatório de ${nomeMes(x.mes)}. Veja em Relatórios.`;
  return `${x.socio} ${NOMES[x.tipo]} ${R(x.valor)}${x.quem ? ' (' + x.quem + ')' : ''}.` + (l.length > 1 ? ` E mais ${l.length - 1}.` : '');
}
async function nuvem(confirmar) {
  try {
    const r = await api('nuvem_sincronizar', !!confirmar);
    if (P?.servidor) P.servidor = await api('servidor_situacao');
    falhaNuvem = '';
    ultimoEnvio = new Date();
    if (r.confirmar) {
      if (!$('dc').open) pedeConfirmacao(r.confirmar, null);
      return;
    }
    if (confirmar || r.novos || r.avisos?.length) {
      if (P) await pinta();
      if (r.recebidos?.length) toast(novidade(r.recebidos)); else if (r.avisos?.length) toast(r.avisos.join(' '));
    }
  } catch (e) {
    falhaNuvem = e.message;
    throw e;
  } finally { if (P) estadoNuvem(); }
}
// Busca novidades sozinho, sem atrapalhar quem está usando
let buscando = false;
setInterval(async () => {
  if (!P?.nuvem || ocupado || buscando || document.querySelector('dialog[open]')) return;
  buscando = true;
  const antes = falhaNuvem;
  await nuvem().catch(e => { if (e.message !== antes && !/^(Sem conexão|O servidor não está)/.test(e.message)) toast(e.message); });
  buscando = false;
}, 20000);
$('fn').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    const s = $('n-senha').value;
    await api('nuvem_criar', $('n-url').value, $('n-email').value, s);
    e.target.reset();
    await pinta();
    await nuvem();
    toast('Envio automático ligado. Agora mande o código ao outro sócio.');
  }, 'n-err');
});
$('n-aqui').addEventListener('click', () => agir(async () => {
  $('n-estado').textContent = 'Abrindo o banco de dados. Pode levar até um minuto.';
  try { await api('servidor_ligar'); await pinta(); } finally { estadoNuvem(); }
  await nuvem();
  toast('Envio automático ligado. Agora mande o código ao outro sócio.');
}, 'n-aqui-err'));
$('n-ficha').addEventListener('click', () => agir(async () => { if (await api('salvar_ficha')) { await pinta(); toast('Ficha salva. Imprima e guarde em lugar fechado.'); } }));
$('n-correio').addEventListener('change', e => agir(async () => { await api('usar_correio', e.target.checked); await pinta(); }));
$('n-copiar').addEventListener('click', () => agir(async () => {
  const c = await api('nuvem_codigo');
  try { await navigator.clipboard.writeText(c); }
  catch {
    const t = document.createElement('textarea');
    t.value = c;
    document.body.append(t);
    t.select();
    const ok = document.execCommand('copy');
    t.remove();
    if (!ok) throw new Error('Não consegui copiar o código.');
  }
  toast('Código copiado. Mande só ao outro sócio.');
}));
$('n-agora').addEventListener('click', () => agir(async () => { await nuvem(); if (!$('dc').open) toast(naRede(P.servidor) ? 'Tudo enviado e recebido.' : 'Guardado neste computador. O que falta sobe sozinho quando houver internet.'); }));
$('n-sair').addEventListener('click', () => agir(async () => { await api('nuvem_sair'); ultimoEnvio = null; falhaNuvem = ''; await pinta(); toast('Envio automático desligado. Nada foi apagado.'); }));
let aoColar = null;
const pedeCodigo = f => { aoColar = f; $('fk').reset(); $('q-err').textContent = ''; $('dn').showModal(); };
$('p-cod').addEventListener('click', () => pedeCodigo());
$('n-cod').addEventListener('click', () => pedeCodigo());
$('q-x').addEventListener('click', () => $('dn').close());
$('fk').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
    if (aoColar) {
      const c = $('q-codigo').value, f = aoColar;
      $('dn').close();
      return f(c);
    }
    toast('Procurando os registros do outro sócio. Pode levar alguns minutos.');
    await api('nuvem_entrar', $('q-codigo').value);
    $('q-codigo').value = '';
    $('dn').close();
    if (P) await pinta();
    if (P || !socios.length) await nuvem(); else toast('Conectado. Entre com a sua senha para receber os lançamentos.');
  }, 'q-err');
});

/* ---------- início ---------- */
rota();
const comeca = () => porta().catch(e => toast(e.message));
// só depois de o aprender.js, que vem em seguida, estar carregado
addEventListener('DOMContentLoaded', () => { window.pywebview?.api?.inicio ? comeca() : addEventListener('pywebviewready', comeca, {once: true}); });
