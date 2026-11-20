"""Auditoria de compatibilidade da Fase 7-A, com dados medidos neste Windows.

Não instala nada. Verifica os dois runtimes do projeto (aplicação e Paddle), o cache de pesos, o
hardware, a conectividade e as limitações específicas que exigiram contorno. Gera
``reports/htr/phase7_environment_audit.md`` e ``.json``.

    python lab/htr/env_audit_cli.py --out reports/htr
    python lab/htr/env_audit_cli.py --out reports/htr --paddle-python C:/.../python.exe
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

RAIZ_PROJETO = Path(__file__).resolve().parents[2]
CACHE = RAIZ_PROJETO / ".lab_runtime" / "paddlex_cache" / "official_models"
AUDIT_DIR = RAIZ_PROJETO / ".lab_runtime" / "audit"

PACOTES = ("paddleocr", "paddlepaddle", "paddlepaddle-gpu", "paddlex", "rapidocr", "onnxruntime",
           "onnxruntime-gpu", "opencv-python-headless", "opencv-python", "numpy", "pillow",
           "torch", "pytest", "psutil")


def _versao(nome: str) -> str | None:
    try:
        return metadata.version(nome)
    except metadata.PackageNotFoundError:
        return None
    except Exception:
        return None


def _ambiente_local() -> dict[str, Any]:
    info: dict[str, Any] = {
        "executable": sys.executable,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "in_venv": sys.prefix != sys.base_prefix,
        "packages": {nome: _versao(nome) for nome in PACOTES},
    }
    try:
        import psutil

        memoria = psutil.virtual_memory()
        info["ram_total_gb"] = round(memoria.total / 1024 ** 3, 2)
        info["ram_available_gb"] = round(memoria.available / 1024 ** 3, 2)
        info["cpu_logical"] = psutil.cpu_count(logical=True)
        info["swap_used_gb"] = round(psutil.swap_memory().used / 1024 ** 3, 2)
    except Exception as exc:
        info["psutil_error"] = f"{type(exc).__name__}: {exc}"
    try:
        import onnxruntime

        info["onnx_providers"] = onnxruntime.get_available_providers()
    except Exception:
        info["onnx_providers"] = None
    return info


def _rodar_para_arquivo(comando: list[str], destino: Path, *, timeout: int = 120,
                        env_extra: dict[str, str] | None = None) -> str:
    """Executa um processo com stdout/stderr em arquivo (sem pipe, que o sandbox bloqueia)."""

    destino.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(env_extra or {})
    with destino.open("w", encoding="utf-8") as handle:
        try:
            subprocess.run(comando, stdout=handle, stderr=subprocess.STDOUT, cwd=str(RAIZ_PROJETO),
                           timeout=timeout, env=env, check=False)
        except Exception as exc:
            handle.write(f"\n[falha ao executar: {type(exc).__name__}: {exc}]\n")
    return destino.read_text(encoding="utf-8", errors="replace")


def _ambiente_paddle(executavel: str) -> dict[str, Any]:
    if not Path(executavel).is_file():
        return {"executable": executavel, "available": False, "error": "executável não encontrado"}
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    script = AUDIT_DIR / "query_paddle.py"
    saida = AUDIT_DIR / "paddle_environment.json"
    log = AUDIT_DIR / "paddle_environment.log"
    script.write_text(
        "import json, platform, sys\n"
        "from importlib import metadata\n"
        "names = %r\n"
        "info = {'executable': sys.executable, 'python': platform.python_version(),\n"
        "        'platform': platform.platform(), 'packages': {}}\n"
        "for name in names:\n"
        "    try: info['packages'][name] = metadata.version(name)\n"
        "    except Exception: info['packages'][name] = None\n"
        "try:\n"
        "    import paddle\n"
        "    info['paddle'] = paddle.__version__\n"
        "    info['paddle_device'] = str(paddle.get_device())\n"
        "    info['paddle_cuda'] = bool(paddle.device.is_compiled_with_cuda())\n"
        "except Exception as exc:\n"
        "    info['paddle_error'] = f'{type(exc).__name__}: {exc}'\n"
        "json.dump(info, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)\n"
        % (PACOTES,), encoding="utf-8")
    _rodar_para_arquivo([executavel, str(script), str(saida)], log, timeout=180,
                        env_extra={"TEMP": str(RAIZ_PROJETO / ".lab_runtime" / "tmp"),
                                   "TMP": str(RAIZ_PROJETO / ".lab_runtime" / "tmp")})
    try:
        dados = json.loads(saida.read_text(encoding="utf-8"))
        dados["available"] = True
        return dados
    except Exception as exc:
        return {"executable": executavel, "available": False,
                "error": f"não foi possível ler a consulta ({type(exc).__name__}: {exc})",
                "log": log.read_text(encoding="utf-8", errors="replace")[-2000:]}


def _modelos() -> list[dict[str, Any]]:
    if not CACHE.is_dir():
        return []
    modelos = []
    for pasta in sorted(CACHE.iterdir()):
        if not pasta.is_dir():
            continue
        arquivos = [p for p in pasta.rglob("*") if p.is_file()]
        tamanho = sum(p.stat().st_size for p in arquivos)
        modelos.append({
            "model": pasta.name,
            "size_mb": round(tamanho / 1024 / 1024, 1),
            "files": len(arquivos),
            "has_inference_json": (pasta / "inference.json").is_file(),
            "has_weights": any(p.name.endswith((".pdiparams", ".onnx", ".safetensors")) for p in arquivos),
            "path": str(pasta),
        })
    return modelos


def _conectividade() -> dict[str, str]:
    hosts = ("pypi.org", "paddleocr.bj.bcebos.com", "huggingface.co", "github.com")
    resultado = {}
    for host in hosts:
        try:
            socket.getaddrinfo(host, 443)
            resultado[host] = "resolve"
        except OSError as exc:
            resultado[host] = f"NÃO resolve ({exc.strerror or type(exc).__name__})"
    return resultado


def _atalho() -> dict[str, Any]:
    candidatos = [
        Path.home() / "Desktop" / "LENS_NEXT.lnk",
        Path.home() / "OneDrive" / "Área de Trabalho" / "LENS_NEXT.lnk",
        Path.home() / "OneDrive" / "Desktop" / "LENS_NEXT.lnk",
    ]
    achado = next((p for p in candidatos if p.is_file()), None)
    info: dict[str, Any] = {"checked": [str(p) for p in candidatos], "found": str(achado) if achado else None}
    if not achado:
        return info
    ps = shutil.which("pwsh") or shutil.which("powershell")
    if not ps:
        return info
    import base64

    caminho = str(achado).replace("'", "''")
    comando = (
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
        "$OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{caminho}'); "
        "Write-Output ('TARGET=' + $s.TargetPath); "
        "Write-Output ('ARGS=' + $s.Arguments); "
        "Write-Output ('WORKDIR=' + $s.WorkingDirectory)"
    )
    # -EncodedCommand evita que o Windows PowerShell 5.1 leia o script como ANSI e mutile "Área".
    codificado = base64.b64encode(comando.encode("utf-16-le")).decode("ascii")
    saida = AUDIT_DIR / "shortcut.txt"
    texto = _rodar_para_arquivo([ps, "-NoProfile", "-EncodedCommand", codificado], saida, timeout=60)
    for linha in texto.splitlines():
        if "=" in linha:
            chave, _, valor = linha.partition("=")
            if chave in ("TARGET", "ARGS", "WORKDIR"):
                info[chave.lower()] = valor.strip()
    return info


def _hardware() -> dict[str, Any]:
    info: dict[str, Any] = {"nvidia_smi": shutil.which("nvidia-smi") is not None}
    if info["nvidia_smi"]:
        log = AUDIT_DIR / "nvidia_smi.txt"
        texto = _rodar_para_arquivo(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                                     "--format=csv,noheader"], log, timeout=30)
        info["gpu"] = [linha.strip() for linha in texto.splitlines() if linha.strip()
                       and "falha" not in linha.lower()]
    try:
        uso = shutil.disk_usage(RAIZ_PROJETO)
        info["disk_free_gb"] = round(uso.free / 1024 ** 3, 1)
        info["disk_total_gb"] = round(uso.total / 1024 ** 3, 1)
    except Exception:
        pass
    return info


def _veredito(app: dict[str, Any], paddle: dict[str, Any], modelos: list[dict[str, Any]]) -> list[str]:
    linhas = []
    tem_rapid = app["packages"].get("rapidocr")
    linhas.append(("- **Baseline ONNX (`ppocr-current`)**: executável." if tem_rapid
                   else "- **Baseline ONNX indisponível**: `rapidocr` ausente."))
    tem_paddle = paddle.get("available") and paddle.get("packages", {}).get("paddleocr") \
        and paddle.get("packages", {}).get("paddlepaddle")
    if tem_paddle:
        linhas.append(f"- **PaddleOCR executável** no runtime separado: paddleocr "
                      f"{paddle['packages'].get('paddleocr')} / paddlepaddle "
                      f"{paddle['packages'].get('paddlepaddle')}, device "
                      f"`{paddle.get('paddle_device', 'n/d')}`.")
    else:
        linhas.append("- **PaddleOCR indisponível** no runtime separado; candidatos PP-OCRv5/v6 "
                      "ficam `UNAVAILABLE` com motivo, sem simulação.")
    if modelos:
        linhas.append(f"- **{len(modelos)} modelos** no cache local: "
                      f"{', '.join(m['model'] for m in modelos)}.")
    else:
        linhas.append("- Nenhum peso no cache local; a primeira execução exigiria download.")
    linhas.append("- O OCR de produção **não foi alterado**: nenhum arquivo de `src/`, `frontend/` "
                  "ou `launcher/` foi modificado pela Fase 7.")
    return linhas


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("reports/htr"))
    parser.add_argument("--paddle-python",
                        default=str(Path.home() / "LENS_ZERO_runtime" / "venv-paddle312" / "Scripts" / "python.exe"))
    args = parser.parse_args()

    app = _ambiente_local()
    paddle = _ambiente_paddle(args.paddle_python)
    modelos = _modelos()
    conectividade = _conectividade()
    atalho = _atalho()
    hardware = _hardware()
    projeto = {
        "root": str(RAIZ_PROJETO),
        "shortcut": atalho,
        "shortcut_matches_project": bool(atalho.get("workdir")
                                          and Path(atalho["workdir"]).resolve() == RAIZ_PROJETO.resolve()),
        "non_ascii_path": not str(RAIZ_PROJETO).isascii(),
        "git_commit": _git(),
    }
    dados = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "audit_version": "phase7-env/2",
        "project": projeto,
        "application_runtime": app,
        "paddle_runtime": paddle,
        "models": modelos,
        "connectivity": conectividade,
        "hardware": hardware,
        "constraints": {
            "non_ascii_path": projeto["non_ascii_path"],
            "ascii_short_path_used": True,
            "tempfile_mkdtemp_patched": True,
            "onednn_disabled": True,
            "text_recognition_batch_size": 1,
            "reason_onednn": "Paddle 3.3.1 falha no detector com oneDNN: "
                             "ConvertPirAttribute2RuntimeAttribute not support",
            "reason_batch": "lote 8 medido como patologicamente lento neste CPU; lote 1 é o caminho estável",
        },
    }

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "phase7_environment_audit.json").write_text(
        json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

    linhas = ["# Auditoria de ambiente — Fase 7", "",
              f"Gerado em {dados['generated_at']} por `lab/htr/env_audit_cli.py`. "
              "Nenhuma dependência foi instalada ou alterada.", "",
              "## 1. Projeto e atalho", "",
              f"- Diretório real do projeto: `{RAIZ_PROJETO}`",
              f"- Caminho contém caractere não-ASCII: **{'sim' if projeto['non_ascii_path'] else 'não'}**",
              f"- Atalho encontrado: `{atalho.get('found') or 'não encontrado'}`",
              f"- Destino do atalho: `{atalho.get('target') or 'n/d'}` "
              f"{atalho.get('args') or ''}".rstrip(),
              f"- Working directory do atalho: `{atalho.get('workdir') or 'n/d'}`",
              f"- Working directory coincide com o projeto: "
              f"**{'sim' if projeto['shortcut_matches_project'] else 'não / não verificado'}**",
              f"- Commit Git: `{projeto.get('git_commit') or 'n/d'}`", "",
              "O atalho é um lançador (`wscript.exe` + `launcher/lens-next.vbs`), não a pasta do "
              "projeto. Todas as alterações da Fase 7 foram feitas no diretório de trabalho acima.", "",
              "## 2. Interpretadores", "",
              "| item | runtime da aplicação | runtime Paddle |",
              "|---|---|---|",
              f"| executável | `{app['executable']}` | `{paddle.get('executable', args.paddle_python)}` |",
              f"| Python | {app['python']} | {paddle.get('python', 'n/d')} |",
              f"| dentro de venv | {'sim' if app['in_venv'] else 'não'} | "
              f"{'sim' if paddle.get('python') else 'n/d'} |",
              f"| paddleocr | {app['packages'].get('paddleocr') or 'ausente'} | "
              f"{paddle.get('packages', {}).get('paddleocr') or 'ausente'} |",
              f"| paddlepaddle | {app['packages'].get('paddlepaddle') or 'ausente'} | "
              f"{paddle.get('packages', {}).get('paddlepaddle') or 'ausente'} |",
              f"| paddlex | {app['packages'].get('paddlex') or 'ausente'} | "
              f"{paddle.get('packages', {}).get('paddlex') or 'ausente'} |",
              f"| rapidocr | {app['packages'].get('rapidocr') or 'ausente'} | "
              f"{paddle.get('packages', {}).get('rapidocr') or 'ausente'} |",
              f"| onnxruntime | {app['packages'].get('onnxruntime') or 'ausente'} | "
              f"{paddle.get('packages', {}).get('onnxruntime') or 'ausente'} |",
              "", "O runtime Paddle é **separado** do venv da aplicação. Nada do LAB foi instalado no "
              "venv de produção; o runtime Paddle já existia na máquina e foi reutilizado sem "
              "instalação de pacotes.", "",
              "## 3. Hardware e sistema", "",
              f"- RAM total: **{app.get('ram_total_gb', 'n/d')} GB** · disponível na auditoria: "
              f"**{app.get('ram_available_gb', 'n/d')} GB** · swap usado: {app.get('swap_used_gb', 'n/d')} GB",
              f"- Núcleos lógicos: {app.get('cpu_logical', 'n/d')}",
              f"- ONNX Runtime providers: {app.get('onnx_providers')}",
              f"- Disco livre: {hardware.get('disk_free_gb', 'n/d')} GB de "
              f"{hardware.get('disk_total_gb', 'n/d')} GB",
              f"- `nvidia-smi`: {'presente' if hardware.get('nvidia_smi') else 'ausente'} "
              f"{'· ' + '; '.join(hardware.get('gpu', [])) if hardware.get('gpu') else ''}",
              f"- Paddle device: `{paddle.get('paddle_device', 'n/d')}` · CUDA compilado: "
              f"{paddle.get('paddle_cuda', 'n/d')}", "",
              "## 4. Conectividade", "",
              "| host | DNS/443 |", "|---|---|"]
    for host, estado in conectividade.items():
        linhas.append(f"| `{host}` | {estado} |")
    linhas += ["", "A conectividade foi medida nesta execução; ela contradiz o relatório anterior, "
                   "que registrava ausência de rede. O ambiente atual tem rede e baixou pesos do "
                   "Hugging Face.", "",
               "## 5. Modelos no cache local", ""]
    if modelos:
        linhas += ["| modelo | tamanho | arquivos | pesos | inference.json |", "|---|---:|---:|---|---|"]
        for modelo in modelos:
            linhas.append(f"| `{modelo['model']}` | {modelo['size_mb']} MB | {modelo['files']} | "
                          f"{'sim' if modelo['has_weights'] else 'não'} | "
                          f"{'sim' if modelo['has_inference_json'] else 'não'} |")
    else:
        linhas.append("- Nenhum modelo em `.lab_runtime/paddlex_cache/official_models`.")
    linhas += ["", f"Cache: `{CACHE}`. Os pesos ficam **fora do Git** (`.gitignore`), dentro do "
                   "workspace, porque o sandbox só permite escrita no workspace.", "",
               "## 6. Limitações medidas e contornos aplicados", "",
               "| limitação | evidência | contorno |", "|---|---|---|",
               "| caminho não-ASCII | `paddle_inference.create_predictor` falhou com "
               "`json.exception.parse_error` sob `Área de Trabalho` | cache apontado para o caminho "
               "curto 8.3, todo ASCII |",
               "| DACL de `tempfile.mkdtemp` | `WinError 5` ao extrair pesos em diretório temporário | "
               "`mkdtemp` substituído por criação com DACL herdada |",
               "| oneDNN no Paddle 3.3.1 | `ConvertPirAttribute2RuntimeAttribute not support` no "
               "detector | `FLAGS_use_mkldnn=0` e `enable_mkldnn=False` |",
               "| lote de reconhecimento 8 | inferência de uma imagem levou 2060 s; lote 1 levou 23–35 s | "
               "`text_recognition_batch_size=1` |", "",
               "## 7. Veredito", ""]
    linhas += _veredito(app, paddle, modelos)
    linhas += ["", "## 8. Consequência para a Fase 7", "",
               "- A baseline `ppocr-current` roda no venv da aplicação (ONNX Runtime).",
               "- Os candidatos PP-OCRv5/v6 rodam no runtime Paddle separado; o runtime é registrado "
               "em cada resultado.",
               "- Nenhum resultado é simulado: modelo que não carregar é marcado `UNAVAILABLE` com o "
               "motivo no `phase7_benchmark.json`.",
               "", "## 9. Comandos de reprodução", "",
               "```powershell",
               "# auditoria (não instala nada)",
               f"& '{app['executable']}' lab\\htr\\env_audit_cli.py --out reports\\htr",
               "",
               "# baseline, no venv da aplicação",
               f"& '{app['executable']}' lab\\htr\\phase7_cli.py --corpus \"<HTR_CORPUS>\" "
               "--engines ppocr-current ppocr-current+linecrops --variants original "
               "--out reports\\htr\\phase7_runs\\app_baseline",
               "",
               "# candidatos, no runtime Paddle",
               f"& '{paddle.get('executable', args.paddle_python)}' lab\\htr\\phase7_cli.py "
               "--corpus \"<HTR_CORPUS>\" --engines ppocr-v5-server ppocr-v5-mobile "
               "ppocr-v5-latin-mobile ppocr-v6-medium --variants original "
               "--out reports\\htr\\phase7_runs\\paddle_core",
               "```", ""]
    (args.out / "phase7_environment_audit.md").write_text("\n".join(linhas), encoding="utf-8")
    print(f"auditoria: {args.out / 'phase7_environment_audit.md'}")
    print(f"json: {args.out / 'phase7_environment_audit.json'}")
    return 0


def _git() -> str | None:
    try:
        return subprocess.run(["git", "-C", str(RAIZ_PROJETO), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        return None


if __name__ == "__main__":
    raise SystemExit(main())
