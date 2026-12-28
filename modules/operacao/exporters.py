from __future__ import annotations

import io
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from typing import List

from core.export_config import REPORT_STYLE_MINT, REPORT_STYLE_PRISMA, load_export_cfg
from core.format import fmt_m
from core.mint_report import render_mint_report_body
from core.order_vendor_resolution import guess_vendor_name_for_pedido
from core.pdf_text import wrap_pdf_text as _wrap_text
from core.printlogs_db import is_test_roll_name
from core.prisma_report import (
    PrismaFabricRow,
    PrismaFileRow,
    PrismaPedidoRow,
    PrismaReportData,
    render_prisma_report_body,
)
from core.station import load_station_operator
from .models import Block, PedidoSummary
from .print_check import observacao_with_warning

try:
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
except Exception:
    canvas = None
    A4 = None

# Largura fixa do PDF Mint (normal, contínuo e pré-visualização) — nunca
# a largura A4 (21 cm) usada por Clássico/Prisma. 8,5 cm (pedido do
# usuário, 23/12/2026: "pode ser ainda mais estreito, mais ou menos
# metade do que é atualmente" — ajuste sobre os 17 cm da especificação
# original do tema, Referencia/Mint-Nexor.zip, LEIA-ME.txt: "mesma
# largura de 17 cm", pedido anterior do mesmo dia ao ver o Mint sair na
# largura A4 em vez de estreito como a referência visual,
# Referencia/Rolo.jpg). Só a largura muda: a altura continua A4
# (paginado) no comprovante normal e dinâmica (2 passadas, igual ao
# resto do app) no contínuo/mobile/pré-visualização.
MINT_PAGE_WIDTH = 8.5 / 2.54 * 72.0

try:
    import fitz  # PyMuPDF
    _HAS_PYMUPDF = True
except Exception:
    fitz = None
    _HAS_PYMUPDF = False

try:
    from PIL import Image
    _HAS_PIL = True
except Exception:
    Image = None
    _HAS_PIL = False


def _cm_to_px(cm: float, dpi: int) -> int:
    return max(1, int(round((float(cm) / 2.54) * int(dpi))))


# Vermelho (pedido do usuário, 23/11/2026) pra destacar ESPAÇO, avisos de
# impressão incompleta e observações na tabela detalhada — mesmo tom já
# usado em _pdf_draw_header pro aviso de "ROLO DE TESTE" e em
# core/prisma_report.py:_SPACE_TEXT/_OBSERVACAO_TEXT, nunca um vermelho
# novo e ligeiramente diferente pro mesmo tipo de destaque.
_WARN_RED = (0.75, 0.0, 0.0)


_ROTATION_TRANSPOSE = {
    0: None,
    90: "ROTATE_90",
    180: "ROTATE_180",
    270: "ROTATE_270",
}


def _apply_rotation(img, rotation: int):
    """Gira o JPG final em múltiplos de 90° (sem reamostragem, já que é
    sempre reta) — usado pra casar com a orientação que a impressora espera
    receber o arquivo, configurável em Configurações."""
    rotation = int(rotation) % 360
    transpose_name = _ROTATION_TRANSPOSE.get(rotation)
    if transpose_name is None:
        return img
    return img.transpose(getattr(Image, transpose_name))


def pdf_first_page_to_jpg_scaled(
    pdf_path: str | Path,
    jpg_path: str | Path,
    *,
    target_width_cm: float,
    dpi: int = 300,
    quality: int = 95,
    rotation: int = 0,
) -> None:
    """
    Renderiza a 1ª página do PDF em JPG com largura física alvo (cm).

    - Gera pixels suficientes para bater a largura em cm no DPI informado
    - Salva o JPG com metadata dpi=(dpi, dpi) para impressão no tamanho correto
    - `rotation` (0/90/180/270) gira o resultado final, pra casar com a
      orientação que a impressora espera receber o arquivo
    """
    if not _HAS_PYMUPDF or fitz is None:
        raise RuntimeError("PyMuPDF não instalado. Instale: pip install pymupdf")

    if not _HAS_PIL or Image is None:
        raise RuntimeError("Pillow não instalado. Instale: pip install pillow")

    if target_width_cm <= 0:
        raise ValueError("target_width_cm deve ser > 0")

    if dpi <= 0:
        raise ValueError("dpi deve ser > 0")

    pdf_path = str(pdf_path)
    jpg_path = str(jpg_path)

    target_width_px = _cm_to_px(target_width_cm, dpi)

    doc = fitz.open(pdf_path)
    try:
        page = doc.load_page(0)
        page_width_pt = float(page.rect.width)
        if page_width_pt <= 0:
            raise RuntimeError("Página inválida para renderizar.")

        zoom = target_width_px / page_width_pt
        mat = fitz.Matrix(zoom, zoom)

        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        img = _apply_rotation(img, rotation)
        img.save(jpg_path, "JPEG", dpi=(dpi, dpi), quality=int(quality))
    finally:
        doc.close()


