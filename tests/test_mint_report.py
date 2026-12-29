"""Testes do tema de comprovante "Mint" (ver especificação do tema Mint,
referência `Referencia/EXEMPLO DE COMO TEM QUE SER O JPG ROLO.jpeg`).

Cobre:
1. `core.mint_report.render_mint_report_body` — desenho puro, dado um
   `PrismaReportData` já pronto (mesmo contrato do Prisma).
2. Os totais crus (`fabric_total_m`/`space_total_m`/`roll_total_m`) que
   `modules.operacao.exporters._build_prisma_report_data` agora calcula a
   partir de `blocks`, usados só pelo Mint.
3. `modules.operacao.exporters.export_pdf`/`export_pdf_continuous` com
   `report_style="mint"` — mesmo princípio dos testes de dispatch do
   Prisma.
4. A regra obrigatória "Mint Dark nunca na exportação de produção":
   `export_pdf`/`export_pdf_continuous` nunca expõem `dark`, e o branch
   Mint de `_render_body` sempre chama o renderizador com `dark=False`,
   não importa o que esteja salvo em `mint_preview_theme`.
5. `export_mint_preview_pdf` (pré-visualização, único lugar que pode
   desenhar Dark) e `modules.operacao.ui.PXPrintLogsUI.on_preview_mint`.
6. Regressão: Clássico e Prisma continuam funcionando depois dos novos
   campos de totais em `PrismaReportData`."""
import inspect
import re
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import fitz
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from core.mint_report import render_mint_report_body
from core.prisma_report import PrismaFabricRow, PrismaFileRow, PrismaPedidoRow, PrismaReportData
from modules.operacao.exporters import (
    _build_prisma_report_data,
    export_mint_preview_pdf,
    export_pdf,
    export_pdf_continuous,
)
from modules.operacao.models import Block, Job, PedidoSummary
from modules.operacao.ui import PXPrintLogsUI


def _sample_data(mode: str = "full") -> PrismaReportData:
    return PrismaReportData(
        roll_id="M1_N_17-12-2026_0298",
        is_test_roll=False,
        printer_full_name="Mimaki TS55-1800 · M1",
        machine_code="M1",
        operator="Gabriel",
        generated_at_label="17/12/2026 10:00:00",
        mode=mode,
        prints_count=2,
        pedidos_count=2,
        fabrics_count=2,
        tipos_label="REPOSIÇÃO",
        normal_pedidos_count=0,
        reposicao_files_count=2,
        reposicao_operator_label="Gabriel",
        rows=[
            PrismaFileRow(
                end_time_label="17/12 10:00:00", pedido="Diversos", document="G7 - RIBANA.jpeg",
                fabric="RIBANA", is_space=False, tipo_label="Reposição", operador="Gabriel",
                metros_label="0.88 m",
            ),
            PrismaFileRow(
                end_time_label="17/12 09:59:00", pedido="ESPAÇO", document="espaço.jpeg",
                fabric="ESPAÇO", is_space=True, tipo_label="", metros_label="1.00 m",
            ),
            PrismaFileRow(
                end_time_label="17/12 09:58:00", pedido="cf7b mundial 2", document="N2 - cf7b mundial 2.jpeg",
                fabric="TACTEL", is_space=False, tipo_label="Reposição", operador="Neuber",
                metros_label="0.62 m",
            ),
        ],
        pedidos_summary=[
            PrismaPedidoRow(pedido="Diversos", file_count=1, metros_label="0.88 m"),
            PrismaPedidoRow(pedido="cf7b mundial 2", file_count=1, metros_label="0.62 m"),
        ],
        fabrics_summary=[
            PrismaFabricRow(fabric="RIBANA", file_count=1, metros_label="0.88 m"),
            PrismaFabricRow(fabric="ESPAÇO", file_count=1, metros_label="1.00 m", is_space=True),
            PrismaFabricRow(fabric="TACTEL", file_count=1, metros_label="0.62 m"),
        ],
        fabric_total_m=1.5,
        space_total_m=1.0,
        roll_total_m=2.5,
    )


def _render_to_text(data: PrismaReportData, *, mirrored: bool = False, continuous: bool = False,
                     dark: bool = False, economic: bool = False, page_w: float | None = None,
                     page_h: float | None = None):
    pw, ph = A4
    if page_w is not None:
        pw = page_w
    if page_h is not None:
        ph = page_h
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "out.pdf"
        c = canvas.Canvas(str(out_path), pagesize=(pw, ph))
        render_mint_report_body(c, pw, ph, data, mirrored, continuous, dark=dark, economic=economic)
        c.save()
        doc = fitz.open(str(out_path))
        try:
            return "".join(page.get_text() for page in doc), len(doc)
        finally:
            doc.close()


