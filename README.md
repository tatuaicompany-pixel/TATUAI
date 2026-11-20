# TATUAI

Leitura acessível de textos para estudantes, em dois modos:

- **Deficiente visual**: a câmera lê o texto (OCR com os motores do LENS NEXT), separa a leitura por matéria
  escolar e lê em voz alta com as vozes do Windows (Maria ou Daniel).
- **Deficiente auditivo**: legendas das aulas em tempo real (Tatu_Whisper dentro do EduTrack, no navegador).

Funciona em **Windows 10/11 64 bits**. Não roda em macOS nem Linux (usa a câmera, o som, as vozes e o
PowerShell do Windows).

## Jeito 1: só o programa (modo visual), sem instalar nada

1. Em **Releases** (lateral direita da página do GitHub), baixe `TatuaiOCR-<versão>-windows-x64.zip`.
2. Extraia o zip numa pasta sua (por exemplo `Documentos\TatuaiOCR`).
3. Abra `TatuaiOCR.exe` e escolha **Deficiente visual**.

O zip já leva o Python, os modelos de OCR e o runtime do Visual C++. As capturas e o histórico ficam na pasta
`data`, ao lado do `.exe`.

Vozes: a Maria vem com o Windows em português; se faltar Maria ou Daniel, o programa avisa. Para instalar:
**Configurações › Hora e idioma › Fala › Adicionar vozes › Português (Brasil)**.

## Jeito 2: tudo, incluindo as legendas (modo auditivo)

O modo auditivo depende do EduTrack e do Tatu_Whisper, que rodam a partir desta pasta. Então clone o repositório
e rode o instalador:

```powershell
git clone <url-deste-repositório> TATUAI
cd TATUAI
.\instalar.bat
```

O `instalar.ps1`:

| Etapa | O que faz |
|---|---|
| Python 3.12 e Node.js | instala pelo `winget` se faltarem (o Windows pode pedir permissão de administrador) |
| Executável | cria o venv de build em `%USERPROFILE%\tatuai-build` com as versões testadas (`tatuai-ocr\requirements-build.lock.txt`), baixa os pesos PP-OCRv5 do HuggingFace (SHA256 conferido), gera o `TatuaiOCR.exe` e o atalho **TATUAI OCR** |
| EduTrack | venv, banco SQLite, matérias, uma `SECRET_KEY` aleatória e o **administrador** (você escolhe e-mail e senha: é o login das legendas) |
| Site do EduTrack | `npm ci` |
| Chave da Groq | pede a chave (opcional; transcrição das legendas) e grava em `Tatu_Whisper\backend\.env` |

A primeira instalação baixa cerca de 1,5 GB e leva de 10 a 30 minutos. Opções: `-SemAuditivo`,
`-SemExecutavel`, `-SemAtalho`, `-BuildDir <pasta>`.

## Chaves e dados pessoais

Nada disso vai para o Git (está no `.gitignore`), e cada máquina tem o seu:

| O quê | Onde fica |
|---|---|
| Chave da Groq (legendas) | `Tatu_Whisper\backend\.env` |
| `SECRET_KEY` e banco do EduTrack | `EduTrack\backend\.env`, `EduTrack\backend\edutrack.db` |
| Capturas da câmera, histórico, log | `data\` ao lado do `TatuaiOCR.exe` |
| Pesos PP-OCRv5 | `%USERPROFILE%\.tatuai\lens-next\models` (no zip do Jeito 1 já vão dentro do programa) |
| Voz escolhida | `%USERPROFILE%\.tatuai\voz\settings.json` |

**Envie pelo Git, não arrastando pastas no site do GitHub**: o upload pelo navegador ignora o `.gitignore`.

## Estrutura

```text
TATUAI/
├── instalar.ps1 / instalar.bat   instalador de um Windows novo
├── tatuai-ocr/                   o programa (launcher, OCR, matérias, voz, interface web, build do .exe)
├── LENS NEXT(vfinal)/            motores de OCR (PP-OCRv5 multiescrita); o tatuai-ocr importa daqui
├── EduTrack/                     plataforma educacional (servidor das legendas, porta 8000)
└── Tatu_Whisper/                 legendas ao vivo (Groq Whisper) dentro do EduTrack
```

As quatro pastas precisam ficar lado a lado com esses nomes: o `tatuai-ocr` procura o `LENS NEXT(vfinal)`, e o
modo auditivo procura o `Tatu_Whisper` e o `EduTrack` subindo pelas pastas (ou pelas variáveis
`TATU_WHISPER_DIR` e `TATU_EDUTRACK_DIR`, que o instalador define).

## Observações

- O modo visual e o EduTrack usam a mesma porta (8000): o TATUAI nunca deixa os dois ligados ao mesmo tempo.
- O modo auditivo precisa de internet (transcrição na Groq). O modo visual funciona offline.
- `TatuaiOCR.exe --modo visual` ou `--modo auditivo` abre direto num modo.
- Gerar o zip de Release: `tatuai-ocr\scripts\gerar-release.ps1` (não inclui a pasta `data`).

Detalhes de cada parte: `tatuai-ocr\README.md`, `tatuai-ocr\CHANGELOG.md`, `EduTrack\README.md`,
`Tatu_Whisper\README.md`, `LENS NEXT(vfinal)\README.md`.
