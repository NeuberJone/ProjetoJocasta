"""Testes de core/roll_thumbnail.py — miniatura visual do rolo (pedido do
usuário, 22/11/2026). Usa diretórios temporários e imagens/PDFs sintéticos
(nunca arquivos reais de produção), mesmo padrão de test_order_pdfs.py.
"""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import fitz
from PIL import Image, ImageFont

from core.roll_thumbnail import (
    REPOSICOES_SUBDIR,
    ThumbnailItem,
    _load_gap_font,
    _scale_to_fit_dimension_limit,
    build_roll_thumbnail,
    candidate_artwork_folders,
    render_roll_thumbnail_to_file,
    render_roll_thumbnail_to_pdf,
    resolve_artwork_path,
)


def _make_jpeg(path: Path, *, width: int, height: int, color=(10, 20, 30)) -> None:
    Image.new("RGB", (width, height), color).save(path, "JPEG")


def _make_pdf(path: Path, *, width: float = 600, height: float = 800) -> None:
    doc = fitz.open()
    try:
        doc.new_page(width=width, height=height)
        doc.save(str(path))
    finally:
        doc.close()


class CandidateArtworkFoldersTests(unittest.TestCase):
    def test_pedido_tries_day_month_folder_then_reposicoes_as_fallback(self):
        """Pedido do usuário (25/11/2026): restringir "Pedido" só à pasta
        do dia, sem fallback nenhum, levava a "Arquivo não encontrado"
        sempre que o item tivesse sido arquivado (ou ainda não movido) pra
        "_Reposições" — mesmo problema real já corrigido pros tipos
        custom/vazio em 24/11/2026, agora universal."""
        folders = candidate_artwork_folders(r"Z:\_Rodar", datetime(2026, 11, 21, 10, 0), "Pedido")
        self.assertEqual(folders, [
            Path(r"Z:\_Rodar") / "21-11",
            Path(r"Z:\_Rodar") / REPOSICOES_SUBDIR / "21-11",
        ])

    def test_reposicao_tries_day_month_folder_then_reposicoes_as_fallback(self):
        folders = candidate_artwork_folders(r"Z:\_Rodar", datetime(2026, 11, 21, 10, 0), "Reposição")
        self.assertEqual(folders, [
            Path(r"Z:\_Rodar") / "21-11",
            Path(r"Z:\_Rodar") / REPOSICOES_SUBDIR / "21-11",
        ])

    def test_unknown_tipo_tries_both_pedido_first(self):
        folders = candidate_artwork_folders(r"Z:\_Rodar", datetime(2026, 11, 21, 10, 0), "")
        self.assertEqual(folders, [
            Path(r"Z:\_Rodar") / "21-11",
            Path(r"Z:\_Rodar") / REPOSICOES_SUBDIR / "21-11",
        ])

    def test_fora_do_padrao_also_tries_both_pedido_first(self):
        """Achado real do usuário (24/11/2026): um rolo com itens "Fora do
        padrão" não achou os JPGs — o operador tinha arquivado eles em
        "_Reposições" mesmo sem o nome bater com a regra "Reposição", e a
        busca só tentava a pasta do dia pra qualquer `tipo` não-vazio
        diferente de "Reposição". Agora TODO tipo tenta as duas, pedido
        normal antes de reposição."""
        folders = candidate_artwork_folders(r"Z:\_Rodar", datetime(2026, 11, 21, 10, 0), "Fora do padrão")
        self.assertEqual(folders, [
            Path(r"Z:\_Rodar") / "21-11",
            Path(r"Z:\_Rodar") / REPOSICOES_SUBDIR / "21-11",
        ])

    def test_custom_rule_tipo_also_tries_both_pedido_first(self):
        folders = candidate_artwork_folders(r"Z:\_Rodar", datetime(2026, 11, 21, 10, 0), "Teste")
        self.assertEqual(folders, [
            Path(r"Z:\_Rodar") / "21-11",
            Path(r"Z:\_Rodar") / REPOSICOES_SUBDIR / "21-11",
        ])

    def test_blank_root_returns_no_candidates(self):
        self.assertEqual(candidate_artwork_folders("", datetime(2026, 11, 21), "Pedido"), [])