def pdf_all_pages_to_jpg_scaled(
    pdf_path: str | Path,
    jpg_path: str | Path,
    *,
    target_width_cm: float,
    dpi: int = 300,
    quality: int = 95,
    page_gap_px: int = 0,
    rotation: int = 0,
) -> None:
    """
    Como pdf_first_page_to_jpg_scaled, mas concatena TODAS as páginas do PDF
    verticalmente num único JPG contínuo, em vez de só renderizar a 1ª página
    (útil quando o PDF tem mais de uma página, ex.: modo Completo).

    `rotation` (0/90/180/270) gira o JPG final já combinado.
    """
    if not _HAS_PYMUPDF or fitz is None:
        raise RuntimeError("PyMuPDF não instalado. Instale: pip install pymupdf")

    if not _HAS_PIL or Image is None:
        raise RuntimeError("Pillow não instalado. Instale: pip install pillow")

    if target_width_cm <= 0:
        raise ValueError("target_width_cm deve ser > 0")

    if dpi <= 0:
        raise ValueError("dpi deve ser > 0")

    pdf_path = str(pdf_path)
    jpg_path = str(jpg_path)

    target_width_px = _cm_to_px(target_width_cm, dpi)

    doc = fitz.open(pdf_path)
    try:
        if doc.page_count == 0:
            raise RuntimeError("PDF sem páginas para renderizar.")

        page0_width_pt = float(doc.load_page(0).rect.width)
        if page0_width_pt <= 0:
            raise RuntimeError("Página inválida para renderizar.")

        zoom = target_width_px / page0_width_pt
        mat = fitz.Matrix(zoom, zoom)

        page_images = []
        for i in range(doc.page_count):
            pix = doc.load_page(i).get_pixmap(matrix=mat, alpha=False)
            page_images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))

        if len(page_images) == 1:
            combined = page_images[0]
        else:
            total_width = max(im.width for im in page_images)
            total_height = sum(im.height for im in page_images) + page_gap_px * (len(page_images) - 1)
            combined = Image.new("RGB", (total_width, total_height), "white")
            y = 0
            for im in page_images:
                combined.paste(im, (0, y))
                y += im.height + page_gap_px

        combined = _apply_rotation(combined, rotation)
        combined.save(jpg_path, "JPEG", dpi=(dpi, dpi), quality=int(quality))
    finally:
        doc.close()


def mirror_and_normal_to_jpg_scaled(
    normal_pdf_path: str | Path,
    mirror_pdf_path: str | Path,
    jpg_path: str | Path,
    *,
    target_width_cm: float,
    dpi: int = 300,
    quality: int = 95,
    col_gap_px: int = 0,
    row_gap_px: int = 0,
    rotation: int = 0,
) -> None:
    """
    Gera um único JPG com o PDF espelhado à esquerda e o normal (não
    espelhado) à direita, lado a lado, para cada página — e empilha os pares
    verticalmente quando o PDF tem mais de uma página. Usado quando a
    pasta/arquivo da impressora está configurado (único arquivo que ela
    recebe, então precisa trazer as duas versões).

    `rotation` (0/90/180/270) gira o JPG final já combinado.
    """
    if not _HAS_PYMUPDF or fitz is None:
        raise RuntimeError("PyMuPDF não instalado. Instale: pip install pymupdf")

    if not _HAS_PIL or Image is None:
        raise RuntimeError("Pillow não instalado. Instale: pip install pillow")

    if target_width_cm <= 0:
        raise ValueError("target_width_cm deve ser > 0")

    if dpi <= 0:
        raise ValueError("dpi deve ser > 0")

    jpg_path = str(jpg_path)
    target_width_px = _cm_to_px(target_width_cm, dpi)

    doc_normal = fitz.open(str(normal_pdf_path))
    doc_mirror = fitz.open(str(mirror_pdf_path))
    try:
        page_count = max(doc_normal.page_count, doc_mirror.page_count)
        if page_count == 0:
            raise RuntimeError("PDF sem páginas para renderizar.")

        page0_width_pt = float(
            (doc_normal if doc_normal.page_count else doc_mirror).load_page(0).rect.width
        )
        if page0_width_pt <= 0:
            raise RuntimeError("Página inválida para renderizar.")
        zoom = target_width_px / page0_width_pt
        mat = fitz.Matrix(zoom, zoom)

        row_images = []
        for i in range(page_count):
            im_normal = None
            im_mirror = None
            if i < doc_normal.page_count:
                pix = doc_normal.load_page(i).get_pixmap(matrix=mat, alpha=False)
                im_normal = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            if i < doc_mirror.page_count:
                pix = doc_mirror.load_page(i).get_pixmap(matrix=mat, alpha=False)
                im_mirror = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

            h = max(im.height for im in (im_normal, im_mirror) if im is not None)
            w_normal = im_normal.width if im_normal is not None else target_width_px
            w_mirror = im_mirror.width if im_mirror is not None else target_width_px
            row = Image.new("RGB", (w_mirror + col_gap_px + w_normal, h), "white")
            if im_mirror is not None:
                row.paste(im_mirror, (0, 0))
            if im_normal is not None:
                row.paste(im_normal, (w_mirror + col_gap_px, 0))
            row_images.append(row)

        if len(row_images) == 1:
            combined = row_images[0]
        else:
            total_width = max(im.width for im in row_images)
            total_height = sum(im.height for im in row_images) + row_gap_px * (len(row_images) - 1)
            combined = Image.new("RGB", (total_width, total_height), "white")
            y = 0
            for im in row_images:
                combined.paste(im, (0, y))
                y += im.height + row_gap_px

        combined = _apply_rotation(combined, rotation)
        combined.save(jpg_path, "JPEG", dpi=(dpi, dpi), quality=int(quality))
    finally:
        doc_normal.close()
        doc_mirror.close()


