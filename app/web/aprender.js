'use strict';
/* Aprender: o guia escrito de cada situação e o treino, que é o próprio programa sobre um caixa inventado.
   Os passos na tela usam o driver.js (MIT). */
let TREINO = false, FEITOS = [], guiaAtual = null, tocando = 0;
const semAcento = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/* ---------- passos do treino ----------
   clique: espera a pessoa fazer. campo: espera preencher e clicar em Continuar. olhe: só explica. */
const clique = (e, t, d, faz, ok) => ({tipo: 'clique', e, t, d, faz, ok});
const campo = (e, t, d, ex, ok, exato) => ({tipo: 'campo', e, t, d, ex, exato, ok: ok || (() => !!$(e.slice(1)).value.trim())});
const olhe = (e, t, d, v) => ({tipo: 'olhe', e, t, d, v});
const abre = (v, nome, d) => clique(`nav a[href="#${v}"]`, `Abra ${nome}`, d, `Clique em ${nome}.`, () => location.hash === '#' + v);
let antes = 0;
const gravou = () => P.lancamentos.length > antes;
const aviso = titulo => () => [...document.querySelectorAll('#alertas .warn')].find(w => w.textContent.startsWith(titulo));
const pendente = (trecho, qual) => () => [...document.querySelectorAll(`#bk-pend [data-${qual}]`)].find(b => P.banco.pendentes[b.dataset[qual]].texto.includes(trecho));

