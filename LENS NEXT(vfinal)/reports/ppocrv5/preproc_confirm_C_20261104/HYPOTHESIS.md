# Hipótese pré-registrada — Sauvola em fotos de árabe e coreano (2026-11-04)

Registrada **antes** de rodar na partição C, a partir do experimento de desenvolvimento
`reports/ppocrv5/preproc_dev_20261104/` (A+B, reconhecedor forçado).

- **Observado em A+B (variante foto):** Sauvola (janela 31, k = 0,2) baixou o CER do árabe de 23,6% para 11,9%
  (10 páginas) e do coreano de 6,2% para 0,8% (3 páginas). Piorou o latino (1,27% → 1,52%, 44 páginas) e o tailandês
  (0,33% → 1,66%). No total, 38 páginas melhoraram e 34 pioraram.
- **H1:** na partição C, variante foto, reconhecedor forçado, Sauvola reduz o CER micro do árabe (8 páginas) e do
  coreano (2 páginas) em relação ao original.
- **Guarda H2:** no latino (variante foto, partição C), Sauvola não aumenta o CER micro em mais de 0,5 p.p.
- **Regra:** resultado medido uma única vez. Mesmo com H1 e H2 confirmadas, nada muda no produto nesta etapa: a
  amostra é pequena, a degradação "foto" é sintética e aplicar por escrita exige identificar a escrita antes do
  pré-processamento (segunda passada). A confirmação só autoriza um experimento com fotos reais.
