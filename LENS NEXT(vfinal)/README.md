# TATU'AI LENS NEXT

Leitura local de documentos (imagens e PDF) com OCR convencional multiescrita. Todo o reconhecimento roda na própria
máquina: nenhum documento é enviado para serviços externos. A única exceção é opcional e sob demanda: a revisão do
**texto** reconhecido pela Groq, desligada por padrão e com consentimento a cada documento
([detalhes](docs/ai/llm-postprocessing.md)).

- **Revisão por LLM (opcional):** aba "Correção por LLM" do resultado; cada correção é validada localmente e o texto
  original é preservado. Também disponível como aplicativo independente: `TATUAI_LENS_PostProcessor.exe`
  ([standalone/postprocessor](standalone/postprocessor/README.md)).

- **Motor principal:** PP-OCRv5 mobile (ONNX oficial do PaddlePaddle). Detector compartilhado, 12 reconhecedores por
  escrita e identificação automática da escrita, com escolha manual opcional.
- **Escritas reconhecidas:** latina, cirílica, grega, árabe, devanágari, tâmil, télugo, tailandesa, coreana, chinesa
  e japonesa. O estado medido de cada uma está em [docs/ai/language-coverage.md](docs/ai/language-coverage.md).
- **Interface:** página única no navegador, com arquivo, colar (Ctrl+V), arrastar ou câmera → pré-visualização →
  reconhecimento → texto, blocos, coordenadas e confiança → copiar e exportar (TXT, DOCX, JSON).

## Início rápido (Windows 11)

1. Python 3.12.10 do ambiente em `%USERPROFILE%\.tatuai\lens-next\venv`, único runtime aceito ([setup](docs/engineering/setup.md) · [regra](docs/engineering/python-runtime.md)).
2. Duplo clique em `launcher\instalar-atalho.vbs` para criar o atalho **LENS_NEXT** na Área de Trabalho.
3. Abra pelo atalho. O inicializador confere o ambiente e os pesos (SHA256), sobe o servidor local e abre a
   interface.

## Documentação

Comece por [docs/index.md](docs/index.md).