const GUIAS = [
  ['Para começar', [
    {id: 'conhecer', nome: 'Conhecer o programa', quando: 'Você nunca usou, ou quer saber para que serve cada tela.',
      texto: ['Caixa mostra o saldo, os últimos lançamentos e o que precisa ser conferido.', 'Entrada é o dinheiro que a empresa recebeu. Compra é o dinheiro que saiu.', 'Auto lê a foto do caderno e monta os lançamentos para você conferir.',
        'Histórico guarda tudo, e é nele que se corrige um erro.', 'Banco compara o extrato com o que os sócios declararam.', 'Livro-caixa e Relatórios servem para o fim do mês, para o outro sócio e para o contador.'],
      passos: [olhe('.cash', 'O saldo', 'É o que entrou menos o que saiu. Ele muda sozinho a cada lançamento.', 'caixa'), olhe('#ult', 'Os últimos lançamentos', 'Mostra quem lançou, em que dia e de qual obra. O outro sócio vê a mesma lista.'),
        olhe('#alertas', 'Pontos para conferir', 'O programa aponta compra sem nota, compra repetida e outros casos. Nenhum aviso impede você de trabalhar.'),
        olhe('nav a[href="#entrada"]', 'Entrada', 'Use quando a empresa receber dinheiro. O valor soma no saldo.'), olhe('nav a[href="#compra"]', 'Compra', 'Use quando pagar qualquer coisa da empresa, também mão de obra e gasolina. O valor sai do saldo.'),
        olhe('nav a[href="#auto"]', 'Auto', 'Se você anota no caderno, fotografe a folha. A IA copia as linhas e você confere.'), olhe('nav a[href="#painel"]', 'Painel', 'Gráficos de quanto cada obra recebeu e gastou.'),
        olhe('nav a[href="#historico"]', 'Histórico', 'Todos os lançamentos, desde o primeiro. Nada é apagado. Um erro é corrigido aqui.'), olhe('nav a[href="#banco"]', 'Banco', 'Compara o extrato com o que foi declarado e mostra o que faltou.'),
        olhe('nav a[href="#livro"]', 'Livro-caixa', 'Gera o mês para o contador. Aqui cada sócio também assina as contas do mês.'), olhe('nav a[href="#relatorios"]', 'Relatórios', 'O relatório de cada mês, enviado de um sócio ao outro.'),
        olhe('nav a[href="#socios"]', 'Sócios', 'Liga a troca automática entre os dois computadores e guarda a ficha de recuperação.')]},
    {id: 'primeiro', nome: 'Preparar o primeiro dia', quando: 'O programa acabou de ser instalado e ainda não tem os dois sócios.',
      texto: ['O primeiro sócio abre o programa, escreve o nome e cria uma senha. Anote a senha em lugar seguro: ninguém consegue recuperá-la.', 'Em Sócios, ele clica em "Ligar envio automático" e depois em "Copiar código para o outro sócio".',
        'O código dá acesso ao caixa. Mande só ao outro sócio, por conversa privada.', 'O segundo sócio abre o programa no computador dele, clica em "Usar código de conexão", cola o código e cria o próprio acesso. Na primeira vez, os dois computadores precisam estar ligados.',
        'Comparem por telefone o código que aparece na tela antes de confirmar.', 'Em Sócios, clique em "Salvar ficha de recuperação", imprima e guarde fora do computador. Com ela e a senha, os dados voltam em um computador novo.',
        'Se a empresa já tem dinheiro em caixa, registre uma entrada com o nome "Saldo inicial do caixa".']},
  ]],
  ['No dia a dia', [
    {id: 'entrada', busca: 'pix recebimento cliente pagou caiu', nome: 'Recebi dinheiro de um cliente', quando: 'Caiu um Pix, um boleto foi pago ou o cliente pagou em dinheiro.',
      texto: ['Abra Entrada e escreva o valor recebido.', 'Escreva qual empresa ou pessoa pagou e de qual obra é.', 'Confira a data e a forma. Se já emitiu a nota fiscal, ponha o número.', 'Clique em "Registrar entrada". O valor soma no saldo.'],
      passos: [abre('entrada', 'Entrada', 'Vamos registrar um Pix que um cliente mandou hoje.'), campo('#e-valor', 'Quanto entrou', 'Escreva o valor com vírgula nos centavos.', '1.500,00', () => cent($('e-valor').value) > 0),
        campo('#e-quem', 'Quem pagou', 'O nome da empresa ou da pessoa. Use sempre o mesmo nome, para os gráficos somarem certo.', 'Padaria Modelo'), campo('#e-data', 'Quando', 'O dia em que o dinheiro caiu. Já vem com a data de hoje.'),
        campo('#e-forma', 'Como', 'Escolha Pix, dinheiro, boleto ou outra forma.'), olhe('#e-doc', 'Nota fiscal', 'Se você já emitiu a nota para o cliente, ponha o número aqui. Sem ele, o programa aceita e deixa um aviso.'),
        campo('#e-obra', 'De qual obra', 'É o que permite saber se a obra deu lucro.', 'Reforma da padaria'), clique('#fe .pri', 'Registre', 'Confira tudo antes. Depois de registrado, só dá para corrigir, não apagar.', 'Clique em Registrar entrada.', gravou),
        olhe('.cash', 'Somou no saldo', 'O valor entrou na hora. No caixa de verdade, o outro sócio também recebe.'), olhe('#ult', 'Aparece na lista', 'O lançamento fica com o seu nome e o dia.')]},
    {id: 'compra', busca: 'foto cupom material declarar gasto gasolina combustível', nome: 'Fiz uma compra e tenho a nota', quando: 'Comprou material, ferramenta ou serviço e tem a nota ou o cupom.',
      texto: ['Fotografe a nota com boa luz e passe a foto para o computador.', 'Abra Compra e escolha a foto em "Foto da nota fiscal". O programa lê valor, data e CNPJ.', 'Confira o que ele leu e complete fornecedor, obra e o que foi comprado.', 'Clique em "Declarar compra". O valor sai do saldo.', 'Guarde o papel da nota. A foto não substitui a nota.'],
      passos: [abre('compra', 'Compra', 'Vamos declarar uma furadeira, com a foto da nota.'), clique('#c-nota', 'Comece pela foto', 'No treino entra uma nota de exemplo. No caixa de verdade, o Windows pede a sua foto.', 'Clique para escolher a foto e espere a leitura.', () => !!nota && !lendo),
        olhe('#c-lido', 'O que ele leu', 'Compare com o papel. A leitura pode errar, principalmente em nota amassada ou apagada.'), campo('#c-valor', 'Confira o valor', 'O total da nota de exemplo é R$ 348,90.', '348,90', () => cent($('c-valor').value) === 34890, true),
        campo('#c-quem', 'De quem comprou', 'O nome da loja ou do prestador.', 'Ferragem Modelo'), campo('#c-obra', 'Para qual obra', 'Comece a escrever e o programa sugere as obras que já existem.', 'Reforma do salão'), campo('#c-forma', 'Como pagou', 'Escolha a forma que você usou.'),
        campo('#c-categoria', 'Tipo de gasto', 'Ajuda o contador e os gráficos.'), campo('#c-desc', 'O que foi comprado', 'Poucas palavras bastam.', 'Furadeira'), clique('#fc .pri', 'Declare', 'Ao declarar, o valor sai do saldo.', 'Clique em Declarar compra.', gravou),
        olhe('.cash', 'Saiu do saldo', 'A compra já foi descontada, e a foto da nota ficou guardada com ela.')]},
    {id: 'semnota', busca: 'perdi a nota sumiu recibo cupom perdida', nome: 'Comprei e não tenho a nota', quando: 'O vendedor não deu nota, ou o papel se perdeu.',
      texto: ['Declare a compra do mesmo jeito, sem a foto. É melhor registrar sem nota do que não registrar.', 'Ela fica marcada como "Compra sem nota fiscal" nos pontos para conferir, e os dois sócios veem.', 'Peça a segunda via à loja, com a data e o valor. Guarde o que tiver: recibo, comprovante do Pix.', 'Pergunte ao contador se aquele gasto pode ficar sem nota.'],
      passos: [abre('compra', 'Compra', 'Vamos declarar um frete pago sem nota.'), campo('#c-valor', 'Valor', 'Quanto você pagou.', '120,00', () => cent($('c-valor').value) > 0), campo('#c-quem', 'Quem recebeu', 'O nome de quem fez o serviço.', 'Carreto do Nilo'),
        campo('#c-obra', 'Obra', 'Para qual obra foi.', 'Reforma do salão'), campo('#c-desc', 'O que foi', 'Diga o que você pagou.', 'Frete de areia'), olhe('#c-nota', 'Sem foto', 'Deixe vazio. O programa aceita.'),
        clique('#fc .pri', 'Declare', 'O valor sai do saldo mesmo sem a nota.', 'Clique em Declarar compra.', gravou), olhe(aviso('Compra sem nota'), 'Ficou marcada', 'A compra aparece aqui para os dois sócios. Se a nota aparecer depois, guarde o papel para o contador.')]},
    {id: 'auto', busca: 'manuscrito foto folha letra papel ia', nome: 'Anotei tudo no caderno', quando: 'Os gastos estão escritos à mão, em uma ou várias folhas.',
      texto: ['Fotografe cada folha de cima, com boa luz e inteira.', 'Abra Auto e escolha todas as fotos juntas, em qualquer ordem.', 'Espere a leitura. Pode levar alguns minutos por foto. Você pode usar o resto do programa enquanto isso.', 'Compare todas as linhas com a foto. Os campos em amarelo são os que a IA não teve certeza, mas ela também pode errar sem avisar.',
        'Se a folha estiver bagunçada, ou com partes em lugares diferentes, o programa põe tudo em ordem de data.', 'Se esqueceu uma foto, use "Acrescentar fotos". As correções já feitas continuam.', 'Clique em "Confirmar e gravar no caixa". Antes disso, nada é gravado.'],
      passos: [abre('auto', 'Auto', 'Vamos ler uma folha de caderno de exemplo.'), clique('#o-foto', 'Escolha a foto', 'No treino entra a folha de exemplo, com a leitura pronta. No caixa de verdade, a IA leva alguns minutos.', 'Clique e espere a leitura terminar.', () => !!RAS?.itens.length && !$('fo').hidden),
        olhe('.papel', 'A folha', 'A foto fica ao lado para você comparar. Clique nela para ampliar.'), olhe('#o-linhas .lin', 'Cada linha virou um lançamento', 'Compare o dia, o valor e o nome de cada linha com o papel, mesmo sem amarelo.'),
        {...campo('#o-linhas [data-i="1"] [data-k="valor"]', 'Este está errado', 'O amarelo diz que a IA teve dúvida. No papel, a diária do João é R$ 220,00.', '220,00', () => RAS?.itens[1].valor === 22000, true), e: () => document.querySelector('#o-linhas [data-i="1"] [data-k="valor"]')},
        olhe('#o-obra', 'A obra', 'Vale para todas as linhas que não dizem de qual obra são.'), olhe('#o-meses', 'Como o mês vai ficar', 'O saldo já conta com as linhas da folha e muda enquanto você corrige.'),
        clique('#fo button.pri', 'Grave', 'Só agora os lançamentos entram no caixa.', 'Clique em Confirmar e gravar no caixa.', () => gravou() && !RAS), olhe('#z-lista', 'O relatório saiu', 'O mês da folha já terminou, então o relatório dele foi criado para o outro sócio.')]},
    {id: 'achar', nome: 'Quero achar um lançamento antigo', quando: 'O cliente, o fornecedor ou o outro sócio perguntou sobre um valor.',
      texto: ['Abra Histórico.', 'Escreva no campo Buscar um pedaço do nome, da obra ou do que foi comprado.', 'Use Mostrar para ver só entradas, só compras ou só correções, e Sócio para ver só os de um.', 'Em "Ver nota" aparece a foto guardada.'],
      passos: [abre('historico', 'Histórico', 'Vamos achar a compra de cimento.'), campo('#h-q', 'Busque', 'Um pedaço da palavra já serve.', 'cimento', () => semAcento($('h-q').value).includes('cimento'), true), olhe('#lista', 'Achou', 'Cada lançamento mostra quem fez, quando registrou e o selo que prova que ele não mudou.'),
        olhe('#h-t', 'Filtros', 'Também dá para ver só entradas, compras ou correções.'), olhe('#h-s', 'Por sócio', 'E só o que um dos dois lançou.')]},
  ]],
  ['Quando algo saiu errado', [
    {id: 'correcao', busca: 'corrigir errado apagar excluir editar mudar devolução', nome: 'Errei o valor de um lançamento', quando: 'Digitou um número errado, ou devolveu parte da compra.',
      texto: ['Abra Histórico e ache o lançamento.', 'Clique em Corrigir, ponha o valor certo e escreva o motivo.', 'O saldo muda na hora. O valor antigo continua visível, riscado, com o motivo. A lei pede assim.', 'A correção só muda o valor. Se o erro foi no nome, na data ou na obra, anule com valor 0 e lance de novo.', 'Se você devolveu parte da compra, ponha o valor que ficou e escreva "devolução".'],
      passos: [abre('historico', 'Histórico', 'O pedreiro Davi recebeu R$ 1.750,00, mas foi lançado R$ 1.800,00.'), clique(() => document.querySelector(`#lista [data-c="${P.lancamentos.find(x => x.quem === 'Pedreiro Davi').hash}"]`), 'Ache o lançamento', 'Cada lançamento tem o botão Corrigir.', 'Clique em Corrigir.', () => $('dlg').open),
        campo('#d-valor', 'O valor certo', 'Escreva quanto foi de verdade.', '1.750,00', () => cent($('d-valor').value) === 175000, true), campo('#d-motivo', 'O motivo', 'O outro sócio e o contador vão ler.', 'Digitei errado'),
        clique('#fd .pri', 'Registre', 'A correção entra como um novo registro.', 'Clique em Registrar correção.', gravou), olhe('#lista', 'O antigo continua aqui', 'O valor errado fica riscado ao lado do certo. Assim ninguém muda nada escondido.')]},
    {id: 'anular', busca: 'repetido duplicado apagar excluir cancelar', nome: 'Lancei a mesma coisa duas vezes', quando: 'Os dois sócios declararam a mesma compra, ou você clicou de novo sem querer.',
      texto: ['O programa avisa em "Possível compra repetida".', 'Abra Histórico, clique em Corrigir em um dos dois e ponha o valor 0.', 'Escreva no motivo que era repetido. O dinheiro volta ao saldo.'],
      passos: [olhe(aviso('Possível compra repetida'), 'O aviso', 'A tinta de R$ 640,00 foi lançada pelos dois sócios. O programa percebeu.', 'caixa'), abre('historico', 'Histórico', 'Vamos anular um dos dois.'), clique('#lista [data-c]', 'O mais novo está no alto', 'Basta anular um. O outro fica valendo.', 'Clique em Corrigir.', () => $('dlg').open),
        campo('#d-valor', 'Ponha zero', 'O zero anula o lançamento sem apagá-lo.', '0', () => cent($('d-valor').value) === 0, true), campo('#d-motivo', 'O motivo', 'Conte por que ele não vale.', 'Lançado duas vezes'), clique('#fd .pri', 'Registre', 'O valor volta ao saldo.', 'Clique em Registrar correção.', gravou),
        olhe('#lista', 'Anulado', 'O lançamento continua no histórico, com valor zero e o motivo.')]},
  ]],
  ['Banco', [
    {id: 'extrato', busca: 'ofx tarifa taxa santander', nome: 'Conferir o extrato do banco', quando: 'Uma vez por mês, para achar o que alguém esqueceu de lançar.',
      texto: ['No site do banco, exporte o extrato do mês em OFX. Às vezes o nome é Money. O PDF do Santander Empresas também serve.', 'Em Banco, clique em "Importar extrato".', 'O que aparece em "Sem declaração" está no banco e não está no caixa. Clique em Declarar ou em "Registrar entrada".',
        'O que não é compra nem recebimento, como saque ou transferência entre contas da empresa, você justifica com um motivo.', 'As taxas avulsas aparecem juntas. Um botão põe todas no relatório do mês, e cada uma só entra uma vez.'],
      passos: [abre('banco', 'Banco', 'Vamos conferir o mês passado.'), clique('#b-ofx', 'Importe', 'No treino entra um extrato de exemplo. No caixa de verdade, o Windows pede o arquivo do banco.', 'Clique em Importar extrato.', () => !!P?.extratos.length), olhe('#bk-res', 'O resultado', 'O programa casou sozinho o que estava declarado e mostra o que sobrou.'),
        clique('#bk-taxas [data-t]', 'As taxas do Pix', 'O programa separa as taxas avulsas. Cada uma entra em um relatório só.', 'Clique para pôr as taxas no relatório.', gravou), clique(pendente('Saque', 'j'), 'Um saque', 'Tirar dinheiro do banco para o caixa não é compra. Basta explicar.', 'Clique em Justificar.', () => $('dj').open),
        campo('#j-motivo', 'O motivo', 'Fica registrado com o seu nome.', 'Saque para despesas da obra'), clique('#fj .pri', 'Registre', 'O movimento sai da lista do que falta.', 'Clique em Registrar.', () => !$('dj').open && P.banco.justificados.length > 0),
        clique(pendente('Ferragem', 'd'), 'Uma compra esquecida', 'Alguém pagou a ferragem e não lançou.', 'Clique em Declarar.', () => location.hash === '#compra'), campo('#c-quem', 'De quem', 'O valor e a data vieram do banco.', 'Ferragem Modelo'), campo('#c-obra', 'Obra', 'Para qual obra foi.', 'Reforma do salão'),
        campo('#c-desc', 'O que foi', 'Pergunte a quem comprou.', 'Parafusos e buchas'), clique('#fc .pri', 'Declare', 'Com isso o mês fica completo.', 'Clique em Declarar compra.', gravou), abre('banco', 'Banco', 'Veja como ficou.'), olhe('#bk-res', 'Tudo confere', 'Nada mais está no banco sem explicação no caixa.')]},
    {id: 'cartao', nome: 'Paguei com cartão de crédito', quando: 'A compra foi hoje, mas o dinheiro só sai do banco na fatura.',
      texto: ['Declare a compra no dia em que ela foi feita, com a forma "Cartão de crédito".', 'Quando a fatura aparecer no extrato, não declare de novo. Em Banco, clique em Justificar e escreva "fatura do cartão".', 'Assim cada compra conta uma vez só. O saldo do programa fica menor que o do banco até a fatura ser paga.']},
    {id: 'dinheiro', nome: 'Paguei com dinheiro vivo', quando: 'Você sacou no banco e pagou em notas.',
      texto: ['O saque não é compra. Em Banco, justifique o saque.', 'Cada pagamento feito com esse dinheiro é uma compra, com a forma "Dinheiro".', 'Lance no mesmo dia. Pagamento em dinheiro não aparece no extrato, então o programa não consegue avisar se você esquecer.']},
  ]],
  ['Obras e sócios', [
    {id: 'painel', nome: 'Saber se a obra deu lucro', quando: 'Quer ver quanto cada obra recebeu e gastou.',
      texto: ['Escreva o nome da obra sempre igual nos lançamentos.', 'Abra Painel. Os gráficos já vêm prontos.', 'Em "O que a análise encontrou" aparecem obra que gastou mais do que recebeu, mês fora do normal e outros pontos.', 'Em "Montar outros gráficos" você cria os seus. Nada ali altera o caixa.'],
      passos: [abre('painel', 'Painel', 'Vamos ver as duas obras do treino.'), olhe('#a-resumo', 'O resumo', 'A conta é refeita a cada lançamento, neste computador.'), olhe('#a-achados', 'O que a análise encontrou', 'São regras fixas. Os dois sócios veem o mesmo resultado.'), olhe('#a-grafs', 'Os gráficos', 'Passe o mouse para ver os valores.'), olhe('#a-explorar', 'Os seus gráficos', 'Abre uma tela para montar outros, arrastando os campos.')]},
    {id: 'parcelas', nome: 'O cliente paga a obra em partes', quando: 'Sinal, medição ou parcelas.',
      texto: ['Registre uma entrada para cada pagamento, no dia em que ele cair.', 'Use sempre o mesmo nome de obra e de cliente. O Painel soma tudo.', 'Não lance o valor total combinado antes de receber: o saldo ficaria maior do que o dinheiro que existe.']},
    {id: 'equipe', busca: 'pedreiro funcionário ajudante', nome: 'Paguei a equipe ou um prestador', quando: 'Diária, empreitada, salário ou encargo.',
      texto: ['É uma compra. Para diarista e empreiteiro, use o tipo "Serviço de terceiros". Para empregado registrado, "Salários e encargos".', 'Em "O que foi comprado", escreva o período, por exemplo "diárias de 1 a 5".', 'Guarde o recibo assinado. Pergunte ao contador quais pagamentos exigem nota ou recolhimento.']},
    {id: 'retirada', busca: 'pro labore lucro salário do sócio', nome: 'Um sócio tirou dinheiro para si', quando: 'Pró-labore, divisão de lucro ou um gasto pessoal pago pela empresa.',
      texto: ['Declare como compra, com o tipo "Retirada de sócio" e o nome do sócio como fornecedor.', 'Escreva o que é: pró-labore, lucro ou gasto pessoal. As regras de imposto são diferentes, então confirme com o contador.', 'Não misture gasto pessoal com gasto de obra. O outro sócio vê cada retirada.']},
  ]],
  ['Fim do mês', [
    {id: 'contas', busca: 'assinar prestação de contas fechar mês', nome: 'Fechar o mês com o outro sócio', quando: 'O mês terminou e os dois precisam concordar com os valores.',
      texto: ['Antes, confira o extrato em Banco e resolva os pontos para conferir.', 'Abra Livro-caixa e escolha o mês que terminou.', 'Confira os valores e clique em "Estou de acordo". Cada sócio assina no próprio computador.', 'Se você não concorda com algo, use "Assinar com ressalva" e escreva o que não está certo.',
        'Quando os dois assinam, o relatório final sai sozinho e fica em Relatórios.', 'Se alguém mudar algo no mês depois, a assinatura perde a validade e o programa pede de novo.'],
      passos: [abre('livro', 'Livro-caixa', 'A outra sócia já assinou o mês passado. Falta você.'), {...campo('#r-mes', 'Escolha o mês', 'Use o mês passado. O mês atual só pode ser assinado quando terminar.', '', () => CONTAS?.mes === mesPassado(), true), ex: () => mesPassado()},
        olhe('#t-res', 'Confira', 'Saldo anterior, o que entrou, o que saiu e quem já assinou.'), clique('#t-sim', 'Assine', 'A assinatura usa a sua senha de acesso e vale como declaração sua entre os sócios.', 'Clique em Estou de acordo.', () => !!CONTAS?.socios.find(s => s.eu)?.assinatura?.vale),
        abre('relatorios', 'Relatórios', 'Os dois assinaram, então o relatório saiu sozinho.'), olhe('#z-lista .rel', 'O relatório do mês', 'Em "Salvar PDF" você guarda uma cópia. O outro sócio recebe a dele sozinho.')]},
    {id: 'contador', nome: 'Mandar o mês ao contador', quando: 'O contador pediu o movimento.',
      texto: ['Abra Livro-caixa e escolha o mês.', '"Salvar em PDF" gera o livro para ler e imprimir, com a soma de cada dia. "Salvar planilha CSV" abre no Excel.', 'Preencha uma vez a razão social e o CNPJ em "Dados da empresa".', 'Junte as notas fiscais originais. O livro não substitui a nota nem as declarações.'],
      passos: [abre('livro', 'Livro-caixa', 'Vamos ver onde sai o arquivo.'), {...campo('#r-mes', 'Escolha o mês', 'Use o mês passado, que já terminou.', '', () => $('r-mes').value === mesPassado(), true), ex: () => mesPassado()}, olhe('#fl .pri', 'Em PDF', 'O Windows pergunta onde salvar. O arquivo traz cada compra em sua linha e a soma do dia.'),
        olhe('#r-csv', 'Em planilha', 'Serve para o contador importar ou somar no Excel.'), olhe('#fr', 'Dados da empresa', 'Aparecem no alto do PDF. No caixa de verdade, preencha uma vez.')]},
    {id: 'assinar', busca: 'gov.br certificado jurídico validade', nome: 'O relatório precisa valer fora da empresa', quando: 'Banco, juiz ou outra pessoa vai usar o documento.',
      texto: ['Em Relatórios, salve o PDF do mês.', 'Entre em assinador.iti.br com a sua conta gov.br prata ou ouro e assine o PDF. É de graça.', 'Volte a Relatórios e use "Anexar PDF assinado". Os dois sócios podem assinar o mesmo arquivo, um depois do outro.', 'Com certificado digital A1, dá para assinar direto em "Assinar com certificado".', 'Alguns atos exigem certificado ICP-Brasil ou cartório. Pergunte antes a quem vai receber.']},
  ]],
  ['Problemas e cuidados', [
    {id: 'internet', nome: 'Estou sem internet', quando: 'Na obra, na estrada ou quando a rede cai.', texto: ['Continue usando. Tudo é gravado neste computador.', 'Quando a internet voltar, o que falta é enviado sozinho.', 'A IA do Auto também funciona sem internet, depois de guardada no computador.']},
    {id: 'chegou', busca: 'sincronizar atraso', nome: 'O outro sócio não recebeu o que lancei', quando: 'O saldo dos dois está diferente.',
      texto: ['Em Sócios, veja a mensagem de "Envio automático". Ela diz se está ligado e quanto falta enviar.', 'Clique em "Enviar agora" nos dois computadores.', 'Confira se os dois usam a mesma versão do programa.', 'Se não resolver, use "Salvar arquivo" em um computador e "Abrir arquivo recebido" no outro.']},
    {id: 'computador', busca: 'perdi roubaram formatei recuperar', nome: 'O computador quebrou ou foi trocado', quando: 'Perda, roubo, formatação ou computador novo.',
      texto: ['No computador novo, abra o programa e clique em "Usar código de conexão".', 'Cole o código da ficha de recuperação ou peça ao outro sócio para copiar o dele em Sócios.', 'Entre com o seu nome e a senha de sempre. Os lançamentos, as fotos e os relatórios voltam.', 'Sem o código e sem o computador do outro sócio, não há como recuperar. Por isso a ficha deve ficar impressa e guardada.']},
    {id: 'senha', busca: 'perdi senha trocar', nome: 'Esqueci a minha senha', quando: 'O programa não aceita a senha.',
      texto: ['Confira se a tecla Caps Lock está ligada e se o nome escolhido é o seu.', 'Ninguém consegue recuperar ou trocar a senha, nem quem fez o programa. É isso que impede alguém de lançar em seu nome.', 'Os dados não se perdem: o outro sócio continua vendo tudo com a senha dele.', 'Por isso, guarde a senha anotada em lugar fechado desde o primeiro dia.']},
    {id: 'versao', busca: 'atualizar pendrive', nome: 'Saiu uma versão nova', quando: 'Você recebeu um CaixaAJ.exe mais novo.',
      texto: ['Feche o programa e troque o arquivo antigo pelo novo. Os dados ficam no computador, fora do .exe, e não mudam.', 'A IA já guardada é aproveitada, se ela não tiver mudado.', 'Os dois sócios devem trocar no mesmo dia.', 'Na tela azul do Windows, clique em "Mais informações" e em "Executar assim mesmo". Só faça isso com o arquivo baixado da página do programa.']},
    {id: 'adulterado', nome: 'Apareceu "histórico adulterado"', quando: 'A faixa vermelha surgiu no alto da tela.',
      texto: ['Alguém ou algum problema no disco mudou os dados por fora do programa.', 'Pare de lançar neste computador. Não apague nada.', 'Abra Histórico para ver quais registros não conferem e compare com o computador do outro sócio, que tem uma cópia completa.', 'Para voltar ao normal, recupere os dados em um computador limpo, com o código de conexão.']},
  ]],
];
const TODOS = GUIAS.flatMap(g => g[1]);