def pdf_first_page_to_jpg_sized(
    pdf_path: str | Path,
    jpg_path: str | Path,
    target_width_cm: float,
    dpi: int = 300,
) -> None:
    """
    Compat wrapper.

    Mantido para não quebrar chamadas antigas, mas delega para
    pdf_first_page_to_jpg_scaled para evitar duplicação de lógica.
    """
    pdf_first_page_to_jpg_scaled(
        pdf_path,
        jpg_path,
        target_width_cm=target_width_cm,
        dpi=dpi,
        quality=95,
    )


def _pdf_need_new_page(y: float, min_y: float = 60, continuous: bool = False) -> bool:
    # `continuous=True` é usado só para o PDF intermediário que gera o JPG
    # (ver export_pdf_continuous) — ali o objetivo é um único "rolo" de
    # página sem quebras, já que a quebra de página normal (cabeçalho
    # repetido + margens) não faz sentido numa imagem contínua.
    if continuous:
        return False
    return y < min_y


def _roll_total_m(blocks: List[Block]) -> float:
    return sum(b.total_m for b in blocks)


def _tipos_label(pedidos: List[PedidoSummary] | None) -> str:
    """Tipos de impressão distintos no rolo (pedido do usuário, 23/11/2026),
    ex.: "REPOSIÇÃO - PEDIDO" — ordem de primeira aparição entre os
    pedidos do rolo, nunca alfabética (evitaria inventar uma prioridade
    entre eles que ninguém pediu)."""
    seen: List[str] = []
    for p in pedidos or []:
        tipo = (p.tipo or "").strip().upper()
        if tipo and tipo not in seen:
            seen.append(tipo)
    return " - ".join(seen)


def _pdf_draw_header(
    c, roll_name: str, machine: str, mode: str, page_w: float, top_y: float, tipos_label: str = "",
) -> float:
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, top_y, f"Ordem do Rolo - {roll_name}")

    # Tipos de impressão distintos no rolo (pedido do usuário, 23/11/2026),
    # logo abaixo do nome do rolo, no mesmo tamanho — ex.: "REPOSIÇÃO - PEDIDO".
    shift = 0
    if tipos_label:
        c.setFont("Helvetica-Bold", 14)
        c.drawString(40, top_y - 18, tipos_label)
        shift += 18

    # Rolo de teste (nome terminado em "_TESTE" — ver core.printlogs_db.
    # TEST_ROLL_SUFFIX): além da marca já estar no próprio nome, repete em
    # destaque (negrito + vermelho) pra nunca passar batido num comprovante
    # impresso — ele não representa produção real.
    if is_test_roll_name(roll_name):
        c.setFont("Helvetica-Bold", 10)
        c.setFillColorRGB(*_WARN_RED)
        c.drawString(40, top_y - 18 - shift, "ROLO DE TESTE — não representa produção real")
        c.setFillColorRGB(0, 0, 0)
        shift += 16

    c.setFont("Helvetica", 10)
    c.drawString(
        40,
        top_y - 18 - shift,
        (
            f"Máquina: {machine}    "
            f"Modo: {'Completo' if mode == 'full' else 'Resumido'}    "
            f"Gerado: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"
        ),
    )

    # "Operador de fechamento" é quem fecha/atualiza o rolo NESTE
    # computador (Configurações → Identificador deste computador) — opcional,
    # some da linha (sem reservar espaço) quando não está cadastrado.
    operator = load_station_operator()
    line_y = top_y - 26 - shift
    if operator:
        c.drawString(40, top_y - 32 - shift, f"Operador de fechamento: {operator}")
        line_y = top_y - 40 - shift

    c.line(40, line_y, page_w - 40, line_y)
    return line_y - 14


def _draw_wrapped_cell(
    c,
    x: float,
    y_top: float,
    lines: List[str],
    font_name: str,
    font_size: int,
    line_h: float,
) -> None:
    c.setFont(font_name, font_size)
    yy = y_top
    for line in lines:
        c.drawString(x, yy, line)
        yy -= line_h


