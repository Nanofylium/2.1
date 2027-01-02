"""Regras que apontam lançamentos para os sócios conferirem. Nenhuma bloqueia."""
from datetime import date, datetime
from statistics import median

from . import documentos

LIMITE_DME = 30_000_00  # IN RFB 1.761/2017, por pagador e por mês


def alertas(lancamentos, banco=None):
    saida = []

    def avisa(titulo, x, texto):
        saida.append({"titulo": titulo, "num": x["num"], "quem": x["quem"], "socio": x["socio"], "valor": x["atual"], "texto": texto})

    entradas = sum(x["atual"] for x in lancamentos if x["tipo"] == "entrada")
    compras = [x for x in lancamentos if x["tipo"] == "compra"]
    if entradas < sum(x["atual"] for x in compras):
        saida.append({"titulo": "Saldo negativo", "num": 0, "texto": "As compras passaram do dinheiro recebido."})

    if banco and banco["pendentes"]:
        saida.append({"titulo": "Movimentos do banco sem declaração", "num": 0,
                      "texto": f"{len(banco['pendentes'])} a conferir. Veja em Banco."})
    for x in lancamentos:
        if banco and x["num"] in banco["semBanco"]:
            avisa("Não aparece no extrato", x, "O banco não mostra este valor perto dessa data.")
    for x in lancamentos:
        if x["tipo"] == "entrada" and x["atual"] and not x["doc"]:
            avisa("Entrada sem nota emitida", x, "Informe o número da nota fiscal emitida ao cliente.")
    especie = {}
    for x in lancamentos:
        if x["tipo"] == "entrada" and x["forma"] == "Dinheiro":
            chave = (x["data"][:7], x["cnpj"] or x["quem"].casefold())
            total, _ = especie.get(chave, (0, None))
            especie[chave] = (total + x["atual"], x)
    for total, x in especie.values():
        if total >= LIMITE_DME:
            avisa("Verificar declaração DME", x, "Este cliente pagou R$ 30 mil ou mais em dinheiro no mês. Fale com o contador: a declaração vence no último dia útil do mês seguinte.")

    anteriores, tarifas = [], []
    for x in compras:
        if x["atual"] == 0:
            avisa("Compra anulada", x, "Confira o motivo da correção no histórico.")
            continue
        if x.get("tarifa"):  # não tem nota, e o banco cobra valores iguais: só importa não contar duas vezes
            igual = next((a for a in tarifas if a["tarifa"] == x["tarifa"]), None)
            if igual:
                avisa("Mesma taxa lançada duas vezes", x, f"É a mesma taxa do lançamento {igual['num']}. Anule um dos dois.")
            tarifas.append(x)
            continue
        dia = date.fromisoformat(x["data"])
        chave = (x["lido"] or {}).get("chave", "")
        igual = next((a for a in anteriores if (x["nota"] and a["nota"] == x["nota"]) or (chave and (a["lido"] or {}).get("chave") == chave)), None)
        emitente = documentos.da_chave(chave)["cnpj"] if chave else ""
        if emitente and x["cnpj"] and emitente != x["cnpj"]:
            avisa("Fornecedor diferente da nota", x, "O CNPJ informado não é o de quem emitiu a nota.")
        if igual:
            avisa("Mesma nota usada duas vezes", x, f"É a mesma nota do lançamento {igual['num']}.")
        else:
            igual = next((a for a in anteriores if a["quem"].casefold() == x["quem"].casefold() and a["atual"] == x["atual"]
                          and abs((date.fromisoformat(a["data"]) - dia).days) <= 3), None)
            if igual:
                avisa("Possível compra repetida", x, f"Igual ao lançamento {igual['num']}.")
        if not x["nota"]:
            avisa("Compra sem nota fiscal", x, "Falta a foto da nota.")
        elif x["lido"] and x["lido"]["valores"] and x["atual"] not in x["lido"]["valores"]:
            avisa("Valor diferente da nota", x, "O valor declarado não aparece na foto da nota.")
        if len(anteriores) >= 4:
            tipico = median(a["atual"] for a in anteriores)
            if x["atual"] > 3 * tipico:
                avisa("Valor fora do padrão", x, "Passa de 3 vezes o valor típico das compras.")
        atraso = (datetime.fromisoformat(x["em"]).astimezone().date() - dia).days
        if atraso > 7:
            avisa("Declarada com atraso", x, f"Foi registrada {atraso} dias depois da compra.")
        anteriores.append(x)
    gerais = [a for a in saida if not a["num"]]  # valem para o caixa todo: vão na frente, para não sumirem no fim da lista
    return gerais + [a for a in saida[::-1] if a["num"]]
