"""Testes de modules.planejador.build_planejador_thumbnail_items —
miniatura visual do rolo (pedido do usuário, 22/11/2026), lado Planejador:
ver core/roll_thumbnail.py pro desenho completo e
modules/operacao/parser.py:build_thumbnail_items pro equivalente da
Operação (duas implementações de propósito — o Planejador usa a imagem
já em memória quando existe, sem o conceito de Pedido/Reposição nem uma
data por item que só a Operação tem)."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from modules.planejador import Job, build_planejador_thumbnail_items


def _job(*, name="arte.jpg", path=None, length_m=1.0, is_gap=False) -> Job:
    return Job(name=name, path=path, fabric="DRYFIT", w_px=100, h_px=100, length_m=length_m, is_gap=is_gap)


class BuildPlanejadorThumbnailItemsTests(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_dir.cleanup)
        self.tmp = Path(self._tmp_dir.name)

    def test_gap_never_tries_to_resolve_anything(self):
        gap = _job(name="ESPAÇO", is_gap=True)
        items = build_planejador_thumbnail_items([gap], str(self.tmp), datetime(2026, 11, 22))
        self.assertTrue(items[0].is_gap)
        self.assertIsNone(items[0].artwork_path)

    def test_uses_in_memory_path_when_it_still_exists_on_disk(self):
        """Exportação nova: a imagem já está em memória (Job.path),
        nunca precisa procurar em Z:\\_Rodar."""
        real_file = self.tmp / "arte.jpg"
        real_file.write_bytes(b"fake")
        job = _job(path=real_file)

        items = build_planejador_thumbnail_items([job], r"Z:\_Rodar_que_nao_existe", datetime(2026, 11, 22))
        self.assertEqual(items[0].artwork_path, real_file)

    def test_falls_back_to_rodar_root_when_path_is_none(self):
        """Rolo reaberto pra editar: Job.path é None (ver
        job_from_known_length) — cai pra busca por nome na pasta
        compartilhada, usando a data da exportação como aproximação."""
        folder = self.tmp / "22-11"
        folder.mkdir()
        (folder / "arte.jpg").write_bytes(b"fake")
        job = _job(path=None)

        items = build_planejador_thumbnail_items([job], str(self.tmp), datetime(2026, 11, 22))
        self.assertEqual(items[0].artwork_path, folder / "arte.jpg")

    def test_falls_back_to_rodar_root_when_in_memory_path_no_longer_exists(self):
        """Caminho em memória existe (não é None), mas o arquivo em si já
        foi apagado/movido do disco — ainda tenta a pasta compartilhada
        antes de desistir."""
        folder = self.tmp / "22-11"
        folder.mkdir()
        (folder / "arte.jpg").write_bytes(b"fake")
        stale_path = self.tmp / "nao_existe_mais.jpg"
        job = _job(name="arte.jpg", path=stale_path)

        items = build_planejador_thumbnail_items([job], str(self.tmp), datetime(2026, 11, 22))
        self.assertEqual(items[0].artwork_path, folder / "arte.jpg")

    def test_nothing_found_anywhere_leaves_artwork_path_none(self):
        job = _job(path=None)
        items = build_planejador_thumbnail_items([job], str(self.tmp), datetime(2026, 11, 22))
        self.assertIsNone(items[0].artwork_path)


if __name__ == "__main__":
    unittest.main()
