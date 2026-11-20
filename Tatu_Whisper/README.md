# Tatu_Whisper — legendagem inteligente do TATU

Núcleo isolado de legendagem do TATU'AI: captura e limpeza de áudio no navegador → transcrição Groq Whisper →
revisão e classificação pedagógica Groq LLM → materiais organizados no EduTrack. Funciona como **barra lateral**
dentro do TATU (frontend do EduTrack) e é iniciado pelo atalho **Tatu_Whisper** da Área de Trabalho.

```
navegador (barra lateral)                         servidor EduTrack (127.0.0.1:8000)
┌──────────────────────────────┐                 ┌──────────────────────────────────────────┐
│ microfone + WebRTC APM       │  WAV 16 kHz     │ /api/v1/whisper  (montado, sem 2º servidor)│
│ passa-alta 80 Hz (4ª ordem)  │ ──blocos──────▶ │  sessões · reconciliação · filtros         │──▶ Groq Whisper
│ AudioWorklet: VAD, SNR, 16k  │                 │  revisão/classificação em 2º plano         │──▶ Groq LLM
│ segmentação + fila + polling │ ◀──estado────── │  adaptador EduTrack (tabelas existentes)   │──▶ edutrack.db
└──────────────────────────────┘                 └──────────────────────────────────────────┘
```

A legenda nunca espera a LLM: o Whisper responde, o trecho aparece; correção e classificação chegam depois.
Se a LLM falhar, a transcrição original continua normalmente.

## Estrutura

| Pasta | Conteúdo |
|---|---|
| `backend/tatu_whisper/` | `api.py` (rotas), `sessions.py` (ingestão e revisão assíncrona), `reconcile.py` (sobreposição, duplicatas, alucinações), `pedagogy.py` (esquemas, prompts, travas), `groq_client.py` (REST via httpx), `edutrack.py` (persistência), `config.py` (chave e configurações) |
| `backend/tests/` | testes de contrato com o EduTrack real e uma Groq simulada |
| `frontend/src/audio/` | `capture.ts` (getUserMedia, grafo Web Audio, recuperação de dispositivo), `processor.worklet.js` |
| `frontend/src/engine/` | `chunker.ts` (segmentação, WAV), `captionEngine.ts` (fila, polling, restauração), `api.ts` |
| `frontend/src/ui/` | barra lateral Liquid Glass, Configurações de IA, Biblioteca |
| `launcher/` | `Start-TatuWhisper.ps1`, `tatu-whisper.vbs`, `criar-atalho.ps1`, ícone |

No EduTrack, a integração se resume a adaptadores: `backend/app/integrations/tatu_whisper.py` (+2 linhas em
`main.py`), alias `@tatu-whisper` em `frontend/vite.config.ts`, contrato `src/tatu-whisper.d.ts`, stub para quando
o módulo não existe, montagem única em `App.tsx` (fora das rotas: navegar não interrompe a captura) e uma linha de
CSS que reserva espaço para o painel. Sem a pasta Tatu_Whisper, o EduTrack funciona normalmente.

## Engenharia de áudio

- **WebRTC Audio Processing nativo** (`echoCancellation`, `noiseSuppression`, `autoGainControl`) e
  `voiceIsolation` quando a plataforma oferece. O painel mostra o que o navegador realmente aplicou
  (`track.getSettings()`).
- **Passa-alta Butterworth de 4ª ordem em 80 Hz**: remove ronco, zumbido da rede (60 Hz), ar-condicionado e
  manuseio, preservando a fundamental da voz.
- **AudioWorklet**: reamostragem com filtro anti-aliasing para 16 kHz; piso de ruído por estatística mínima;
  SNR; VAD por energia + razão da banda de voz (300–3400 Hz), com histerese (3 de 5 quadros) e 300 ms de
  persistência para não cortar finais de palavra.
- **Segmentação**: 300 ms de pré-roll; fecha em pausas naturais (≥ 5 s de bloco) ou no fim da fala; em fala
  contínua corta no quadro mais silencioso dos últimos 2 s (máx. 14 s) com **800 ms de sobreposição**, reconciliada
  no servidor; descarta rajadas curtas (tosse, batida); normaliza o ganho (até +18 dB, sem atenuar).
- **RNNoise: avaliado e não adotado.** Empilhado sobre a supressão do WebRTC, um segundo supressor produz
  artefatos que apagam consoantes e pioram o reconhecimento; exigiria também uma dependência WASM nova.
  Reavaliar só com teste A/B de taxa de erro em gravações reais.
- **Recuperação**: microfone desconectado → nova tentativa a cada 2 s (até 15); contexto de áudio
  interrompido → retomado; rede caída → blocos ficam na fila e são reenviados em ordem; servidor reiniciado →
  sessão restaurada a partir da cópia local; recarregar a aba → a aula é retomada.

## Transcrição (Groq Whisper)

`whisper-large-v3-turbo` por padrão; `whisper-large-v3` nas configurações. A API da Groq não faz streaming:
o envio é por blocos, em ordem, um por vez. Para cada bloco: `verbose_json` com timestamps por segmento,
idioma detectado (fixado após 3 blocos concordantes, evitando trocas em trechos curtos), prompt com o contexto
da aula e as últimas palavras, descarte de alucinações típicas do Whisper (limiares `no_speech_prob`,
`avg_logprob`, `compression_ratio`, frases conhecidas como "Obrigado." em silêncio e palavra solta de até 2 letras
em bloco com menos de 1 s de voz), remoção de palavras repetidas
da sobreposição e de decodificações duplicadas. A estrutura de segmentos permite incluir identificação de
interlocutores no futuro.

