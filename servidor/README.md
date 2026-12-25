# Servidor do Caixa AJ

É um [PocketBase](https://github.com/pocketbase/pocketbase) (MIT) com duas tabelas que só aceitam registros novos. Ele guarda tudo **cifrado**: a chave fica só nos computadores dos sócios, então a hospedagem não lê valores, nomes nem notas.

## Colocar no ar

1. Publique esta pasta em um serviço que rode `Dockerfile` e ofereça disco permanente.
2. Monte o disco em `/pb_data`. Sem ele, o servidor perde os dados ao reiniciar.
3. Defina as variáveis `CAIXA_EMAIL` (pode ser inventado, como `caixa@aj.local`) e `CAIXA_SENHA` (20 caracteres ou mais, usada só aqui).
4. Use o endereço `https://` do serviço no programa, em **Sócios > Envio automático**.
5. O primeiro sócio copia o código de conexão e o envia ao outro por um canal privado.

O log do primeiro início traz um link para criar o administrador. Ele pode apagar tabelas inteiras, então guarde esse acesso. Se isso acontecer, os computadores ainda têm o histórico completo e o reenviam a um servidor novo.

Faça cópias de `/pb_data`.