class ResolveArtworkPathTests(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_dir.cleanup)
        self.root = Path(self._tmp_dir.name)

    def test_finds_file_in_pedido_folder(self):
        folder = self.root / "21-11"
        folder.mkdir(parents=True)
        _make_jpeg(folder / "arte.jpeg", width=100, height=50)

        found = resolve_artwork_path(str(self.root), "arte.jpeg", datetime(2026, 11, 21), "Pedido")
        self.assertEqual(found, folder / "arte.jpeg")

    def test_finds_file_in_reposicoes_folder(self):
        folder = self.root / REPOSICOES_SUBDIR / "21-11"
        folder.mkdir(parents=True)
        _make_jpeg(folder / "arte.jpeg", width=100, height=50)

        found = resolve_artwork_path(str(self.root), "arte.jpeg", datetime(2026, 11, 21), "Reposição")
        self.assertEqual(found, folder / "arte.jpeg")

    def test_unknown_tipo_falls_back_to_reposicoes_when_pedido_missing(self):
        folder = self.root / REPOSICOES_SUBDIR / "21-11"
        folder.mkdir(parents=True)
        _make_jpeg(folder / "arte.jpeg", width=100, height=50)

        found = resolve_artwork_path(str(self.root), "arte.jpeg", datetime(2026, 11, 21), "")
        self.assertEqual(found, folder / "arte.jpeg")

    def test_missing_file_returns_none(self):
        found = resolve_artwork_path(str(self.root), "nao-existe.jpeg", datetime(2026, 11, 21), "Pedido")
        self.assertIsNone(found)

    def test_finds_file_nested_in_a_subfolder_of_the_day_folder(self):
        """Achado do usuário (22/11/2026): o arquivo pode estar numa
        subpasta dentro da pasta do dia (ex.: organizada por cliente),
        não só direto nela."""
        folder = self.root / "21-11" / "Cliente X" / "Pedido 42"
        folder.mkdir(parents=True)
        _make_jpeg(folder / "arte.jpeg", width=100, height=50)

        found = resolve_artwork_path(str(self.root), "arte.jpeg", datetime(2026, 11, 21), "Pedido")
        self.assertEqual(found, folder / "arte.jpeg")

    def test_finds_file_nested_in_a_subfolder_of_the_reposicoes_day_folder(self):
        folder = self.root / REPOSICOES_SUBDIR / "21-11" / "Cliente X"
        folder.mkdir(parents=True)
        _make_jpeg(folder / "arte.jpeg", width=100, height=50)

        found = resolve_artwork_path(str(self.root), "arte.jpeg", datetime(2026, 11, 21), "Reposição")
        self.assertEqual(found, folder / "arte.jpeg")

    def test_never_matches_a_same_named_file_in_a_different_day_folder(self):
        wrong_day = self.root / "20-11" / "arte.jpeg"
        wrong_day.parent.mkdir(parents=True)
        _make_jpeg(wrong_day, width=100, height=50)

        found = resolve_artwork_path(str(self.root), "arte.jpeg", datetime(2026, 11, 21), "Pedido")
        self.assertIsNone(found)

    def test_filename_with_bracket_characters_is_matched_literally_not_as_a_glob_pattern(self):
        folder = self.root / "21-11" / "sub"
        folder.mkdir(parents=True)
        tricky_name = "pedido [1] (2).jpeg"
        _make_jpeg(folder / tricky_name, width=100, height=50)

        found = resolve_artwork_path(str(self.root), tricky_name, datetime(2026, 11, 21), "Pedido")
        self.assertEqual(found, folder / tricky_name)


