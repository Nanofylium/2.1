"""Treino: o programa de verdade sobre um caixa inventado, para aprender fazendo.

Vive em uma pasta temporária, em outra janela e com outro livro. Não tem rede, não lê arquivos
do computador e não conhece o caixa da empresa, então nada do treino chega a ele."""
import base64
import io
import os
import shutil
import tempfile
import threading
import time
from datetime import date, timedelta

from . import folhas
from .livro import Erro, Livro
from .main import WEB, Api, ponte
from .nuvem import Nuvem

EU, OUTRA = "Você, no treino", "Paula, sócia de exemplo"
RAZAO = "TREINO, DADOS INVENTADOS"
FOLHA = os.path.join(WEB, "treino-folha.jpg")


def _mes_passado(dia):
    return (date.today().replace(day=1) - timedelta(days=1)).replace(day=dia).isoformat()


def _compra(valor, dia, quem, obra, desc, categoria="Material", forma="Pix"):
    return "compra", {"valor": valor, "data": dia, "quem": quem, "obra": obra, "desc": desc, "categoria": categoria, "forma": forma}


def _entrada(valor, dia, quem, obra, doc):
    return "entrada", {"valor": valor, "data": dia, "quem": quem, "obra": obra, "doc": doc, "forma": "Pix"}


def _semear(livro):
    """Um mês já terminado, com lançamentos dos dois, que a outra sócia já assinou."""
    senha = os.urandom(16).hex()
    salao, escola = "Reforma do salão", "Pintura da escola"
    livro.criar_socio(OUTRA, senha, True)
    outra = livro.chave, livro.eu
    livro.criar_socio(EU, senha, True)
    eu = livro.chave, livro.eu
    livro.registrar("dados_empresa", {"razao": RAZAO, "cnpj": ""})
    livro._gravar_config("blockchain", "0")
    for quem, (tipo, d) in ((eu, _entrada(12_000_00, _mes_passado(3), "Condomínio Jardim Modelo", salao, "101")),
                            (outra, _compra(2_350_00, _mes_passado(6), "Depósito Exemplo", salao, "Cimento e areia")),
                            (eu, _compra(1_800_00, _mes_passado(12), "Pedreiro Davi", salao, "Duas semanas de serviço", "Serviço de terceiros")),
                            (outra, _compra(640_00, _mes_passado(20), "Tintas Modelo", escola, "Tinta acrílica")),
                            (eu, _entrada(4_500_00, _mes_passado(22), "Escola Exemplo", escola, "102")),
                            (outra, _compra(95_00, date.today().isoformat(), "Posto Modelo", escola, "Gasolina", "Combustível e transporte"))):
        livro.chave, livro.eu = quem
        livro.registrar(tipo, d)
    livro.chave, livro.eu = outra
    from . import relatorio
    mes = _mes_passado(1)[:7]
    r = relatorio.fechar(livro.lancamentos(), int(mes[:4]), int(mes[5:]))
    livro.registrar("ciencia", {"mes": mes, "selo": r["selo"], "saldo": r["final"], "acordo": True, "motivo": ""})
    livro.chave, livro.eu = eu


def extrato_exemplo():
    """O banco mostra o que foi declarado e mais quatro movimentos que ninguém declarou."""
    d = _mes_passado
    itens = [(d(3), 12_000_00, "Pix Recebido Condomínio Jardim Modelo"), (d(6), -2_350_00, "Pix Enviado Depósito Exemplo"), (d(12), -1_800_00, "Pix Enviado Davi"),
             (d(13), -2_10, "Tarifa Avulsa Envio Pix " + "/".join(d(12).split("-")[::-1])), (d(15), -300_00, "Saque no caixa eletrônico"), (d(18), -187_40, "Pix Enviado Ferragem Modelo"),
             (d(20), -640_00, "Pix Enviado Tintas Modelo"), (d(21), -2_10, "Tarifa Avulsa Envio Pix " + "/".join(d(20).split("-")[::-1])), (d(22), 4_500_00, "Pix Recebido Escola Exemplo")]
    fim = (date.today().replace(day=1) - timedelta(days=1)).isoformat()
    return {"banco": "033", "conta": "0001", "inicio": d(1), "fim": fim, "itens": [{"id": "", "data": a, "valor": v, "texto": t} for a, v, t in itens]}


def nota_exemplo():
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (900, 1000), "white")
    hoje = date.today().strftime("%d/%m/%Y")
    for i, l in enumerate(("NOTA DE EXEMPLO, SEM VALOR", "FERRAGEM MODELO LTDA", "CNPJ 11.222.333/0001-81", f"EMISSAO {hoje} 10:32", "1 FURADEIRA 1 UN X 348,90  348,90", "VALOR TOTAL R$ 348,90", "PAGAMENTO PIX")):
        ImageDraw.Draw(im).text((40, 60 + 110 * i), l, fill="black", font=ImageFont.load_default(38))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=90)
    return b.getvalue()


