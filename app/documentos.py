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