class BuildRollThumbnailTests(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_dir.cleanup)
        self.root = Path(self._tmp_dir.name)

    def test_image_height_follows_its_own_aspect_ratio_not_real_length(self):
        """Pedido do usuário (25/11/2026), revertendo a decisão de
        23/11/2026 (ver histórico desta mesma classe de testes no
        CHANGELOG): esticar/repetir a arte pra "bater" com o comprimento
        real levou a três correções em cima do mesmo problema (distorção,
        depois repetição visível, depois colunas gigantes). O jeito certo
        é mostrar a arte real do jeito que ela é — só escalada pra bater a
        LARGURA da coluna, preservando a proporção original — igual a
        colar o arquivo de verdade na miniatura. Arquivo 200×100 (2:1),
        escalado pra largura 100, dá 50px de altura, nunca os 30px que o
        `length_m` escolhido daria."""
        path = self.root / "a.jpeg"
        _make_jpeg(path, width=200, height=100)  # 2:1

        result = build_roll_thumbnail(
            [ThumbnailItem(label="a.jpeg", length_m=0.003, artwork_path=path)],
            target_width_px=100, max_height_px=10_000, dpi=254,
        )
        self.assertEqual(result.width, 100)
        # 50px da arte + 40px da faixa com o nome do arquivo em cima dela
        # (LABEL_BAND_HEIGHT_CM 0.4cm a 254dpi — pedido do usuário, 26/11/2026).
        self.assertEqual(result.height, 90)

    def test_pdf_artwork_height_follows_its_own_aspect_ratio_not_real_length(self):
        path = self.root / "a.pdf"
        _make_pdf(path, width=200, height=400)  # 1:2

        result = build_roll_thumbnail(
            [ThumbnailItem(label="a.pdf", length_m=0.0077, artwork_path=path)],
            target_width_px=100, max_height_px=10_000, dpi=254,
        )
        self.assertEqual(result.width, 100)
        self.assertEqual(result.height, 240)  # 200px da arte + 40px da faixa do nome

    def test_small_artwork_is_shown_once_never_tiled_regardless_of_real_length(self):
        """Achado do usuário (24/11/2026 → revertido em 25/11/2026): uma
        amostra pequena (quase quadrada) representando um comprimento real
        bem maior não deve mais ser repetida (tile) pra preencher esse
        comprimento — isso virou colunas gigantes (ver 1.6.72/1.6.74 no
        CHANGELOG). Agora a arte real aparece UMA vez só, do jeito que é,
        mesmo com um `length_m` enorme."""
        path = self.root / "amostra.png"
        with Image.new("RGB", (100, 10), (10, 20, 30)) as source:
            for x in range(100):
                source.putpixel((x, 0), (255, 0, 0))
            source.save(path)

        with build_roll_thumbnail(
            [ThumbnailItem(label=path.name, length_m=10.0, artwork_path=path)],
            target_width_px=100, max_height_px=100_000, dpi=254,
        ) as result:
            # Altura é só a da arte real (10px) + a faixa do nome do
            # arquivo em cima (40px) — nunca repetida pra tentar preencher
            # os 10m de `length_m`.
            self.assertEqual(result.size, (100, 50))
            self.assertEqual(result.getpixel((0, 40)), (255, 0, 0))
            self.assertEqual(result.getpixel((0, 45)), (10, 20, 30))

    def test_tall_artwork_is_shown_whole_never_cropped_regardless_of_real_length(self):
        """Simétrico ao teste acima: uma arte real mais alta que o
        comprimento real do item (`length_m` minúsculo) também não é mais
        cortada pra "bater" com o comprimento — aparece inteira, do jeito
        que é."""
        path = self.root / "alta.png"
        with Image.new("RGB", (100, 40), (10, 20, 30)) as source:
            for x in range(100):
                source.putpixel((x, 0), (255, 0, 0))
                source.putpixel((x, 39), (0, 255, 0))
            source.save(path)

        with build_roll_thumbnail(
            [ThumbnailItem(label=path.name, length_m=0.0001, artwork_path=path)],
            target_width_px=100, max_height_px=10_000, dpi=254,
        ) as result:
            # 40px da arte + 40px da faixa do nome do arquivo em cima dela.
            self.assertEqual(result.size, (100, 80))
            self.assertEqual(result.getpixel((0, 40)), (255, 0, 0))
            self.assertEqual(result.getpixel((0, 79)), (0, 255, 0))

    def test_transparent_artwork_is_composited_on_white(self):
        path = self.root / "transparente.png"
        with Image.new("RGBA", (100, 40), (0, 0, 0, 0)) as source:
            source.putpixel((20, 20), (255, 0, 0, 128))
            source.save(path)

        # `length_m` é irrelevante pro tamanho do bloco (só a arte real
        # importa) — testa só a composição sobre fundo branco.
        with build_roll_thumbnail(
            [ThumbnailItem(label=path.name, length_m=0.004, artwork_path=path)],
            target_width_px=100, max_height_px=100, dpi=254,
        ) as result:
            self.assertEqual(result.getpixel((0, 0)), (255, 255, 255))
            # (20, 20) na arte original — deslocado 40px pra baixo pela
            # faixa do nome do arquivo em cima dela.
            self.assertEqual(result.getpixel((20, 60)), (255, 127, 127))

    def test_palette_transparency_is_composited_on_white(self):
        path = self.root / "paleta.png"
        with Image.new("P", (100, 40), 0) as source:
            source.putpalette([0, 0, 0, 255, 0, 0] + [0] * 762)
            source.putpixel((20, 20), 1)
            source.save(path, transparency=0)

        with build_roll_thumbnail(
            [ThumbnailItem(label=path.name, length_m=0.004, artwork_path=path)],
            target_width_px=100, max_height_px=100, dpi=254,
        ) as result:
            self.assertEqual(result.getpixel((0, 0)), (255, 255, 255))
            # (20, 20) na arte original — deslocado 40px pra baixo pela
            # faixa do nome do arquivo em cima dela.
            self.assertEqual(result.getpixel((20, 60)), (255, 0, 0))

    def test_corrupt_artwork_keeps_placeholder_and_following_items(self):
        corrupt = self.root / "corrompida.png"
        corrupt.write_bytes(b"invalid image")
        valid = self.root / "valida.png"
        with Image.new("RGB", (100, 20), "red") as source:
            source.save(valid)

        with build_roll_thumbnail(
            [
                ThumbnailItem(label=corrupt.name, length_m=0.01, artwork_path=corrupt),
                ThumbnailItem(label=valid.name, length_m=0.002, artwork_path=valid),
            ],
            target_width_px=100, max_height_px=200, dpi=254,
        ) as result:
            # Placeholder tem altura FIXA (NOT_FOUND_BLOCK_HEIGHT_CM, 8cm a
            # 254dpi = 800px) — maior que `max_height_px` (200), então entra
            # inteiro na própria coluna (item isolado maior que o limite,
            # mesma regra de sempre) e o item válido seguinte vai pra uma
            # coluna nova.
            self.assertEqual(result.size, (200, 800))
            self.assertEqual(result.getpixel((0, 0)), (120, 120, 120))
            # Linha 10 da arte válida, na 2ª coluna — deslocada 40px pra
            # baixo pela faixa do nome do arquivo em cima dela.
            self.assertEqual(result.getpixel((150, 50)), (255, 0, 0))

    def test_items_stack_vertically_in_order(self):
        path_a = self.root / "a.jpeg"
        path_b = self.root / "b.jpeg"
        _make_jpeg(path_a, width=100, height=30)
        _make_jpeg(path_b, width=100, height=20)

        result = build_roll_thumbnail(
            [
                ThumbnailItem(label="a.jpeg", length_m=0.003, artwork_path=path_a),
                ThumbnailItem(label="b.jpeg", length_m=0.002, artwork_path=path_b),
            ],
            target_width_px=100, max_height_px=10_000, dpi=254,
        )
        self.assertEqual(result.width, 100)
        # (40 faixa + 30 arte) + (40 faixa + 20 arte) + a linha separadora
        # entre os dois (SEPARATOR_HEIGHT_CM 0.05cm a 254dpi = 5px) —
        # pedido do usuário (26/11/2026): sem moldura nenhuma, duas artes
        # reais coladas ficavam impossíveis de diferenciar uma da outra,
        # e sem o nome em cima não dava pra saber de qual arquivo cada
        # pedaço veio.
        self.assertEqual(result.height, 135)

    def test_separator_line_is_drawn_between_consecutive_items_in_a_column(self):
        """Pedido do usuário (26/11/2026): "separação visual entre as
        miniaturas pra poder diferenciar onde começa um arquivo e termina
        outro" — uma linha fina e escura na junção entre dois itens
        empilhados na mesma coluna, nunca antes do primeiro item."""
        path_a = self.root / "a.jpeg"
        path_b = self.root / "b.jpeg"
        _make_jpeg(path_a, width=100, height=30, color=(255, 255, 255))
        _make_jpeg(path_b, width=100, height=20, color=(255, 255, 255))

        result = build_roll_thumbnail(
            [
                ThumbnailItem(label="a.jpeg", length_m=0.003, artwork_path=path_a),
                ThumbnailItem(label="b.jpeg", length_m=0.002, artwork_path=path_b),
            ],
            target_width_px=100, max_height_px=10_000, dpi=254,
        )
        # Nenhuma linha no topo (antes do primeiro item) — (50, 0) cai
        # dentro da própria faixa do nome do arquivo, fundo branco.
        self.assertEqual(result.getpixel((50, 0)), (255, 255, 255))
        # Primeiro bloco = faixa do nome (40px) + arte (30px) = 70px.
        # Linha separadora logo abaixo dele (y=70..74, 5px a 254dpi),
        # antes do segundo bloco (faixa do 2º arquivo) começar em y=75.
        self.assertEqual(result.getpixel((50, 72)), (0, 0, 0))
        self.assertEqual(result.getpixel((50, 76)), (255, 255, 255))

    def test_missing_file_becomes_outlined_placeholder_without_failing(self):
        result = build_roll_thumbnail(
            [ThumbnailItem(label="sumiu.jpeg", length_m=1.0, artwork_path=None)],
            target_width_px=100, max_height_px=10_000, dpi=100,
        )
        self.assertEqual(result.width, 100)
        # 8cm (NOT_FOUND_BLOCK_HEIGHT_CM) a 100dpi ≈ 315px — nunca o 1m real.
        self.assertAlmostEqual(result.height, 315, delta=2)
        # Borda do retângulo (ver _PLACEHOLDER_BORDER) no canto — nunca um
        # bloco cinza sólido (fácil de confundir com avanço de longe) nem
        # branco puro (igual um avanço de verdade).
        self.assertEqual(result.getpixel((0, 0)), (120, 120, 120))
        self.assertNotEqual(result.getpixel((0, 0)), (255, 255, 255))

    def test_not_found_placeholder_height_is_fixed_regardless_of_real_length(self):
        """Mesmo raciocínio do avanço/ESPAÇO (ver
        test_gap_becomes_fixed_height_block_with_length_label): sem arte
        real pra mostrar, o comprimento real não deve influenciar o
        tamanho do bloco — só aparece como texto dentro dele."""
        small = build_roll_thumbnail(
            [ThumbnailItem(label="sumiu.jpeg", length_m=0.001, artwork_path=None)],
            target_width_px=100, max_height_px=100_000, dpi=100,
        )
        large = build_roll_thumbnail(
            [ThumbnailItem(label="sumiu.jpeg", length_m=50.0, artwork_path=None)],
            target_width_px=100, max_height_px=100_000, dpi=100,
        )
        self.assertEqual(small.height, large.height)

    def test_gap_becomes_fixed_height_block_with_length_label(self):
        """Achado do usuário (24/11/2026): um avanço de vários metros
        ocupava a miniatura inteira sem acrescentar informação nenhuma —
        agora vira sempre um retângulo de altura FIXA (GAP_BLOCK_HEIGHT_CM),
        nunca proporcional ao comprimento real; o comprimento vira só o
        texto "ESPAÇO DE <length_m>m" centralizado dentro dele."""
        result = build_roll_thumbnail(
            [ThumbnailItem(label="avanço", length_m=4.87, artwork_path=None, is_gap=True)],
            target_width_px=200, max_height_px=10_000, dpi=100,
        )
        self.assertEqual(result.width, 200)
        # 2cm (GAP_BLOCK_HEIGHT_CM) a 100dpi ≈ 79px — nunca os 4,87m reais.
        self.assertAlmostEqual(result.height, 79, delta=2)
        # Borda do retângulo, mesma cor do aviso "Arquivo não encontrado".
        self.assertEqual(result.getpixel((0, 0)), (120, 120, 120))
        # Fundo longe da borda e do texto centralizado continua branco.
        self.assertEqual(result.getpixel((5, 5)), (255, 255, 255))

    def test_gap_font_prefers_a_real_truetype_font_for_accented_text(self):
        """Achado real (24/11/2026): ImageFont.load_default() (o bitmap
        embutido do Pillow) não tem o glifo de "Ç" — "ESPAÇO" virava um
        quadrado vazio (glifo ausente) no lugar do Ç. _load_gap_font
        precisa preferir uma fonte de verdade do Windows (Nexor é
        Windows-only), que cobre acentuação latina."""
        font = _load_gap_font(20)
        self.assertIsInstance(font, ImageFont.FreeTypeFont)

    def test_gap_font_falls_back_to_default_without_raising(self):
        with patch("core.roll_thumbnail._GAP_FONT_CANDIDATES", ()):
            font = _load_gap_font(20)
        self.assertIsNotNone(font)

    def test_exceeding_max_height_wraps_into_a_new_column(self):
        path = self.root / "a.jpeg"
        _make_jpeg(path, width=100, height=60)

        result = build_roll_thumbnail(
            [
                ThumbnailItem(label="a.jpeg", length_m=0.006, artwork_path=path),
                ThumbnailItem(label="a.jpeg", length_m=0.006, artwork_path=path),
            ],
            target_width_px=100, max_height_px=100, dpi=254,  # 60+60=120 > 100 -> quebra
        )
        self.assertEqual(result.width, 200)  # duas colunas
        # cada coluna com 1 item só: 40px da faixa do nome + 60px da arte.
        self.assertEqual(result.height, 100)

    def test_single_item_taller_than_limit_is_never_split(self):
        path = self.root / "a.jpeg"
        _make_jpeg(path, width=100, height=150)

        result = build_roll_thumbnail(
            [ThumbnailItem(label="a.jpeg", length_m=0.015, artwork_path=path)],
            target_width_px=100, max_height_px=100, dpi=254,
        )
        self.assertEqual(result.width, 100)  # uma coluna só
        # item inteiro (150px) + faixa do nome (40px), mesmo excedendo o limite.
        self.assertEqual(result.height, 190)

    def test_decode_failure_after_a_successful_dimension_peek_keeps_the_planned_height(self):
        """A 1ª passada (layout) só lê as DIMENSÕES do arquivo — se a
        decodificação de verdade falhar depois, na 2ª passada (ex.:
        cabeçalho válido, conteúdo corrompido no meio), o bloco vira o
        aviso de "não encontrado" do MESMO tamanho já reservado no
        layout, nunca o tamanho padrão (NOT_FOUND_BLOCK_HEIGHT_CM) —
        senão desalinharia o resto da coluna."""
        path = self.root / "a.jpeg"
        _make_jpeg(path, width=100, height=60)  # label(40) + arte(60) = 100px a 254dpi

        with patch(
            "core.roll_thumbnail._open_artwork_image", side_effect=RuntimeError("boom"),
        ):
            result = build_roll_thumbnail(
                [ThumbnailItem(label="a.jpeg", length_m=0.006, artwork_path=path)],
                target_width_px=100, max_height_px=10_000, dpi=254,
            )

        # Altura planejada (100px), não os 800px do placeholder padrão.
        self.assertEqual(result.height, 100)

    def test_never_holds_more_than_one_decoded_artwork_in_memory_at_once(self):
        """O motivo real de existir a 1ª passada (ver docstring do
        módulo): a versão antiga desta função guardava a imagem CHEIA já
        decodificada de CADA item numa lista até o final, o que esgotava
        a memória num rolo real comprido o bastante — daí pra frente todo
        item seguinte virava "Arquivo não encontrado" por falta de RAM.
        Confere que nunca há mais de uma arte real aberta ao mesmo tempo:
        conta aberturas vs. fechamentos de _open_artwork_image."""
        paths = []
        for i in range(5):
            path = self.root / f"item{i}.jpeg"
            _make_jpeg(path, width=100, height=20 + i)
            paths.append(path)

        from core import roll_thumbnail as rt_module
        real_open = rt_module._open_artwork_image
        concurrent = {"current": 0, "max_seen": 0}

        def _tracked_open(path, target_width_px):
            img = real_open(path, target_width_px)
            concurrent["current"] += 1
            concurrent["max_seen"] = max(concurrent["max_seen"], concurrent["current"])
            original_close = img.close

            def _close():
                concurrent["current"] -= 1
                original_close()

            img.close = _close
            return img

        items = [ThumbnailItem(label=p.name, length_m=0.001, artwork_path=p) for p in paths]
        with patch("core.roll_thumbnail._open_artwork_image", side_effect=_tracked_open):
            build_roll_thumbnail(items, target_width_px=100, max_height_px=10_000, dpi=254)

        self.assertEqual(concurrent["max_seen"], 1)
        self.assertEqual(concurrent["current"], 0)


