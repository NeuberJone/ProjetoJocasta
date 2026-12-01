# core/sizes.py
"""Cadastro de tamanhos usados pelo bloco "Tamanho + tipo de peça" dos
padrões de impressão (ver core/print_pattern.py, KIND_SIZE_PIECE) — pedido
do usuário (24/11/2026): pedidos "peça a peça" (ao contrário do "pedido
corrido", que já tinha regra própria) nomeiam o arquivo como
"<nome do pedido> - <tamanho> <tipo> [X<quantidade>]", ex.:
"7 Encontro com Primos - G REG X50" (50 regatas tamanho G do pedido "7
Encontro com Primos"). O TAMANHO varia por cliente (PP/P/M/G/GG/GG1/GG2/XG,
numeração infantil, etc.) — em vez de uma lista fixa no código, um cadastro
próprio (igual ao que o usuário já usa em outro sistema, "moldmotor"), pra
ele cadastrar/editar os tamanhos que usa sem precisar de código novo.

Nenhum tamanho vem pré-cadastrado: fica vazio até o usuário cadastrar os
seus em Configurações (mesmo critério de "nunca inventar/adivinhar um
cadastro" já usado em core/fabrics.py — um tecido/tamanho só é reconhecido
se tiver sido cadastrado de verdade)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import List

from core.json_store import ConfigurationWriteError, read_json_config, require, write_json_config
from core.logging_config import get_logger, log_exception

_logger = get_logger(__name__)


def _sizes_store_path() -> Path:
    appdata = Path(os.environ.get("APPDATA") or str(Path.home()))
    base = appdata / "Nexor"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log_exception(_logger, "Sizes configuration directory unavailable", exc)
        raise ConfigurationWriteError(base / "sizes.json", "Não foi possível acessar a pasta de tamanhos.") from exc
    return base / "sizes.json"


def _validate_sizes(raw: object, path: Path) -> None:
    require(isinstance(raw, dict), path, "$", "Esperado um objeto de cadastro de tamanhos.")
    sizes = raw.get("sizes", [])
    require(isinstance(sizes, list), path, "sizes", "Esperada uma lista de tamanhos.")
    for i, item in enumerate(sizes):
        require(isinstance(item, str), path, f"sizes[{i}]", "Esperado texto.")


def _dedupe(sizes: List[str]) -> List[str]:
    out: List[str] = []
    for s in sizes:
        s = str(s or "").strip()
        if s and s not in out:
            out.append(s)
    return out


def load_sizes() -> List[str]:
    p = _sizes_store_path()
    raw = read_json_config(p, {"sizes": []}, validator=_validate_sizes)
    return _dedupe(raw.get("sizes", []))


def save_sizes(sizes: List[str]) -> None:
    p = _sizes_store_path()
    write_json_config(p, {"sizes": _dedupe(sizes)}, validator=_validate_sizes)


def known_size_names() -> List[str]:
    """Tamanhos cadastrados — usado pelo compilador do bloco "Tamanho + tipo
    de peça" (core/print_pattern.py) para montar a alternância regex a
    partir do cadastro atual, sem acoplar core/print_types/print_pattern a
    uma tela específica."""
    return load_sizes()


__all__ = ["load_sizes", "save_sizes", "known_size_names"]
