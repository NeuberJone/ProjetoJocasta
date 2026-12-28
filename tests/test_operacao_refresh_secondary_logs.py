"""Testes de modules.operacao.ui.PXPrintLogsUI.on_refresh_secondary_logs
— pedido do usuário (04/12/2026): "Coloca um botão pra atualizar os
logs, ele deverá ler os logs novamente caso tenha sido importado antes
de terminar de processar os logs adicionais". Chama o método direto
num SimpleNamespace, sem instanciar nenhum widget — mesmo padrão de
test_operacao_roll_thumbnail_export.py."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from modules.operacao.ui import PXPrintLogsUI


def _make_app(*, machine="M1", jobs=None, blocks=None):
    status = MagicMock()
    status.cget.return_value = "Pronto"
    return SimpleNamespace(
        Jobs=jobs if jobs is not None else [object()],
        machine=machine,
        blocks=blocks if blocks is not None else [],
        status=status,
        refresh_blocks=MagicMock(),
        on_select_block=MagicMock(),
    )


class RefreshSecondaryLogsButtonTests(unittest.TestCase):
    def test_warns_without_jobs(self):
        app = _make_app(jobs=[])
        with patch("modules.operacao.ui.messagebox") as mock_mb, \
             patch("modules.operacao.ui.refresh_secondary_check") as mock_refresh:
            PXPrintLogsUI.on_refresh_secondary_logs(app)

        mock_mb.showinfo.assert_called_once()
        mock_refresh.assert_not_called()
        app.refresh_blocks.assert_not_called()

    def test_warns_when_printer_not_found(self):
        app = _make_app()
        with patch("modules.operacao.ui.find_printer_by_display_name", return_value=None), \
             patch("modules.operacao.ui.messagebox") as mock_mb, \
             patch("modules.operacao.ui.refresh_secondary_check") as mock_refresh:
            PXPrintLogsUI.on_refresh_secondary_logs(app)

        mock_mb.showinfo.assert_called_once()
        mock_refresh.assert_not_called()

    def test_warns_when_machine_has_no_secondary_log_enabled(self):
        app = _make_app()
        printer = SimpleNamespace(secondary_log_enabled=False, secondary_log_folder="")
        with patch("modules.operacao.ui.find_printer_by_display_name", return_value=printer), \
             patch("modules.operacao.ui.messagebox") as mock_mb, \
             patch("modules.operacao.ui.refresh_secondary_check") as mock_refresh:
            PXPrintLogsUI.on_refresh_secondary_logs(app)

        mock_mb.showinfo.assert_called_once()
        mock_refresh.assert_not_called()

    def test_refreshes_rebuilds_blocks_and_reports_how_many_changed(self):
        app = _make_app(machine="M1")
        printer = SimpleNamespace(secondary_log_enabled=True, secondary_log_folder=r"Y:\Logs")
        new_blocks = [object()]
        with patch("modules.operacao.ui.find_printer_by_display_name", return_value=printer), \
             patch("modules.operacao.ui.refresh_secondary_check", return_value=2) as mock_refresh, \
             patch("modules.operacao.ui.build_blocks", return_value=new_blocks) as mock_build, \
             patch("modules.operacao.ui.messagebox") as mock_mb:
            PXPrintLogsUI.on_refresh_secondary_logs(app)

        mock_refresh.assert_called_once_with(app.Jobs, r"Y:\Logs")
        mock_build.assert_called_once_with(app.Jobs, "M1")
        self.assertEqual(app.blocks, new_blocks)
        app.refresh_blocks.assert_called_once()
        app.on_select_block.assert_called_once()
        mock_mb.showinfo.assert_not_called()
        app.status.configure.assert_called_once()
        status_text = app.status.configure.call_args.kwargs.get("text") or app.status.configure.call_args[0][0]
        self.assertIn("2", status_text)

    def test_reports_zero_changed_without_failing(self):
        app = _make_app(machine="M1")
        printer = SimpleNamespace(secondary_log_enabled=True, secondary_log_folder=r"Y:\Logs")
        with patch("modules.operacao.ui.find_printer_by_display_name", return_value=printer), \
             patch("modules.operacao.ui.refresh_secondary_check", return_value=0), \
             patch("modules.operacao.ui.build_blocks", return_value=[]), \
             patch("modules.operacao.ui.messagebox") as mock_mb:
            PXPrintLogsUI.on_refresh_secondary_logs(app)

        mock_mb.showinfo.assert_not_called()
        status_text = app.status.configure.call_args.kwargs.get("text") or app.status.configure.call_args[0][0]
        self.assertIn("0", status_text)


if __name__ == "__main__":
    unittest.main()