def _pdf_draw_summary_table(
    c,
    blocks: List[Block],
    y: float,
    page_w: float,
    page_h: float,
    roll_name: str,
    machine: str,
    mode: str,
    mirrored: bool,
    continuous: bool = False,
    tipos_label: str = "",
) -> float:
    """
    Resumo:
    - Total (m) centralizado, usando fmt_m
    - Arquivos (quantidade de jobs do tecido nesse rolo) centralizado
    - Total geral no final
    """
    # área útil A4 com margem 40 => ~515
    w_num = 30
    w_fab = 180
    w_total = 90
    w_jobs = 70
    w_last = 145  # reservado para "Último fim"

    def _reprint_summary_header(y0: float) -> float:
        c.setFont("Helvetica-Bold", 12)
        c.drawString(40, y0, "Resumo (ordem do rolo)")
        y0 -= 16

        c.setFont("Helvetica", 10)
        c.line(40, y0, page_w - 40, y0)
        y0 -= 18

        c.setFont("Helvetica-Bold", 10)
        x = 40
        c.drawString(x, y0, "#")
        x += w_num
        c.drawString(x, y0, "Tecido")
        x += w_fab
        c.drawCentredString(x + (w_total / 2), y0, "Total (m)")
        x += w_total
        c.drawCentredString(x + (w_jobs / 2), y0, "Arquivos")
        x += w_jobs
        c.drawString(x, y0, "Último fim")
        y0 -= 14

        c.setFont("Helvetica", 10)
        return y0

    y = _reprint_summary_header(y)

    for index, block in enumerate(blocks, start=1):
        if _pdf_need_new_page(y, min_y=85, continuous=continuous):
            if mirrored:
                c.restoreState()
            c.showPage()
            if mirrored:
                c.saveState()
                c.transform(-1, 0, 0, 1, page_w, 0)

            y = page_h - 40
            y = _pdf_draw_header(c, roll_name, machine, mode, page_w, y, tipos_label)
            y = _reprint_summary_header(y)

        # ESPAÇO destacado em vermelho na linha inteira (pedido do
        # usuário, 25/11/2026) — mesmo tom já usado na tabela detalhada
        # (ver acima) e no Prisma (core/prisma_report.py:_SPACE_TEXT);
        # faltava só aqui, no resumo (ordem do rolo).
        c.setFillColorRGB(*(_WARN_RED if block.is_gap else (0, 0, 0)))

        x = 40
        c.drawString(x, y, str(index))
        x += w_num

        c.drawString(x, y, block.fabric)
        x += w_fab

        c.drawCentredString(x + (w_total / 2), y, fmt_m(block.total_m))
        x += w_total

        c.drawCentredString(x + (w_jobs / 2), y, str(block.job_count))
        x += w_jobs

        c.drawString(x, y, block.newest_end.strftime("%d/%m/%Y %H:%M:%S"))
        c.setFillColorRGB(0, 0, 0)
        y -= 14

    if _pdf_need_new_page(y, min_y=85, continuous=continuous):
        if mirrored:
            c.restoreState()
        c.showPage()
        if mirrored:
            c.saveState()
            c.transform(-1, 0, 0, 1, page_w, 0)

        y = page_h - 40
        y = _pdf_draw_header(c, roll_name, machine, mode, page_w, y, tipos_label)

    y -= 6
    c.setLineWidth(1)
    c.line(40, y, page_w - 40, y)
    y -= 18

    total_roll = _roll_total_m(blocks)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(40, y, "Total geral do rolo:")
    c.drawRightString(page_w - 40, y, fmt_m(total_roll))
    c.setFont("Helvetica", 10)
    y -= 18

    return y


def _pdf_draw_pedidos_table(
    c,
    pedidos: List[PedidoSummary],
    y: float,
    page_w: float,
    page_h: float,
    roll_name: str,
    machine: str,
    mode: str,
    mirrored: bool,
    continuous: bool = False,
    tipos_label: str = "",
) -> float:
    w_num = 30
    w_ped = 280
    w_total = 90
    w_jobs = 90

    def _reprint_pedidos_header(y0: float) -> float:
        c.setFont("Helvetica-Bold", 12)
        c.drawString(40, y0, "Pedidos no rolo")
        y0 -= 16

        c.setFont("Helvetica", 10)
        c.line(40, y0, page_w - 40, y0)
        y0 -= 18

        c.setFont("Helvetica-Bold", 10)
        x = 40
        c.drawString(x, y0, "#")
        x += w_num
        c.drawString(x, y0, "Pedido")
        x += w_ped
        c.drawCentredString(x + (w_total / 2), y0, "Total (m)")
        x += w_total
        c.drawCentredString(x + (w_jobs / 2), y0, "Arquivos")
        y0 -= 14

        c.setFont("Helvetica", 10)
        return y0

    y = _reprint_pedidos_header(y)

    for index, pedido in enumerate(pedidos, start=1):
        if _pdf_need_new_page(y, min_y=60, continuous=continuous):
            if mirrored:
                c.restoreState()
            c.showPage()
            if mirrored:
                c.saveState()
                c.transform(-1, 0, 0, 1, page_w, 0)

            y = page_h - 40
            y = _pdf_draw_header(c, roll_name, machine, mode, page_w, y, tipos_label)
            y = _reprint_pedidos_header(y)

        x = 40
        c.drawString(x, y, str(index))
        x += w_num

        c.drawString(x, y, pedido.pedido)
        x += w_ped

        c.drawCentredString(x + (w_total / 2), y, fmt_m(pedido.total_m))
        x += w_total

        c.drawCentredString(x + (w_jobs / 2), y, str(pedido.job_count))
        y -= 14

    return y


