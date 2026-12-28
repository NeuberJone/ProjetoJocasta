"""Testes de modules.operacao.ui.PXPrintLogsUI._find_cross_roll_duplicates
— pedido do usuário (15/12/2026): "Avisos de duplicidade não precisam
aparecer quando rolo teste estiver marcado, pois não são rolos de
produção real". Chama o método direto num SimpleNamespace, sem
instanciar nenhum widget — mesmo padrão de
test_operacao_roll_thumbnail_export.py."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from modules.operacao.ui import PXPrintLogsUI


def _make_app(*, is_test: bool, jobs=None, edit_roll_id=None):
    var_is_test = MagicMock()
    var_is_test.get.return_value = is_test
    return SimpleNamespace(
        Jobs=jobs if jobs is not None else [object()],
        mcfg={},
        edit_roll_id=edit_roll_id,
        var_is_test=var_is_test,
    )


class FindCrossRollDuplicatesTestRollTests(unittest.TestCase):
    def test_test_roll_never_queries_or_matches_duplicates(self):
        """Rolo de teste marcado: nem chega a consultar o banco — nunca
        gera aviso nenhum, mesmo que o pedido/tecido tenha sido impresso
        de verdade em outro rolo antes."""
        app = _make_app(is_test=True)
        with patch("modules.operacao.ui.find_cross_roll_duplicates") as mock_find:
            result = PXPrintLogsUI._find_cross_roll_duplicates(app)

        self.assertEqual(result, {})
        mock_find.assert_not_called()

    def test_normal_roll_still_queries_for_duplicates(self):
        """Sem a marca de teste, comportamento de sempre: consulta e
        devolve o que o banco encontrar."""
        app = _make_app(is_test=False, edit_roll_id=7)
        matches = {("P1", "DRYFIT"): [{"roll_name": "M1-0001"}]}
        with patch("modules.operacao.ui.find_cross_roll_duplicates", return_value=matches) as mock_find:
            result = PXPrintLogsUI._find_cross_roll_duplicates(app)

        self.assertEqual(result, matches)
        mock_find.assert_called_once_with(app.Jobs, app.mcfg, exclude_roll_id=7)

    def test_test_roll_skips_the_import_warning_dialog(self):
        app = _make_app(is_test=True)
        app._find_cross_roll_duplicates = lambda: PXPrintLogsUI._find_cross_roll_duplicates(app)
        with patch("modules.operacao.ui.find_cross_roll_duplicates") as mock_find, \
             patch("modules.operacao.ui.messagebox") as mock_mb:
            PXPrintLogsUI._warn_duplicates_on_import(app)

        mock_find.assert_not_called()
        mock_mb.showwarning.assert_not_called()

    def test_test_roll_skips_the_export_confirmation_dialog(self):
        app = _make_app(is_test=True)
        app._find_cross_roll_duplicates = lambda: PXPrintLogsUI._find_cross_roll_duplicates(app)
        with patch("modules.operacao.ui.find_cross_roll_duplicates") as mock_find, \
             patch("modules.operacao.ui.messagebox") as mock_mb:
            proceed = PXPrintLogsUI._confirm_duplicates_on_export(app)

        self.assertTrue(proceed)
        mock_find.assert_not_called()
        mock_mb.askyesno.assert_not_called()


if __name__ == "__main__":
    unittest.main()
