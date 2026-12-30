# Caixa AJ

Programa para Windows em que os dois sócios da AJ Serviços de Construção registram o dinheiro que entra e declaram as compras. Funciona sem internet.

**Versão de teste.** Ainda não use para controlar dinheiro real.

## O que faz

- **Entrada:** qual empresa pagou e quanto. Soma no saldo.
- **Compra:** dá baixa no saldo, com foto da nota.
- **Leitura da nota:** uma IA local (RapidOCR) lê valor, data e CNPJ da foto no próprio computador.
- **Painel de BI:** gráficos do [Graphic Walker](https://github.com/Kanaries/graphic-walker) sobre os dados do caixa, dentro do programa e sem internet. Os sócios também montam os próprios gráficos.
- **Análise automática:** a cada lançamento, procura obra que gastou mais do que recebeu, mês acima do normal, caixa perto de acabar, compras sem nota e limites legais, e põe na frente o gráfico que explica. São regras e contas fixas, não um modelo que conversa. Só lê, nunca altera registros, e dá o mesmo resultado para os dois sócios.
- **Prestação de contas:** cada sócio assina o mês, de acordo ou com ressalva. Se algo mudar no mês, a assinatura perde a validade.
- **Relatórios:** o PDF do mês vai cifrado ao outro sócio pelo próprio programa, sozinho, quando os dois assinam a prestação de contas. Quem recebe deixa um comprovante de abertura ao salvar o PDF.
- **Blockchain:** cada relatório é registrado no Bitcoin pelo OpenTimestamps. Só sai um código embaralhado. A prova `.ots` pode ser conferida sem este programa.
- **Assinatura digital:** o PDF pode ser assinado com certificado ICP-Brasil A1 ou pelo gov.br, fora do programa, e anexado.
- **Livro-caixa do mês:** em PDF ou CSV, para o contador.
- **Código da nota:** lê o QR code ou o código de barras e identifica quem emitiu, o número e o uso repetido da mesma nota. Não consulta a Receita.
- **Banco:** compara o extrato OFX com o que foi declarado e mostra o que ficou de fora.
- **Correção:** entra como novo registro. O original continua visível.
- **Pontos para conferir:** compra repetida, mesma nota usada duas vezes, valor diferente da nota, sem nota, fora do padrão ou declarada com atraso.

## Como os sócios ficam com os mesmos dados

Cada computador guarda o histórico completo. Com o **envio automático**, cada registro chega cifrado ao outro sócio em menos de um minuto, com o programa aberto nos dois lados. Sem internet, o registro fica guardado e é enviado depois.

### Tudo dentro do `.exe`, sem computador principal

Cada computador tem um banco de dados completo, que já vem dentro do `.exe`, e os dois se copiam. Em **Sócios > Envio automático**, o primeiro sócio clica em **Ligar envio automático** e manda o código. O outro clica em **Tenho um código**. Não há mensalidade nem mudança no roteador.

- **Um dos dois desligado:** o outro continua lançando. A troca acontece quando os dois computadores estiverem ligados e com internet ao mesmo tempo, mesmo com o programa fechado. **Se nunca coincidirem, os registros não se encontram.** Nesse caso, use também a pasta compartilhada, ou alugue um servidor.
- **Computador perdido:** o outro tem tudo. No computador novo, use o código do outro sócio. Um código antigo não pode ser cancelado: quem ficou com o computador perdido continua recebendo se souber a senha do Windows.
- A troca liga junto com o Windows, em segundo plano, até ser desligada na mesma tela. Desligue antes de apagar ou trocar o `.exe`.
- **Fora da mesma rede:** a ligação usa o [iroh](https://github.com/n0-computer/iroh). Ele tenta o caminho direto e, se a rede não deixar, passa por retransmissores públicos e gratuitos da n0. Eles veem os endereços de internet e o volume, mas não o conteúdo. São **sem garantia de funcionamento** e indicados pela n0 para uso pequeno, não para produção. Se pararem, os registros ficam guardados e restam a pasta compartilhada, o arquivo ou um servidor alugado.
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

Os dados ficam em `%LOCALAPPDATA%\CaixaAJ`, sem criptografia: quem usa o mesmo usuário do Windows consegue ler. O código de conexão do servidor fica no mesmo lugar. A pasta compartilhada e os arquivos `.ajcaixa` não são cifrados e podem ser lidos por quem os receber.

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
- `app/copia.py`: cópia entre os bancos de dados dos sócios
- `servidor/`: banco de dados e servidor alugado
- `app/relatorio.py`: livro-caixa mensal
- `app/documentos.py`: CPF e CNPJ
- `app/web/`: telas

Projetos de terceiros usados: veja [TERCEIROS.md](TERCEIROS.md).
