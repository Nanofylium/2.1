"""Assinatura de PDF com certificado digital ICP-Brasil (arquivo A1) e leitura das assinaturas de um PDF.

A senha do certificado é usada na hora e não é guardada.
"""
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .livro import Erro

logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
logging.getLogger("pyhanko_certvalidator").setLevel(logging.CRITICAL)


def _nome(cert):
    return str(cert.subject.native.get("common_name") or "Assinante sem nome")[:120]


def _icp(cert):
    o = cert.issuer.native.get("organization_name") or ""
    return "ICP-Brasil" in (o if isinstance(o, str) else " ".join(o))


def assinar(pdf, pfx, senha, exigir_icp=True):
    from cryptography.hazmat.primitives.serialization import pkcs12
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers
    try:
        pkcs12.load_key_and_certificates(pfx, senha.encode())
    except ValueError:
        raise Erro("Não consegui abrir o certificado. Confira o arquivo e a senha.") from None
    s = signers.SimpleSigner.load_pkcs12_data(pfx, other_certs=[], passphrase=senha.encode())
    if s is None or s.signing_cert is None:
        raise Erro("Não consegui abrir o certificado. Confira o arquivo e a senha.")
    c = s.signing_cert
    if exigir_icp and not _icp(c):
        raise Erro("Este certificado não é da ICP-Brasil. Assine pelo gov.br e depois anexe o PDF assinado.")
    v = c["tbs_certificate"]["validity"]
    if not v["not_before"].native <= datetime.now(timezone.utc) <= v["not_after"].native:
        raise Erro("Este certificado está vencido.")
    try:
        w = IncrementalPdfFileWriter(io.BytesIO(pdf))
        usados = {f[0] for f in fields.enumerate_sig_fields(w)}
        campo = next(f"Assinatura{i}" for i in range(1, 100) if f"Assinatura{i}" not in usados)
        dados = signers.PdfSignatureMetadata(field_name=campo, subfilter=fields.SigSeedSubFilter.PADES, md_algorithm="sha256")
        with ThreadPoolExecutor(1) as t:  # o pyHanko precisa de uma linha de execução só dele
            return t.submit(signers.sign_pdf, w, dados, signer=s).result().getvalue()
    except Exception:
        logging.exception("falha ao assinar o PDF")
        raise Erro("Não consegui assinar o PDF com este certificado.") from None


def _regras():
    """Regras padrão do que pode mudar em um PDF já assinado, mais a segunda assinatura com carimbo visível.

    O assinador do gov.br marca a primeira assinatura como certificação. A norma do PDF deixa outra pessoa
    assinar depois disso, mas o pyHanko, por padrão, só aceita se o carimbo for invisível.
    """
    from pyhanko.sign.diff_analysis import DEFAULT_DIFF_POLICY as padrao
    from pyhanko.sign.diff_analysis import (FormUpdatingRule, GenericFieldModificationRule, SigFieldCreationRule, SigFieldModificationRule,
                                            StandardDiffPolicy)
    return StandardDiffPolicy(global_rules=padrao.global_rules, form_rule=FormUpdatingRule(
        field_rules=[SigFieldCreationRule(allow_new_visible_after_certify=True), SigFieldModificationRule(), GenericFieldModificationRule()]))


def assinaturas(pdf):
    """Quem assinou o PDF e se o conteúdo assinado continua igual. A cadeia da ICP-Brasil não é conferida aqui."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.diff_analysis import SuspiciousModification
    try:
        lidas = []
        for s in PdfFileReader(io.BytesIO(pdf), strict=False).embedded_regular_signatures:
            s.compute_integrity_info(diff_policy=_regras())
            r = s.summarise_integrity_info()
            ok = _integra(s)
            quando = s.self_reported_timestamp
            lidas.append({"nome": _nome(s.signer_cert), "icp": _icp(s.signer_cert), "integra": ok and r["docmdp_ok"] is not False,
                          "quando": quando.astimezone(timezone.utc).isoformat() if quando else ""})
        return lidas
    except SuspiciousModification:
        raise Erro("O PDF foi mexido depois de assinado.") from None
    except Exception:
        logging.exception("falha ao ler o PDF")
        raise Erro("Não consegui ler as assinaturas deste PDF.") from None


def _integra(s):
    from pyhanko.sign.validation.generic_cms import validate_sig_integrity
    intacto, valido = validate_sig_integrity(s.signer_info, s.signer_cert, "data", s.compute_digest())
    return bool(intacto and valido)
