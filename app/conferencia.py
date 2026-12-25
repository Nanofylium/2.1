"""Regras que apontam lançamentos para os sócios conferirem. Nenhuma bloqueia."""
from datetime import date, datetime
from statistics import median


def alertas(lancamentos):
    saida = []

    def avisa(titulo, x, texto):
        saida.append({"titulo": titulo, "num": x["num"], "quem": x["quem"], "socio": x["socio"], "valor": x["atual"], "texto": texto})

    entradas = sum(x["atual"] for x in lancamentos if x["tipo"] == "entrada")
    compras = [x for x in lancamentos if x["tipo"] == "compra"]
    if entradas < sum(x["atual"] for x in compras):
        saida.append({"titulo": "Saldo negativo", "num": 0, "texto": "As compras passaram do dinheiro recebido."})

    anteriores = []
    for x in compras:
        if x["atual"] == 0:
            avisa("Compra anulada", x, "Confira o motivo da correção no histórico.")
            continue
        dia = date.fromisoformat(x["data"])
        igual = next((a for a in anteriores if x["nota"] and a["nota"] == x["nota"]), None)
        if igual:
            avisa("Mesma nota usada duas vezes", x, f"A foto é a mesma do lançamento {igual['num']}.")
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
    return saida[::-1]
