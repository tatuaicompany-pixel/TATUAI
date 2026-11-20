"""Detecção de hardware para seleção de dispositivo e diagnóstico.

Somente leitura: registro do Windows (nome da CPU e adaptadores de vídeo), psutil (RAM) e
`nvidia-smi` (VRAM NVIDIA), quando presente. Nenhuma configuração do sistema é alterada.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass, field

import psutil

_GPU_PROVIDERS = ("CUDAExecutionProvider", "DmlExecutionProvider", "TensorrtExecutionProvider", "OpenVINOExecutionProvider")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class GpuInfo:
    name: str
    vendor: str
    vram_total_mb: int | None = None
    vram_used_mb: int | None = None


@dataclass
class HardwareInfo:
    cpu_name: str
    logical_cores: int
    ram_total_mb: int
    os: str
    python: str
    gpus: list[GpuInfo] = field(default_factory=list)
    onnx_providers: list[str] = field(default_factory=list)

    @property
    def gpu_execution_available(self) -> bool:
        return any(provider in _GPU_PROVIDERS for provider in self.onnx_providers)


def _cpu_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or "desconhecido"


def _windows_display_adapters() -> list[str]:
    if sys.platform != "win32":
        return []
    import winreg

    names: list[str] = []
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            index = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, index)
                except OSError:
                    break
                index += 1
                if not sub.isdigit():
                    continue
                try:
                    with winreg.OpenKey(root, sub) as key:
                        names.append(str(winreg.QueryValueEx(key, "DriverDesc")[0]))
                except OSError:
                    continue
    except OSError:
        return []
    return sorted(set(names))


def _nvidia_query() -> list[GpuInfo]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        output = subprocess.run(
            [exe, "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, creationflags=_NO_WINDOW,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    gpus = []
    for row in output.strip().splitlines():
        parts = [part.strip() for part in row.split(",")]
        if len(parts) == 3:
            try:
                gpus.append(GpuInfo(parts[0], "NVIDIA", int(float(parts[1])), int(float(parts[2]))))
            except ValueError:
                gpus.append(GpuInfo(parts[0], "NVIDIA"))
    return gpus


def _onnx_providers() -> list[str]:
    try:
        import onnxruntime

        return list(onnxruntime.get_available_providers())
    except ImportError:
        return []


def detect_hardware() -> HardwareInfo:
    gpus = _nvidia_query()
    nvidia_names = {gpu.name for gpu in gpus}
    for adapter in _windows_display_adapters():
        if adapter in nvidia_names or any(adapter.endswith(name) for name in nvidia_names):
            continue
        vendor = "Intel" if "intel" in adapter.lower() else "NVIDIA" if "nvidia" in adapter.lower() else "AMD" if "amd" in adapter.lower() or "radeon" in adapter.lower() else "outro"
        if vendor == "NVIDIA" and gpus:
            continue
        gpus.append(GpuInfo(adapter, vendor))
    return HardwareInfo(
        cpu_name=_cpu_name(),
        logical_cores=os.cpu_count() or 1,
        ram_total_mb=int(psutil.virtual_memory().total / 1_048_576),
        os=f"{platform.system()} {platform.release()} ({platform.version()})",
        python=platform.python_version(),
        gpus=gpus,
        onnx_providers=_onnx_providers(),
    )


def memory_snapshot() -> dict[str, int | None]:
    process = psutil.Process()
    vm = psutil.virtual_memory()
    vram_used = None
    for gpu in _nvidia_query():
        vram_used = (vram_used or 0) + (gpu.vram_used_mb or 0)
    return {
        "process_rss_mb": int(process.memory_info().rss / 1_048_576),
        "system_available_mb": int(vm.available / 1_048_576),
        "system_total_mb": int(vm.total / 1_048_576),
        "nvidia_vram_used_mb": vram_used,
    }
