# LAB · PP-OCRv5 multiescrita — triagem, diagnóstico e paridade

Ferramentas de medição do motor `ppocrv5-mobile` **pelo mesmo caminho do produto**: preparo de página → motor →
layout. O LAB não instala nada. Tudo roda no venv da aplicação; só a paridade usa o runtime Paddle da Fase 7 — hoje bloqueada pela regra de runtime único (docs/engineering/python-runtime.md).
Saídas brutas vão para `.lab_runtime/` (fora do Git); relatórios versionados vão para `reports/ppocrv5/<run-id>/`.

## Conjunto sintético (ground truth verificável por construção)

`texts.py` define as frases; o GT é exatamente a string renderizada. `render_set.py` renderiza com Chrome/Edge
headless e perfil temporário isolado, com fontes do Windows e shaping completo (árabe, índicas, tailandês). Gera duas
variantes por imagem: `clean` e `photo` (perspectiva, rotação ±2,5°, iluminação irregular, desfoque, ruído, JPEG 55).

| Partição | Uso | Estado |
|---|---|---|
| A | Calibração dos limiares do roteador | Desenvolvimento |
| B | Primeira triagem (2026-11-04); depois de vista, usada no diagnóstico do roteador | Desenvolvimento |
| C | **Confirmação**: frases novas, escritas depois da correção; medida uma única vez | Avaliação |

**Isto é triagem sintética, não validação com documentos reais** (protocolo `lnx-bench-1`, `lab/PROTOCOLO_BENCHMARK.md`).

## Comandos (Windows, PowerShell, na raiz do projeto)

```powershell
$py  = "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe"
$pad = "C:\Users\sandr\LENS_ZERO_runtime\venv-paddle312\Scripts\python.exe"   # só para a paridade
$env:PYTHONIOENCODING = "utf-8"

# conjuntos
& $py -X utf8 lab/ppocrv5/render_set.py --out .lab_runtime/ppocrv5_set --splits A B
& $py -X utf8 lab/ppocrv5/render_set.py --out .lab_runtime/ppocrv5_set_C --splits C

# triagem: auto (produto) · manual (reconhecedor certo forçado) · v6 (motor anterior)
& $py -X utf8 lab/ppocrv5/eval_cli.py --set .lab_runtime/ppocrv5_set --out .lab_runtime/ppocrv5_runs/<id> --modes auto --split dev
& $py -X utf8 lab/ppocrv5/eval_cli.py --set .lab_runtime/ppocrv5_set_C --out reports/ppocrv5/<id> --modes auto manual v6 --split C

# diagnóstico da sondagem (escores por linha × reconhecedor × orientação × janela)
& $py -X utf8 lab/ppocrv5/diag_probe.py --set .lab_runtime/ppocrv5_set --items th-B1-f2-clean ru-B1-f1-clean

# paridade ONNX (produto) × PaddlePaddle nativo nos mesmos pixels — só pesos nativos já em cache (sem download)
& $py  -X utf8 lab/ppocrv5/parity_cli.py dump --set .lab_runtime/ppocrv5_set --work .lab_runtime/ppocrv5_parity
& $pad -X utf8 lab/ppocrv5/parity_cli.py native --work .lab_runtime/ppocrv5_parity
& $py  -X utf8 lab/ppocrv5/parity_cli.py compare --work .lab_runtime/ppocrv5_parity --out reports/ppocrv5/<id>

# dados reais (corpus manuscrito de 30 fotos; mede transferência/regressão, não impresso)
& $py -X utf8 lab/ppocrv5/corpus_eval.py --corpus corpus --out reports/ppocrv5/<id>/real_corpus

# relatório por escrita/idioma a partir de um results.json (sem refazer OCR): CER+IC95, CER por grafema, WER, EM, p50/p90/p95
& $py -X utf8 lab/ppocrv5/report_cli.py --results reports/ppocrv5/<id>/results.json --out reports/ppocrv5/<id>/report

# custo de execução: carga a frio, RSS (pico), latência p50/p90/p95, vazão; --mode auto|manual
& $py -X utf8 lab/ppocrv5/resource_cli.py --set .lab_runtime/ppocrv5_set_C --variant clean --mode auto --out reports/ppocrv5/<id>/auto_clean

# pré-processamento por escrita (só A+B, reconhecedor forçado): original, cinza, autocontraste, CLAHE, Sauvola, Otsu
& $py -X utf8 lab/ppocrv5/degradation_cli.py --set .lab_runtime/ppocrv5_set --out reports/ppocrv5/<id>
```

`--probe-window R` (só no LAB) sobrepõe a janela de sondagem do motor. O valor fica registrado em `meta`.

## Métricas

`lab/metrics.py` (`lnx-bench-1`): CER micro por ponto de código NFC (estrito); exact match por página e por linha;
acerto da escrita por linha (`script_ok`, só no modo auto); status da identificação; latência por página
(`recognize_page`, sem o carregamento a frio). Resultados publicados em
[docs/ai/language-coverage.md](../../docs/ai/language-coverage.md).
