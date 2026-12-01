import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.sizes import known_size_names, load_sizes, save_sizes


class SizesRegistryTests(unittest.TestCase):
    """Cadastro de tamanhos (core/sizes.py) usado pelo bloco "Tamanho + tipo
    de peça" dos padrões de impressão "peça a peça" (ver core/print_pattern.py,
    KIND_SIZE_PIECE) — pedido do usuário (24/11/2026)."""

    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.store_path = Path(self._tmp_dir.name) / "sizes.json"
        self._patcher = patch("core.sizes._sizes_store_path", return_value=self.store_path)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        self._tmp_dir.cleanup()

    def test_starts_empty_without_any_default(self):
        # Nenhum tamanho é pré-cadastrado (ver docstring do módulo) —
        # diferente de core/fabrics.py, que tem uma lista padrão.
        self.assertEqual(load_sizes(), [])
        self.assertEqual(known_size_names(), [])

    def test_save_and_reload_round_trip(self):
        save_sizes(["G", "GG", "P"])
        self.assertEqual(load_sizes(), ["G", "GG", "P"])

    def test_save_deduplicates_preserving_first_occurrence_order(self):
        save_sizes(["G", "GG", "G", "P", "GG"])
        self.assertEqual(load_sizes(), ["G", "GG", "P"])

    def test_save_strips_blank_entries(self):
        save_sizes(["G", "  ", "", "GG"])
        self.assertEqual(load_sizes(), ["G", "GG"])


if __name__ == "__main__":
    unittest.main()
