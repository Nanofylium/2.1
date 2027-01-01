"""Situações vistas em PDFs públicos assinados no gov.br e com ICP-Brasil."""
import io
from datetime import datetime

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import fields, signers
from reportlab.pdfgen.canvas import Canvas

from app import certificado


def _assinante(nome):
    k = rsa.generate_private_key(65537, 2048)
    n = x509.Name([x509.NameAttribute(x509.NameOID.ORGANIZATION_NAME, "Gov-Br"), x509.NameAttribute(x509.NameOID.COMMON_NAME, nome)])
    c = x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(1)
    c = c.not_valid_before(datetime(2026, 1, 1)).not_valid_after(datetime(2099, 1, 1)).sign(k, hashes.SHA256())
    p = pkcs12.serialize_key_and_certificates(b"a", k, c, None, serialization.BestAvailableEncryption(b"1"))
    return signers.SimpleSigner.load_pkcs12_data(p, other_certs=[], passphrase=b"1")


def _carimbar(pdf, nome, campo, x, certifica):
    """Como o assinador do gov.br: carimbo visível, e a primeira assinatura como certificação."""
    w = IncrementalPdfFileWriter(io.BytesIO(pdf))
    dados = signers.PdfSignatureMetadata(field_name=campo, md_algorithm="sha256", certify=certifica, docmdp_permissions=fields.MDPPerm.FILL_FORMS)
    return signers.PdfSigner(dados, _assinante(nome), new_field_spec=fields.SigFieldSpec(campo, box=(x, 50, x + 150, 90))).sign_pdf(w).getvalue()


def test_dois_socios_assinam_o_mesmo_pdf_no_gov_br():
    b = io.BytesIO()
    c = Canvas(b)
    c.drawString(50, 700, "Prestação de contas")
    c.save()
    um = _carimbar(b.getvalue(), "Ana", "Signature1", 50, True)
    dois = _carimbar(um, "Bia", "Signature2", 250, False)
    assert [(a["nome"], a["integra"]) for a in certificado.assinaturas(dois)] == [("Ana", True), ("Bia", True)]
    # mudar a página depois de assinada continua proibido
    w = IncrementalPdfFileWriter(io.BytesIO(dois))
    pag = w.root["/Pages"]["/Kids"][0]
    from pyhanko.pdf_utils import generic
    pag[generic.pdf_name("/Contents")] = w.add_object(generic.StreamObject(stream_data=b"BT (outro valor) Tj ET"))
    w.update_container(pag)
    s = io.BytesIO()
    w.write(s)
    assert not any(a["integra"] for a in certificado.assinaturas(s.getvalue()))