def _render_to_words(data: PrismaReportData, *, page_w: float, page_h: float = 1600, continuous: bool = True):
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "out.pdf"
        c = canvas.Canvas(str(out_path), pagesize=(page_w, page_h))
        render_mint_report_body(c, page_w, page_h, data, mirrored=False, continuous=continuous)
        c.save()
        doc = fitz.open(str(out_path))
        try:
            words = []
            for page in doc:
                words.extend(page.get_text("words"))
            return words
        finally:
            doc.close()


def _overlapping_word_pairs(words):
    """Palavras desenhadas na MESMA linha de base (mesmo `y` passado a
    `drawString`/`drawRightString` — a borda inferior do bbox do PyMuPDF é
    estável pra isso, ao contrário da superior, que varia com o tamanho da
    fonte de cada palavra) e que também se cruzam horizontalmente — ou
    seja, texto desenhado por cima de outro texto, ilegível na prática.
    Comparar só a faixa vertical cheia do bbox (sem usar a base) dá falso
    positivo entre linhas vizinhas quando uma delas usa fonte bem maior
    (ex.: o nome do rolo, de até 30pt, encostando no rótulo "Ordem do
    rolo" acima, de 11pt, sem nenhuma sobreposição visual de verdade)."""
    pairs = []
    for i in range(len(words)):
        y1a = words[i][3]
        x0a, x1a = words[i][0], words[i][2]
        for j in range(i + 1, len(words)):
            y1b = words[j][3]
            if abs(y1a - y1b) < 1.0:
                x0b, x1b = words[j][0], words[j][2]
                horizontal_overlap = min(x1a, x1b) - max(x0a, x0b)
                if horizontal_overlap > 1:
                    pairs.append((words[i][4], words[j][4]))
    return pairs


class NarrowMintPageNoOverlapTests(unittest.TestCase):
    """Rolo real reportado pelo usuário (28/12/2026): no comprovante mobile
    Mint, gerado na largura de produção (`MINT_PAGE_WIDTH`, 8,5cm desde
    1.6.105), o cabeçalho/rodapé (data x "Fechamento por"), o título "03
    Resumo de tecidos na ordem do rolo" e as colunas das tabelas de
    Pedidos/Tecidos saíam com texto sobreposto e ilegível — as larguras de
    coluna fixas (26/70/80pt) e o texto de largura fixa foram pensados pro
    Mint original de 17cm, e nunca testados geometricamente numa página tão
    estreita quanto a de produção (os testes de largura estreita existentes
    só conferiam que o texto aparecia, nunca que não se sobrepunha)."""

    def _production_width_data(self) -> PrismaReportData:
        fabrics = ["TELINHA", "RIBANA", "DRYFIT", "DRY FAVO"]
        rows = []
        fabrics_summary = []
        for fabric in fabrics:
            rows.append(PrismaFileRow(
                end_time_label="28/12 11:00", pedido="ESPAÇO", document="espaco.jpeg",
                fabric="ESPAÇO", is_space=True, tipo_label="", metros_label="1.00 m",
            ))
            fabrics_summary.append(PrismaFabricRow(fabric="ESPAÇO", file_count=1, metros_label="1.00 m", is_space=True))
            rows.append(PrismaFileRow(
                end_time_label="28/12 11:01", pedido="Diversos", document=f"N1 - {fabric.title()}.jpg",
                fabric=fabric, is_space=False, tipo_label="Reposição", operador="Neuber",
                metros_label="1.00 m",
            ))
            fabrics_summary.append(PrismaFabricRow(fabric=fabric, file_count=1, metros_label="1.00 m"))
        return PrismaReportData(
            roll_id="M1_N_28-12-2026_0314", is_test_roll=False, printer_full_name="Mimaki · M1",
            machine_code="M1", operator="Neuber", generated_at_label="28/12/2026 11:06:52",
            mode="full", prints_count=4, pedidos_count=1, fabrics_count=4, tipos_label="REPOSIÇÃO",
            normal_pedidos_count=0, reposicao_files_count=4, reposicao_operator_label="Neuber",
            rows=rows,
            pedidos_summary=[PrismaPedidoRow(pedido="Diversos", file_count=4, metros_label="3.59 m")],
            fabrics_summary=fabrics_summary,
            fabric_total_m=3.59, space_total_m=4.0, roll_total_m=7.59,
        )

    def _mint_width(self) -> float:
        from modules.operacao.exporters import MINT_PAGE_WIDTH
        return MINT_PAGE_WIDTH

    def test_no_overlapping_text_at_production_mint_width(self):
        data = self._production_width_data()
        words = _render_to_words(data, page_w=self._mint_width())
        overlaps = _overlapping_word_pairs(words)
        self.assertEqual(overlaps, [], f"texto sobreposto: {overlaps}")

    def test_header_date_and_fechamento_never_overlap_even_with_long_operator_name(self):
        data = self._production_width_data()
        data.operator = "Maria das Graças de Oliveira Santos"
        words = _render_to_words(data, page_w=self._mint_width())
        overlaps = _overlapping_word_pairs(words)
        self.assertEqual(overlaps, [])

    def test_section_title_never_overflows_narrow_page(self):
        data = self._production_width_data()
        words = _render_to_words(data, page_w=self._mint_width())
        page_w = self._mint_width()
        for x0, y0, x1, y1, text, *_ in words:
            self.assertLessEqual(x1, page_w, f"'{text}' passa da borda da página ({x1} > {page_w})")

    def test_table_columns_never_overlap_at_17cm_either(self):
        """Regressão: a largura original do Mint (17cm, 1.6.103/104) também
        não pode ganhar sobreposição com as larguras de coluna dinâmicas."""
        data = self._production_width_data()
        wide_w = 17 / 2.54 * 72.0
        words = _render_to_words(data, page_w=wide_w)
        overlaps = _overlapping_word_pairs(words)
        self.assertEqual(overlaps, [])

    def test_multi_word_pedido_name_in_table_never_overlaps_columns(self):
        """Rolo real (29/12/2026, `M1_N_29-12-2026_0318`): um pedido de duas
        palavras ("COM PRIMOS") era mais largo do que a largura "sobra tudo
        pro nome" calculada por `_table_col_widths` — a largura era
        calculada certa, mas nunca aplicada ao desenho da célula, então o
        nome vazava por cima de Arquivos/Total. `_table_col_widths` dá pra
        coluna 1 só o que sobra das outras três, então um nome mais largo
        do que isso é o caso de todo rolo com pedido/tecido de nome longo,
        não uma coincidência deste rolo."""
        data = self._production_width_data()
        data.pedidos_summary = [PrismaPedidoRow(pedido="COM PRIMOS BORGES LTDA", file_count=3, metros_label="8,95 m")]
        data.fabrics_summary = [PrismaFabricRow(fabric="DRY FAVO MISTO ESPECIAL", file_count=3, metros_label="8,95 m")]
        words = _render_to_words(data, page_w=self._mint_width())
        overlaps = _overlapping_word_pairs(words)
        self.assertEqual(overlaps, [], f"texto sobreposto: {overlaps}")
        self.assertIn("COM", [w[4] for w in words])
        self.assertIn("LTDA", [w[4] for w in words])  # nunca corta/trunca (seção 4 da especificação)

    def test_continuation_header_never_overflows_with_long_real_roll_id(self):
        """Mesmo rolo real: `_continuation_header` desenhava
        "Ordem do rolo — M1_N_29-12-2026_0318 (continuação)" em 11pt fixo,
        sem nenhum ajuste de largura — saía cortado na borda da página
        estreita assim que o comprovante precisava de uma segunda página."""
        data = self._production_width_data()
        data.roll_id = "M1_N_29-12-2026_0318"
        data.rows = list(data.rows) * 30  # força quebra de página no modo normal (não contínuo)
        words = _render_to_words(data, page_w=self._mint_width(), page_h=841.89, continuous=False)
        page_w = self._mint_width()
        for x0, y0, x1, y1, text, *_ in words:
            self.assertLessEqual(x1, page_w + 0.5, f"'{text}' passa da borda da página ({x1} > {page_w})")
        self.assertIn("continuação", "".join(w[4] for w in words))


