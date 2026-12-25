"""CPF e CNPJ, inclusive o CNPJ com letras emitido desde julho de 2026."""
import re


def _digito(texto, pesos):
    r = sum((ord(c) - 48) * p for c, p in zip(texto, pesos)) % 11
    return "0" if r < 2 else str(11 - r)


def cnpj_valido(t):
    if not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", t) or len(set(t)) == 1:
        return False
    return all(t[n] == _digito(t, [(n - 1 - i) % 8 + 2 for i in range(n)]) for n in (12, 13))


def cpf_valido(t):
    if not re.fullmatch(r"[0-9]{11}", t) or len(set(t)) == 1:
        return False
    return all(t[n] == _digito(t, range(n + 1, 1, -1)) for n in (9, 10))


def chave_valida(t):
    """Chave de acesso de 44 posições da NF-e ou NFC-e."""
    if not re.fullmatch(r"[0-9]{6}[0-9A-Z]{12}[0-9]{26}", t) or t[20:22] not in ("55", "65"):
        return False
    return t[43] == _digito(t, [(42 - i) % 8 + 2 for i in range(43)])


def da_chave(t):
    """CNPJ de quem emitiu e número da nota, que fazem parte da chave."""
    emitente = t[6:20]
    return {"cnpj": emitente if cnpj_valido(emitente) else "", "numero": str(int(t[25:34]))}


def limpo(t):
    return re.sub(r"[.\-/\s]", "", t).upper()


def valido(t):
    return cnpj_valido(t) or cpf_valido(t)


def formatar(t):
    if len(t) == 14:
        return f"{t[:2]}.{t[2:5]}.{t[5:8]}/{t[8:12]}-{t[12:]}"
    if len(t) == 11:
        return f"{t[:3]}.{t[3:6]}.{t[6:9]}-{t[9:]}"
    return t
