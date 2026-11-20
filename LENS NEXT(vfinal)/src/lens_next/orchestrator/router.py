"""Roteador de capacidades (router/1) — a automação do LENS NEXT.

O usuário nunca escolhe OCR, HTR, OMR ou matemática. O roteador:
1. parte da capacidade base `printed_ocr` (texto impresso é o conteúdo padrão de documentos);
2. adiciona capacidades indicadas por detectores com sinal `detected`;
3. escolhe, para cada capacidade, o motor instalado de maior prioridade;
4. atribui a cada decisão as regiões em que aquele motor deve atuar;
5. registra como limitação toda capacidade necessária sem motor, toda capacidade sem região e todo
   detector indisponível.

Não executa motores indiscriminadamente: somente as capacidades necessárias entram no plano, e cada
motor atua apenas nas regiões atribuídas. Uma capacidade com motor instalado mas sem região fica em
`no_region` — jamais é promovida a varredura da página inteira.
"""

from __future__ import annotations

from ..capabilities import CAPABILITY_NAMES
from ..contracts import Region, RoutingDecision, RoutingPlan, RoutingSignal
from ..recognition import EngineRegistry
from ..system.hardware import HardwareInfo
from .detectors import DETECTORS

ROUTER_VERSION = "router/1"
BASE_CAPABILITY = "printed_ocr"


def _choose_device(preference: str, devices: tuple[str, ...], hardware: HardwareInfo) -> tuple[str, str]:
    gpu_ready = "gpu" in devices and hardware.gpu_execution_available
    if preference == "gpu":
        if gpu_ready:
            return "gpu", "GPU solicitada nas configurações e suportada pelo motor."
        return "cpu", "GPU solicitada, mas nenhum motor instalado tem execução em GPU validada; usando CPU."
    if preference == "cpu":
        return "cpu", "CPU definida nas configurações."
    if gpu_ready:
        return "gpu", "Seleção automática: GPU compatível disponível."
    reason = "Seleção automática: o motor instalado executa em CPU (ONNX Runtime CPU)."
    if hardware.gpus:
        reason += " GPU detectada, mas sem provedor de execução GPU instalado e validado."
    return "cpu", reason


def plan_routing(
    signals: list[RoutingSignal],
    registry: EngineRegistry,
    *,
    device_preference: str,
    hardware: HardwareInfo,
    base_regions: list[Region] | None = None,
) -> RoutingPlan:
    """Monta o plano. `base_regions` são as regiões da capacidade base (uma por página).

    Quando `base_regions` é None o plano não acompanha regiões (modo usado por testes de
    roteamento puro); com a lista presente, toda decisão passa a carregar `region_ids`.
    """
    required: dict[str, str] = {
        BASE_CAPABILITY: "Capacidade base: nenhum detector instalado descarta a presença de texto impresso."
    }
    limitations: list[str] = []
    track_regions = base_regions is not None
    region_ids: dict[str, list[str]] = {}
    if base_regions is not None:
        region_ids[BASE_CAPABILITY] = [region.id for region in base_regions]
    implied = {detector.id: detector.implies_capability for detector in DETECTORS}
    for signal in signals:
        capability = implied.get(signal.detector_id)
        if signal.status == "detected" and capability:
            required.setdefault(capability, f"Sinal positivo do detector: {signal.name}.")
            region_ids.setdefault(capability, []).extend(region.id for region in signal.regions)
        elif signal.status == "unavailable":
            limitations.append(f"Não verificado — {signal.detail}")
        elif signal.status == "failed":
            # Falha de detector não é ausência de conteúdo: a capacidade fica sem verificação.
            limitations.append(f"Não verificado — {signal.name} falhou: {signal.detail}")
        for limitation in signal.limitations:
            limitations.append(f"{signal.name}: {limitation}")

    decisions: list[RoutingDecision] = []
    device, device_reason = "cpu", "Nenhum motor selecionado."
    for capability, reason in required.items():
        engines = registry.installed_for(capability)
        name = CAPABILITY_NAMES.get(capability, capability)
        assigned = region_ids.get(capability, [])
        if engines and track_regions and not assigned:
            engine = engines[0]
            decisions.append(RoutingDecision(
                capability=capability, capability_name=name, required_because=reason,
                engine_id=engine.info.id, status="no_region", region_ids=[],
                detail=(f"{engine.info.name} está instalado, mas nenhuma região foi delimitada para esta "
                        f"capacidade. O motor não foi executado: submeter a página inteira seria varredura "
                        f"indiscriminada."),
            ))
            limitations.append(f"{name}: motor instalado, mas nenhuma região delimitada; não executado.")
        elif engines:
            engine = engines[0]
            if capability == BASE_CAPABILITY:
                device, device_reason = _choose_device(device_preference, engine.info.devices, hardware)
            maturity = "provisório (não promovido)" if engine.info.maturity != "approved" else "aprovado"
            decisions.append(RoutingDecision(
                capability=capability, capability_name=name, required_because=reason,
                engine_id=engine.info.id, status="selected", region_ids=assigned,
                detail=f"{engine.info.name} — {maturity}.",
            ))
        else:
            decisions.append(RoutingDecision(
                capability=capability, capability_name=name, required_because=reason,
                engine_id=None, status="no_engine",
                detail="Capacidade necessária, mas nenhum motor instalado. Conteúdo correspondente não foi reconhecido.",
            ))
            limitations.append(f"{name}: necessária, mas sem motor instalado.")
    return RoutingPlan(
        router_version=ROUTER_VERSION,
        signals=signals,
        decisions=decisions,
        limitations=limitations,
        device=device,
        device_reason=device_reason,
    )
