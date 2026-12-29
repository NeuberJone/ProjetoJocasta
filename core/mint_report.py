"""Renderizador visual do comprovante "Mint" (ver especificação do tema
Mint, referência visual `Referencia/Rolo.jpg` — um mockup do comprovante
em si, diferente de `Referencia/EXEMPLO DE COMO TEM QUE SER O JPG ROLO.jpeg`,
que é uma foto de outro recurso, a arte física impressa no rolo),
compartilhado entre Operação e Planejador — mesmo princípio arquitetural do
Clássico e do Prisma (`core/prisma_report.py`): um único módulo de desenho,
reaproveitando o mesmo contrato de dados `PrismaReportData` (já genérico o
bastante pros três temas), sem depender de nenhum dos outros dois
renderizadores nem alterar o que eles desenham.

Mint tem duas variantes independentes:

- Visualização: Light (padrão) ou Dark. Dark é SÓ pra pré-visualização em
  tela (ver `modules/operacao/exporters.py:export_mint_preview_pdf`) —
  `render_mint_report_body` aceita `dark=True`, mas nenhuma das funções de
  EXPORTAÇÃO de produção (`export_pdf`/`export_pdf_continuous`, chamadas
  a partir de `_render_body`) jamais passa isso adiante; estruturalmente
  não há como um PDF/JPG de produção sair escuro.
- Impressão: padrão ou econômico (`economic=True` remove preenchimentos
  coloridos pra gastar menos tinta, sem mudar nenhum cálculo nem esconder
  informação).

Tipografia: a especificação pede Lato, com Arial/Segoe UI como alternativa.
O reportlab usado neste projeto só embute as 14 fontes-base do PDF (sem
Lato/Arial reais) — Helvetica é a mais próxima disponível (métricas
compatíveis com Arial) e é a mesma já usada pelo Clássico e pelo Prisma;
nenhuma fonte nova foi empacotada só para o Mint."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence

try:
    from reportlab.pdfbase import pdfmetrics
except Exception:
    pdfmetrics = None

from core.format import fmt_m
from core.pdf_text import wrap_pdf_text as _wrap
from core.prisma_report import PrismaReportData

# Reduzida de 40 pra 16 (29/12/2026, achado real: rolo 342 só usava 66,8% da
# largura do Mint estreito — 8,5cm desde 1.6.105 — com a margem antiga,
# alongando o comprovante à toa). Constante só deste módulo (nunca importada
# em outro lugar, ver topo do arquivo) — não afeta Clássico/Prisma, que têm
# seu próprio PAGE_MARGIN em core/prisma_report.py.
PAGE_MARGIN = 16


def _rgb(hex_code: str) -> tuple:
    hex_code = hex_code.strip().lstrip("#")
    r = int(hex_code[0:2], 16) / 255.0
    g = int(hex_code[2:4], 16) / 255.0
    b = int(hex_code[4:6], 16) / 255.0
    return (r, g, b)


# Paleta Mint Light — valores exatos da especificação.
_L_BG = _rgb("FFFFFF")
_L_INK = _rgb("142839")
_L_MUTED = _rgb("475C68")
_L_GREEN = _rgb("006C66")
_L_GREEN_DARK = _rgb("00524F")
_L_TITLE_BG = _rgb("DCEFEB")
_L_COL_BG = _rgb("E8F1F0")
_L_LINE = _rgb("CDD9DA")
_L_SPACE_TEXT = _rgb("AC3721")
_L_SPACE_BG = _rgb("FFF1EB")

# Paleta Mint Dark — só visualização em tela (nunca impressão/exportação).
# A especificação só dá fundo/texto/verde/cabeçalhos/espaço(texto e fundo);
# "muted" e "linha" não têm valor próprio nela — derivados aqui a partir do
# texto/fundo claros informados, pra manter a mesma hierarquia (texto
# secundário mais apagado, divisórias discretas) sem inventar um tom novo
# de destaque.
_D_BG = _rgb("102225")
_D_INK = _rgb("F0F9F8")
_D_MUTED = (0.70, 0.82, 0.80)
_D_GREEN = _rgb("85E8CF")
_D_GREEN_DARK = _rgb("85E8CF")
_D_TITLE_BG = _rgb("204242")
_D_COL_BG = _rgb("204242")
_D_LINE = (0.24, 0.36, 0.36)
_D_SPACE_TEXT = _rgb("FFAC95")
_D_SPACE_BG = _rgb("402D2A")


@dataclass
class _Palette:
    bg: tuple
    ink: tuple
    muted: tuple
    green: tuple
    green_dark: tuple
    title_bg: tuple
    col_bg: tuple
    line: tuple
    space_text: tuple
    space_bg: tuple
    economic: bool


def _palette(dark: bool, economic: bool) -> _Palette:
    if dark:
        # Regra obrigatória da especificação: Mint Dark nunca é usado na
        # impressão — "econômico" é um conceito de impressão, não de
        # visualização em tela, então é ignorado aqui (nunca chega
        # combinado na prática: ver render_mint_report_body).
        return _Palette(_D_BG, _D_INK, _D_MUTED, _D_GREEN, _D_GREEN_DARK,
                         _D_TITLE_BG, _D_COL_BG, _D_LINE, _D_SPACE_TEXT, _D_SPACE_BG,
                         economic=False)
    return _Palette(_L_BG, _L_INK, _L_MUTED, _L_GREEN, _L_GREEN_DARK,
                     _L_TITLE_BG, _L_COL_BG, _L_LINE, _L_SPACE_TEXT, _L_SPACE_BG,
                     economic=economic)


def _mm(value: float) -> str:
    """Metros em pt-BR (vírgula), 2 casas — ver seção 8 da especificação
    Mint. `fmt_m` (compartilhado com Clássico/Prisma) usa ponto; o Mint é o
    único tema com essa exigência explícita, então a troca de separador
    fica só aqui, sem mudar `fmt_m` nem o arredondamento que ele já faz."""
    return fmt_m(value).replace(".", ",")


def _label_mm(label: str) -> str:
    """Mesma troca de separador de `_mm`, só que a partir de um
    `metros_label` já formatado por `fmt_m` em outro lugar (ex.:
    `PrismaFileRow.metros_label`) — evita reformatar o número cru de novo."""
    return (label or "").replace(".", ",")


def _classification_label(tipos_label: str) -> str:
    """"PEDIDO"/"REPOSIÇÃO"/"REPOSIÇÃO - PEDIDO" (`_tipos_label`, mesmo
    rótulo do Clássico/Prisma) -> "Pedido"/"Reposição"/"Reposição +
    pedido" — formato exigido pela referência visual do Mint
    (`Referencia/Rolo.jpg`): primeira palavra com inicial maiúscula, as
    seguintes em minúsculas, unidas por "+". Só muda a apresentação deste
    tema; a ordem (primeira aparição entre os pedidos do rolo) continua
    vindo de `_tipos_label`, nunca recalculada aqui."""
    parts = [p.strip() for p in (tipos_label or "").split(" - ") if p.strip()]
    if not parts:
        return ""
    return " + ".join(p.capitalize() if i == 0 else p.lower() for i, p in enumerate(parts))


def _date_time_label(generated_at_label: str) -> str:
    """"17/12/2026 16:20:28" -> "17/12/2026  •  16:20:28" — mesmo valor de
    `PrismaReportData.generated_at_label`, só com o separador visual da
    referência do Mint entre data e hora."""
    date_part, sep, time_part = (generated_at_label or "").partition(" ")
    if not sep:
        return generated_at_label or ""
    return f"{date_part}  •  {time_part}"


def _text_w(text: str, font: str, size: float) -> float:
    if pdfmetrics is None:
        return len(text) * size * 0.5
    return pdfmetrics.stringWidth(text, font, size)


def _fit_size(text: str, max_w: float, font: str, max_size: float, min_size: float) -> float:
    size = max_size
    while size > min_size and _text_w(text, font, size) > max_w:
        size -= 1
    return size


def _begin_page(c, page_w: float, page_h: float, mirrored: bool, pal: _Palette) -> None:
    if mirrored:
        c.saveState()
        c.transform(-1, 0, 0, 1, page_w, 0)
    c.setFillColorRGB(*pal.bg)
    c.rect(0, 0, page_w, page_h, stroke=0, fill=1)


def _end_page(c, mirrored: bool) -> None:
    if mirrored:
        c.restoreState()
    c.showPage()


def _need_new_page(y: float, min_y: float, continuous: bool) -> bool:
    return False if continuous else y < min_y


def _continuation_header(c, page_w: float, y: float, data: PrismaReportData, pal: _Palette) -> float:
    """Cabeçalho leve, repetido só nas páginas de continuação — a primeira
    página já tem o cabeçalho completo (`_header_or_footer`) e o rodapé
    repete o mesmo cabeçalho completo no fim (ver seção 9 da
    especificação)."""
    usable_w = page_w - 2 * PAGE_MARGIN
    c.setFillColorRGB(*pal.green)
    c.rect(PAGE_MARGIN, y, usable_w, 3, stroke=0, fill=1)
    y -= 16
    c.setFillColorRGB(*pal.ink)
    # Fonte dinâmica (mesma técnica de `_section_band`/`_header_or_footer`):
    # achado real (29/12/2026, rolo 342) — "Ordem do rolo — M1_N_29-12-2026_0318
    # (continuação)" em 11pt fixo passava da borda da página estreita do Mint.
    title = f"Ordem do rolo — {data.roll_id} (continuação)"
    size = _fit_size(title, usable_w, "Helvetica-Bold", 11, 7)
    c.setFont("Helvetica-Bold", size)
    c.drawString(PAGE_MARGIN, y, title)
    y -= 10
    c.setStrokeColorRGB(*pal.line)
    c.setLineWidth(1)
    c.line(PAGE_MARGIN, y, page_w - PAGE_MARGIN, y)
    return y - 18


def _header_or_footer(c, page_w: float, y: float, data: PrismaReportData, pal: _Palette) -> float:
    """Desenha o bloco de identificação do rolo — usado IDENTICAMENTE como
    cabeçalho (topo da primeira página) e como rodapé (fim do comprovante,
    seção 9 da especificação: "repetir integralmente o cabeçalho"). Nunca
    truncar o nome do rolo (seção 3): a fonte diminui dinamicamente e, se
    ainda assim não couber, quebra em mais linhas — nunca corta texto."""
    usable_w = page_w - 2 * PAGE_MARGIN

    c.setFillColorRGB(*pal.green)
    c.rect(PAGE_MARGIN, y, usable_w, 3, stroke=0, fill=1)
    y -= 16

    c.setFillColorRGB(*pal.ink)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(PAGE_MARGIN, y, "Ordem do rolo")
    classification = _classification_label(data.tipos_label)
    if classification:
        c.setFillColorRGB(*pal.green)
        c.setFont("Helvetica-Bold", 11)
        c.drawRightString(page_w - PAGE_MARGIN, y, classification)
    y -= 14

    if data.is_test_roll:
        c.setFillColorRGB(*pal.space_text)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(PAGE_MARGIN, y, "ROLO DE TESTE")
        y -= 12

    y -= 10
    roll_id = data.roll_id or ""
    size = _fit_size(roll_id, usable_w, "Helvetica-Bold", 30, 14)
    lines = _wrap(roll_id, usable_w, "Helvetica-Bold", size)
    c.setFillColorRGB(*pal.green_dark)
    for line in lines:
        c.setFont("Helvetica-Bold", size)
        c.drawString(PAGE_MARGIN, y, line)
        y -= size * 1.15
    y -= 4

    c.setFillColorRGB(*pal.muted)
    c.setFont("Helvetica-Bold", 10)
    date_label = _date_time_label(data.generated_at_label)
    fechamento = f"Fechamento por {data.operator}" if data.operator else "Fechamento pendente"
    # Lado a lado só cabe nas páginas largas (Clássico/Prisma-like); na
    # largura estreita do Mint (8,5cm desde 1.6.105) as duas strings somadas
    # passam da página e se sobrepõem — empilha em duas linhas quando não
    # couberem juntas, nunca deixa sobrepor.
    if _text_w(date_label, "Helvetica-Bold", 10) + _text_w(fechamento, "Helvetica-Bold", 10) + 12 <= usable_w:
        c.drawString(PAGE_MARGIN, y, date_label)
        c.drawRightString(page_w - PAGE_MARGIN, y, fechamento)
        y -= 10
    else:
        c.drawString(PAGE_MARGIN, y, date_label)
        y -= 12
        c.drawString(PAGE_MARGIN, y, fechamento)
        y -= 10

    c.setStrokeColorRGB(*pal.line)
    c.setLineWidth(1)
    c.line(PAGE_MARGIN, y, page_w - PAGE_MARGIN, y)
    return y - 18


def _draw_footer(c, page_w: float, page_h: float, y: float, data: PrismaReportData, pal: _Palette,
                  mirrored: bool, continuous: bool) -> float:
    if _need_new_page(y, 170, continuous):
        _end_page(c, mirrored)
        _begin_page(c, page_w, page_h, mirrored, pal)
        y = page_h - 40
        y = _continuation_header(c, page_w, y, data, pal)
    return _header_or_footer(c, page_w, y, data, pal)


def _section_band(c, page_w: float, y: float, pal: _Palette, number: str, title: str) -> float:
    """Faixa de título de seção ("01  Arquivos impressos") — número menor
    e discreto, título maior e em destaque (ver `Referencia/Rolo.jpg`),
    nunca o mesmo tamanho/cor pros dois."""
    usable_w = page_w - 2 * PAGE_MARGIN
    band_h = 26
    if not pal.economic:
        c.setFillColorRGB(*pal.title_bg)
        c.rect(PAGE_MARGIN, y - band_h, usable_w, band_h, stroke=0, fill=1)
    else:
        c.setStrokeColorRGB(*pal.line)
        c.setLineWidth(1)
        c.line(PAGE_MARGIN, y - band_h, page_w - PAGE_MARGIN, y - band_h)
    x = PAGE_MARGIN + 8
    if number:
        c.setFillColorRGB(*pal.muted)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(x, y - band_h + 10, number)
        x += _text_w(number, "Helvetica-Bold", 9) + 10
    c.setFillColorRGB(*pal.green_dark)
    # Fonte dinâmica (mesma técnica do nome do rolo em `_header_or_footer`):
    # na largura estreita do Mint (8,5cm desde 1.6.105), "Resumo de tecidos
    # na ordem do rolo" no tamanho fixo de sempre passava da página.
    size = _fit_size(title, page_w - PAGE_MARGIN - x, "Helvetica-Bold", 13, 8)
    c.setFont("Helvetica-Bold", size)
    c.drawString(x, y - band_h + 9, title)
    return y - band_h - 10


def _row_detail_text(row) -> str:
    """"Tecido / Pedido • Tipo • Operador" (seção 4 da especificação) —
    só os campos presentes, nunca um separador solto."""
    parts: List[str] = []
    if row.fabric and row.pedido:
        parts.append(f"{row.fabric} / {row.pedido}")
    elif row.fabric or row.pedido:
        parts.append(row.fabric or row.pedido)
    if row.tipo_label:
        parts.append(row.tipo_label)
    if row.operador:
        parts.append(row.operador)
    return " • ".join(parts)


def _draw_files_section(c, page_w: float, page_h: float, y: float, data: PrismaReportData, pal: _Palette,
                         mirrored: bool, continuous: bool) -> float:
    usable_w = page_w - 2 * PAGE_MARGIN
    y = _section_band(c, page_w, y, pal, "01", "Arquivos impressos")

    def ensure_space(min_y: float, band_title: str) -> None:
        nonlocal y
        if _need_new_page(y, min_y, continuous):
            _end_page(c, mirrored)
            _begin_page(c, page_w, page_h, mirrored, pal)
            y = page_h - 40
            y = _continuation_header(c, page_w, y, data, pal)
            y = _section_band(c, page_w, y, pal, "01", band_title)

    for row in data.rows:
        ensure_space(70, "Arquivos impressos (continuação)")

        if row.is_space:
            metros_disp = _label_mm(row.metros_label)
            box_h = 22
            if not pal.economic:
                c.setFillColorRGB(*pal.space_bg)
                c.rect(PAGE_MARGIN, y - box_h, usable_w, box_h, stroke=0, fill=1)
            c.setFillColorRGB(*pal.space_text)
            c.setFont("Helvetica-Bold", 9)
            c.drawString(PAGE_MARGIN + 8, y - box_h + 8, "Espaço entre impressões")
            c.drawRightString(page_w - PAGE_MARGIN - 8, y - box_h + 8, metros_disp)
            y -= box_h + 6
            continue

        metros_disp = _label_mm(row.metros_label)
        metros_w = _text_w(metros_disp, "Helvetica-Bold", 10)
        name_max_w = max(usable_w - 16 - metros_w - 10, 80)
        name_lines = _wrap(row.document, name_max_w, "Helvetica-Bold", 10)

        c.setFillColorRGB(*pal.ink)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(PAGE_MARGIN + 8, y - 11, name_lines[0])
        c.setFillColorRGB(*pal.green_dark)
        c.drawRightString(page_w - PAGE_MARGIN - 8, y - 11, metros_disp)
        y -= 13
        c.setFillColorRGB(*pal.ink)
        for extra in name_lines[1:]:
            c.setFont("Helvetica-Bold", 10)
            c.drawString(PAGE_MARGIN + 8, y - 11, extra)
            y -= 13

        detail = _row_detail_text(row)
        if detail:
            c.setFillColorRGB(*pal.muted)
            c.setFont("Helvetica", 8.5)
            for dl in _wrap(detail, usable_w - 16, "Helvetica", 8.5):
                c.drawString(PAGE_MARGIN + 8, y - 9, dl)
                y -= 11

        if row.observacao:
            c.setFillColorRGB(*pal.space_text)
            c.setFont("Helvetica-Oblique", 8)
            for ol in _wrap(row.observacao, usable_w - 16, "Helvetica-Oblique", 8):
                c.drawString(PAGE_MARGIN + 8, y - 9, ol)
                y -= 10

        y -= 6
        c.setStrokeColorRGB(*pal.line)
        c.setLineWidth(0.5)
        c.line(PAGE_MARGIN, y, page_w - PAGE_MARGIN, y)
        y -= 8

    return y


def _draw_table(
    c, page_w: float, page_h: float, y: float, pal: _Palette, data: PrismaReportData,
    mirrored: bool, continuous: bool, band_title: str, headers: Sequence[str],
    col_widths: Sequence[float], rows: Sequence[Sequence[str]],
    is_space_row: Optional[Callable[[int], bool]] = None,
) -> float:
    usable_w = page_w - 2 * PAGE_MARGIN

    # Colunas em negrito (ver "Referencia/Rolo.jpg"): nome (Pedido/Tecido)
    # e Total — "Nº" e "Arquivos" ficam em peso normal. Mesmas duas colunas
    # nas duas tabelas (Pedidos/Tecidos), por isso fixo aqui em vez de
    # parâmetro — ver seção 2 da especificação: "Títulos e metragens em
    # negrito".
    bold_cols = {1, 3}

    # Nº e Pedido/Tecido alinhados à esquerda; Arquivos e Total à direita
    # (ver "Referencia/Rolo.jpg" — só os dois últimos são valores
    # numéricos de fato).
    left_cols = {0, 1}

    def header_row(yy: float) -> float:
        if not pal.economic:
            c.setFillColorRGB(*pal.col_bg)
            c.rect(PAGE_MARGIN, yy - 16, usable_w, 16, stroke=0, fill=1)
        c.setFillColorRGB(*pal.muted)
        c.setFont("Helvetica-Bold", 7.5)
        x = PAGE_MARGIN + 6
        for ci, (header, w) in enumerate(zip(headers, col_widths)):
            if ci in left_cols:
                c.drawString(x, yy - 11, header)
            else:
                c.drawRightString(x + w - 10, yy - 11, header)
            x += w
        return yy - 20

    y = header_row(y)
    for idx, row in enumerate(rows):
        if _need_new_page(y, 56, continuous):
            _end_page(c, mirrored)
            _begin_page(c, page_w, page_h, mirrored, pal)
            y = page_h - 40
            y = _continuation_header(c, page_w, y, data, pal)
            y = _section_band(c, page_w, y, pal, "", band_title)
            y = header_row(y)

        is_space = bool(is_space_row(idx)) if is_space_row else False
        row_h = 16
        if is_space and not pal.economic:
            c.setFillColorRGB(*pal.space_bg)
            c.rect(PAGE_MARGIN, y - row_h + 4, usable_w, row_h, stroke=0, fill=1)
        text_color = pal.space_text if is_space else pal.ink
        x = PAGE_MARGIN + 6
        for ci, (cell, w) in enumerate(zip(row, col_widths)):
            c.setFillColorRGB(*text_color)
            font = "Helvetica-Bold" if ci in bold_cols else "Helvetica"
            c.setFont(font, 8.5)
            if ci in left_cols:
                text = str(cell)
                # Só a coluna 1 (Pedido/Tecido, texto livre) precisa de ajuste: as
                # outras têm largura calculada em cima do próprio conteúdo
                # (`_table_col_widths`), nunca menor que ele. Achado real
                # (29/12/2026, rolo 342): pedido com duas palavras ("COM PRIMOS")
                # passava da largura calculada e sobrepunha Arquivos/Total — a
                # largura "sobra tudo pro nome" nunca foi, de fato, aplicada ao
                # desenho, só ao cálculo. Encolhe a fonte (mesma técnica do nome
                # do rolo/título de seção) em vez de cortar: Mint nunca trunca
                # texto (ver `test_pagination_repeats_continuation_header_never_truncates`).
                if ci == 1:
                    c.setFont(font, _fit_size(text, w - 8, font, 8.5, 5))
                c.drawString(x, y - 11, text)
            else:
                c.drawRightString(x + w - 10, y - 11, str(cell))
            x += w
        y -= row_h
        c.setStrokeColorRGB(*pal.line)
        c.setLineWidth(0.4)
        c.line(PAGE_MARGIN, y + 2, page_w - PAGE_MARGIN, y + 2)

    return y - 8


def _table_col_widths(usable_w: float, headers: Sequence[str], rows: Sequence[Sequence[str]]) -> List[float]:
    """Larguras calculadas a partir do conteúdo real (cabeçalho e linhas) das
    colunas numéricas — Nº/Arquivos/Total sempre recebem só o que precisam,
    e Pedido/Tecido (índice 1, a única coluna de texto livre) fica com todo
    o resto. Os pontos fixos de antes (26/70/80, pensados pro Mint original
    de 17cm) sobravam de propósito nessa largura, mas davam coluna de nome
    NEGATIVA — e nome/Arquivos/Total sobrepostos — na largura estreita de
    8,5cm (1.6.105)."""
    bold_cols = {1, 3}
    left_cols = {0, 1}
    widths = [0.0, 0.0, 0.0, 0.0]
    for ci in (0, 2, 3):
        font = "Helvetica-Bold" if ci in bold_cols else "Helvetica"
        content_w = max((_text_w(str(row[ci]), font, 8.5) for row in rows), default=0.0)
        header_w = _text_w(headers[ci], "Helvetica-Bold", 7.5)
        pad = 14 if ci in left_cols else 20
        widths[ci] = max(content_w, header_w) + pad
    widths[1] = max(30.0, usable_w - widths[0] - widths[2] - widths[3])
    return widths


def _pedidos_table(c, page_w, page_h, y, pal, data, mirrored, continuous) -> float:
    usable_w = page_w - 2 * PAGE_MARGIN
    headers = ["Nº", "Pedido", "Arquivos", "Total"]
    rows = [
        (str(i + 1), p.pedido, str(p.file_count), _label_mm(p.metros_label))
        for i, p in enumerate(data.pedidos_summary)
    ]
    col_widths = _table_col_widths(usable_w, headers, rows)
    y = _section_band(c, page_w, y, pal, "02", "Pedidos no rolo")
    return _draw_table(
        c, page_w, page_h, y, pal, data, mirrored, continuous,
        "02   Pedidos no rolo (continuação)",
        headers, col_widths, rows,
    )


def _tecidos_table(c, page_w, page_h, y, pal, data, mirrored, continuous) -> float:
    usable_w = page_w - 2 * PAGE_MARGIN
    headers = ["Nº", "Tecido", "Arquivos", "Total"]
    rows = []
    for i, f in enumerate(data.fabrics_summary):
        name = "Espaço" if f.is_space else f.fabric
        arquivos = "—" if f.is_space else str(f.file_count)
        rows.append((str(i + 1), name, arquivos, _label_mm(f.metros_label)))
    col_widths = _table_col_widths(usable_w, headers, rows)
    y = _section_band(c, page_w, y, pal, "03", "Resumo de tecidos na ordem do rolo")
    return _draw_table(
        c, page_w, page_h, y, pal, data, mirrored, continuous,
        "03   Resumo de tecidos na ordem do rolo (continuação)",
        headers, col_widths, rows,
        is_space_row=lambda i: data.fabrics_summary[i].is_space,
    )


def _draw_totals(c, page_w: float, y: float, pal: _Palette, data: PrismaReportData) -> float:
    usable_w = page_w - 2 * PAGE_MARGIN

    c.setFillColorRGB(*pal.ink)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(PAGE_MARGIN + 8, y - 10, "Tecidos")
    c.drawRightString(page_w - PAGE_MARGIN - 8, y - 10, _mm(data.fabric_total_m))
    y -= 16

    c.setFillColorRGB(*pal.space_text)
    c.setFont("Helvetica", 10)
    c.drawString(PAGE_MARGIN + 8, y - 10, "Espaços")
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(page_w - PAGE_MARGIN - 8, y - 10, _mm(data.space_total_m))
    y -= 20

    band_h = 32
    if not pal.economic:
        c.setFillColorRGB(*pal.title_bg)
        c.rect(PAGE_MARGIN, y - band_h, usable_w, band_h, stroke=0, fill=1)
    c.setFillColorRGB(*pal.ink)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(PAGE_MARGIN + 8, y - band_h + 11, "Total do rolo")
    c.setFillColorRGB(*pal.green_dark)
    c.setFont("Helvetica-Bold", 17)
    c.drawRightString(page_w - PAGE_MARGIN - 8, y - band_h + 12, _mm(data.roll_total_m))
    return y - band_h - 10


def render_mint_report_body(
    c,
    page_w: float,
    page_h: float,
    data: PrismaReportData,
    mirrored: bool,
    continuous: bool,
    *,
    dark: bool = False,
    economic: bool = False,
) -> float:
    """Desenha o comprovante Mint completo no canvas `c` já aberto — mesmo
    contrato de `render_prisma_report_body`/`_render_report_body` (não
    chama `c.save()`; quem chama decide isso).

    `dark` é só pra pré-visualização em tela (seção 11 da especificação:
    nunca na exportação de produção — ver o docstring do módulo).
    `economic` (seção 12) remove preenchimentos coloridos; ignorado junto
    com `dark=True` porque "impressão econômica" é um conceito de
    impressão, não de visualização."""
    pal = _palette(dark, economic and not dark)

    y = page_h - 40
    _begin_page(c, page_w, page_h, mirrored, pal)
    y = _header_or_footer(c, page_w, y, data, pal)

    if data.mode == "summary":
        y = _tecidos_table(c, page_w, page_h, y, pal, data, mirrored, continuous)
        y = _draw_totals(c, page_w, y, pal, data)
        y = _draw_footer(c, page_w, page_h, y, data, pal, mirrored, continuous)
        _end_page(c, mirrored)
        return y

    y = _draw_files_section(c, page_w, page_h, y, data, pal, mirrored, continuous)

    if _need_new_page(y, 140, continuous):
        _end_page(c, mirrored)
        _begin_page(c, page_w, page_h, mirrored, pal)
        y = page_h - 40
        y = _continuation_header(c, page_w, y, data, pal)
    y = _pedidos_table(c, page_w, page_h, y, pal, data, mirrored, continuous)

    if _need_new_page(y, 140, continuous):
        _end_page(c, mirrored)
        _begin_page(c, page_w, page_h, mirrored, pal)
        y = page_h - 40
        y = _continuation_header(c, page_w, y, data, pal)
    y = _tecidos_table(c, page_w, page_h, y, pal, data, mirrored, continuous)

    if _need_new_page(y, 90, continuous):
        _end_page(c, mirrored)
        _begin_page(c, page_w, page_h, mirrored, pal)
        y = page_h - 40
        y = _continuation_header(c, page_w, y, data, pal)
    y = _draw_totals(c, page_w, y, pal, data)

    y = _draw_footer(c, page_w, page_h, y, data, pal, mirrored, continuous)
    _end_page(c, mirrored)
    return y
