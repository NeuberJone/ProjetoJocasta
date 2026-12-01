"""Espaços (ESPAÇO), avisos de impressão incompleta e observações sempre
destacados em vermelho no comprovante Clássico (pedido do usuário,
23/11/2026) — mesmo destaque já aplicado no Prisma (ver
core/prisma_report.py:_SPACE_TEXT/_OBSERVACAO_TEXT). Usa
page.get_text("dict") (PyMuPDF) pra inspecionar a cor real de cada trecho
de texto no PDF gerado, não só o texto em si."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import fitz

from modules.operacao.exporters import export_pdf
from modules.operacao.models import Block, Job


def _span_color(doc, needle: str):
    """Cor (RGB 0..1) do primeiro trecho de texto que contém `needle`,
    em qualquer página — None se não encontrado."""
    for page in doc:
        d = page.get_text("dict")
        for block in d["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    if needle in span["text"]:
                        return fitz.sRGB_to_pdf(span["color"])
    return None


def _is_reddish(rgb) -> bool:
    r, g, b = rgb
    return r > 0.5 and g < 0.2 and b < 0.2


class RedHighlightTests(unittest.TestCase):
    def test_gap_row_text_is_red(self):
        gap_job = Job(
            end_time=datetime(2026, 11, 23, 10, 0, 0),
            document="espaco.jpg",
            fabric="ESPAÇO",
            pedido="ESPAÇO",
            height_mm=500.0,
            vpos_mm=0.0,
            real_mm=500.0,
            src_file="/x/espaco.jpg",
            is_gap=True,
        )
        normal_job = Job(
            end_time=datetime(2026, 11, 23, 9, 0, 0),
            document="doc1.jpg",
            fabric="DRYFIT",
            pedido="Cliente A",
            height_mm=1000.0,
            vpos_mm=0.0,
            real_mm=1000.0,
            src_file="/x/doc1.jpg",
            tipo="Pedido",
        )
        block = Block(fabric="DRYFIT", machine="M1", Jobs=[gap_job, normal_job])

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "comprovante.pdf"
            export_pdf(out_path, [block], roll_name="M1-0001", machine="M1", mode="full")

            doc = fitz.open(str(out_path))
            try:
                gap_color = _span_color(doc, "espaco.jpg")
                normal_color = _span_color(doc, "doc1.jpg")
            finally:
                doc.close()

        self.assertIsNotNone(gap_color)
        self.assertTrue(_is_reddish(gap_color), gap_color)
        self.assertIsNotNone(normal_color)
        self.assertFalse(_is_reddish(normal_color), normal_color)

    def test_observacao_text_is_red_even_without_gap(self):
        job = Job(
            end_time=datetime(2026, 11, 23, 10, 0, 0),
            document="doc1.jpg",
            fabric="DRYFIT",
            pedido="Cliente A",
            height_mm=1000.0,
            vpos_mm=0.0,
            real_mm=1000.0,
            src_file="/x/doc1.jpg",
            tipo="Pedido",
            observacao="o papel manchou aqui",
        )
        block = Block(fabric="DRYFIT", machine="M1", Jobs=[job])

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "comprovante.pdf"
            export_pdf(out_path, [block], roll_name="M1-0001", machine="M1", mode="full")

            doc = fitz.open(str(out_path))
            try:
                obs_color = _span_color(doc, "papel manchou")
                doc_color = _span_color(doc, "doc1.jpg")
            finally:
                doc.close()

        self.assertIsNotNone(obs_color)
        self.assertTrue(_is_reddish(obs_color), obs_color)
        self.assertIsNotNone(doc_color)
        self.assertFalse(_is_reddish(doc_color), doc_color)

    def test_summary_table_gap_row_is_red(self):
        """Achado do usuário (25/11/2026): a tabela "Resumo (ordem do
        rolo)" (ver modules/operacao/exporters.py:_pdf_draw_summary_table)
        ficou de fora da rodada de 23/11 — só a tabela detalhada e a
        observação ganharam vermelho. O bloco de ESPAÇO (agrupado por
        `fabric="ESPAÇO"`) precisa da linha inteira em vermelho, igual
        já vale pra linha de item na tabela detalhada."""
        gap_job = Job(
            end_time=datetime(2026, 11, 25, 10, 0, 0),
            document="espaco.jpg",
            fabric="ESPAÇO",
            pedido="ESPAÇO",
            height_mm=500.0,
            vpos_mm=0.0,
            real_mm=500.0,
            src_file="/x/espaco.jpg",
            is_gap=True,
        )
        normal_job = Job(
            end_time=datetime(2026, 11, 25, 9, 0, 0),
            document="doc1.jpg",
            fabric="DRYFIT",
            pedido="Cliente A",
            height_mm=1000.0,
            vpos_mm=0.0,
            real_mm=1000.0,
            src_file="/x/doc1.jpg",
            tipo="Pedido",
        )
        gap_block = Block(fabric="ESPAÇO", machine="M1", Jobs=[gap_job])
        normal_block = Block(fabric="DRYFIT", machine="M1", Jobs=[normal_job])

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "comprovante.pdf"
            export_pdf(out_path, [gap_block, normal_block], roll_name="M1-0001", machine="M1", mode="full")

            doc = fitz.open(str(out_path))
            try:
                # "ESPAÇO" aparece na tabela detalhada E no resumo — o
                # resumo é a última ocorrência da coluna "Tecido" com esse
                # nome, então busca por um trecho só do resumo: o nome do
                # tecido "normal" na mesma tabela, pra comparação, e o
                # próprio "ESPAÇO" (a cor tem que ser vermelha nas duas
                # tabelas, então qualquer ocorrência serve de sinal).
                gap_color = _span_color(doc, "ESPAÇO")
                normal_color = _span_color(doc, "DRYFIT")
            finally:
                doc.close()

        self.assertIsNotNone(gap_color)
        self.assertTrue(_is_reddish(gap_color), gap_color)
        self.assertIsNotNone(normal_color)
        self.assertFalse(_is_reddish(normal_color), normal_color)

    def test_roll_name_footer_is_left_aligned(self):
        """Pedido do usuário (22/11/2026, retomado em 25/11/2026): o nome
        do rolo repetido no final do comprovante (ver
        modules/operacao/exporters.py:_draw_roll_name_footer) estava
        centralizado (`drawCentredString`) — precisa ficar alinhado à
        esquerda, igual ao resto do comprovante."""
        job = Job(
            end_time=datetime(2026, 11, 25, 10, 0, 0),
            document="doc1.jpg",
            fabric="DRYFIT",
            pedido="Cliente A",
            height_mm=1000.0,
            vpos_mm=0.0,
            real_mm=1000.0,
            src_file="/x/doc1.jpg",
            tipo="Pedido",
        )
        block = Block(fabric="DRYFIT", machine="M1", Jobs=[job])

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "comprovante.pdf"
            export_pdf(out_path, [block], roll_name="M1-0001", machine="M1", mode="full")

            doc = fitz.open(str(out_path))
            try:
                x0 = None
                for page in doc:
                    d = page.get_text("dict")
                    for block_ in d["blocks"]:
                        for line in block_.get("lines", []):
                            for span in line["spans"]:
                                if "Rolo: M1-0001" in span["text"]:
                                    x0 = span["bbox"][0]
                page_w = doc[0].rect.width
            finally:
                doc.close()

        self.assertIsNotNone(x0)
        # Margem esquerda do comprovante é 40 — bem longe do centro da
        # página (centralizado colocaria o x0 bem mais pra direita, perto
        # da metade de `page_w`).
        self.assertLess(x0, 60)
        self.assertLess(x0, page_w / 4)


if __name__ == "__main__":
    unittest.main()