def _leitura(foto):
    """O que a IA teria lido na folha de exemplo, com um valor errado de propósito."""
    def linha(pos, dia, escrito, tipo, valor, quem, desc, categoria="Material", duvidas=()):
        return {"foto": foto, "escrito": escrito, "tipo": tipo, "data": f"2026-12-{dia}", "valor": valor, "quem": quem, "desc": desc, "obra": "", "categoria": categoria,
                "forma": folhas.SEM_FORMA, "duvidas": list(duvidas), "parte": "", "pos": pos}
    return {"folha": "manuscrito", "titulo": "Gastos da obra - dezembro 2026", "total": 0, "saldos": [], "itens": [
        linha(0, "02", "02/12 parafusos Ferragem Lima R$ 87,50", "compra", 87_50, "Ferragem Lima", "parafusos"),
        linha(1, "04", "04/12 pedreiro João diária R$ 270,00", "compra", 270_00, "João", "diária de pedreiro", "Serviço de terceiros", ["valor"]),
        linha(2, "09", "09/12 pagamento recebido Clinica Vida R$ 5.300,00", "entrada", 5_300_00, "Clinica Vida", ""),
        linha(3, "15", "15/12 telhas Casa do Telhado R$ 2.118,40", "compra", 2_118_40, "Casa do Telhado", "telhas"),
        linha(4, "12", "12/12 almoço equipe Bar do Zé R$ 96,00", "compra", 96_00, "Bar do Zé", "almoço da equipe", "Outros")]}


class _IaDeTreino:
    """Entrega a leitura já pronta: o treino não depende da IA nem da memória do computador."""
    etapa, foto, inicio = "", (0, 0), 0

    def estado(self):
        return {"pronta": True, "etapa": self.etapa, "erro": "", "feito": 0, "foto": self.foto, "segundos": round(time.time() - self.inicio) if self.inicio else 0, "total": 0, "modelo": "treino", "dentro": True}

    def ler(self, fotos, pronto):
        self.etapa, self.foto, self.inicio = "lendo", (1, len(fotos)), time.time()

        def roda():
            try:
                time.sleep(2)
                for h, _ in fotos:
                    pronto(h, _leitura(h), "")
            finally:
                self.etapa = ""
        threading.Thread(target=roda, daemon=True).start()

    def cancelar(self):
        pass


def _so_no_caixa(nome):
    def f(self, *_):
        raise Erro("No treino este botão fica desligado, para nada sair daqui. No caixa de verdade ele funciona.")
    f.__name__ = nome
    return ponte(f)


class Treino(Api):
    def __init__(self, guia="", ao_concluir=None, feitos=None):
        self._pasta = tempfile.mkdtemp(prefix="caixaaj-treino-")
        self._vez = 0
        super().__init__(self._novo())
        self._ia = _IaDeTreino()
        self._guia, self._ao_concluir, self._ler_feitos = guia, ao_concluir or (lambda g: None), feitos or (lambda: [])

    def _novo(self):
        """Semeia uma vez e depois copia: criar os acessos demora em computador lento."""
        modelo = os.path.join(self._pasta, "modelo.db")
        if not self._vez:
            l = Livro(modelo)
            _semear(l)
            self._acesso = l.chave, l.eu
            l.db.close()
        self._vez += 1
        livro = Livro(shutil.copy(modelo, os.path.join(self._pasta, f"treino{self._vez}.db")))
        livro.chave, livro.eu = self._acesso
        return livro

    def _encerrar(self):
        self._livro.db.close()
        shutil.rmtree(self._pasta, ignore_errors=True)

    def _dialogo(self, tipo, **k):
        # só salvar: abrir arquivos do sócio aqui não faria sentido
        if "save_filename" not in k:
            raise Erro("No treino, o programa usa os arquivos de exemplo.")
        return super()._dialogo(tipo, **{**k, "save_filename": "TREINO-" + k["save_filename"]})

    def _abrir_extrato(self):
        return [extrato_exemplo()]

    @ponte
    def inicio(self):
        return {**Api.inicio(self)["dados"], "treino": True, "guia": self._guia}

    @ponte
    def aprender(self):
        return {"feitos": self._ler_feitos(), "boasvindas": False}

    @ponte
    def recomecar(self, guia=""):
        """Cada guia começa do mesmo ponto, com o que ele precisa."""
        self._guia = ""
        velho, self._livro = self._livro, self._novo()
        velho.db.close()
        self._nuvem = Nuvem(self._livro)
        self._leituras, self._nos_pdfs, self._copias = {}, {}, {}
        if guia == "anular":  # a mesma compra, lançada outra vez
            self._livro.registrar(*_compra(640_00, _mes_passado(20), "Tintas Modelo", "Pintura da escola", "Tinta acrílica"))

    @ponte
    def guia_feito(self, guia):
        self._ao_concluir(guia)

    @ponte
    def exemplo(self, qual):
        if qual == "nota":
            return base64.b64encode(nota_exemplo()).decode()
        with open(FOLHA, "rb") as f:
            return base64.b64encode(f.read()).decode()

    @ponte
    def auto_ler(self, fotos):
        with open(FOLHA, "rb") as f:
            r = Api.auto_ler(self, [{"nome": "folha de exemplo", "dados": base64.b64encode(f.read()).decode()}])
        if not r["ok"]:
            raise Erro(r["erro"])
        return r["dados"]

    @ponte
    def carimbar(self):
        return 0

    @ponte
    def abrir_treino(self, guia=""):
        raise Erro("O treino já está aberto.")

    @ponte
    def fechar_treino(self):
        threading.Thread(target=self._janela.destroy, daemon=True).start()


# Tudo que sai do computador, troca dados com o outro sócio ou mexe no acesso
DESLIGADOS = ("criar_socio", "entrar", "sair", "auto_baixar", "nuvem_criar", "nuvem_entrar", "servidor_ligar", "usar_correio", "nuvem_codigo", "salvar_ficha", "nuvem_sair",
              "nuvem_sincronizar", "assinar_relatorio", "anexar_assinado", "usar_blockchain", "conferir_carimbo", "dados_empresa", "exportar", "importar", "importar_com_codigo",
              "confirmar_importacao", "escolher_pasta", "sincronizar")
for _n in DESLIGADOS:
    setattr(Treino, _n, _so_no_caixa(_n))
