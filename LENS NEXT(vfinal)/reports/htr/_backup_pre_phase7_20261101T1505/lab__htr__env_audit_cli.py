"""Auditoria de compatibilidade do ambiente (Fase 7-A).

Não instala nada. Apenas constata o que existe e grava `phase7_environment_audit.md`.

    python lab/htr/env_audit_cli.py --out reports/htr
"""

from __future__ import annotations

import argparse
import platform
import shutil
import sys
from importlib import metadata, util
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PACOTES = ("paddleocr", "paddlepaddle", "paddlepaddle-gpu", "rapidocr", "onnxruntime",
           "onnxruntime-gpu", "opencv-python-headless", "numpy", "pillow", "torch")


def versao(nome: str) -> str:
    try:
        return metadata.version(nome)
    except metadata.PackageNotFoundError:
        return "ausente"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("reports/htr"))
    args = parser.parse_args()

    linhas = ["# Auditoria de ambiente — Fase 7", "",
              "Gerado por `lab/htr/env_audit_cli.py`. Nenhuma dependência foi instalada ou alterada.",
              "", "## Interpretador", "",
              f"- Executável: `{sys.executable}`",
              f"- Versão: **{platform.python_version()}**",
              f"- Plataforma: {platform.platform()}",
              f"- Dentro de venv: **{'sim' if sys.prefix != sys.base_prefix else 'não'}**", ""]

    linhas += ["## Pacotes", "", "| pacote | versão |", "|---|---|"]
    for pacote in PACOTES:
        linhas.append(f"| `{pacote}` | {versao(pacote)} |")
    linhas.append("")

    # modelos ONNX efetivamente presentes no pacote rapidocr
    linhas += ["## Modelos ONNX presentes (pacote `rapidocr`)", ""]
    if util.find_spec("rapidocr") is None:
        linhas.append("- `rapidocr` não instalado: nenhum modelo ONNX local verificável.")
    else:
        import rapidocr

        modelos = Path(rapidocr.__file__).parent / "models"
        if not modelos.is_dir():
            linhas.append(f"- pasta de modelos não encontrada em `{modelos}`")
        else:
            arquivos = sorted(modelos.glob("*.onnx"))
            if not arquivos:
                linhas.append(f"- `{modelos}` existe, mas sem arquivos .onnx")
            for arquivo in arquivos:
                linhas.append(f"- `{arquivo.name}` — {arquivo.stat().st_size / 1024 / 1024:.1f} MB")
    linhas.append("")

    # hardware
    linhas += ["## Hardware", ""]
    try:
        import psutil

        linhas.append(f"- RAM total: **{psutil.virtual_memory().total / 1024**3:.1f} GB** · "
                      f"disponível: {psutil.virtual_memory().available / 1024**3:.1f} GB")
        linhas.append(f"- Núcleos lógicos: {psutil.cpu_count(logical=True)}")
    except ImportError:
        linhas.append("- `psutil` ausente: memória não verificada")
    linhas.append(f"- `nvidia-smi` no PATH: **{'sim' if shutil.which('nvidia-smi') else 'não'}**")
    if util.find_spec("onnxruntime") is not None:
        import onnxruntime

        linhas.append(f"- Provedores de execução do ONNX Runtime: {onnxruntime.get_available_providers()}")
    linhas.append("")

    # conectividade — decide se os pesos PP-OCRv5 podem ser baixados
    linhas += ["## Conectividade (necessária para baixar pesos PP-OCRv5)", ""]
    import socket

    for host in ("pypi.org", "paddleocr.bj.bcebos.com", "huggingface.co"):
        try:
            socket.getaddrinfo(host, 443)
            estado = "resolve"
        except OSError as exc:
            estado = f"NÃO resolve ({exc.strerror or type(exc).__name__})"
        linhas.append(f"- `{host}`: **{estado}**")
    linhas.append("")

    # veredito de compatibilidade
    linhas += ["## Veredito", ""]
    tem_paddleocr = versao("paddleocr") != "ausente"
    tem_paddle = versao("paddlepaddle") != "ausente" or versao("paddlepaddle-gpu") != "ausente"
    if tem_paddleocr and tem_paddle:
        linhas.append("- **PaddleOCR executável**: os candidatos PP-OCRv5/v6 podem rodar neste ambiente.")
    elif tem_paddleocr:
        linhas.append("- `paddleocr` presente sem `paddlepaddle`: os candidatos ficam `UNAVAILABLE`.")
    else:
        linhas.append("- **PaddleOCR ausente**: os candidatos PP-OCRv5/v6 ficam `UNAVAILABLE`. "
                      "A baseline ONNX atual independe disso.")
    if versao("rapidocr") == "ausente":
        linhas.append("- `rapidocr` ausente: a baseline `ppocr-current` também fica `UNAVAILABLE`.")
    else:
        linhas.append("- `rapidocr` presente: a baseline `ppocr-current` pode rodar.")
    linhas.append("")

    args.out.mkdir(parents=True, exist_ok=True)
    destino = args.out / "phase7_environment_audit.md"
    destino.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print("\n".join(linhas[-8:]))
    print(f"\nrelatório: {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