class RenderMintReportBodyTests(unittest.TestCase):
    def test_full_mode_contains_all_sections_and_data(self):
        text, _ = _render_to_text(_sample_data("full"))
        self.assertIn("Ordem do rolo", text)
        self.assertIn("M1_N_17-12-2026_0298", text)
        self.assertIn("01", text)
        self.assertIn("Arquivos impressos", text)
        self.assertIn("G7 - RIBANA.jpeg", text)
        self.assertIn("0,88 m", text)  # pt-BR, vírgula
        self.assertIn("RIBANA / Diversos", text)
        self.assertIn("Reposição", text)  # classificação: "Reposição", não "REPOSIÇÃO"
        self.assertIn("Gabriel", text)
        self.assertIn("Espaço entre impressões", text)
        self.assertIn("02", text)
        self.assertIn("Pedidos no rolo", text)
        self.assertIn("Diversos", text)
        self.assertIn("cf7b mundial 2", text)
        self.assertIn("03", text)
        self.assertIn("Resumo de tecidos na ordem do rolo", text)
        self.assertIn("TACTEL", text)
        self.assertIn("Tecidos", text)
        self.assertIn("Espaços", text)
        self.assertIn("Total do rolo", text)
        self.assertIn("1,50 m", text)
        self.assertIn("2,50 m", text)
        self.assertIn("Fechamento por Gabriel", text)

    def test_summary_mode_skips_files_and_pedidos_sections(self):
        text, _ = _render_to_text(_sample_data("summary"))
        self.assertIn("Resumo de tecidos na ordem do rolo", text)
        self.assertIn("Total do rolo", text)
        self.assertNotIn("Arquivos impressos", text)
        self.assertNotIn("Pedidos no rolo", text)

    def test_header_and_footer_are_identical_and_both_present(self):
        """Seção 9 da especificação: o rodapé repete integralmente o
        cabeçalho (mesmo componente)."""
        text, _ = _render_to_text(_sample_data("full"))
        self.assertEqual(text.count("M1_N_17-12-2026_0298"), 2)
        self.assertEqual(text.count("Fechamento por Gabriel"), 2)
        self.assertEqual(text.count("Ordem do rolo"), 2)

    def test_classification_label_matches_visual_reference_format(self):
        """"PEDIDO - REPOSIÇÃO" (formato do Clássico/Prisma) -> "Pedido +
        reposição" no Mint — ver `Referencia/Rolo.jpg` ("Reposição +
        pedido"): primeira palavra capitalizada, as demais em minúsculas,
        unidas por "+", nunca o formato cru (maiúsculas, " - ")."""
        data = _sample_data("full")
        data.tipos_label = "REPOSIÇÃO - PEDIDO"
        text, _ = _render_to_text(data)
        self.assertIn("Reposição + pedido", text)
        self.assertNotIn("REPOSIÇÃO", text)
        self.assertNotIn("REPOSIÇÃO - PEDIDO", text)

    def test_classification_label_single_type_is_just_capitalized(self):
        data = _sample_data("full")
        data.tipos_label = "PEDIDO"
        text, _ = _render_to_text(data)
        self.assertIn("Pedido", text)
        self.assertNotIn("PEDIDO", text)

    def test_date_and_time_separated_by_bullet(self):
        data = _sample_data("full")
        data.generated_at_label = "17/12/2026 10:00:00"
        text, _ = _render_to_text(data)
        self.assertIn("17/12/2026", text)
        self.assertIn("•", text)

    def test_pedidos_and_tecidos_tables_use_unpadded_row_numbers(self):
        """Ver `Referencia/Rolo.jpg`: "1", "2"... nunca "01", "02"."""
        data = _sample_data("full")
        text, _ = _render_to_text(data)
        self.assertNotIn("01", text.split("Pedidos no rolo", 1)[1].split("Resumo de tecidos", 1)[0])

    def test_test_roll_banner_shown_only_when_flagged(self):
        data = _sample_data("full")
        data.is_test_roll = True
        text, _ = _render_to_text(data)
        self.assertIn("ROLO DE TESTE", text)

        data2 = _sample_data("full")
        data2.is_test_roll = False
        text2, _ = _render_to_text(data2)
        self.assertNotIn("ROLO DE TESTE", text2)

    def test_missing_operator_shows_pending_label(self):
        data = _sample_data("full")
        data.operator = ""
        text, _ = _render_to_text(data)
        self.assertIn("Fechamento pendente", text)

    def test_space_row_never_shows_fabric_or_pedido_info(self):
        data = _sample_data("full")
        text, _ = _render_to_text(data)
        # A linha de espaço não tem segunda linha de detalhe — "ESPAÇO"
        # (nome de tecido/pedido internos do espaço) nunca aparece no texto
        # visível, só o rótulo "Espaço entre impressões".
        self.assertIn("Espaço entre impressões", text)
        self.assertNotIn("ESPAÇO /", text)

    def test_single_file_roll_renders_without_space_section(self):
        data = _sample_data("full")
        data.rows = [data.rows[0]]
        data.pedidos_summary = [data.pedidos_summary[0]]
        data.fabrics_summary = [data.fabrics_summary[0]]
        data.space_total_m = 0.0
        data.roll_total_m = data.fabric_total_m
        text, _ = _render_to_text(data)
        self.assertIn("G7 - RIBANA.jpeg", text)
        self.assertNotIn("Espaço entre impressões", text)
        self.assertIn("0,00 m", text)  # Espaços = 0,00 m, nunca omitido

    def test_many_spaces_are_not_duplicated_or_merged(self):
        data = _sample_data("full")
        space_row = PrismaFileRow(
            end_time_label="x", pedido="ESPAÇO", document="espaço.jpeg", fabric="ESPAÇO",
            is_space=True, tipo_label="", metros_label="1.00 m",
        )
        data.rows = [space_row, space_row, space_row]
        text, _ = _render_to_text(data)
        self.assertEqual(text.count("Espaço entre impressões"), 3)

    def test_continuous_mode_never_breaks_page(self):
        data = _sample_data("full")
        data.rows = data.rows * 60  # bastante conteúdo pra forçar quebra em modo normal
        _, continuous_pages = _render_to_text(data, continuous=True)
        _, paged_pages = _render_to_text(data, continuous=False)
        self.assertEqual(continuous_pages, 1)
        self.assertGreater(paged_pages, 1)

    def test_pagination_repeats_continuation_header_never_truncates(self):
        data = _sample_data("full")
        data.rows = list(data.rows) * 60  # bastante conteúdo pra forçar quebra
        text, pages = _render_to_text(data, continuous=False)
        self.assertGreater(pages, 1)
        self.assertIn("(continuação)", text)
        self.assertNotIn("…", text)  # Mint nunca usa reticências

    def test_long_filename_in_files_section_never_loses_characters(self):
        """A metragem (alinhada à direita) fica na mesma linha de base do
        nome do arquivo — por isso a ordem em que o extrator de texto do
        PDF devolve os dois pode intercalar os dois textos; a garantia que
        importa (seção 4: "não sobrepor a metragem", "nunca truncar") é
        que nenhum caractere do nome do arquivo se perde, não a ordem
        exata em que o extrator os devolve."""
        data = _sample_data("full")
        long_name = "ARQUIVO-" * 30 + ".jpeg"
        data.rows[0].document = long_name
        text, _ = _render_to_text(data)
        self.assertNotIn("…", text)
        flat_counts = Counter(re.sub(r"\s+", "", text))
        name_counts = Counter(re.sub(r"\s+", "", long_name))
        for ch, count in name_counts.items():
            self.assertGreaterEqual(flat_counts.get(ch, 0), count)

    def test_long_roll_name_never_truncated(self):
        data = _sample_data("full")
        long_roll = "M1_N_17-12-2026_" + "0" * 30 + "9999-NOME-DE-ROLO-MUITO-LONGO"
        data.roll_id = long_roll
        text, _ = _render_to_text(data)
        self.assertNotIn("…", text)
        flat = re.sub(r"\s+", "", text)
        self.assertIn(re.sub(r"\s+", "", long_roll), flat)

    def test_custom_narrow_page_width_still_renders_everything(self):
        """Seção 10: não assumir 80mm fixo nem nenhuma largura fixa — o
        desenho tem que caber e continuar legível numa página bem mais
        estreita que A4."""
        narrow_w = 80 * 2.83465  # ~80mm em pontos
        text, _ = _render_to_text(_sample_data("full"), page_w=narrow_w, page_h=1600)
        self.assertIn("Total do rolo", text)
        self.assertIn("G7 - RIBANA.jpeg", text)

    def test_economic_mode_preserves_all_text_content(self):
        """Seção 12: o modo econômico só remove preenchimentos coloridos,
        nunca informação."""
        data = _sample_data("full")
        text_normal, _ = _render_to_text(data, economic=False)
        text_eco, _ = _render_to_text(data, economic=True)
        self.assertEqual(text_normal, text_eco)

    def test_dark_preview_renders_same_content_as_light(self):
        """Dark muda só cor — nunca conteúdo (ver seção 11)."""
        data = _sample_data("full")
        text_light, _ = _render_to_text(data, dark=False)
        text_dark, _ = _render_to_text(data, dark=True)
        self.assertEqual(text_light, text_dark)

    def test_mirrored_rendering_does_not_crash_and_keeps_content(self):
        data = _sample_data("full")
        text_normal, _ = _render_to_text(data, mirrored=False)
        text_mirrored, _ = _render_to_text(data, mirrored=True)
        self.assertEqual(text_normal, text_mirrored)