def _render_report_body(
    c,
    page_w: float,
    page_h: float,
    roll_name: str,
    machine: str,
    mode: str,
    mirrored: bool,
    blocks: List[Block],
    pedidos: List[PedidoSummary] | None,
    continuous: bool,
) -> float:
    """Desenha cabeçalho + tabela de pedidos do rolo (modo completo) +
    pedidos no rolo + resumo, no canvas `c` já aberto — com quebra de
    página normal (`continuous=False`, usado no PDF que o usuário abre/
    imprime) ou numa única página contínua, sem nunca quebrar
    (`continuous=True`, usado só no PDF intermediário de onde o JPG é
    renderizado — ver export_pdf_continuous). Não chama `c.save()`; quem
    chama decide isso. Retorna o `y` final após desenhar tudo."""
    tipos_label = _tipos_label(pedidos)

    def _begin_page() -> None:
        if mirrored:
            c.saveState()
            c.transform(-1, 0, 0, 1, page_w, 0)

    def _end_page() -> None:
        if mirrored:
            c.restoreState()
        c.showPage()

    def _draw_roll_name_footer(y0: float) -> float:
        """Repete o nome do rolo no final do comprovante (pedido do
        usuário) — além do cabeçalho, quem só olhar a última página/folha
        solta do comprovante (ex.: depois de separar as páginas) também
        consegue identificar de qual rolo ela é."""
        if _pdf_need_new_page(y0, min_y=40, continuous=continuous):
            _end_page()
            _begin_page()
            y0 = page_h - 40
            y0 = _pdf_draw_header(c, roll_name, machine, mode, page_w, y0, tipos_label)
        y0 -= 4
        c.setLineWidth(1)
        c.line(40, y0, page_w - 40, y0)
        y0 -= 16
        c.setFont("Helvetica-Bold", 10)
        c.drawString(40, y0, f"Rolo: {roll_name}")
        c.setFont("Helvetica", 10)
        return y0 - 14

    y = page_h - 40
    _begin_page()
    y = _pdf_draw_header(c, roll_name, machine, mode, page_w, y, tipos_label)

    if mode == "summary":
        y = _pdf_draw_summary_table(
            c, blocks, y, page_w, page_h, roll_name, machine, mode, mirrored, continuous=continuous,
            tipos_label=tipos_label,
        )
        y = _draw_roll_name_footer(y)
        _end_page()
        return y

    # completo
    # w_end alargada de 80 para 100: em "Helvetica" 10pt o EndTime completo
    # ("11/11/2026 09:59:00") mede ~92pt — com 80pt ele invadia a coluna
    # seguinte (Arquivo), sobrepondo texto. Achado ao investigar a mesma
    # queixa de sobreposição no recurso "Prisma" (ver core/prisma_report.py)
    # — bug pré-existente do Clássico, não introduzido por ele.
    w_end = 100
    w_doc = 130
    w_fab = 60
    w_ped = 95
    w_tipo = 45
    w_op = 50
    w_size = 35

    font = "Helvetica"
    font_bold = "Helvetica-Bold"
    font_italic = "Helvetica-Oblique"
    fs_head = 10
    fs_row = 10
    fs_obs = 9
    line_h = 12
    line_h_obs = 11

    def _reprint_jobs_header(y0: float) -> float:
        c.setFont("Helvetica-Bold", 12)
        c.drawString(40, y0, "Pedidos (último impresso primeiro)")
        y0 -= 16

        c.setFont("Helvetica", 10)
        c.line(40, y0, page_w - 40, y0)
        y0 -= 18

        c.setFont(font_bold, fs_head)
        xh = 40
        c.drawString(xh, y0, "EndTime")
        xh += w_end
        c.drawString(xh, y0, "Arquivo")
        xh += w_doc
        c.drawString(xh, y0, "Tecido")
        xh += w_fab
        c.drawString(xh, y0, "Pedido")
        xh += w_ped
        c.drawString(xh, y0, "Tipo")
        xh += w_tipo
        c.drawString(xh, y0, "Operador")
        xh += w_op
        c.drawString(xh, y0, "Tamanho")
        y0 -= 14

        c.setFont(font, fs_row)
        return y0

    y = _reprint_jobs_header(y)

    for block_index, block in enumerate(blocks):
        if block_index > 0:
            if _pdf_need_new_page(y, min_y=95, continuous=continuous):
                _end_page()
                _begin_page()
                y = page_h - 40
                y = _pdf_draw_header(c, roll_name, machine, mode, page_w, y, tipos_label)
                y = _reprint_jobs_header(y)

            c.setLineWidth(1)
            c.line(40, y + 6, page_w - 40, y + 6)
            y -= 8

        for job in sorted(block.Jobs, key=lambda j: j.end_time, reverse=True):
            end_txt = job.end_time.strftime("%d/%m/%Y %H:%M:%S")
            doc_txt = job.document
            fab_txt = job.fabric
            ped_txt = job.pedido
            tipo_txt = job.tipo
            op_txt = job.operador
            size_txt = fmt_m(job.real_m, suffix=False)
            obs_txt = observacao_with_warning(job.observacao, job.print_status, job.print_status_detail)

            doc_lines = _wrap_text(doc_txt, w_doc - 6, font, fs_row)
            fab_lines = _wrap_text(fab_txt, w_fab - 6, font, fs_row)
            ped_lines = _wrap_text(ped_txt, w_ped - 6, font, fs_row)
            tipo_lines = _wrap_text(tipo_txt, w_tipo - 6, font, fs_row)
            op_lines = _wrap_text(op_txt, w_op - 6, font, fs_row)
            # Observação entra como uma ou mais linhas abaixo da linha
            # principal, ocupando a largura inteira da tabela (texto livre,
            # pode ser mais longo do que qualquer coluna) — só reserva esse
            # espaço quando o operador realmente anotou algo no item.
            obs_lines = (
                _wrap_text(f"Obs: {obs_txt}", page_w - 80 - 10, font_italic, fs_obs)
                if obs_txt
                else []
            )

            row_lines = max(len(doc_lines), len(fab_lines), len(ped_lines), len(tipo_lines), len(op_lines), 1)
            row_h = row_lines * line_h + len(obs_lines) * line_h_obs

            if _pdf_need_new_page(y - row_h, min_y=95, continuous=continuous):
                _end_page()
                _begin_page()
                y = page_h - 40
                y = _pdf_draw_header(c, roll_name, machine, mode, page_w, y, tipos_label)
                y = _reprint_jobs_header(y)

            x0 = 40
            c.setFont(font, fs_row)
            # ESPAÇO destacado em vermelho na linha inteira (pedido do
            # usuário, 23/11/2026) — mesmo tom já usado no Prisma
            # (core/prisma_report.py:_SPACE_TEXT) pro mesmo tipo de linha.
            c.setFillColorRGB(*(_WARN_RED if job.is_gap else (0, 0, 0)))

            c.drawString(x0, y, end_txt)
            _draw_wrapped_cell(c, x0 + w_end, y, doc_lines, font, fs_row, line_h)
            _draw_wrapped_cell(c, x0 + w_end + w_doc, y, fab_lines, font, fs_row, line_h)
            _draw_wrapped_cell(c, x0 + w_end + w_doc + w_fab, y, ped_lines, font, fs_row, line_h)
            _draw_wrapped_cell(c, x0 + w_end + w_doc + w_fab + w_ped, y, tipo_lines, font, fs_row, line_h)
            _draw_wrapped_cell(c, x0 + w_end + w_doc + w_fab + w_ped + w_tipo, y, op_lines, font, fs_row, line_h)
            c.drawRightString(
                x0 + w_end + w_doc + w_fab + w_ped + w_tipo + w_op + w_size - 2,
                y,
                size_txt,
            )

            y -= row_lines * line_h

            if obs_lines:
                # Observação (e o aviso de impressão incompleta que
                # observacao_with_warning antepõe a ela) sempre em
                # vermelho, mesmo fora de uma linha de ESPAÇO — é o que
                # mais precisa chamar atenção na conferência.
                c.setFillColorRGB(*_WARN_RED)
                _draw_wrapped_cell(c, x0 + 10, y, obs_lines, font_italic, fs_obs, line_h_obs)
                y -= len(obs_lines) * line_h_obs

    c.setFillColorRGB(0, 0, 0)
    y -= 6
    if _pdf_need_new_page(y, min_y=120, continuous=continuous):
        _end_page()
        _begin_page()
        y = page_h - 40
        y = _pdf_draw_header(c, roll_name, machine, mode, page_w, y, tipos_label)

    c.setLineWidth(1.5)
    c.line(40, y, page_w - 40, y)
    y -= 22

    # Pedidos no rolo aparece antes do resumo — resumo do rolo é o fechamento
    # do relatório (PDF e JPG, já que o JPG é renderizado a partir deste PDF).
    if pedidos:
        y = _pdf_draw_pedidos_table(
            c, pedidos, y, page_w, page_h, roll_name, machine, mode, mirrored, continuous=continuous,
            tipos_label=tipos_label,
        )

        y -= 10
        if _pdf_need_new_page(y, min_y=90, continuous=continuous):
            _end_page()
            _begin_page()
            y = page_h - 40
            y = _pdf_draw_header(c, roll_name, machine, mode, page_w, y, tipos_label)

    y = _pdf_draw_summary_table(
        c, blocks, y, page_w, page_h, roll_name, machine, mode, mirrored, continuous=continuous,
        tipos_label=tipos_label,
    )
    y = _draw_roll_name_footer(y)

    _end_page()
    return y


