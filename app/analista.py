"""Análise automática do caixa.

Roda sozinha a cada registro, a cada troca com o outro sócio e a cada extrato.
São regras e contas fixas, feitas neste computador: os mesmos registros dão o
mesmo resultado para os dois sócios. Só lê. Nunca cria, muda ou apaga registro.
"""
from collections import defaultdict
from datetime import date, timedelta

from .relatorio import reais

LIMITE_ME = 360_000_00        # LC 123/2006, art. 3º, I: receita bruta no ano
LIMITE_LUCRO = 50_000_00      # Lei 15.270/2025: lucro pago à mesma pessoa no mês
URGENTE, ATENCAO, INFO = "urgente", "atencao", "info"
ORDEM = {URGENTE: 0, ATENCAO: 1, INFO: 2}

CAMPOS = [
    *({"fid": f, "name": n, "semanticType": s, "analyticType": "dimension"} for f, n, s in (
        ("mes", "Mês", "ordinal"), ("data", "Data", "temporal"), ("tipo", "Movimento", "nominal"), ("obra", "Obra", "nominal"),
        ("quem", "Empresa ou fornecedor", "nominal"), ("categoria", "Tipo de gasto", "nominal"), ("socio", "Sócio que registrou", "nominal"),
        ("forma", "Forma de pagamento", "nominal"), ("nota", "Nota fiscal", "nominal"))),
    {"fid": "valor", "name": "Valor (R$)", "semanticType": "quantitative", "analyticType": "measure"},
    {"fid": "saldo", "name": "Efeito no saldo (R$)", "semanticType": "quantitative", "analyticType": "measure"},
]


def _rs(c):
    return "R$\u00a0" + reais(c)  # não separa o R$ do número


def _mes(m, n):
    """Soma n meses a um texto como 2026-12."""
    t = int(m[:4]) * 12 + int(m[5:]) - 1 + n
    return f"{t // 12}-{t % 12 + 1:02d}"


def _nome_mes(m):
    return f"{m[5:]}/{m[:4]}"


def _plural(n, um, varios):
    return f"{n} {um if n == 1 else varios}"


class _Nomes:
    """Junta 'Obra A' e 'obra a' no mesmo grupo e mantém a primeira escrita."""
    def __init__(self):
        self.vistos = {}

    def __call__(self, t):
        return self.vistos.setdefault(" ".join(t.split()).casefold(), t)


def linhas(lancamentos):
    """Uma linha por lançamento, com o valor já corrigido. Só para gráficos: o caixa guarda centavos."""
    obra, quem, saida = _Nomes(), _Nomes(), []
    for x in lancamentos:
        if x["tipo"] == "correcao" or not x["atual"]:
            continue
        entrada = x["tipo"] == "entrada"
        com_nota = x["doc"] if entrada else x["nota"] or x["doc"]
        saida.append({
            "mes": x["data"][:7], "data": x["data"], "tipo": "Entrada" if entrada else "Compra", "obra": obra(x["obra"]), "quem": quem(x["quem"]),
            "categoria": "Recebimento" if entrada else x["categoria"], "socio": x["socio"], "forma": x["forma"],
            "nota": "Com nota" if com_nota else "Sem nota", "valor": x["atual"] / 100, "saldo": (1 if entrada else -1) * x["atual"] / 100,
        })
    return saida


def _soma(itens, chave):
    s = defaultdict(int)
    for x in itens:
        s[chave(x)] += x["atual"]
    return s