class MintTotalsFromBuildPrismaReportDataTests(unittest.TestCase):
    """`_build_prisma_report_data` agora também calcula
    fabric_total_m/space_total_m/roll_total_m (seção 8 da especificação
    Mint) — direto de `blocks`, nunca um cálculo novo de metragem/espaço."""

    def _jobs(self):
        t0 = datetime(2026, 12, 17, 10, 0, 0)
        return [
            Job(end_time=t0, document="a.jpeg", fabric="RIBANA", pedido="Diversos",
                height_mm=880, vpos_mm=0, real_mm=880, src_file="a.jpeg", tipo="Reposição", operador="Gabriel"),
            Job(end_time=t0.replace(minute=1), document="espaço.jpeg", fabric="ESPAÇO", pedido="ESPAÇO",
                height_mm=1000, vpos_mm=0, real_mm=1000, src_file="espaço.jpeg", is_gap=True, tipo=""),
            Job(end_time=t0.replace(minute=2), document="b.jpeg", fabric="TACTEL", pedido="cf7b mundial 2",
                height_mm=620, vpos_mm=0, real_mm=620, src_file="b.jpeg", tipo="Reposição", operador="Neuber"),
        ]

    def test_totals_match_blocks_and_are_consistent(self):
        jobs = self._jobs()
        blocks = [Block(fabric=j.fabric, machine="M1", Jobs=[j]) for j in jobs]
        data = _build_prisma_report_data("M1-0001", "M1", "full", blocks, [], "")
        self.assertAlmostEqual(data.fabric_total_m, 1.5)
        self.assertAlmostEqual(data.space_total_m, 1.0)
        self.assertAlmostEqual(data.roll_total_m, data.fabric_total_m + data.space_total_m)

    def test_no_spaces_means_zero_space_total(self):
        jobs = [j for j in self._jobs() if not j.is_gap]
        blocks = [Block(fabric=j.fabric, machine="M1", Jobs=[j]) for j in jobs]
        data = _build_prisma_report_data("M1-0001", "M1", "full", blocks, [], "")
        self.assertEqual(data.space_total_m, 0.0)
        self.assertAlmostEqual(data.roll_total_m, data.fabric_total_m)

    def test_multiple_non_contiguous_spaces_sum_without_duplicating(self):
        t0 = datetime(2026, 12, 17, 10, 0, 0)

        def gap(i):
            return Job(
                end_time=t0.replace(minute=i), document="espaço.jpeg", fabric="ESPAÇO", pedido="ESPAÇO",
                height_mm=1000, vpos_mm=0, real_mm=1000, src_file="espaço.jpeg", is_gap=True, tipo="",
            )

        fabric_job = Job(
            end_time=t0, document="a.jpeg", fabric="RIBANA", pedido="Diversos",
            height_mm=880, vpos_mm=0, real_mm=880, src_file="a.jpeg", tipo="Pedido",
        )
        blocks = [
            Block(fabric="RIBANA", machine="M1", Jobs=[fabric_job]),
            Block(fabric="ESPAÇO", machine="M1", Jobs=[gap(1)]),
            Block(fabric="RIBANA", machine="M1", Jobs=[fabric_job]),
            Block(fabric="ESPAÇO", machine="M1", Jobs=[gap(2)]),
        ]
        data = _build_prisma_report_data("M1-0001", "M1", "full", blocks, [], "")
        self.assertAlmostEqual(data.space_total_m, 2.0)
        self.assertAlmostEqual(data.fabric_total_m, 1.76)

    def test_hundreds_of_files_do_not_lose_metros(self):
        t0 = datetime(2026, 12, 17, 10, 0, 0)
        jobs = [
            Job(end_time=t0 + timedelta(minutes=i), document=f"f{i}.jpeg", fabric="RIBANA",
                pedido="Diversos", height_mm=100, vpos_mm=0, real_mm=100, src_file=f"f{i}.jpeg", tipo="Pedido")
            for i in range(300)
        ]
        blocks = [Block(fabric="RIBANA", machine="M1", Jobs=jobs)]
        data = _build_prisma_report_data("M1-0001", "M1", "full", blocks, [], "")
        self.assertAlmostEqual(data.fabric_total_m, 30.0)
        self.assertEqual(len(data.rows), 300)