class ArtworkBlockHeightPeekTests(unittest.TestCase):
    """_artwork_block_height_px (pedido do usuário, 30/11/2026): mesma
    altura final que _open_artwork_image/_scale_to_width_px produziria,
    lida só das dimensões do arquivo, nunca decodificando os pixels."""

    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_dir.cleanup)
        self.root = Path(self._tmp_dir.name)

    def test_image_height_matches_the_real_scaled_height(self):
        from core.roll_thumbnail import _artwork_block_height_px, _open_artwork_image

        path = self.root / "a.jpeg"
        _make_jpeg(path, width=200, height=100)

        peeked = _artwork_block_height_px(path, 150)
        with _open_artwork_image(path, 150) as real:
            self.assertEqual(peeked, real.height)

    def test_pdf_height_matches_the_real_rendered_height(self):
        from core.roll_thumbnail import _artwork_block_height_px, _open_artwork_image

        path = self.root / "a.pdf"
        _make_pdf(path, width=200, height=400)

        peeked = _artwork_block_height_px(path, 150)
        with _open_artwork_image(path, 150) as real:
            self.assertEqual(peeked, real.height)

    def test_corrupt_file_raises_instead_of_returning_a_bogus_height(self):
        from core.roll_thumbnail import _artwork_block_height_px

        corrupt = self.root / "corrompida.png"
        corrupt.write_bytes(b"invalid image")

        with self.assertRaises(Exception):
            _artwork_block_height_px(corrupt, 100)