def _build_prisma_report_data(
    roll_name: str,
    machine: str,
    mode: str,
    blocks: List[Block],
    pedidos: List[PedidoSummary] | None,
    printer_name: str,
) -> PrismaReportData:
    """Converte o modelo de dados da Operação (Block/Job/PedidoSummary)
    para o contrato genérico do renderizador Prisma compartilhado
    (core.prisma_report) — ver diagnóstico em CHANGELOG: `report_style`
    chegava até aqui mas nunca era usado para escolher um desenho
    diferente do Clássico; esta função é o que faltava."""
    pedidos = pedidos or []

    prints_count = 0
    reposicao_files_count = 0
    reposicao_operators: set[str] = set()
    fabric_order: "OrderedDict[str, list]" = OrderedDict()  # fabric -> [file_count, total_m]
    rows: List[PrismaFileRow] = []
    # Pré-visualização de vendedor (ver core.order_vendor_resolution.
    # guess_vendor_name_for_pedido) — o pedido ainda não tem order_id aqui
    # (exportar acontece antes de salvar o rolo), então isto NUNCA grava
    # vínculo nenhum, só mostra quando há uma única correspondência exata.
    # Cache por nome de pedido: vários itens do mesmo pedido não repetem a
    # mesma busca no índice.
    vendor_guess_cache: dict[str, str] = {}

    def _vendor_for(pedido_name: str) -> str:
        if pedido_name not in vendor_guess_cache:
            vendor_guess_cache[pedido_name] = guess_vendor_name_for_pedido(pedido_name)
        return vendor_guess_cache[pedido_name]

    for block in blocks:
        for job in sorted(block.Jobs, key=lambda j: j.end_time, reverse=True):
            is_space = job.is_gap
            if not is_space:
                prints_count += 1
                entry = fabric_order.setdefault(job.fabric, [0, 0.0])
                entry[0] += 1
                entry[1] += job.real_m
                if job.tipo == "Reposição":
                    reposicao_files_count += 1
                    if job.operador:
                        reposicao_operators.add(job.operador)

            rows.append(PrismaFileRow(
                end_time_label=job.end_time.strftime("%d/%m %H:%M:%S"),
                pedido=job.pedido,
                document=job.document,
                fabric=job.fabric,
                is_space=is_space,
                tipo_label="" if is_space else job.tipo,
                operador="" if is_space else job.operador,
                vendor="" if is_space else _vendor_for(job.pedido),
                observacao=observacao_with_warning(job.observacao, job.print_status, job.print_status_detail),
                metros_label=fmt_m(job.real_m),
            ))

    fabric_cards = [
        PrismaFabricRow(fabric=name, file_count=count, metros_label=fmt_m(total), is_space=False)
        for name, (count, total) in fabric_order.items()
    ]
    # Uma linha por bloco/corrida, na mesma ordem e com os mesmos valores
    # da tabela "Resumo (ordem do rolo)" do Clássico — nunca agrupado por
    # nome de tecido através de corridas não contíguas (pedido explícito
    # do usuário: a lista de tecidos/espaços do Prisma deve bater exatamente
    # com a do Clássico, só com outra aparência).
    fabrics_summary = [
        PrismaFabricRow(
            fabric=block.fabric,
            file_count=block.job_count,
            metros_label=fmt_m(block.total_m),
            is_space=block.is_gap,
            last_end_label=block.newest_end.strftime("%d/%m/%Y %H:%M:%S"),
        )
        for block in blocks
    ]
    pedidos_summary = [
        PrismaPedidoRow(pedido=p.pedido, file_count=p.job_count, metros_label=fmt_m(p.total_m))
        for p in pedidos
    ]
    normal_pedidos_count = sum(1 for p in pedidos if p.tipo == "Pedido")
    reposicao_operator_label = next(iter(reposicao_operators)) if len(reposicao_operators) == 1 else ""

    # Totais em metros crus (não formatados) pro tema Mint (ver
    # core/mint_report.py e PrismaReportData.fabric_total_m/space_total_m/
    # roll_total_m) — mesma fonte (`blocks`) e mesma regra já usada acima
    # pra `fabrics_summary`, nunca um cálculo novo de metragem/espaço.
    fabric_total_m = sum(block.total_m for block in blocks if not block.is_gap)
    space_total_m = sum(block.total_m for block in blocks if block.is_gap)

    return PrismaReportData(
        roll_id=roll_name,
        is_test_roll=is_test_roll_name(roll_name),
        printer_full_name=f"{printer_name} · {machine}" if printer_name else machine,
        machine_code=machine,
        operator=load_station_operator(),
        generated_at_label=datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        mode=mode,
        prints_count=prints_count,
        pedidos_count=len(pedidos),
        fabrics_count=len(fabric_order),
        tipos_label=_tipos_label(pedidos),
        normal_pedidos_count=normal_pedidos_count,
        reposicao_files_count=reposicao_files_count,
        reposicao_operator_label=reposicao_operator_label,
        fabric_cards=fabric_cards,
        rows=rows,
        pedidos_summary=pedidos_summary,
        fabrics_summary=fabrics_summary,
        fabric_total_m=fabric_total_m,
        space_total_m=space_total_m,
        roll_total_m=fabric_total_m + space_total_m,
    )


