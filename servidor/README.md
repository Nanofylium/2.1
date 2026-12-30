# Servidor do Caixa AJ

É um [PocketBase](https://github.com/pocketbase/pocketbase) (MIT) com duas tabelas que só aceitam registros novos. Ele guarda tudo **cifrado**: a chave fica só nos computadores dos sócios, então a hospedagem não lê valores, nomes nem notas.

**Esta pasta só é necessária para alugar um servidor.** O `.exe` já traz o servidor: em Sócios, "Usar este computador como servidor".

## Colocar no ar no Railway

1. Crie a conta em [railway.com](https://railway.com) e assine o plano Hobby. No teste grátis, os dados são apagados quando ele acaba.
2. Novo projeto, a partir do repositório do GitHub `Nanofylium/2.1`.
3. No serviço, em **Settings**, preencha **Root Directory** com `/servidor` e **Watch Paths** com `/servidor/**`.
4. Em **Variables**, crie `CAIXA_EMAIL` (pode ser inventado, como `caixa@aj.local`), `CAIXA_SENHA` (20 caracteres ou mais, usada só aqui) e `PORT` com `8080`.
5. Crie um **Volume** ligado ao serviço, com **mount path** `/pb_data`. Sem ele, o servidor perde os dados a cada publicação.
6. Publique (**Deploy**).
7. Em **Settings > Networking**, gere um domínio público na porta 8080.
8. Abra `https://SEU-DOMINIO/api/health`. Deve aparecer "API is healthy".
9. No programa, em **Sócios > Envio automático**, informe o endereço, o e-mail e a senha. Depois copie o código de conexão e mande ao outro sócio por um canal privado.

`CAIXA_EMAIL` e `CAIXA_SENHA` só valem no primeiro início. Trocar as variáveis depois não muda a conta.

Outro serviço que rode `Dockerfile` com disco permanente também serve.

O log do primeiro início traz um link para criar o administrador. Ele pode apagar tabelas inteiras, então guarde esse acesso. Se isso acontecer, os computadores ainda têm o histórico completo e o reenviam a um servidor novo.

Faça cópias de `/pb_data`.
