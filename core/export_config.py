"""Padrões de exportação (PDF/JPG) compartilhados entre Operação e
Planejador.

Antes cada módulo guardava sua própria cópia desses valores (Modo do PDF,
largura do JPG espelhado, DPI), o que fazia a mesma configuração aparecer
duas vezes em Configurações e podia ficar dessincronizada entre os dois
módulos. Agora é uma única configuração, usada pelos dois."""
from __future__ import annotations

from core.config import read_module_cfg, write_module_cfg

EXPORT_MODULE = "Exportacao"

REPORT_STYLE_CLASSIC = "classic"
REPORT_STYLE_PRISMA = "prisma"
VALID_REPORT_STYLES = {REPORT_STYLE_CLASSIC, REPORT_STYLE_PRISMA}

EXPORT_DEFAULTS: dict = {
    "report_mode_default": "full",
    "mirror_jpg_width_mode": "17",
    "mirror_jpg_width_cm_custom": 17.0,
    "mirror_jpg_dpi": 300,
    # Largura do JPG ROLO (miniatura visual do rolo, ver
    # core/roll_thumbnail.py) — separada da largura do JPG espelhado
    # acima: são dois arquivos diferentes, com finalidades diferentes
    # (achado do usuário, 23/11/2026, antes reaproveitava a largura do
    # espelhado sem que isso fosse uma escolha).
    "thumb_jpg_width_mode": "17",
    "thumb_jpg_width_cm_custom": 17.0,
    # Pasta compartilhada (mesma pra M1/M2/M3) onde os arquivos originais
    # ficam disponíveis por alguns dias/semanas depois de impressos — ver
    # core/roll_thumbnail.py. "" (padrão) desativa a miniatura do rolo:
    # sem essa pasta não há como localizar nenhum arquivo original.
    "artwork_rodar_dir": "",
    # Gera o Gabarito (miniatura visual do rolo) automaticamente toda vez
    # que o rolo é fechado/atualizado (ver core/roll_thumbnail.py) — pedido
    # do usuário (26/11/2026): o operador quis poder desligar essa geração
    # automática (continua existindo um botão em Operação pra gerar o
    # Gabarito manualmente a qualquer momento, mesmo com isso desligado).
    # Só tem efeito com "artwork_rodar_dir" configurada.
    "generate_thumbnail_on_close": True,
    # Largura do Gabarito MOBILE (pedido do usuário, 26/11/2026): uma
    # segunda miniatura, mais estreita/leve, pensada pra abrir bem numa
    # tela de celular — mesmo conteúdo do Gabarito normal (ver
    # core/roll_thumbnail.py), só numa largura menor e num PDF (uma
    # página por item, pedido do usuário, 01/12/2026) em vez de um JPG
    # único. Separada da largura do Gabarito normal (thumb_jpg_width_*)
    # pelo mesmo motivo de sempre: são dois arquivos diferentes, com
    # finalidades diferentes.
    "thumb_mobile_width_mode": "custom",
    "thumb_mobile_width_cm_custom": 9.0,
    # Liga/desliga a geração automática de cada variante "mobile" ao
    # fechar/atualizar o rolo (pedido do usuário, 26/11/2026) — mesmo
    # padrão do Gabarito normal acima: desligar aqui não desativa o
    # recurso, só a geração AUTOMÁTICA; o botão "Gerar Gabarito" em
    # Operação sempre gera as duas variantes (normal e mobile),
    # independente destas opções.
    "generate_mobile_comprovante_on_close": True,
    "generate_mobile_thumbnail_on_close": True,
    # Estilo do comprovante (ver especificação "Prisma"): instalações
    # existentes e novas sempre começam em Clássico — só muda se o usuário
    # escolher Prisma explicitamente em Configurações (read_module_cfg
    # preenche este campo a partir daqui quando ausente do JSON salvo, então
    # uma config antiga sem este campo também cai em Clássico automaticamente).
    "report_style": REPORT_STYLE_CLASSIC,
}


def load_export_cfg() -> dict:
    return read_module_cfg(EXPORT_MODULE, dict(EXPORT_DEFAULTS))


def save_export_cfg(cfg: dict) -> None:
    write_module_cfg(EXPORT_MODULE, cfg)


def report_filename_tag(mode: str, report_style: str) -> str:
    """Sufixo de modo usado no nome dos arquivos de comprovante (PDF e
    JPG) — compartilhado entre Operação e Planejador. Modo completo não
    leva sufixo nenhum (removendo o antigo "_FULL" dos novos arquivos;
    rolos já exportados antes continuam com o nome antigo, intocados).
    Resumido continua marcado com "_SUMMARY".

    `report_style` é aceito só por compatibilidade de assinatura com os
    chamadores (Operação/Planejador) — não entra mais no nome do arquivo
    (pedido explícito do usuário: nunca gerar "_PRISMA" no nome). Clássico
    e Prisma do mesmo rolo/modo geram o mesmo nome; exportar os dois estilos
    pro mesmo rolo sobrescreve o arquivo anterior."""
    parts = []
    if mode != "full":
        parts.append("SUMMARY")
    return "_".join(parts)