def _render_body(
    c,
    page_w: float,
    page_h: float,
    roll_name: str,
    machine: str,
    mode: str,
    mirrored: bool,
    blocks: List[Block],
    pedidos: List[PedidoSummary] | None,
    continuous: bool,
    report_style: str,
    printer_name: str = "",
) -> float:
    """Ponto único de decisão Clássico x Prisma — chamado tanto por
    export_pdf quanto por export_pdf_continuous, pra nunca haver os dois
    fluxos decidindo o estilo de jeitos diferentes."""
    if report_style == REPORT_STYLE_PRISMA:
        data = _build_prisma_report_data(roll_name, machine, mode, blocks, pedidos, printer_name)
        return render_prisma_report_body(c, page_w, page_h, data, mirrored, continuous)
    if report_style == REPORT_STYLE_MINT:
        data = _build_prisma_report_data(roll_name, machine, mode, blocks, pedidos, printer_name)
        # "mint_print_mode" é lido aqui (nunca recebido como parâmetro) de
        # propósito: export_pdf/export_pdf_continuous não ganham um
        # parâmetro novo só pro Mint, e isso também garante que nenhum
        # chamador de produção tem como passar `dark=True` por engano —
        # só export_mint_preview_pdf (pré-visualização) chama
        # render_mint_report_body com esse flag.
        economic = str(load_export_cfg().get("mint_print_mode", "standard")) == "economic"
        return render_mint_report_body(
            c, page_w, page_h, data, mirrored, continuous, dark=False, economic=economic
        )
    return _render_report_body(
        c, page_w, page_h, roll_name, machine, mode, mirrored, blocks, pedidos, continuous=continuous
    )