class ExportPdfMintDispatchTests(unittest.TestCase):
    """`export_pdf`/`export_pdf_continuous` com report_style="mint"."""

    def _job_and_block(self):
        job = Job(
            end_time=datetime(2026, 12, 17, 10, 0, 0), document="a.jpeg", fabric="RIBANA",
            pedido="Diversos", height_mm=880.0, vpos_mm=0.0, real_mm=880.0,
            src_file="a.jpeg", tipo="Reposição", operador="Gabriel",
        )
        return [Block(fabric="RIBANA", machine="M1", Jobs=[job])]

    def test_mint_style_renders_mint_layout(self):
        blocks = self._job_and_block()
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "mint.pdf"
            export_pdf(
                out_path, blocks, roll_name="M1-0001", machine="M1", mode="full",
                report_style="mint", printer_name="Mimaki TS55-1800",
            )
            doc = fitz.open(str(out_path))
            try:
                text = "".join(page.get_text() for page in doc)
            finally:
                doc.close()
        self.assertIn("Ordem do rolo", text)
        self.assertIn("Arquivos impressos", text)
        self.assertIn("Total do rolo", text)
        self.assertNotIn("COMPROVANTE DE PRODUÇÃO", text)  # marca exclusiva do Prisma
        self.assertNotIn("EndTime", text)  # marca exclusiva do Clássico

    def test_mint_style_also_applies_to_continuous_export(self):
        blocks = self._job_and_block()
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "mint_continuous.pdf"
            export_pdf_continuous(
                out_path, blocks, roll_name="M1-0001", machine="M1", mode="full",
                mirrored=True, report_style="mint",
            )
            doc = fitz.open(str(out_path))
            try:
                self.assertEqual(len(doc), 1)
                text = "".join(page.get_text() for page in doc)
            finally:
                doc.close()
        self.assertIn("Total do rolo", text)

    def test_mint_economic_print_mode_is_read_from_export_config(self):
        blocks = self._job_and_block()
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "mint_eco.pdf"
            with patch(
                "modules.operacao.exporters.load_export_cfg",
                return_value={"mint_print_mode": "economic"},
            ):
                export_pdf(out_path, blocks, roll_name="M1-0001", machine="M1", mode="full", report_style="mint")
            doc = fitz.open(str(out_path))
            try:
                text_eco = "".join(page.get_text() for page in doc)
            finally:
                doc.close()

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "mint_standard.pdf"
            with patch(
                "modules.operacao.exporters.load_export_cfg",
                return_value={"mint_print_mode": "standard"},
            ):
                export_pdf(out_path, blocks, roll_name="M1-0001", machine="M1", mode="full", report_style="mint")
            doc = fitz.open(str(out_path))
            try:
                text_standard = "".join(page.get_text() for page in doc)
            finally:
                doc.close()

        self.assertEqual(text_eco, text_standard)  # econômico não esconde informação

    def test_mint_page_is_narrower_than_a4_unlike_classic_and_prisma(self):
        """Pedido do usuário, 23/12/2026, ao ver o Mint sair na largura A4
        em vez de estreito como a referência visual (`Referencia/Rolo.jpg`),
        e depois ajustado pra "mais ou menos metade do que é atualmente":
        o Mint tem largura fixa própria (8,5 cm — ver
        `modules.operacao.exporters.MINT_PAGE_WIDTH`), nunca a A4 usada
        por Clássico/Prisma."""
        blocks = self._job_and_block()
        with tempfile.TemporaryDirectory() as tmp:
            mint_path = Path(tmp) / "mint.pdf"
            export_pdf(mint_path, blocks, roll_name="M1-0001", machine="M1", mode="full", report_style="mint")
            doc = fitz.open(str(mint_path))
            try:
                mint_width = doc[0].rect.width
            finally:
                doc.close()

            mint_continuous_path = Path(tmp) / "mint_continuous.pdf"
            export_pdf_continuous(
                mint_continuous_path, blocks, roll_name="M1-0001", machine="M1", mode="full",
                report_style="mint",
            )
            doc = fitz.open(str(mint_continuous_path))
            try:
                mint_continuous_width = doc[0].rect.width
            finally:
                doc.close()

            classic_path = Path(tmp) / "classic.pdf"
            export_pdf(classic_path, blocks, roll_name="M1-0001", machine="M1", mode="full")
            doc = fitz.open(str(classic_path))
            try:
                classic_width = doc[0].rect.width
            finally:
                doc.close()

        self.assertAlmostEqual(mint_width, 8.5 / 2.54 * 72.0, places=1)
        self.assertAlmostEqual(mint_continuous_width, 8.5 / 2.54 * 72.0, places=1)
        self.assertAlmostEqual(classic_width, A4[0], places=1)
        self.assertLess(mint_width, classic_width)

    def test_classic_and_prisma_unaffected_by_new_mint_branch(self):
        """Regressão: Clássico e Prisma continuam exatamente como antes."""
        blocks = self._job_and_block()
        with tempfile.TemporaryDirectory() as tmp:
            classic_path = Path(tmp) / "classic.pdf"
            export_pdf(classic_path, blocks, roll_name="M1-0001", machine="M1", mode="full")
            doc = fitz.open(str(classic_path))
            try:
                classic_text = "".join(p.get_text() for p in doc)
            finally:
                doc.close()
            self.assertIn("Ordem do Rolo - M1-0001", classic_text)

            prisma_path = Path(tmp) / "prisma.pdf"
            export_pdf(prisma_path, blocks, roll_name="M1-0001", machine="M1", mode="full", report_style="prisma")
            doc = fitz.open(str(prisma_path))
            try:
                prisma_text = "".join(p.get_text() for p in doc)
            finally:
                doc.close()
            self.assertIn("COMPROVANTE DE PRODUÇÃO", prisma_text)


