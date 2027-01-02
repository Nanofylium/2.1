# Projetos de terceiros

| Projeto | Uso | Licença |
| --- | --- | --- |
| [RapidOCR](https://github.com/RapidAI/RapidOCR), com modelos do [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | Leitura da nota fiscal sem internet | Apache-2.0 |
| [ONNX Runtime](https://onnxruntime.ai) | Executa os modelos | MIT |
| [pywebview](https://pywebview.flowrl.com) | Janela do programa | BSD-3-Clause |
| [cryptography](https://github.com/pyca/cryptography) | Assinaturas e senhas | Apache-2.0 ou BSD-3-Clause |
| [ZXing-C++](https://github.com/zxing-cpp/zxing-cpp) | Lê o QR code e o código de barras da nota | Apache-2.0 |
| [ofxparse](https://github.com/jseutter/ofxparse) | Lê o extrato do banco em OFX | MIT |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), com o [PDFium](https://pdfium.googlesource.com/pdfium/) | Lê o extrato do banco em PDF | BSD-3-Clause e Apache-2.0 |
| [Graphic Walker](https://github.com/Kanaries/graphic-walker) | Painel de BI | Apache-2.0 |
| [PocketBase](https://github.com/pocketbase/pocketbase) | Banco de dados do servidor, dentro do `.exe` ou alugado | MIT |
| [iroh](https://github.com/n0-computer/iroh) | Liga os computadores dos sócios sem servidor alugado | MIT ou Apache-2.0 |
| [nostr-sdk](https://github.com/rust-nostr/nostr), do protocolo aberto [Nostr](https://github.com/nostr-protocol/nips) | Cópia cifrada na rede | MIT |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Roda a IA que lê o manuscrito, neste computador | MIT |
| [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B), convertido pela [Unsloth](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) | IA que lê o manuscrito, dentro do .exe completo ou baixada no primeiro uso | Apache-2.0 |
| [pyHanko](https://github.com/MatthiasValvekens/pyHanko) | Assina PDF com certificado digital | MIT |
| [ReportLab](https://www.reportlab.com/opensource/) | Livro-caixa em PDF | BSD-3-Clause |
| Pillow e NumPy | Tratamento das fotos | MIT-CMU e BSD-3-Clause |
| Barlow e Barlow Condensed | Letras | OFL-1.1, em `app/web/fontes/LICENSE-OFL.txt` |

O texto completo das licenças, inclusive das dependências indiretas, vai dentro do `.exe`, em Sócios, "Licenças dos projetos usados".

O Graphic Walker entra com mudanças, todas em `painel/gerar.mjs`: sem mapas, sem folha de estilo externa e com textos em português. Os mapas saíram porque dependem do react-leaflet, cuja licença (Hippocratic) não é de código aberto. A geração do painel para se aparecer um pacote com licença fora da lista aceita.

O iroh inclui partes sob MPL-2.0, sem alterações. A lista e os endereços do código estão nas licenças do programa.

O registro em blockchain segue o formato aberto do [OpenTimestamps](https://opentimestamps.org). O código é próprio (`app/blockchain.py`), porque a biblioteca Python deles é LGPL.

Por escolha, o projeto não usa bibliotecas Python GPL, que obrigariam a distribuir o programa inteiro sob a mesma licença. O ofxtools ficou de fora por isso.

O logotipo pertence à AJ Serviços de Construção.
