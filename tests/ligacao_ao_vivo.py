"""Confere a ligação direta com a internet de verdade. Roda no GitHub."""
import http.server
import os
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import ligacao  # noqa: E402

DADOS = os.urandom(2_000_000)


class Resposta(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(DADOS)))
        self.end_headers()
        self.wfile.write(DADOS)


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Resposta)
threading.Thread(target=web.serve_forever, daemon=True).start()
segredo, quem = ligacao.novo_segredo()
servidor = ligacao.Atendente(segredo, "senha", web.server_port)
for _ in range(60):
    if servidor.na_internet():
        break
    time.sleep(0.5)
print("retransmissor:", servidor.ponto.addr().relay_url())
ponte = ligacao.Ponte(quem, "senha")
for tentativa in range(6):
    inicio = time.monotonic()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{ponte.porta}/", timeout=40) as r:
            assert r.read() == DADOS
        print(f"2 MB em {time.monotonic() - inicio:.1f} s, tentativa {tentativa + 1}")
        break
    except OSError as e:
        print("falhou:", e)
        time.sleep(3)
else:
    sys.exit(1)
print("caminhos:", ponte._con.paths())
ponte.fechar()
servidor.fechar()