class MintDarkNeverReachesProductionExportTests(unittest.TestCase):
    """Regra obrigatória da especificação (seção 11): Mint Dark nunca pode
    sair num PDF/JPG de produção."""

    def test_export_pdf_has_no_dark_parameter(self):
        self.assertNotIn("dark", inspect.signature(export_pdf).parameters)

    def test_export_pdf_continuous_has_no_dark_parameter(self):
        self.assertNotIn("dark", inspect.signature(export_pdf_continuous).parameters)

    def test_render_body_mint_branch_always_calls_renderer_with_dark_false(self):
        """Mesmo que "mint_preview_theme" esteja salvo como "dark" em
        Configurações, a exportação de produção (export_pdf) nunca repassa
        isso — só a pré-visualização (export_mint_preview_pdf) pode."""
        job = Job(
            end_time=datetime(2026, 12, 17, 10, 0, 0), document="a.jpeg", fabric="RIBANA",
            pedido="Diversos", height_mm=880.0, vpos_mm=0.0, real_mm=880.0, src_file="a.jpeg", tipo="Pedido",
        )
        blocks = [Block(fabric="RIBANA", machine="M1", Jobs=[job])]

        with patch("modules.operacao.exporters.load_export_cfg",
                   return_value={"mint_preview_theme": "dark", "mint_print_mode": "standard"}), \
             patch("modules.operacao.exporters.render_mint_report_body", return_value=100.0) as mock_render:
            with tempfile.TemporaryDirectory() as tmp:
                export_pdf(
                    Path(tmp) / "out.pdf", blocks, roll_name="M1-0001", machine="M1", mode="full",
                    report_style="mint",
                )
        mock_render.assert_called_once()
        self.assertFalse(mock_render.call_args.kwargs.get("dark"))