/* ---------- a lista ---------- */
let pintado = '';
function pintaGuias() {
  const q = semAcento($('g-q').value.trim()).split(/\s+/).filter(Boolean);
  const praticos = TODOS.filter(g => g.passos), feitos = praticos.filter(g => FEITOS.includes(g.id)).length;
  $('g-conta').textContent = feitos === praticos.length ? 'Você praticou todos os guias.' : `${feitos} de ${praticos.length} guias praticados neste computador.`;
  const serve = g => { const t = semAcento([g.nome, g.quando, g.busca, ...g.texto].join(' ')); return q.every(p => t.includes(p)); };
  const novo = GUIAS.map(([grupo, l]) => [grupo, l.filter(serve)]).filter(([, l]) => l.length).map(([grupo, l]) => `<h2>${grupo}</h2>` + l.map(g =>
    `<details class="guia" data-g="${g.id}"><summary><b>${g.nome}</b>${g.passos ? `<span class="feito${FEITOS.includes(g.id) ? ' ok-feito' : ''}">${FEITOS.includes(g.id) ? 'Praticado' : 'Com treino'}</span>` : ''}<small>${g.quando}</small></summary><ol>${g.texto.map(t => `<li>${t}</li>`).join('')}</ol>` +
    (g.passos ? `<button data-pratica="${g.id}" aria-label="Praticar: ${g.nome}">${FEITOS.includes(g.id) ? 'Praticar de novo' : 'Praticar no treino'}</button>` : '') + '</details>').join('')).join('') || '<p class="soft">Não achei. Tente uma palavra só, como nota, senha ou banco.</p>';
  if (novo === pintado) return;  // refazer a lista perderia a rolagem e o guia aberto
  const abertos = [...document.querySelectorAll('#g-lista details[open]')].map(d => d.dataset.g);
  $('g-lista').innerHTML = pintado = novo;
  document.querySelectorAll('#g-lista details').forEach(d => { d.open = abertos.includes(d.dataset.g); });
}
async function aprender() {
  const a = await api('aprender');
  FEITOS = a.feitos;
  $('cx-ola').hidden = TREINO || !a.boasvindas;
  pintaGuias();
}
async function mostraGuia(id) {
  location.hash = 'aprender';
  $('g-q').value = '';
  pintaGuias();
  const d = document.querySelector(`#g-lista [data-g="${id}"]`);
  await new Promise(ok => setTimeout(ok, 60));  // a troca de tela volta ao topo
  d.open = true;
  d.scrollIntoView({block: 'center'});
  d.querySelector('summary').focus({preventScroll: true});
}
const praticar = id => agir(async () => {
  if (TREINO) return comecaGuia(id);
  toast('Abrindo o treino em outra janela.');
  await api('abrir_treino', id || '');
});
$('g-q').addEventListener('input', pintaGuias);
$('g-lista').addEventListener('click', e => { const id = e.target.dataset.pratica; if (id) praticar(id); });
$('g-treino').addEventListener('click', () => praticar(TREINO ? 'conhecer' : ''));
$('p-treino').addEventListener('click', () => praticar(''));
$('ola-sim').addEventListener('click', () => praticar('conhecer'));
$('ola-nao').addEventListener('click', () => agir(async () => { await api('dispensar_boasvindas'); $('cx-ola').hidden = true; toast('Quando quiser, está em Aprender.'); }));
addEventListener('focus', () => { if (P && !TREINO) aprender().catch(() => 0); });