class RenderRollThumbnailToFileTests(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_dir.cleanup)
        self.root = Path(self._tmp_dir.name)

    def test_saves_a_real_jpeg_file_with_dpi_metadata(self):
        path = self.root / "a.jpeg"
        _make_jpeg(path, width=200, height=100)
        out = self.root / "miniatura.jpg"

        render_roll_thumbnail_to_file(
            [ThumbnailItem(label="a.jpeg", length_m=0.01, artwork_path=path)],
            out, target_width_cm=10.0, dpi=100,
        )
        self.assertTrue(out.exists())
        with Image.open(out) as img:
            self.assertEqual(img.format, "JPEG")
            self.assertEqual(img.info.get("dpi"), (100, 100))

    def test_leaves_no_tmp_file_or_broken_output_when_save_fails(self):
        """Achado do usuário (23/11/2026): um rolo de produção real deixou
        um JPG de 0 bytes quando o encoder falhou no meio (nesse caso,
        dimensão passando do limite do JPEG — ver test abaixo pro ajuste
        automático). Mesmo numa falha de salvamento genuinamente
        inesperada (simulada aqui), `output_path` nunca deve ficar num
        estado quebrado, e o arquivo temporário nunca deve sobrar."""
        path = self.root / "a.jpeg"
        _make_jpeg(path, width=200, height=100)
        out = self.root / "miniatura.jpg"

        with patch("PIL.Image.Image.save", side_effect=OSError("encoder error -2 when writing image file")):
            with self.assertRaises(OSError):
                render_roll_thumbnail_to_file(
                    [ThumbnailItem(label="a.jpeg", length_m=0.01, artwork_path=path)],
                    out, target_width_cm=10.0, dpi=100,
                )

        self.assertFalse(out.exists())
        self.assertFalse(out.with_name(out.name + ".tmp").exists())

    def test_very_long_roll_is_scaled_down_to_stay_under_the_jpeg_dimension_limit(self):
        """Um rolo longo o bastante pra precisar de muitas colunas ultrapassa
        o limite de largura do encoder JPEG (achado real do usuário,
        23/11/2026, ver core/roll_thumbnail.py:_JPEG_MAX_DIMENSION_PX) — a
        miniatura inteira (nunca só uma dimensão) é reduzida pra caber,
        com o DPI salvo ajustado na mesma proporção, em vez de deixar o
        salvamento falhar com um JPG de 0 bytes."""
        path = self.root / "a.jpeg"
        _make_jpeg(path, width=50, height=50)
        out = self.root / "miniatura.jpg"

        items = [
            ThumbnailItem(label=f"item{i}", length_m=0.02, artwork_path=path)
            for i in range(6)
        ]
        with patch("core.roll_thumbnail._JPEG_MAX_DIMENSION_PX", 80):
            render_roll_thumbnail_to_file(
                items, out, target_width_cm=10.0, dpi=100, max_length_cm=0.01,
            )

        self.assertTrue(out.exists())
        with Image.open(out) as img:
            self.assertLessEqual(max(img.size), 80)
            dpi = img.info.get("dpi")
            self.assertIsNotNone(dpi)
            self.assertLess(dpi[0], 100)


