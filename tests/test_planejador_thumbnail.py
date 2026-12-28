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


def _job(*, name="arte.jpg", path=None, length_m=1.0, is_gap=False, observacao="") -> Job:
    return Job(
        name=name, path=path, fabric="DRYFIT", w_px=100, h_px=100, length_m=length_m, is_gap=is_gap,
        observacao=observacao,
    )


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

    def test_gap_observacao_is_still_carried_over_as_the_item_note(self):
        """Achado real do usuário (03/12/2026): uma observação posta num
        avanço saía no comprovante mas não aparecia na miniatura — o
        avanço do Planejador também passa a observação adiante, igual ao
        equivalente da Operação (modules/operacao/parser.py:
        build_thumbnail_items)."""
        gap = _job(name="ESPAÇO", is_gap=True, observacao="conferir depois")
        items = build_planejador_thumbnail_items([gap], str(self.tmp), datetime(2026, 11, 22))
        self.assertEqual(items[0].note, "conferir depois")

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

    def test_fabric_header_is_inserted_right_after_a_gap_before_the_next_fabric(self):
        """Pedido do usuário (04/12/2026): "logo depois de um espaço e
        antes de começar um tecido, quero um texto... escrito o nome do
        tecido e o tamanho até o próximo espaço"."""
        gap = _job(name="ESPAÇO", is_gap=True, length_m=1.0)
        job1 = Job(name="a.jpg", path=None, fabric="DRYFIT", w_px=100, h_px=100, length_m=2.0)
        job2 = Job(name="b.jpg", path=None, fabric="DRYFIT", w_px=100, h_px=100, length_m=3.0)

        items = build_planejador_thumbnail_items([gap, job1, job2], str(self.tmp), datetime(2026, 11, 22))

        self.assertEqual(len(items), 4)
        self.assertTrue(items[0].is_gap)
        header = items[1]
        self.assertTrue(header.is_fabric_header)
        self.assertEqual(header.label, "DRYFIT")
        self.assertEqual(header.length_m, 5.0)
        self.assertEqual(items[2].label, "a.jpg")
        self.assertEqual(items[3].label, "b.jpg")

    def test_no_fabric_header_when_a_gap_is_the_last_item(self):
        gap = _job(name="ESPAÇO", is_gap=True, length_m=1.0)
        items = build_planejador_thumbnail_items([gap], str(self.tmp), datetime(2026, 11, 22))
        self.assertEqual(len(items), 1)

    def test_no_fabric_header_between_two_consecutive_gaps(self):
        gap1 = _job(name="ESPAÇO", is_gap=True, length_m=1.0)
        gap2 = _job(name="ESPAÇO", is_gap=True, length_m=0.5)
        items = build_planejador_thumbnail_items([gap1, gap2], str(self.tmp), datetime(2026, 11, 22))
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0].is_gap)
        self.assertTrue(items[1].is_gap)


if __name__ == "__main__":
    unittest.main()