def export_pdf(
    out_path: str | Path,
    blocks: List[Block],
    roll_name: str,
    machine: str,
    mode: str = "full",
    mirrored: bool = False,
    pedidos: List[PedidoSummary] | None = None,
    report_style: str = "classic",
    printer_name: str = "",
) -> None:
    if canvas is None or A4 is None:
        raise RuntimeError("reportlab não está instalado. Instale: pip install reportlab")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    page_w, page_h = A4
    if report_style == REPORT_STYLE_MINT:
        page_w = MINT_PAGE_WIDTH
    c = canvas.Canvas(str(out_path), pagesize=(page_w, page_h))

    _render_body(
        c, page_w, page_h, roll_name, machine, mode, mirrored, blocks, pedidos,
        continuous=False, report_style=report_style, printer_name=printer_name,
    )
    c.save()


def export_pdf_continuous(
    out_path: str | Path,
    blocks: List[Block],
    roll_name: str,
    machine: str,
    mode: str = "full",
    mirrored: bool = False,
    pedidos: List[PedidoSummary] | None = None,
    report_style: str = "classic",
    printer_name: str = "",
) -> None:
    """Como export_pdf, mas numa única página contínua, sem quebras — sem
    o espaço de cabeçalho/margem repetido que uma quebra de página normal
    introduz. Usado só para gerar o PDF intermediário que vira o JPG
    enviado pra impressora: nesse JPG a quebra de página do comprovante em
    papel não faz sentido (ele pode — e deve — ser contínuo). O PDF salvo
    de verdade para o usuário abrir/imprimir continua vindo de export_pdf,
    paginado normalmente.

    Como a altura final depende do conteúdo (nº de blocos/pedidos/itens,
    que varia por rolo), a página é medida em duas passadas: a 1ª desenha
    num canvas descartável, de altura arbitrária, só para descobrir quanto
    de altura o conteúdo realmente ocupa; a 2ª desenha de verdade num
    canvas já do tamanho exato (altura do conteúdo + margens), sem sobrar
    nem faltar espaço."""
    if canvas is None or A4 is None:
        raise RuntimeError("reportlab não está instalado. Instale: pip install reportlab")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    page_w, _ = A4
    if report_style == REPORT_STYLE_MINT:
        page_w = MINT_PAGE_WIDTH

    # 1ª passada (medição): altura de referência arbitrária — como
    # continuous=True nunca quebra página, o valor em si não importa, só
    # serve de ponto de partida pra medir quanto o conteúdo desce.
    probe_h = 1000.0
    c_probe = canvas.Canvas(io.BytesIO())
    c_probe.setPageSize((page_w, probe_h))
    y_final = _render_body(
        c_probe, page_w, probe_h, roll_name, machine, mode, mirrored, blocks, pedidos,
        continuous=True, report_style=report_style, printer_name=printer_name,
    )
    content_drop = (probe_h - 40) - y_final

    # 2ª passada (real): altura exata = o que o conteúdo ocupou + margem de
    # topo (40, igual ao resto do app) + uma folga pequena no fim (20).
    final_h = content_drop + 60
    c = canvas.Canvas(str(out_path))
    c.setPageSize((page_w, final_h))
    _render_body(
        c, page_w, final_h, roll_name, machine, mode, mirrored, blocks, pedidos,
        continuous=True, report_style=report_style, printer_name=printer_name,
    )
    c.save()


def export_mint_preview_pdf(
    out_path: str | Path,
    blocks: List[Block],
    roll_name: str,
    machine: str,
    mode: str = "full",
    pedidos: List[PedidoSummary] | None = None,
    printer_name: str = "",
    dark: bool = False,
) -> None:
    """Pré-visualização do comprovante Mint (seção 13 da especificação:
    "disponibilizar pré-visualização antes da exportação") — ÚNICO ponto
    do código que pode desenhar Mint Dark. `export_pdf`/
    `export_pdf_continuous` (via `_render_body`) nunca chamam esta função
    nem aceitam `dark`; quem gera PDF/JPG de produção (`on_export` em
    modules/operacao/ui.py) continua exclusivamente por eles, sempre em
    Mint Light. Isso faz a regra "Mint Dark nunca na impressão" valer pela
    própria estrutura do código, não só por convenção.

    Sempre numa página só, contínua (mesma técnica de altura dinâmica de
    `export_pdf_continuous`), nunca espelhada — é só pra olhar na tela
    antes de exportar de verdade."""
    if canvas is None or A4 is None:
        raise RuntimeError("reportlab não está instalado. Instale: pip install reportlab")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    page_w = MINT_PAGE_WIDTH
    data = _build_prisma_report_data(roll_name, machine, mode, blocks, pedidos, printer_name)
    economic = str(load_export_cfg().get("mint_print_mode", "standard")) == "economic"

    probe_h = 1000.0
    c_probe = canvas.Canvas(io.BytesIO())
    c_probe.setPageSize((page_w, probe_h))
    y_final = render_mint_report_body(
        c_probe, page_w, probe_h, data, mirrored=False, continuous=True, dark=dark, economic=economic
    )
    content_drop = (probe_h - 40) - y_final

    final_h = content_drop + 60
    c = canvas.Canvas(str(out_path))
    c.setPageSize((page_w, final_h))
    render_mint_report_body(
        c, page_w, final_h, data, mirrored=False, continuous=True, dark=dark, economic=economic
    )
    c.save()