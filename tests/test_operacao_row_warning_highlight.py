"""`modules.operacao.ui._row_needs_warning` decide quais linhas das
listagens "Lista do rolo"/"Detalhes do bloco" ganham a tag "m1_warn" (cor
de "perigo" do tema, vermelha em todos os temas — ver core/theme.py).
Pedido do usuário (23/11/2026): espaços (ESPAÇO), avisos de impressão
incompleta/log M1 e observações sempre destacados — antes só cobria os
dois primeiros."""
import unittest
from datetime import datetime

from modules.operacao.m1_check import STATUS_NOT_FOUND
from modules.operacao.models import Job
from modules.operacao.print_check import STATUS_INCOMPLETE
from modules.operacao.ui import _row_needs_warning


def _job(**overrides) -> Job:
    base = dict(
        end_time=datetime(2026, 11, 23, 10, 0, 0),
        document="doc1.jpg",
        fabric="DRYFIT",
        pedido="Cliente A",
        height_mm=1000.0,
        vpos_mm=0.0,
        real_mm=1000.0,
        src_file="/x/doc1.jpg",
    )
    base.update(overrides)
    return Job(**base)


class RowNeedsWarningTests(unittest.TestCase):
    def test_plain_job_does_not_need_warning(self):
        self.assertFalse(_row_needs_warning(_job()))

    def test_gap_job_needs_warning(self):
        self.assertTrue(_row_needs_warning(_job(is_gap=True)))

    def test_job_with_observacao_needs_warning(self):
        self.assertTrue(_row_needs_warning(_job(observacao="o papel manchou aqui")))

    def test_incomplete_print_still_needs_warning(self):
        self.assertTrue(_row_needs_warning(_job(print_status=STATUS_INCOMPLETE)))

    def test_m1_warn_status_still_needs_warning(self):
        self.assertTrue(_row_needs_warning(_job(m1_status=STATUS_NOT_FOUND)))


if __name__ == "__main__":
    unittest.main()
