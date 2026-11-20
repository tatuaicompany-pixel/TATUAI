# LAB — Pesquisa e benchmark do LENS NEXT

O LAB é o ambiente de **experimentos** do LENS NEXT. Ele é **separado da aplicação**:

- **Código separado.** Nada em `lab/` é importado pela aplicação (`src/`, `frontend/`, `launcher/`), e o LAB não
  modifica a aplicação. Quando for preciso medir a aplicação inteira, o LAB a chama como caixa-preta, por uma
  interface pública e com o commit registrado.
- **Ambiente virtual próprio.** O LAB tem um venv exclusivo (Python 3.12), com dependências próprias. Nunca instale
  pacotes do LAB no venv da aplicação, nem o contrário. Sugestão de local: fora do OneDrive (ex.:
  `C:\Users\sandr\LENS_NEXT_lab\.venv-lab`), a confirmar pelo coordenador.
- **Dados e pesos fora do repositório e fora do OneDrive.** Imagens, transcrições sensíveis, pesos e caches ficam numa
  raiz externa; o repositório guarda só manifests com SHA-256, código, protocolos e relatórios.
- **Nada é promovido daqui.** O LAB emite pareceres (recomenda / inconclusivo / não recomenda). A troca de motor na
  aplicação só acontece por decisão do coordenador, depois da reprodução independente pelo Agente 4.

## Regras essenciais

1. Siga `PROTOCOLO_BENCHMARK.md` (versão atual: `lnx-bench-1`). Métrica oficial: CER micro, normalização `fiel`,
   agregado `all_inputs`, IC por bootstrap de documentos.
2. Só dados reais **autorizados**, com ground truth em dupla transcrição. Sintéticos ficam rotulados como tal.
3. A partição `TEST` é selada: roda uma vez por finalista, com `--final-confirmation`, depois de pré-registro.
4. Cada rodada grava numa pasta nova em `runs/`; nunca sobrescreva uma rodada.
5. Nenhum treinamento sem dataset autorizado e protocolo aprovado. Nenhum download de modelo sem autorização.
6. Todo número publicado cita dataset (manifest + hash), condições, comando, versão do código e dos pesos.

## Documentos relacionados

- `docs/research/R-001-licoes-do-legado.md` — o que o projeto anterior mediu e errou.
- `docs/research/R-002-candidatos-motores.md` — candidatos e shortlist por subsistema.