class RenderRollThumbnailToPdfTests(unittest.TestCase):
    """Gabarito MOBILE (pedido do usuário, 01/12/2026, substituindo o JPG
    único das tentativas de 30/11/2026): "o gabarito mobile não abriu no
    telefone, ficou grande pra mandar pelo whatsapp e compartilhado pelo
    drive não funcionou" — uma página de PDF por item, em vez de uma
    imagem única."""

    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_dir.cleanup)
        self.root = Path(self._tmp_dir.name)

    def test_saves_one_page_per_item_in_printing_order(self):
        path_a = self.root / "a.jpeg"
        path_b = self.root / "b.jpeg"
        _make_jpeg(path_a, width=100, height=30)
        _make_jpeg(path_b, width=100, height=20)
        out = self.root / "miniatura_mobile.pdf"

        render_roll_thumbnail_to_pdf(
            [
                ThumbnailItem(label="a.jpeg", length_m=0.003, artwork_path=path_a),
                ThumbnailItem(label="b.jpeg", length_m=0.002, artwork_path=path_b),
            ],
            out, target_width_cm=10.0, dpi=254,
        )

        self.assertTrue(out.exists())
        with fitz.open(str(out)) as doc:
            self.assertEqual(doc.page_count, 2)
            # target_width_cm=10cm a 254dpi = 1000px de largura — a arte
            # 100x30 escala 10x (pra bater a largura), virando 300px de
            # altura; + 40px da faixa do nome = 340px, convertido pra
            # pontos (72/254 por px).
            page1 = doc.load_page(0)
            self.assertAlmostEqual(page1.rect.height, 340 * 72 / 254, delta=1)
            # Arte 100x20 escala pra 200px de altura; + 40px da faixa.
            page2 = doc.load_page(1)
            self.assertAlmostEqual(page2.rect.height, 240 * 72 / 254, delta=1)

    def test_gap_and_missing_file_become_their_own_pages_without_failing(self):
        out = self.root / "miniatura_mobile.pdf"

        render_roll_thumbnail_to_pdf(
            [
                ThumbnailItem(label="avanço", length_m=2.0, artwork_path=None, is_gap=True),
                ThumbnailItem(label="sumiu.jpeg", length_m=1.0, artwork_path=None),
            ],
            out, target_width_cm=10.0, dpi=100,
        )

        self.assertTrue(out.exists())
        with fitz.open(str(out)) as doc:
            self.assertEqual(doc.page_count, 2)

    def test_never_holds_more_than_one_decoded_artwork_in_memory_at_once(self):
        """Mesma garantia de build_roll_thumbnail (ver docstring do
        módulo) — cada página é desenhada e inserida no PDF antes de
        passar pra próxima, nunca mais de uma arte real decodificada ao
        mesmo tempo."""
        paths = []
        for i in range(5):
            path = self.root / f"item{i}.jpeg"
            _make_jpeg(path, width=100, height=20 + i)
            paths.append(path)

        from core import roll_thumbnail as rt_module
        real_open = rt_module._open_artwork_image
        concurrent = {"current": 0, "max_seen": 0}

        def _tracked_open(path, target_width_px):
            img = real_open(path, target_width_px)
            concurrent["current"] += 1
            concurrent["max_seen"] = max(concurrent["max_seen"], concurrent["current"])
            original_close = img.close

            def _close():
                concurrent["current"] -= 1
                original_close()

            img.close = _close
            return img

        items = [ThumbnailItem(label=p.name, length_m=0.001, artwork_path=p) for p in paths]
        out = self.root / "miniatura_mobile.pdf"
        with patch("core.roll_thumbnail._open_artwork_image", side_effect=_tracked_open):
            render_roll_thumbnail_to_pdf(items, out, target_width_cm=10.0, dpi=100)

        self.assertEqual(concurrent["max_seen"], 1)
        self.assertEqual(concurrent["current"], 0)

    def test_leaves_no_tmp_file_when_save_fails(self):
        path = self.root / "a.jpeg"
        _make_jpeg(path, width=100, height=30)
        out = self.root / "miniatura_mobile.pdf"

        with patch("fitz.Document.save", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                render_roll_thumbnail_to_pdf(
                    [ThumbnailItem(label="a.jpeg", length_m=0.003, artwork_path=path)],
                    out, target_width_cm=10.0, dpi=100,
                )

        self.assertFalse(out.exists())
        self.assertFalse(out.with_name(out.name + ".tmp").exists())


class ScaleToFitDimensionLimitTests(unittest.TestCase):
    def test_image_within_limit_is_returned_unchanged(self):
        img = Image.new("RGB", (40, 20), "white")
        out, dpi = _scale_to_fit_dimension_limit(img, 300, max_dimension_px=100)
        self.assertIs(out, img)
        self.assertEqual(dpi, 300)

    def test_image_over_limit_is_scaled_down_preserving_aspect_and_dpi_proportionally(self):
        img = Image.new("RGB", (400, 100), "white")
        out, dpi = _scale_to_fit_dimension_limit(img, 300, max_dimension_px=100)
        self.assertEqual(out.size, (100, 25))
        self.assertEqual(dpi, 75)


if __name__ == "__main__":
    unittest.main()
