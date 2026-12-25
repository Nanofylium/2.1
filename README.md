# Caixa AJ

Programa para Windows em que os dois sócios da AJ Serviços de Construção registram o dinheiro que entra e declaram as compras. Funciona sem internet.

**Versão de teste.** Ainda não use para controlar dinheiro real.

## O que faz

- **Entrada:** qual empresa pagou e quanto. Soma no saldo.
- **Compra:** dá baixa no saldo, com foto da nota.
- **Leitura da nota:** uma IA local (RapidOCR) lê valor, data e CNPJ da foto no próprio computador.
- **Correção:** entra como novo registro. O original continua visível.
- **Pontos para conferir:** compra repetida, mesma nota usada duas vezes, valor diferente da nota, sem nota, fora do padrão ou declarada com atraso.

## Como os sócios ficam com os mesmos dados

Cada computador guarda o histórico completo. A troca é feita por um arquivo `.ajcaixa` ou por uma pasta que os dois compartilham (Google Drive, OneDrive ou rede). Na primeira troca, comparem por telefone o código mostrado na tela.

Em um computador novo: abra o arquivo mais recente do caixa e entre com a sua senha.

## O que protege o histórico, e o que não protege

| Situação | Resultado |
| --- | --- |
| Alterar ou apagar registros no arquivo do banco | O programa acusa "histórico adulterado" |
| Lançar em nome do outro sócio | Exige a senha dele |
| Refazer lançamentos que o outro sócio já recebeu | O computador do outro acusa duas versões |
| Refazer lançamentos que ninguém recebeu ainda | **Não é detectado** |
| Apagar o banco inteiro | Os dados voltam do arquivo do outro sócio, até a última troca |
| Não declarar uma compra | **Não é detectado.** Exige comparar com o extrato do banco |
| Esquecer a senha | **Não há recuperação** |

Os dados ficam em `%LOCALAPPDATA%\CaixaAJ`, sem criptografia: quem usa o mesmo usuário do Windows consegue ler. Os arquivos `.ajcaixa` também podem ser lidos por quem os receber.

## Desenvolvimento

```
pip install -r requirements-dev.txt
python -m pytest -q
python executar.py
```

A cada envio ao GitHub, o fluxo em `.github/workflows/exe.yml` testa, gera e testa o `.exe` no Windows.

- `app/livro.py`: registros, assinaturas, verificação e troca entre sócios
- `app/leitor.py`: leitura da nota
- `app/conferencia.py`: regras dos avisos
- `app/web/`: telas

Projetos de terceiros usados: veja [TERCEIROS.md](TERCEIROS.md).
