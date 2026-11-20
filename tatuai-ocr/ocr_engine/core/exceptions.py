"""Erros previsíveis do motor OCR. Nenhum except silencioso."""


class OCREngineError(Exception):
    """Erro de domínio do TATUAI OCR."""


class IngestionError(OCREngineError):
    """Falha ao carregar ou validar o documento de entrada."""


class UnsupportedFormatError(IngestionError):
    """Formato de arquivo não suportado."""


class RecognitionError(OCREngineError):
    """Falha no motor de reconhecimento."""


class PreprocessingError(OCREngineError):
    """Falha em uma variante de pré-processamento."""


class ConfigurationError(OCREngineError):
    """Configuração inválida."""