class ExportMintPreviewPdfTests(unittest.TestCase):
    """`export_mint_preview_pdf` — único ponto que pode desenhar Dark."""

    def _job_and_block(self):
        job = Job(
            end_time=datetime(2026, 12, 17, 10, 0, 0), document="a.jpeg", fabric="RIBANA",
            pedido="Diversos", height_mm=880.0, vpos_mm=0.0, real_mm=880.0,
            src_file="a.jpeg", tipo="Reposição", operador="Gabriel",
        )
        return [Block(fabric="RIBANA", machine="M1", Jobs=[job])]

    def test_preview_dark_and_light_both_render_single_page(self):
        blocks = self._job_and_block()
        with tempfile.TemporaryDirectory() as tmp:
            light_path = Path(tmp) / "light.pdf"
            dark_path = Path(tmp) / "dark.pdf"
            export_mint_preview_pdf(light_path, blocks, "M1-0001", "M1", dark=False)
            export_mint_preview_pdf(dark_path, blocks, "M1-0001", "M1", dark=True)
            for path in (light_path, dark_path):
                doc = fitz.open(str(path))
                try:
                    self.assertEqual(len(doc), 1)
                    self.assertIn("Total do rolo", "".join(p.get_text() for p in doc))
                finally:
                    doc.close()

    def test_preview_page_is_narrower_than_a4(self):
        blocks = self._job_and_block()
        with tempfile.TemporaryDirectory() as tmp:
            preview_path = Path(tmp) / "preview.pdf"
            export_mint_preview_pdf(preview_path, blocks, "M1-0001", "M1")
            doc = fitz.open(str(preview_path))
            try:
                width = doc[0].rect.width
            finally:
                doc.close()
        self.assertAlmostEqual(width, 8.5 / 2.54 * 72.0, places=1)


