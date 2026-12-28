"""Testes de modules.operacao.ui.PXPrintLogsUI._export_roll_thumbnail e
.on_generate_gabarito — achado/pedido do usuário (22/11/2026, retomado
26/11/2026): miniatura visual do rolo ("Gabarito"), chamada depois do
rolo já salvo em on_export OU sob demanda pelo botão "Gerar Gabarito"
(ver core/roll_thumbnail.py pro desenho completo). Chama os métodos
direto num SimpleNamespace, sem instanciar nenhum widget — mesmo padrão
de _make_operacao_app em tests/test_prisma_report.py."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from modules.operacao.ui import PXPrintLogsUI


def _make_app(*, machine: str = "M1") -> SimpleNamespace:
    return SimpleNamespace(Jobs=[object()], machine=machine)


class ExportRollThumbnailTests(unittest.TestCase):
    def test_blank_rodar_dir_skips_generation_without_error(self):
        app = _make_app()
        with patch("modules.operacao.ui.load_export_cfg", return_value={"artwork_rodar_dir": ""}), \
             patch("modules.operacao.ui.render_roll_thumbnail_to_file") as mock_render:
            PXPrintLogsUI._export_roll_thumbnail(app, Path("/x/jpg"), "base", 17.0, 300, 0)
        mock_render.assert_not_called()

    def test_configured_rodar_dir_renders_with_the_export_width_and_dpi(self):
        """generate_mobile=False isola só a variante normal — ver
        test_also_renders_the_mobile_variant_by_default pra confirmar que
        o padrão (sem passar generate_normal/generate_mobile) gera as
        duas, e test_mobile_variant_uses_its_own_width_and_dpi pra
        confirmar os valores próprios da variante mobile."""
        app = _make_app()
        items = [object()]
        with patch("modules.operacao.ui.load_export_cfg", return_value={"artwork_rodar_dir": r"Z:\_Rodar"}), \
             patch("modules.operacao.ui.build_thumbnail_items", return_value=items) as mock_build, \
             patch("modules.operacao.ui.resolve_thumbnail_output_path", return_value=Path("/x/jpg/base_miniatura.jpg")) as mock_resolve, \
             patch("modules.operacao.ui.render_roll_thumbnail_to_file") as mock_render:
            PXPrintLogsUI._export_roll_thumbnail(
                app, Path("/x/jpg"), "base", 21.0, 300, 90, generate_mobile=False,
            )

        mock_build.assert_called_once_with(app.Jobs, r"Z:\_Rodar")
        mock_resolve.assert_called_once_with("M1", Path("/x/jpg"), "base")
        mock_render.assert_called_once_with(
            items, Path("/x/jpg/base_miniatura.jpg"),
            target_width_cm=21.0, dpi=300, quality=95, rotation=90,
        )

    def test_also_renders_the_mobile_variant_by_default(self):
        """Pedido do usuário (26/11/2026): o botão "Gerar Gabarito" (ver
        on_generate_gabarito) chama este método sem passar
        generate_normal/generate_mobile — os valores padrão (True, True)
        precisam gerar as DUAS variantes, não só a normal. A variante
        mobile (PDF, pedido do usuário, 01/12/2026) não chama mais
        resolve_thumbnail_output_path — o caminho vem de
        resolve_mobile_comprovante_dir (ver test_mobile_variant_uses_
        its_own_width_and_pdf_format abaixo)."""
        app = _make_app()
        with patch("modules.operacao.ui.load_export_cfg", return_value={"artwork_rodar_dir": r"Z:\_Rodar"}), \
             patch("modules.operacao.ui.build_thumbnail_items", return_value=[object()]), \
             patch("modules.operacao.ui.resolve_thumbnail_output_path") as mock_resolve, \
             patch("modules.operacao.ui.resolve_mobile_comprovante_dir", return_value=Path("/x/jpg/Mobile")), \
             patch("modules.operacao.ui.render_roll_thumbnail_to_file") as mock_render, \
             patch("modules.operacao.ui.render_roll_thumbnail_to_pdf") as mock_render_pdf:
            PXPrintLogsUI._export_roll_thumbnail(app, Path("/x/jpg"), "base", 21.0, 300, 90)

        # Só o Gabarito NORMAL ainda usa resolve_thumbnail_output_path.
        mock_resolve.assert_called_once()
        mock_render.assert_called_once()
        mock_render_pdf.assert_called_once()

    def test_mobile_variant_uses_its_own_width_and_pdf_format(self):
        """DPI do mobile = o mesmo DPI do normal (ver _MOBILE_THUMB_DPI em
        modules/operacao/ui.py). A LARGURA (bem menor) e o formato PDF —
        uma página por item, pedido do usuário (01/12/2026): "o gabarito
        mobile não abriu no telefone, ficou grande pra mandar pelo
        whatsapp e compartilhado pelo drive não funcionou" — distinguem
        o mobile do normal agora."""
        app = _make_app()
        with patch(
            "modules.operacao.ui.load_export_cfg",
            return_value={
                "artwork_rodar_dir": r"Z:\_Rodar",
                "thumb_mobile_width_mode": "custom",
                "thumb_mobile_width_cm_custom": 9.0,
            },
        ), patch("modules.operacao.ui.build_thumbnail_items", return_value=[object()]), \
             patch(
                 "modules.operacao.ui.resolve_mobile_comprovante_dir", return_value=Path("/x/jpg/Mobile"),
             ) as mock_mobile_dir, \
             patch("modules.operacao.ui.render_roll_thumbnail_to_pdf") as mock_render:
            PXPrintLogsUI._export_roll_thumbnail(
                app, Path("/x/jpg"), "base", 21.0, 300, 90, generate_normal=False,
            )

        mock_render.assert_called_once()
        args, kwargs = mock_render.call_args
        self.assertEqual(kwargs["target_width_cm"], 9.0)
        self.assertEqual(kwargs["dpi"], 300)
        # Caminho vem da mesma pasta do comprovante mobile (pedido do
        # usuário, 03/12/2026: "cria uma pasta separada dos comprovantes
        # normais... para os comprovantes e miniaturas mobile").
        mock_mobile_dir.assert_called_once_with("", Path("/x/jpg"))
        self.assertEqual(args[1], Path("/x/jpg/Mobile/base_miniatura_mobile.pdf"))

    def test_mobile_variant_never_applies_the_printer_mirror_rotation(self):
        """Achado do usuário (02/12/2026): o Gabarito mobile saía na
        horizontal em vez de vertical — `rotation` (parâmetro recebido
        por `_export_roll_thumbnail`, vindo de `printer.jpg_rotation`,
        pra orientar o JPG espelhado físico que vai pra RIP) estava
        sendo aplicado também ao PDF mobile, que é só pra leitura humana
        numa tela de celular e deve ficar sempre na orientação natural
        de cada bloco. `rotation=90` aqui simula uma impressora
        configurada com rotação física — mesmo assim o PDF mobile tem
        que ir com rotation=0."""
        app = _make_app()
        with patch("modules.operacao.ui.load_export_cfg", return_value={"artwork_rodar_dir": r"Z:\_Rodar"}), \
             patch("modules.operacao.ui.build_thumbnail_items", return_value=[object()]), \
             patch("modules.operacao.ui.resolve_mobile_comprovante_dir", return_value=Path("/x/jpg/Mobile")), \
             patch("modules.operacao.ui.render_roll_thumbnail_to_pdf") as mock_render:
            PXPrintLogsUI._export_roll_thumbnail(
                app, Path("/x/jpg"), "base", 21.0, 300, 90, generate_normal=False,
            )

        mock_render.assert_called_once()
        self.assertEqual(mock_render.call_args.kwargs["rotation"], 0)

    def test_mobile_variant_ignores_printer_specific_thumb_output_dir(self):
        """Pedido explícito do usuário (01/12/2026): comprovantes e
        Gabarito mobile no mesmo esquema de pastas do comprovante mobile
        — mesmo com a impressora tendo thumb_output_dir próprio
        configurado (o que SIM desvia o Gabarito normal, ver
        resolve_thumbnail_output_path), o mobile continua sempre na
        pasta resolvida por resolve_mobile_comprovante_dir, nunca na
        pasta própria da impressora."""
        app = _make_app()
        with patch(
            "modules.operacao.ui.load_export_cfg",
            return_value={"artwork_rodar_dir": r"Z:\_Rodar"},
        ), patch("modules.operacao.ui.build_thumbnail_items", return_value=[object()]), \
             patch(
                 "modules.operacao.ui.find_printer_by_display_name",
                 return_value=SimpleNamespace(thumb_output_dir=r"Z:\GabaritoM1"),
             ), patch(
                 "modules.operacao.ui.resolve_mobile_comprovante_dir", return_value=Path("/x/jpg/Mobile"),
             ), patch("modules.operacao.ui.render_roll_thumbnail_to_pdf") as mock_render:
            PXPrintLogsUI._export_roll_thumbnail(
                app, Path("/x/jpg"), "base", 21.0, 300, 90, generate_normal=False,
            )

        args, _ = mock_render.call_args
        self.assertEqual(args[1], Path("/x/jpg/Mobile/base_miniatura_mobile.pdf"))

    def test_mobile_variant_uses_the_configured_mobile_comprovante_dir(self):
        """`mobile_comprovante_output_dir` (Configurações · Exportação)
        vale pro Gabarito mobile também, não só pro comprovante mobile —
        os dois sempre na MESMA pasta (pedido do usuário, 03/12/2026)."""
        app = _make_app()
        with patch(
            "modules.operacao.ui.load_export_cfg",
            return_value={
                "artwork_rodar_dir": r"Z:\_Rodar",
                "mobile_comprovante_output_dir": r"Z:\MobileCustom",
            },
        ), patch("modules.operacao.ui.build_thumbnail_items", return_value=[object()]), \
             patch(
                 "modules.operacao.ui.resolve_mobile_comprovante_dir", return_value=Path(r"Z:\MobileCustom"),
             ) as mock_mobile_dir, \
             patch("modules.operacao.ui.render_roll_thumbnail_to_pdf") as mock_render:
            PXPrintLogsUI._export_roll_thumbnail(
                app, Path("/x/jpg"), "base", 21.0, 300, 90, generate_normal=False,
            )

        mock_mobile_dir.assert_called_once_with(r"Z:\MobileCustom", Path("/x/jpg"))
        args, _ = mock_render.call_args
        self.assertEqual(args[1], Path(r"Z:\MobileCustom") / "base_miniatura_mobile.pdf")

    def test_blank_rodar_dir_skips_generation_without_error_even_with_only_mobile(self):
        app = _make_app()
        with patch("modules.operacao.ui.load_export_cfg", return_value={"artwork_rodar_dir": ""}), \
             patch("modules.operacao.ui.render_roll_thumbnail_to_file") as mock_render:
            PXPrintLogsUI._export_roll_thumbnail(
                app, Path("/x/jpg"), "base", 17.0, 300, 0, generate_normal=False, generate_mobile=True,
            )
        mock_render.assert_not_called()

    def test_both_flags_false_skips_entirely_without_touching_filesystem(self):
        app = _make_app()
        with patch("modules.operacao.ui.load_export_cfg", return_value={"artwork_rodar_dir": r"Z:\_Rodar"}), \
             patch("modules.operacao.ui.build_thumbnail_items") as mock_build, \
             patch("modules.operacao.ui.render_roll_thumbnail_to_file") as mock_render:
            PXPrintLogsUI._export_roll_thumbnail(
                app, Path("/x/jpg"), "base", 17.0, 300, 0, generate_normal=False, generate_mobile=False,
            )
        mock_build.assert_not_called()
        mock_render.assert_not_called()


def _make_full_app(*, machine="M1", jobs=None, roll_name="M1-0001", target_cm=17.0):
    status = MagicMock()
    status.cget.return_value = "Pronto"
    return SimpleNamespace(
        Jobs=jobs if jobs is not None else [object()],
        machine=machine,
        status=status,
        _get_roll_name=lambda: roll_name,
        _get_thumbnail_target_cm=lambda: target_cm,
        _export_roll_thumbnail=MagicMock(),
    )


class GenerateGabaritoButtonTests(unittest.TestCase):
    """Botão "Gerar Gabarito" (pedido do usuário, 26/11/2026): gera a
    miniatura do rolo sob demanda, sem depender de "Fechar Rolo" nem da
    opção "gerar automaticamente" em Configurações · Exportação."""

    def test_warns_without_jobs(self):
        app = _make_full_app(jobs=[])
        with patch("modules.operacao.ui.messagebox") as mock_mb:
            PXPrintLogsUI.on_generate_gabarito(app)
        mock_mb.showwarning.assert_called_once()
        app._export_roll_thumbnail.assert_not_called()

    def test_warns_when_rodar_dir_not_configured(self):
        app = _make_full_app()
        with patch("modules.operacao.ui.load_export_cfg", return_value={"artwork_rodar_dir": ""}), \
             patch("modules.operacao.ui.messagebox") as mock_mb:
            PXPrintLogsUI.on_generate_gabarito(app)
        mock_mb.showwarning.assert_called_once()
        app._export_roll_thumbnail.assert_not_called()

    def test_generates_using_export_config_width_dpi_and_printer_rotation(self):
        """Pasta padrão é a de PDFs/comprovantes, não mais a de JPGs
        (pedido do usuário, 30/11/2026: Gabarito normal e mobile juntos
        do comprovante normal/mobile na mesma pasta)."""
        app = _make_full_app(machine="M1", roll_name="M1-0001", target_cm=21.0)
        with patch(
            "modules.operacao.ui.load_export_cfg",
            return_value={"artwork_rodar_dir": r"Z:\_Rodar", "mirror_jpg_dpi": 300},
        ), patch(
            "modules.operacao.ui.find_printer_by_display_name",
            return_value=SimpleNamespace(jpg_rotation=270),
        ), patch(
            "modules.operacao.ui.pdf_dir", return_value=Path("/x/pdf"),
        ), patch("modules.operacao.ui.messagebox") as mock_mb:
            PXPrintLogsUI.on_generate_gabarito(app)

        app._export_roll_thumbnail.assert_called_once()
        default_dir, roll_name, target_cm, dpi, rotation = app._export_roll_thumbnail.call_args[0]
        self.assertEqual(default_dir, Path("/x/pdf"))
        # Nome do arquivo final é sempre o nome do rolo puro (pedido do
        # usuário, 26/11/2026) — ver resolve_thumbnail_output_path.
        self.assertEqual(roll_name, "M1-0001")
        self.assertEqual(target_cm, 21.0)
        self.assertEqual(dpi, 300)
        self.assertEqual(rotation, 270)
        mock_mb.showinfo.assert_called_once()
        mock_mb.showerror.assert_not_called()

    def test_shows_error_message_without_raising_when_generation_fails(self):
        app = _make_full_app()
        app._export_roll_thumbnail.side_effect = RuntimeError("boom")
        with patch(
            "modules.operacao.ui.load_export_cfg", return_value={"artwork_rodar_dir": r"Z:\_Rodar"},
        ), patch(
            "modules.operacao.ui.find_printer_by_display_name", return_value=None,
        ), patch(
            "modules.operacao.ui.pdf_dir", return_value=Path("/x/pdf"),
        ), patch("modules.operacao.ui.messagebox") as mock_mb:
            PXPrintLogsUI.on_generate_gabarito(app)

        mock_mb.showerror.assert_called_once()
        mock_mb.showinfo.assert_not_called()


if __name__ == "__main__":
    unittest.main()
