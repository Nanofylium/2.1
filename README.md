# Caixa AJ

Programa para Windows em que os dois sócios da AJ Serviços de Construção registram o dinheiro que entra e declaram as compras. Funciona sem internet.

**Versão de teste.** Ainda não use para controlar dinheiro real.

## O que faz

- **Entrada:** qual empresa pagou e quanto. Soma no saldo.
- **Compra:** dá baixa no saldo, com foto da nota.
- **Leitura da nota:** uma IA local (RapidOCR) lê valor, data e CNPJ da foto no próprio computador.
- **Auto:** lê a foto de um manuscrito, mesmo com várias linhas, e monta o rascunho dos lançamentos e dos relatórios de cada mês. Nada é gravado antes de o sócio conferir. Veja [Botão Auto](#botão-auto).
- **Painel de BI:** gráficos do [Graphic Walker](https://github.com/Kanaries/graphic-walker) sobre os dados do caixa, dentro do programa e sem internet. Os sócios também montam os próprios gráficos.
- **Análise automática:** a cada lançamento, procura obra que gastou mais do que recebeu, mês acima do normal, caixa perto de acabar, compras sem nota e limites legais, e põe na frente o gráfico que explica. São regras e contas fixas, não um modelo que conversa. Só lê, nunca altera registros, e dá o mesmo resultado para os dois sócios.
- **Prestação de contas:** cada sócio assina o mês, de acordo ou com ressalva. Se algo mudar no mês, a assinatura perde a validade.
- **Relatórios:** o PDF do mês vai cifrado ao outro sócio pelo próprio programa, sozinho, quando os dois assinam a prestação de contas. Quem recebe deixa um comprovante de abertura ao salvar o PDF.
- **Horário da emissão:** cada PDF traz a data, a hora, o minuto e o segundo em que foi emitido, pelo relógio do computador, no horário de Brasília. O registro em blockchain é a prova independente da data.
- **Blockchain:** cada relatório é registrado no Bitcoin pelo OpenTimestamps. Só sai um código embaralhado. A prova `.ots` pode ser conferida sem este programa.
- **Assinatura digital:** o PDF pode ser assinado com certificado ICP-Brasil A1 ou pelo gov.br, fora do programa, e anexado.
- **Taxas avulsas do banco:** o programa lê o extrato (OFX de qualquer banco ou PDF do Santander Empresas), separa as taxas avulsas e põe cada uma no relatório do dia da operação que a gerou. No Auto, o botão "Pôr taxas do extrato" traz só as do período da folha; em Banco, um botão lança as do mês. Cada taxa tem um código próprio e só entra em um relatório, mesmo que o extrato seja importado de novo. Se o mês já foi assinado, ela entra no dia da cobrança, para não mudar o que foi assinado. O PDF só é aceito se o saldo de cada linha confirmar os valores lidos.
- **Livro-caixa do mês:** em PDF ou CSV, para o contador. No PDF, cada compra fica em sua linha, com a soma do dia embaixo e o total do mês no fim. O CSV traz só os lançamentos, para as contas na planilha não somarem em dobro.
- **Código da nota:** lê o QR code ou o código de barras e identifica quem emitiu, o número e o uso repetido da mesma nota. Não consulta a Receita.
- **Banco:** compara o extrato OFX com o que foi declarado e mostra o que ficou de fora.
- **Correção:** entra como novo registro. O original continua visível.
- **Aprender:** o programa ensina a usá-lo. São 25 guias por situação, de "recebi de um cliente" a "o computador quebrou", com busca. Em 12 deles dá para praticar, com balões do [driver.js](https://github.com/kamranahmedse/driver.js) que apontam onde clicar e esperam a pessoa fazer. Veja [Treino](#treino).
- **Pontos para conferir:** compra repetida, mesma nota usada duas vezes, valor diferente da nota, sem nota, fora do padrão ou declarada com atraso.

## Treino

O treino abre outra janela do mesmo programa, com um caixa inventado. Funciona antes de criar a conta, sem senha e sem internet.

- **Não toca no caixa da empresa.** Usa outro livro, em uma pasta temporária que é apagada ao fechar. Envio, importação, exportação e assinatura digital ficam desligados, e os PDFs salvos dizem que são de treino.
- Cada guia começa do mesmo ponto: um mês terminado, duas obras e uma sócia de exemplo que já assinou.
- A nota, a folha de caderno e o extrato são de exemplo. A nota é lida de verdade. A leitura da folha já vem pronta, com um erro de propósito para a pessoa corrigir.
- O progresso fica só no computador. Em cada tela, **Como usar esta tela** abre o guia dela.

## Botão Auto

1. Clique em **Auto** e escolha uma ou mais fotos do manuscrito.
2. A IA copia cada linha, separa entradas e compras e põe tudo em ordem de data. A folha pode estar desarrumada, com partes em lugares diferentes, duas colunas ou notas tortas na margem. Ela usa o título de cada parte para saber o mês e a obra.
3. O rascunho aparece ao lado da foto. Corrija o que for preciso. Os campos em que a IA teve dúvida ficam em amarelo, e o programa não grava enquanto houver um deles sem conferir.
4. Em **Confirmar e gravar no caixa**, os lançamentos entram no histórico e os relatórios dos meses são criados.

### Várias fotos no mesmo rascunho

Escolha todas juntas, até 30, em qualquer ordem. Cada linha mostra de qual foto saiu.

| Situação | O que o Auto faz |
| --- | --- |
| Fotos fora de ordem ou de meses diferentes | Ordena pela data e separa um relatório para cada mês |
| Mesma foto escolhida duas vezes | Ignora a segunda |
| Mesma folha fotografada duas vezes | Conta cada linha uma vez e avisa. Há um botão para dizer que são folhas diferentes |
| As duas fotos da mesma folha mostram valores ou datas diferentes | Mostra os dois, e o sócio escolhe |
| Duas linhas com o mesmo dia e valor, ou uma linha que já está no caixa | Pergunta se é o mesmo lançamento. Não grava sem a resposta |
| Linha que começa em uma folha e termina em outra | Junta as partes e mostra as duas fotos |
| Nota fiscal e caderno com a mesma compra | Liga a nota à linha, se o valor for igual e a data estiver a até 7 dias |
| Linha sem data | Fica separada no fim, até o sócio informar o dia |
| Folha sem o mês no título | Usa o título da foto anterior e pede para conferir |
| Foto que não abre, sem lançamentos ou com linhas demais | Avisa e continua com as outras. Dá para girar, ler de novo ou tirar |
| Total escrito na folha | Compara com a soma e avisa se não bater |
| Saldo do caixa escrito na folha | Não vira lançamento. Confere se o primeiro saldo, menos as compras e mais as entradas, dá o último, e mostra a diferença. Se o caixa estiver vazio, oferece lançar o primeiro como saldo inicial |
| Data só no alto de cada parte, ou anotação em várias linhas do papel | Usa a data da parte e junta a anotação até o valor |
| Valor cortado pela borda da foto | Pede para conferir quando o número fica ambíguo |
| Foto esquecida | Entra depois em **Acrescentar fotos**, sem perder as correções |
| Foto que já foi usada em lançamentos gravados | Avisa e não lê de novo |
| Programa fechado ou leitura cancelada | Continua da foto em que parou |
| Mês com relatório já enviado | O relatório antigo não muda. Sai um novo, com a hora da emissão, e os sócios assinam de novo |

### O que é preciso saber

- **A foto não sai do computador.** A IA é um modelo aberto, rodado pelo [llama.cpp](https://github.com/ggml-org/llama.cpp) dentro do próprio programa. São duas IAs pequenas, de 2,2 GB ao todo, que rodam em computadores com 4 GB de memória: uma copia o texto da folha e a outra separa nome, descrição e tipo. A data e o valor saem do texto copiado por regra fixa, sem passar pela segunda. Elas vêm dentro do `.exe` completo. Ao abrir pela primeira vez, o programa as guarda na pasta de dados (ou ao lado do `.exe`, se o disco estiver cheio) e confere o SHA-256, e as versões seguintes já as encontram. No `.exe` pequeno, elas são baixadas uma vez.
- **Nenhuma IA lê letra de mão com exatidão garantida.** Ela pode errar sem ficar em dúvida. Compare todas as linhas com a foto, sobretudo os valores.
- **O manuscrito não substitui a nota fiscal.** A foto fica guardada com os lançamentos, e a compra continua aparecendo como "sem nota".
- Os dois sócios precisam desta versão: as anteriores não reconhecem lançamentos feitos pelo Auto.

## Como os sócios ficam com os mesmos dados

Cada computador guarda o histórico completo. Com o **envio automático**, cada registro chega cifrado ao outro sócio em menos de um minuto, com o programa aberto nos dois lados. Sem internet, o registro fica guardado e é enviado depois.

### Tudo dentro do `.exe`, sem computador principal

Cada computador tem um banco de dados completo, que já vem dentro do `.exe`, e os dois se copiam. Em **Sócios > Envio automático**, o primeiro sócio clica em **Ligar envio automático** e manda o código. O outro clica em **Tenho um código**. Não há mensalidade nem mudança no roteador.

- **Nunca ligados juntos:** cada registro também vira uma publicação cifrada no [Nostr](https://github.com/nostr-protocol/nips), uma rede social aberta. O outro computador recebe de lá quando for ligado.
- **Computador perdido:** em um novo, use o código do outro sócio ou o da ficha de recuperação, e entre com a senha de sempre.

### Cópia na rede

A cópia é completa: registros, fotos e relatórios, em até 4 servidores públicos. Ela sobrevive a desinstalar o programa e à perda dos dois computadores.

- **Para recuperar é preciso o código de conexão e a senha.** Salve a ficha de recuperação em Sócios, imprima e guarde fora do computador. Sem o código, ninguém abre a cópia, nem quem fez o programa.
- **Só a senha não basta, de propósito.** As publicações são visíveis a todos, e uma senha curta poderia ser descoberta por tentativa. O código tem uma chave sorteada de 256 bits.
- **Quem tiver o código consegue ler os dados**, mesmo sem a senha. A senha é exigida para entrar no programa e lançar.
- **O que foi publicado não pode ser recolhido.** Se o código vazar, o que já está na rede fica legível para quem o tiver. Os servidores veem o endereço de internet, os horários e o volume.
- **Os servidores são gratuitos e não garantem guardar para sempre.** O programa confere no dia seguinte, depois a cada 7 dias, e publica de novo o que sumiu, enquanto houver um computador ligado. Para uma segunda garantia, use também a pasta compartilhada no OneDrive ou no Google Drive.
- As fotos podem ter dados de outras pessoas. Mesmo cifradas, elas saem do país: avaliem com o advogado (LGPD, arts. 33 a 36). A cópia pode ser desligada em Sócios.

### Outros detalhes

- A troca liga junto com o Windows, em segundo plano, até ser desligada na mesma tela. Desligue antes de apagar ou trocar o `.exe`.
- **Fora da mesma rede:** a ligação usa o [iroh](https://github.com/n0-computer/iroh). Ele tenta o caminho direto e, se a rede não deixar, passa por retransmissores públicos e gratuitos da n0. Eles veem os endereços de internet e o volume, mas não o conteúdo. São **sem garantia de funcionamento** e indicados pela n0 para uso pequeno, não para produção. Se pararem, restam a cópia na rede, a pasta compartilhada, o arquivo ou um servidor alugado.
- Quem não tem o código não chega ao banco de dados.

Sem servidor, a troca é feita por um arquivo `.ajcaixa` ou por uma pasta que os dois compartilham (Google Drive, OneDrive ou rede). Na primeira troca, comparem por telefone o código mostrado na tela.

Em um computador novo: abra o arquivo mais recente do caixa e entre com a sua senha.

## O que protege o histórico, e o que não protege

| Situação | Resultado |
| --- | --- |
| Alterar ou apagar registros no arquivo do banco | O programa acusa "histórico adulterado" |
| Lançar em nome do outro sócio | Exige a senha dele |
| Refazer lançamentos que o outro sócio já recebeu | O computador do outro acusa duas versões |
| Refazer lançamentos que ninguém recebeu ainda | **Não é detectado.** O envio automático reduz esse intervalo a segundos |
| Alterar ou apagar registros no servidor | A API recusa. O administrador do servidor consegue apagar, mas não ler nem alterar sem ser notado |
| Apagar o banco inteiro | Os dados voltam do arquivo do outro sócio, até a última troca |
| Não declarar uma compra paga pela conta do banco | Aparece em Banco, quando o extrato OFX é importado |
| Não declarar uma compra paga em dinheiro vivo ou por outra conta | **Não é detectado** |
| Alterar o arquivo OFX antes de importar | **Não é detectado.** Baixem o extrato direto do banco, de preferência cada sócio na sua vez |
| Esquecer a senha | **Não há recuperação** |
| Perder os dois computadores e o código | **Não há recuperação** |

Os dados ficam em `%LOCALAPPDATA%\CaixaAJ`, sem criptografia: quem usa o mesmo usuário do Windows consegue ler. O código de conexão do servidor fica no mesmo lugar. Com o envio automático ligado, os arquivos `.ajcaixa`, inclusive os da pasta compartilhada, saem cifrados com o código. Sem ele, podem ser lidos por quem os receber.

## Regras legais consideradas

Nenhum programa deixa a empresa "em conformidade" sozinho. Este apoia o controle e **não substitui o contador, a emissão de notas nem as declarações**. Um contador e um advogado precisam revisar antes do uso real.

| Regra | O que o programa faz | O que continua com a empresa |
| --- | --- | --- |
| Código Civil, arts. 1.183 e 1.184: ordem de data, clareza, sem rasuras | Livro em ordem de data, sem edição, com correção à parte | Escrituração e balanço pelo contador |
| Código Civil, art. 1.194, e CTN, art. 195: guardar livros e comprovantes até o fim dos prazos | Não apaga registros nem fotos | Guardar as notas originais e os XML, e manter cópias |
| LC 123/2006, art. 26 (Simples Nacional): emitir nota e manter livro-caixa com movimento financeiro e bancário | Gera o livro-caixa e avisa quando falta a nota emitida | Emitir as notas e lançar tarifas, impostos, salários e retiradas |
| ITG 2000: correção indica o motivo e o lançamento original | Os dois campos aparecem no livro | Assinaturas e formalidades dos livros oficiais |
| MP 2.200-2/2001, art. 10, § 2º: assinatura fora da ICP-Brasil vale se aceita pelas partes | Termo aceito por cada sócio | Pode não ser aceita por terceiros ou pelo Fisco |
| MP 2.200-2/2001, art. 10, § 1º: presunção de veracidade para quem assina com ICP-Brasil | Assina o relatório com certificado A1 | Ter o certificado e conferir em validar.iti.gov.br |
| Código Civil, art. 107, e MP 2.200-2/2001, art. 10, § 2º: assinatura gov.br entre particulares | Aceita o PDF assinado no gov.br | A aceitação varia por caso. Alguns atos exigem ICP-Brasil ou cartório |
| CPC, art. 369: provas por qualquer meio legal | Registro na blockchain prova a data e que o arquivo não mudou | Não prova autoria nem que os valores são verdadeiros. O juiz avalia cada caso |
| Decreto 10.278/2020: requisitos para a cópia digital valer como original | **Não atende.** A foto é só apoio | Não descartar o papel |
| Código Civil, arts. 1.020, 1.021 e 1.078: contas justificadas aos sócios, acesso aos livros e aprovação anual das contas | Os dois veem tudo, e cada um assina o mês | Aprovar as contas do ano até 30 de abril, na forma que o contador indicar para microempresa |
| LC 123/2006, art. 3º: receita bruta de até R$ 360 mil por ano para microempresa | Avisa a partir de 80% do limite, pela soma das entradas | Apurar a receita pelas notas emitidas. Conferido em dezembro de 2026: o aumento do limite ainda não foi votado |
| Lei 15.270/2025: 10% na fonte sobre lucro acima de R$ 50 mil no mês para a mesma pessoa | Avisa quando as retiradas passam do valor | Separar pró-labore de lucro, reter e recolher |
| IN RFB 1.761/2017 (DME): R$ 30 mil ou mais em espécie do mesmo pagador no mês | Avisa os sócios | Enviar a declaração |
| LGPD e Resolução CD/ANPD 2/2022 | Remove a localização das fotos, exige senha e avisa no termo | Proteger o Windows (senha e BitLocker), ter canal de contato e plano para vazamentos |

## Desenvolvimento

```
pip install -r requirements-dev.txt
python -m pytest -q
cd painel && npm ci && node gerar.mjs && cd ..
python executar.py
```

A cada envio ao GitHub, o fluxo em `.github/workflows/exe.yml` testa, gera e testa o `.exe` no Windows.

- `app/livro.py`: registros, assinaturas, verificação e troca entre sócios
- `app/leitor.py`: leitura da nota
- `app/conferencia.py`: regras dos avisos
- `app/analista.py`: análise automática e escolha dos gráficos
- `painel/`: monta o painel de BI
- `app/blockchain.py`: registro e conferência na blockchain
- `app/certificado.py`: assinatura digital do PDF
- `app/extrato.py`: extrato do banco
- `app/nuvem.py`: envio automático
- `app/servidor.py`: servidor dentro do programa
- `app/ligacao.py`: ligação direta entre os computadores
- `app/correio.py`: cópia cifrada na rede
- `app/copia.py`: cópia entre os bancos de dados dos sócios
- `servidor/`: banco de dados e servidor alugado
- `app/treino.py`: caixa inventado do treino
- `app/web/aprender.js`: guias e passos do treino
- `app/relatorio.py`: livro-caixa mensal
- `app/documentos.py`: CPF e CNPJ
- `app/web/`: telas

Projetos de terceiros usados: veja [TERCEIROS.md](TERCEIROS.md).