def _make_operacao_app(*, export_cfg: dict) -> SimpleNamespace:
    status = Mock()
    return SimpleNamespace(
        blocks=[object()], machine="M1", pedidos=[],
        _get_roll_name=lambda: "M1_17-12-2026_0298",
        var_mode=SimpleNamespace(get=lambda: "full"),
        status=status,
    )


class OnPreviewMintTests(unittest.TestCase):
    """`PXPrintLogsUI.on_preview_mint` — nunca passa por `export_pdf`, só
    por `export_mint_preview_pdf`, e honra "mint_preview_theme"."""

    def test_on_preview_mint_uses_dark_theme_from_config(self):
        app = _make_operacao_app(export_cfg={"mint_preview_theme": "dark"})
        captured = {}

        def _fake_preview(path, *args, **kwargs):
            captured["kwargs"] = kwargs
            Path(path).write_bytes(b"pdf")

        from contextlib import ExitStack
        with ExitStack() as stack:
            stack.enter_context(patch(
                "modules.operacao.ui.load_export_cfg",
                return_value={"mint_preview_theme": "dark"},
            ))
            stack.enter_context(patch("modules.operacao.ui.temp_dir", return_value=Path(tempfile.gettempdir())))
            stack.enter_context(patch(
                "modules.operacao.ui.find_printer_by_display_name", return_value=None,
            ))
            stack.enter_context(patch("modules.operacao.ui.export_mint_preview_pdf", side_effect=_fake_preview))
            stack.enter_context(patch("modules.operacao.ui.os.startfile", create=True))
            PXPrintLogsUI.on_preview_mint(app)

        self.assertTrue(captured["kwargs"].get("dark"))

    def test_on_preview_mint_uses_light_theme_by_default(self):
        app = _make_operacao_app(export_cfg={})
        captured = {}

        def _fake_preview(path, *args, **kwargs):
            captured["kwargs"] = kwargs
            Path(path).write_bytes(b"pdf")

        from contextlib import ExitStack
        with ExitStack() as stack:
            stack.enter_context(patch("modules.operacao.ui.load_export_cfg", return_value={}))
            stack.enter_context(patch("modules.operacao.ui.temp_dir", return_value=Path(tempfile.gettempdir())))
            stack.enter_context(patch("modules.operacao.ui.find_printer_by_display_name", return_value=None))
            stack.enter_context(patch("modules.operacao.ui.export_mint_preview_pdf", side_effect=_fake_preview))
            stack.enter_context(patch("modules.operacao.ui.os.startfile", create=True))
            PXPrintLogsUI.on_preview_mint(app)

        self.assertFalse(captured["kwargs"].get("dark"))


if __name__ == "__main__":
    unittest.main()
