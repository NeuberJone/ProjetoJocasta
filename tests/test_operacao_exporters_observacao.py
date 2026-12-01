"""Confirma que o comprovante (PDF modo completo, de onde o JPG também é
renderizado — ver export_pdf_continuous) imprime a observação de cada item,
além do pedido por linha — pedido reportado pelo usuário: observação não
aparecia em lugar nenhum do comprovante."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import fitz

from modules.operacao.exporters import _tipos_label, export_pdf
from modules.operacao.models import Block, Job, PedidoSummary


class ExportPdfObservacaoTests(unittest.TestCase):
    def test_observacao_and_pedido_appear_in_full_mode_pdf(self):
        job = Job(
            end_time=datetime(2026, 11, 6, 10, 0, 0),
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
                text = "".join(page.get_text() for page in doc)
            finally:
                doc.close()

        self.assertIn("Cliente A", text)
        self.assertIn("o papel manchou aqui", text)

    def test_test_roll_name_shows_warning_banner_in_pdf(self):
        job = Job(
            end_time=datetime(2026, 11, 6, 10, 0, 0),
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
            export_pdf(out_path, [block], roll_name="M1-0001_TESTE", machine="M1", mode="full")

            doc = fitz.open(str(out_path))
            try:
                text = "".join(page.get_text() for page in doc)
            finally:
                doc.close()

        self.assertIn("ROLO DE TESTE", text)

    def test_normal_roll_name_has_no_test_banner(self):
        job = Job(
            end_time=datetime(2026, 11, 6, 10, 0, 0),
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
                text = "".join(page.get_text() for page in doc)
            finally:
                doc.close()

        self.assertNotIn("ROLO DE TESTE", text)


class TiposLabelTests(unittest.TestCase):
    """Rótulo de tipos de impressão distintos no rolo (pedido do usuário,
    23/11/2026) — modules/operacao/exporters.py:_tipos_label, desenhado no
    cabeçalho do comprovante (ver _pdf_draw_header)."""

    def test_empty_or_none_returns_empty_string(self):
        self.assertEqual(_tipos_label(None), "")
        self.assertEqual(_tipos_label([]), "")

    def test_dedupes_and_orders_by_first_appearance(self):
        t0 = datetime(2026, 11, 23, 10, 0, 0)
        pedidos = [
            PedidoSummary(pedido="A", total_m=1.0, job_count=1, newest_end=t0, tipo="reposição"),
            PedidoSummary(pedido="B", total_m=1.0, job_count=1, newest_end=t0, tipo="Pedido"),
            PedidoSummary(pedido="C", total_m=1.0, job_count=1, newest_end=t0, tipo="Reposição"),
        ]
        self.assertEqual(_tipos_label(pedidos), "REPOSIÇÃO - PEDIDO")

    def test_blank_tipo_is_skipped(self):
        t0 = datetime(2026, 11, 23, 10, 0, 0)
        pedidos = [PedidoSummary(pedido="A", total_m=1.0, job_count=1, newest_end=t0, tipo="")]
        self.assertEqual(_tipos_label(pedidos), "")

    def test_single_type_label_appears_in_pdf_header(self):
        job = Job(
            end_time=datetime(2026, 11, 23, 10, 0, 0),
            document="doc.jpg", fabric="DRYFIT", pedido="Cliente A",
            height_mm=1000.0, vpos_mm=0.0, real_mm=1000.0, src_file="/x/doc.jpg", tipo="Pedido",
        )
        block = Block(fabric="DRYFIT", machine="M1", Jobs=[job])
        pedidos = [PedidoSummary(pedido="Cliente A", total_m=10.0, job_count=1, newest_end=job.end_time, tipo="Pedido")]

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "comprovante.pdf"
            export_pdf(out_path, [block], roll_name="M1-0001", machine="M1", mode="full", pedidos=pedidos)

            doc = fitz.open(str(out_path))
            try:
                text = "".join(page.get_text() for page in doc)
            finally:
                doc.close()

        self.assertIn("PEDIDO", text)

    def test_distinct_types_joined_in_header(self):
        t0 = datetime(2026, 11, 23, 10, 0, 0)
        job_rep = Job(
            end_time=t0, document="n1.jpg", fabric="DRYFIT", pedido="N1",
            height_mm=1000.0, vpos_mm=0.0, real_mm=1000.0, src_file="/x/n1.jpg", tipo="Reposição",
        )
        job_ped = Job(
            end_time=t0.replace(minute=1), document="doc.jpg", fabric="DRYFIT", pedido="Cliente A",
            height_mm=1000.0, vpos_mm=0.0, real_mm=1000.0, src_file="/x/doc.jpg", tipo="Pedido",
        )
        block = Block(fabric="DRYFIT", machine="M1", Jobs=[job_rep, job_ped])
        pedidos = [
            PedidoSummary(pedido="N1", total_m=1.0, job_count=1, newest_end=job_rep.end_time, tipo="Reposição"),
            PedidoSummary(pedido="Cliente A", total_m=10.0, job_count=1, newest_end=job_ped.end_time, tipo="Pedido"),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "comprovante.pdf"
            export_pdf(out_path, [block], roll_name="M1-0001", machine="M1", mode="full", pedidos=pedidos)

            doc = fitz.open(str(out_path))
            try:
                text = "".join(page.get_text() for page in doc)
            finally:
                doc.close()

        self.assertIn("REPOSIÇÃO - PEDIDO", text)

    def test_no_pedidos_means_no_label_in_header(self):
        job = Job(
            end_time=datetime(2026, 11, 23, 10, 0, 0),
            document="doc.jpg", fabric="DRYFIT", pedido="Cliente A",
            height_mm=1000.0, vpos_mm=0.0, real_mm=1000.0, src_file="/x/doc.jpg", tipo="Pedido",
        )
        block = Block(fabric="DRYFIT", machine="M1", Jobs=[job])

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "comprovante.pdf"
            export_pdf(out_path, [block], roll_name="M1-0001", machine="M1", mode="full", pedidos=None)

            doc = fitz.open(str(out_path))
            try:
                text = "".join(page.get_text() for page in doc)
            finally:
                doc.close()

        self.assertNotIn("PEDIDO", text)


if __name__ == "__main__":
    unittest.main()
