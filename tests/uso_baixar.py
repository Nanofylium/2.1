"""Abre o .exe marcado como baixado da internet, do jeito do Explorador de Arquivos, e fotografa o que o Windows mostra."""
import subprocess
import sys
import time

from PIL import ImageGrab
from pywinauto import Desktop

exe = sys.argv[1]


def janelas():
    return [(w.window_text(), w.class_name(), w) for w in Desktop(backend="uia").windows()]


def rodando():
    return "CaixaAJ.exe" in subprocess.run(["tasklist"], capture_output=True, text=True, errors="replace").stdout


def e_o_aviso(w):
    try:
        return any("SmartScreen" in d.window_text() for d in w.descendants())
    except Exception:
        return False


antes = {(t, c) for t, c, _ in janelas()}
subprocess.Popen(["explorer.exe", exe])
aviso = None
for i in range(40):
    time.sleep(3)
    novas = [(t, c, w) for t, c, w in janelas() if (t, c) not in antes]
    aviso = next((w for t, c, w in novas if e_o_aviso(w)), aviso)
    if i in (1, 4) or aviso:
        print(i * 3, "s:", [(t, c) for t, c, _ in novas], "rodando:", rodando(), flush=True)
    if aviso or any(t == "Caixa AJ" for t, _, _ in novas):
        break
time.sleep(2)
ImageGrab.grab().save("prints/abrir-1.png")
if aviso:
    textos = lambda: [(d.element_info.control_type, d.window_text()) for d in aviso.descendants() if d.window_text()]
    print("AVISO:", textos())
    for n, nome in enumerate(("More info", "Run anyway", "Run"), 2):
        for d in aviso.descendants():
            if d.window_text().strip() == nome:
                print("clicou em", nome)
                d.click_input()
                time.sleep(3)
                ImageGrab.grab().save(f"prints/abrir-{n}.png")
                break
        try:
            print("agora:", textos())
        except Exception as e:
            print("janela fechou", type(e).__name__)
            break
    for _ in range(30):
        time.sleep(3)
        if any(t == "Caixa AJ" for t, _, _ in janelas()):
            break
time.sleep(5)
ImageGrab.grab().save("prints/abrir-9.png")
print("FIM janelas:", [(t, c) for t, c, _ in janelas()], "rodando:", rodando())