## Inteligência pedagógica (Groq LLM)

Modelo `qwen/qwen3.8-27b` (o mesmo validado no TATU'AI), com `reasoning_effort: none` e no máximo 900 tokens de
saída (a conta limita esse modelo a ~1000 tokens de saída por minuto). Saída estruturada com `json_schema`;
se o modelo recusar, o cliente passa a usar `json_object` e valida localmente.

- **Classificação** com o contexto acumulado da aula (classificação anterior + trecho recente), atualizada a cada
  ~1500 caracteres novos ou 2 min: disciplina (16 categorias), área, assunto, subassuntos, conceitos,
  palavras-chave, definições, fórmulas, nomes, resumo e confiança. Sem evidência → "Outras / Não identificado".
- **Correção contextual** (níveis 1, 2 e 3; padrão 2) usando a disciplina e o assunto da classificação.
  A LLM devolve só os trechos que alterou; o servidor aplica **travas mecânicas**: confiança mínima de 0,7,
  similaridade mínima com o original e limites de crescimento e encolhimento do texto por nível. Correção que
  inventa, completa ou resume é recusada: o original fica e o trecho é marcado como incerto. O original do
  Whisper é sempre preservado e a interface alterna entre **Corrigida** e **Original**.

## Chave da Groq

Configurações → *Configurações de Inteligência Artificial*. A chave é testada na Groq antes de ser salva em
`backend/.env` (ignorado pelo git), nunca volta ao navegador (só a versão mascarada), é removida dos logs e
uma chave válida anterior não é substituída por uma que falhe. Sem chave salva, vale a variável de ambiente
`GROQ_API_KEY` do TATU'AI. Somente professores e administradores alteram a chave.
⚠️ Esta pasta fica no OneDrive: o `.env` é sincronizado com a nuvem. Prefira a variável de ambiente
`GROQ_API_KEY` ou mova a pasta para fora do OneDrive.

## EduTrack: onde os dados ficam (sem migração)

Usa somente tabelas existentes; **nenhuma alteração estrutural do `edutrack.db` é necessária**.

| Tabela | Uso |
|---|---|
| `lectures` | a aula: disciplina, título = assunto, idioma, status (`in_progress`/`completed`), datas; `audio_storage_key` vazio (áudio nunca é salvo) |
| `transcripts` (`raw` / `corrected`) | transcrição original do Whisper e a revisada |
| `transcript_segments` | trechos com início/fim em ms |
| `learning_events` (`lecture_material`) | dono (usuário autenticado) e metadados pedagógicos em `payload`; `payload.session_id` torna o salvamento idempotente |

Salvamento automático a cada 3 min e ao finalizar. Se a disciplina classificada não existir no EduTrack
(ex.: Tecnologia), o painel pede que você escolha a disciplina antes de salvar.

## Operação

- **Atalhos** (criados por `launcher/criar-atalho.ps1`): *Tatu_Whisper* inicia; *Tatu_Whisper - Encerrar* encerra
  só o que o atalho iniciou.
- O launcher localiza o EduTrack (pasta irmã `EduTrack` ou `TATU_EDUTRACK_DIR`); reaproveita um servidor que já
  tenha o módulo; recusa iniciar um segundo servidor; cria o venv e o `node_modules` se faltarem; espera os
  endpoints de saúde reais (`/api/v1/whisper/health` e o frontend em `http://localhost:5173`); abre
  `/?whisper=open`. Logs e estado em `%LOCALAPPDATA%\TatuWhisper`. `-Silent` grava no log sem caixas de mensagem.

## Testes

```powershell
# backend (no venv do EduTrack, a partir de EduTrack\backend)
.venv\Scripts\python.exe -m pytest ..\..\Tatu_Whisper\backend\tests
# frontend (no EduTrack\frontend: inclui os testes do módulo)
npx vitest run
# tipos do módulo
..\..\EduTrack\frontend\node_modules\.bin\tsc -p tsconfig.json   # dentro de Tatu_Whisper\frontend
```

## Validação com a Groq real (18/11/2026, servidores iniciados pelo atalho)

- Testar conexão: conectado (modelos disponíveis + resposta estruturada do `qwen/qwen3.8-27b`) em ~1,3 s.
- Whisper real sobre aula sintetizada com ruído de sala (SNR 9,6 dB): transcrição em português, em ordem e sem
  duplicatas; Qwen real classificou "Matemática / Funções", confiança 95 %.
- Atenção: processos iniciados pelas ferramentas de desenvolvimento recebiam HTTP 403 do edge da Groq; os
  iniciados pela sessão do Windows (atalho) acessam normalmente.

## Pendências conhecidas

- Correção real de um erro de reconhecimento pelo Qwen ainda não observada (nos trechos revisados, o Qwen
  manteve o texto, que estava correto); a lógica de correção e as travas estão cobertas por testes de contrato.
- Funcionamento após reiniciar o Windows: não testado (o atalho não depende de sessão anterior: cria/reaproveita
  tudo a cada execução).