def analisar(lancamentos, hoje=None):
    hoje = hoje or date.today()
    mes = hoje.isoformat()[:7]
    valem = [x for x in lancamentos if x["tipo"] != "correcao" and x["atual"]]
    entradas = [x for x in valem if x["tipo"] == "entrada"]
    compras = [x for x in valem if x["tipo"] == "compra"]
    nome_obra, nome_quem = _Nomes(), _Nomes()
    for x in valem:
        nome_obra(x["obra"]), nome_quem(x["quem"])
    obra, quem = (lambda x: nome_obra(x["obra"])), (lambda x: nome_quem(x["quem"]))
    achados = []

    def achou(id, nivel, titulo, texto, conta, grafico=None):
        achados.append({"id": id, "nivel": nivel, "titulo": titulo, "texto": texto, "conta": conta, "grafico": grafico})

    # ---------- obras ----------
    recebido, gasto = _soma(entradas, obra), _soma(compras, obra)
    for o in sorted(gasto, key=lambda o: recebido[o] - gasto[o]):
        falta = gasto[o] - recebido[o]
        if falta > 0 and recebido[o]:
            achou("obra:" + o, URGENTE, f"{o} gastou mais do que recebeu", f"Faltam {_rs(falta)} para cobrir as compras desta obra.",
                  f"Recebido {_rs(recebido[o])}, menos compras {_rs(gasto[o])}.", {"campo": "obra", "valor": o})

    # ---------- ritmo do mês ----------
    por_mes = _soma(compras, lambda x: x["data"][:7])
    primeiro = min((x["data"][:7] for x in valem), default=mes)
    antes = [m for m in (_mes(mes, -n) for n in (1, 2, 3)) if m >= primeiro]
    if len(antes) >= 2:
        media = sum(por_mes[m] for m in antes) // len(antes)
        if media and por_mes[mes] > media * 1.3:
            achou("mes:" + mes, ATENCAO, "Compras do mês acima do normal", f"Já são {_rs(por_mes[mes])}, {round((por_mes[mes] / media - 1) * 100)}% acima da média.",
                  f"Média de {len(antes)} meses anteriores: {_rs(media)}.", {"campo": "mes", "valor": mes})
            tipos = _soma([x for x in compras if x["data"][:7] == mes], lambda x: x["categoria"])
            passado = _soma([x for x in compras if x["data"][:7] in antes], lambda x: x["categoria"])
            c, alta = max(((c, v - passado[c] // len(antes)) for c, v in tipos.items()), key=lambda t: t[1])
            if alta > 0:
                achou(f"tipo:{mes}:{c}", INFO, f"{c} puxou a alta", f"Este tipo de gasto subiu {_rs(alta)} em relação à média.",
                      f"{_rs(tipos[c])} neste mês, contra média de {_rs(passado[c] // len(antes))}.", {"campo": "categoria", "valor": c})

    # ---------- fôlego do caixa ----------
    saldo = sum(x["atual"] for x in entradas) - sum(x["atual"] for x in compras)
    corte = (hoje - timedelta(90)).isoformat()
    recentes = [x for x in valem if x["data"] > corte]
    if saldo > 0 and valem and min(x["data"] for x in valem) <= (hoje - timedelta(30)).isoformat():
        dias = min(90, (hoje - date.fromisoformat(min(x["data"] for x in valem))).days)
        queda = sum(x["atual"] * (1 if x["tipo"] == "compra" else -1) for x in recentes)
        if queda > 0 and saldo * dias // queda <= 60:
            achou("folego", URGENTE, "O caixa pode acabar em breve", f"Neste ritmo, o saldo dura cerca de {_plural(max(1, saldo * dias // queda), 'dia', 'dias')}.",
                  f"Saldo de {_rs(saldo)} e queda de {_rs(queda)} nos últimos {dias} dias. É uma projeção simples.")

    # ---------- fornecedores e notas ----------
    ultimas = [x for x in recentes if x["tipo"] == "compra" and x["categoria"] != "Retirada de sócio"]
    total = sum(x["atual"] for x in ultimas)
    if len(ultimas) >= 5:
        f, v = max(_soma(ultimas, quem).items(), key=lambda t: t[1])
        if v * 2 > total:
            achou("fornecedor:" + f, INFO, "Compras concentradas em um fornecedor", f"{f} recebeu {round(v * 100 / total)}% do valor das compras. Vale pedir outro orçamento.",
                  f"{_rs(v)} de {_rs(total)} nos últimos 90 dias.", {"campo": "quem", "valor": f})
        sem = [x for x in ultimas if not x["nota"] and not x["doc"]]
        v = sum(x["atual"] for x in sem)
        if v * 5 > total:
            achou("semnota", ATENCAO, "Muitas compras sem nota", f"{round(v * 100 / total)}% do valor não tem nota fiscal informada.",
                  f"{_plural(len(sem), 'compra', 'compras')}, {_rs(v)} de {_rs(total)} nos últimos 90 dias.", {"campo": "nota", "valor": "Sem nota"})

    # ---------- sócios ----------
    retiradas = [x for x in compras if x["categoria"] == "Retirada de sócio"]
    for (m, q), v in sorted(_soma(retiradas, lambda x: (x["data"][:7], quem(x))).items(), reverse=True):
        if v > LIMITE_LUCRO and m >= _mes(mes, -1):
            achou(f"lucro:{m}:{q}", URGENTE, "Retirada acima de R$ 50 mil no mês", f"{q} recebeu {_rs(v)} em {_nome_mes(m)}. Se for lucro, pode haver imposto de 10% retido na fonte. Fale com o contador.",
                  "Soma das retiradas da mesma pessoa no mês. Regra da Lei 15.270/2025, em vigor desde janeiro de 2026.", {"campo": "categoria", "valor": "Retirada de sócio"})
    ano = [x for x in retiradas if x["data"][:4] == mes[:4]]
    if ano:
        partes = sorted(_soma(ano, quem).items(), key=lambda t: -t[1])
        achou("retiradas:" + mes[:4], INFO, f"Retiradas em {mes[:4]}", ", ".join(f"{q}: {_rs(v)}" for q, v in partes[:4]) + ".",
              "Soma das compras do tipo Retirada de sócio, por quem recebeu. Compare com o contrato social.", {"campo": "categoria", "valor": "Retirada de sócio"})

    # ---------- limite da microempresa ----------
    receita = sum(x["atual"] for x in entradas if x["data"][:4] == mes[:4])
    if receita * 5 >= LIMITE_ME * 4:
        passou = receita > LIMITE_ME
        achou("limite:" + mes[:4], URGENTE if passou else ATENCAO, "Limite de microempresa " + ("ultrapassado" if passou else "próximo"),
              f"As entradas de {mes[:4]} somam {_rs(receita)}, e o limite é R$ 360 mil por ano. " +
              ("A empresa pode mudar de porte. Fale com o contador." if passou else f"Faltam {_rs(LIMITE_ME - receita)}."),
              "Soma das entradas do ano. O contador usa a receita das notas emitidas, que pode ser diferente. Quem abriu neste ano tem limite proporcional.", {"campo": "tipo", "valor": "Entrada"})

    achados.sort(key=lambda a: ORDEM[a["nivel"]])
    return {"achados": achados, "resumo": _resumo(mes, entradas, compras, saldo), "campos": CAMPOS, "dados": linhas(lancamentos),
            "graficos": _graficos(achados, valem, gasto, recebido)}


def _resumo(mes, entradas, compras, saldo):
    e, c = (sum(x["atual"] for x in l if x["data"][:7] == mes) for l in (entradas, compras))
    return f"Em {_nome_mes(mes)}, entraram {_rs(e)} e saíram {_rs(c)}. O saldo atual é {_rs(saldo)}."


def _graficos(achados, valem, gasto, recebido):
    """Escolhe os gráficos e põe na frente os que explicam o que foi encontrado."""
    if not valem:
        return []
    soma = {"field": "Valor (R$)", "aggregate": "sum"}
    compra = [{"field": "Movimento", "oneOf": ["Compra"]}]
    barras = lambda id, titulo, campo: {"id": id, "titulo": titulo, "mark": "bar", "x": soma, "y": {"field": campo, "sort": "descending"}, "filters": compra}
    g = [
        {"id": "mes", "titulo": "Entradas e compras por mês", "mark": "bar", "x": ["Mês", "Movimento"], "y": soma, "color": "Movimento", "stack": "none"},
        {"id": "obra", "titulo": "Entradas e compras por obra", "mark": "bar", "x": soma, "y": [{"field": "Obra", "sort": "descending"}, "Movimento"], "color": "Movimento", "stack": "none"},
        barras("categoria", "Compras por tipo de gasto", "Tipo de gasto"),
        barras("quem", "Compras por fornecedor", "Empresa ou fornecedor"),
        barras("socio", "Compras por sócio que registrou", "Sócio que registrou"),
        barras("nota", "Compras com e sem nota", "Nota fiscal"),
    ]
    peso = {}
    for i, a in enumerate(achados):
        if a["grafico"]:
            peso.setdefault(a["grafico"]["campo"], i)
    return sorted(g, key=lambda x: peso.get(x["id"], 99))
