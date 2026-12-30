import sys,time,threading,http.server,urllib.request,concurrent.futures as cf,os,gc
sys.path.insert(0,'.')
import iroh
from app import ligacao as g
g.PRESET=iroh.preset_minimal
if '--semgc' in sys.argv: gc.disable()
D=os.urandom(20000)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s): s.send_response(200);s.send_header('Content-Length',str(len(D)));s.end_headers();s.wfile.write(D)
    def do_POST(s): n=int(s.headers['Content-Length']);s.rfile.read(n);s.do_GET()
    def log_message(*a):pass
class W(http.server.ThreadingHTTPServer): request_queue_size=128
w=W(('127.0.0.1',0),H);threading.Thread(target=w.serve_forever,daemon=True).start()
k,q=g.novo_segredo();a=g.Ligacao(k,'s',w.server_port);b=g.Ligacao(g.novo_segredo()[0],'s',1)
g.DICAS[q]=['127.0.0.1:'+e.rsplit(':',1)[1] for e in a.ponto.bound_sockets() if not e.startswith('[')]
p=b.ponte(q);pior=0;err=0
def um(i):
    t=time.monotonic()
    try:
        d=os.urandom(3_000_000) if i%50==7 else (b'x'*500 if i%3==0 else None)
        assert urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{p}/',data=d),timeout=20).read()==D;return time.monotonic()-t,None
    except Exception as e:return time.monotonic()-t,repr(e)
t0=time.monotonic()
with cf.ThreadPoolExecutor(4) as ex:
    r=[]
    for n,x in enumerate(ex.map(um,range(800))):
        r.append(x)
print('pior',max(x[0] for x in r),'erros',[(i,x) for i,x in enumerate(r) if x[1]][:6],sum(1 for x in r if x[1]),'total',time.monotonic()-t0)