// Em cada tela, o atalho para o guia dela
for (const [v, g] of Object.entries({auto: 'auto', painel: 'painel', entrada: 'entrada', compra: 'compra', historico: 'correcao', banco: 'extrato', livro: 'contas', relatorios: 'assinar', socios: 'primeiro'})) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'ajuda';
  b.textContent = 'Como usar esta tela';
  b.addEventListener('click', () => mostraGuia(g));
  document.querySelector(`#v-${v} h1`).after(b);
}

/* ---------- o treino ---------- */
function ligaTreino() {
  TREINO = true;
  document.body.classList.add('treino');
  $('faixa-treino').hidden = false;
  $('b-sair').textContent = 'Fechar o treino';
  $('g-treino').textContent = 'Conhecer o programa';
  // As fotos do treino são as de exemplo: o Windows não precisa pedir arquivo
  for (const [i, qual] of [['c-nota', 'nota'], ['o-fotos', 'folha']]) $(i).addEventListener('click', e => {
    e.preventDefault();
    if (!$(i).dataset.indo) exemplo(i, qual).catch(x => toast(x.message));
  });
}
async function exemplo(i, qual) {
  $(i).dataset.indo = 1;
  try {
    const b = Uint8Array.from(atob(await api('exemplo', qual)), c => c.charCodeAt()), d = new DataTransfer();
    d.items.add(new File([b], qual + ' de exemplo.jpg', {type: 'image/jpeg'}));
    $(i).files = d.files;
  } finally { delete $(i).dataset.indo; }
  // o botão que abriu a escolha ainda pode estar terminando a ação dele
  for (let n = 0; ocupado && n < 100; n++) await new Promise(ok => setTimeout(ok, 50));
  $(i).dispatchEvent(new Event('change'));
}
async function comecaGuia(id) {
  const g = TODOS.find(x => x.id === id && x.passos);
  if (!g) return;
  paraGuia();
  const vez = ++tocando;
  document.querySelectorAll('dialog[open]').forEach(d => d.close());
  await api('recomecar', id);
  ['fe', 'fc', 'fd', 'fj', 'ft', 'fo', 'fl', 'fz'].forEach(f => $(f).reset());
  limpaNota();
  RAS = CONTAS = null;
  rodava = '';
  clearTimeout(olhando);
  $('h-q').value = $('h-t').value = '';
  $('toast').hidden = $('g-fim').hidden = true;
  location.hash = 'caixa';
  rota();
  await pinta();
  if (vez !== tocando) return;
  antes = P.lancamentos.length;
  const d = guiaAtual = window.driver.js.driver({
    showProgress: true, progressText: '{{current}} de {{total}}', nextBtnText: 'Continuar', prevBtnText: 'Voltar', doneBtnText: 'Terminar', closeBtnLabel: 'Parar o guia', overlayColor: '#000', overlayOpacity: .6, stagePadding: 8, stageRadius: 6,
    allowKeyboardControl: false, overlayClickBehavior: 'none', smoothScroll: false, animate: false, waitForElement: 8000, onElementMissing: 'stay', popoverClass: 'passo', focus: 'element',
    steps: g.passos.map((p, n) => passo(p, n, g)),
    onCloseClick: () => { paraGuia(); location.hash = 'aprender'; toast('Guia parado. Dá para recomeçar quando quiser.'); },
  });
  d.drive();
}
function paraGuia() {
  tocando++;
  clearInterval(vigia);
  guiaAtual?.destroy();
  guiaAtual = null;
}
let vigia = 0;
function passo(p, n, g) {
  const alvo = () => { const e = typeof p.e === 'function' ? p.e() : document.querySelector(p.e); return p.tipo === 'campo' ? e?.closest('label') || e : e; };
  const ex = typeof p.ex === 'function' ? nomeMes(p.ex()) : p.ex;
  const segue = () => {
    if (p.ok && !p.ok()) return guiaAtual.nudge(ex ? `Ainda não está certo. Escreva ${ex}.` : 'Preencha este campo para continuar.');
    if (n === g.passos.length - 1) return terminou(g);
    guiaAtual.moveNext();
  };
  return {
    element: alvo, disableActiveInteraction: p.tipo === 'olhe', data: p,
    popover: {
      title: p.t, description: p.d + (ex ? `<b class="ex">${p.exato ? 'Escreva' : 'Por exemplo'}: ${ex}</b>` : ''), showButtons: p.tipo === 'clique' ? ['close'] : ['next', 'close'], nextBtnText: n === g.passos.length - 1 ? 'Terminar' : 'Continuar',
      ...(p.tipo === 'clique' ? {instruction: p.faz} : {}),
      onNextClick: segue, onDoneClick: segue,
    },
    onHighlightStarted: () => { if (p.v && location.hash !== '#' + p.v) location.hash = p.v; },
    onHighlighted: () => {
      clearInterval(vigia);
      const vez = tocando;
      if (p.tipo === 'campo') {
        const c = alvo()?.querySelector('input,select,textarea');
        c?.focus();
        // Enter mandaria o formulário antes da hora: no guia, ele continua
        c?.addEventListener('keydown', e => { if (e.key === 'Enter' && guiaAtual?.getActiveIndex() === n) { e.preventDefault(); segue(); } });
      }
      if (p.tipo === 'clique') {
        antes = P.lancamentos.length;
        vigia = setInterval(() => {
          if (vez !== tocando || ocupado || !p.ok()) return;
          clearInterval(vigia);
          segue();
        }, 200);
      }
    },
  };
}
async function terminou(g) {
  paraGuia();
  await api('guia_feito', g.id);
  location.hash = 'aprender';
  await aprender();
  const resta = TODOS.filter(x => x.passos && !FEITOS.includes(x.id))[0];
  $('g-fim').hidden = false;
  $('g-fim').innerHTML = `<b>Pronto: você praticou "${g.nome}".</b><p>${resta ? `O próximo pode ser "${resta.nome}".` : 'Você praticou tudo. Agora é só usar o caixa de verdade.'}</p><div class="act">${resta ? `<button class="pri" data-pratica="${resta.id}">Praticar o próximo</button>` : ''}<button data-fecha="1"${resta ? '' : ' class="pri"'}>Fechar o treino</button></div>`;
  scrollTo(0, 0);
  $('g-fim').querySelector('button').focus();
}
$('g-fim').addEventListener('click', e => {
  const {pratica, fecha} = e.target.dataset;
  if (pratica) { $('g-fim').hidden = true; praticar(pratica); }
  if (fecha) api('fechar_treino').catch(x => toast(x.message));
});
