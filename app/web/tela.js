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
  $('c-categoria').innerHTML = i.categorias.map(c => `<option>${esc(c)}</option>`).join('');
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
  await enviar(true);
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
  await api('sair');
  P = null;
  ['fe', 'fc', 'fd', 'fj', 'fn', 'fk'].forEach(f => $(f).reset());
  document.querySelectorAll('dialog[open]').forEach(d => d.close());
  limpaNota();
  await porta();
}
$('b-sair').addEventListener('click', () => agir(sair));
// Sai sozinho depois de 10 minutos parado
let parado = Date.now();
['pointerdown', 'keydown'].forEach(n => addEventListener(n, () => { parado = Date.now(); }));
setInterval(() => { if (P && !ocupado && Date.now() - parado > 6e5) agir(sair); }, 15000);

/* ---------- telas ---------- */
const VISTAS = ['caixa', 'entrada', 'compra', 'historico', 'banco', 'livro', 'socios'];
function rota() {
  const h = VISTAS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'caixa';
  VISTAS.forEach(v => { $('v-' + v).hidden = v !== h; });
  document.querySelectorAll('nav a').forEach(a => {
    const on = a.hash === '#' + h;
    a.classList.toggle('on', on);
    on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current');
  });
  if (!$('r-mes').value) $('r-mes').value = hoje().slice(0, 7);
  for (const i of ['e-data', 'c-data']) if (!$(i).value) $(i).value = hoje();
  scrollTo(0, 0);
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
      (c ? '' : `<span class="acoes">${x.nota ? `<button data-f="${x.nota}">Ver nota</button>` : ''}<button data-c="${x.hash}" aria-label="Corrigir lançamento ${x.num}">Corrigir</button></span>`);
  }
  return h + '</div>';
}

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
  $('alertas').innerHTML = P.alertas.map(a =>
    `<div class="warn"><b>${esc(a.titulo)}</b>${a.num ? `Lançamento ${a.num}, ${esc(a.quem)}, ${R(a.valor)}, ${esc(a.socio)}. ` : ''}${esc(a.texto)}</div>`).join('') || '<p class="soft">Nada para conferir.</p>';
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
    (socios.length < 2 ? '<p class="soft" style="margin-top:14px">Falta o segundo sócio. Envie o arquivo do caixa para ele, peça que crie o acesso dele e abra aqui o arquivo que ele devolver.</p>' : '');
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

/* ---------- banco ---------- */
let mov = null;
const movimento = (m, i) => `<div class="row"><b>${esc(m.texto || 'Movimento sem descrição')}</b><span class="v">${m.valor > 0 ? '+ ' : '− '}${R(Math.abs(m.valor))}</span>` +
  `<small>${D(m.data)}${m.conta ? ', conta final ' + esc(m.conta) : ''}</small>` + (m.motivo ? `<small class="full">${esc(m.motivo.motivo)}, por ${esc(m.motivo.socio)}</small>` :
  `<span class="acoes"><button data-d="${i}">${m.valor > 0 ? 'Registrar entrada' : 'Declarar'}</button><button data-j="${i}">Justificar</button></span>`) + '</div>';
function banco() {
  const b = P.banco;
  $('bk-res').innerHTML = b ? `<p class="${b.pendentes.length ? 'bad' : 'ok'}"><b>${b.conferidos} de ${b.total} movimentos conferem.</b> ${b.pendentes.length ? b.pendentes.length + ' sem declaração.' : 'Nada pendente.'}${b.semBanco.length ? ' Lançamentos que não aparecem no extrato: ' + b.semBanco.join(', ') + '.' : ''}</p>` : '';
  $('bk-pend').innerHTML = b?.pendentes.slice(0, 200).map(movimento).join('') || `<p class="soft">${b ? 'Tudo declarado ou justificado.' : 'Importe um extrato para comparar.'}</p>`;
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

/* ---------- livro-caixa ---------- */
const livro = formato => agir(async () => {
  if (await api('livro_caixa', $('r-mes').value, formato)) toast('Livro-caixa salvo.');
}, 'r-err');
$('fl').addEventListener('submit', e => { e.preventDefault(); livro('pdf'); });
$('r-csv').addEventListener('click', () => livro('csv'));
$('fr').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => { await api('dados_empresa', $('r-razao').value, $('r-cnpj').value); toast('Dados da empresa salvos.'); }, 'r2-err');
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
  r.confirmar ? pedeConfirmacao(r.confirmar, recebido) : await recebido(r);
});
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
function estadoNuvem() {
  $('n-estado').textContent = !P.nuvem ? 'Com um servidor, cada registro chega sozinho ao outro sócio. O servidor guarda tudo cifrado e não consegue ler os valores.'
    : falhaNuvem || (ultimoEnvio ? `Ligado. Última troca às ${ultimoEnvio.toLocaleTimeString('pt-BR')}.` : 'Ligado.');
}
const NOMES = {entrada: 'registrou uma entrada de', compra: 'declarou uma compra de', correcao: 'corrigiu um lançamento para'};
function novidade(l) {
  const x = l[l.length - 1];
  return `${x.socio} ${NOMES[x.tipo]} ${R(x.valor)}${x.quem ? ' (' + x.quem + ')' : ''}.` + (l.length > 1 ? ` E mais ${l.length - 1}.` : '');
}
async function nuvem(confirmar) {
  try {
    const r = await api('nuvem_sincronizar', !!confirmar);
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
$('n-agora').addEventListener('click', () => agir(async () => { await nuvem(); if (!$('dc').open) toast('Tudo enviado e recebido.'); }));
$('n-sair').addEventListener('click', () => agir(async () => { await api('nuvem_sair'); ultimoEnvio = null; falhaNuvem = ''; await pinta(); toast('Envio automático desligado. Nada foi apagado.'); }));
const pedeCodigo = () => { $('fk').reset(); $('q-err').textContent = ''; $('dn').showModal(); };
$('p-cod').addEventListener('click', pedeCodigo);
$('n-cod').addEventListener('click', pedeCodigo);
$('q-x').addEventListener('click', () => $('dn').close());
$('fk').addEventListener('submit', e => {
  e.preventDefault();
  agir(async () => {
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
window.pywebview?.api?.inicio ? comeca() : addEventListener('pywebviewready', comeca, {once: true});
