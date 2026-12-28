"""Testes de persistência do campo `report_style` (Clássico/Prisma/Mint) em
core/export_config.py — ver [[tests/test_report_filename_tag.py]] pro
sufixo de nome de arquivo que consome esse valor. Usa o mesmo padrão de
isolamento de tests/test_config_hardening.py (patch de
core.config._config_path), já que módulos usam
core.config.module_config_path (derivado dali) pra gravar."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import config
from core.export_config import (
    REPORT_STYLE_CLASSIC,
    REPORT_STYLE_MINT,
    REPORT_STYLE_PRISMA,
    VALID_REPORT_STYLES,
    load_export_cfg,
    save_export_cfg,
)


class IsolatedExportConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.json"
        self.patcher = patch("core.config._config_path", return_value=self.path)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        dirs = patch("core.config._ensure_dirs")
        dirs.start()
        self.addCleanup(dirs.stop)

    def _module_path(self) -> Path:
        return config.module_config_path("Exportacao")


class ReportStyleDefaultsTests(IsolatedExportConfigTest):
    def test_fresh_install_defaults_to_classic(self):
        cfg = load_export_cfg()
        self.assertEqual(cfg["report_style"], REPORT_STYLE_CLASSIC)

    def test_old_config_without_report_style_key_still_resolves_to_classic(self):
        """Simula uma instalação existente, que salvou Exportacao.json
        antes do campo report_style existir."""
        module_path = self._module_path()
        module_path.write_text(
            json.dumps({"report_mode_default": "summary", "mirror_jpg_width_mode": "21"}),
            encoding="utf-8",
        )
        cfg = load_export_cfg()
        self.assertEqual(cfg["report_style"], REPORT_STYLE_CLASSIC)
        # Campos antigos continuam intactos — adicionar o default novo não
        # pisou em nada que já existia.
        self.assertEqual(cfg["report_mode_default"], "summary")
        self.assertEqual(cfg["mirror_jpg_width_mode"], "21")

    def test_explicit_prisma_choice_persists_across_reload(self):
        cfg = load_export_cfg()
        cfg["report_style"] = REPORT_STYLE_PRISMA
        save_export_cfg(cfg)

        reloaded = load_export_cfg()
        self.assertEqual(reloaded["report_style"], REPORT_STYLE_PRISMA)

    def test_saving_other_fields_does_not_reset_report_style_back_to_classic(self):
        cfg = load_export_cfg()
        cfg["report_style"] = REPORT_STYLE_PRISMA
        save_export_cfg(cfg)

        cfg2 = load_export_cfg()
        cfg2["mirror_jpg_width_mode"] = "21"
        save_export_cfg(cfg2)

        self.assertEqual(load_export_cfg()["report_style"], REPORT_STYLE_PRISMA)

    def test_valid_report_styles_are_exactly_classic_prisma_and_mint(self):
        self.assertEqual(VALID_REPORT_STYLES, {REPORT_STYLE_CLASSIC, REPORT_STYLE_PRISMA, REPORT_STYLE_MINT})

    def test_explicit_mint_choice_persists_across_reload(self):
        cfg = load_export_cfg()
        cfg["report_style"] = REPORT_STYLE_MINT
        save_export_cfg(cfg)

        reloaded = load_export_cfg()
        self.assertEqual(reloaded["report_style"], REPORT_STYLE_MINT)


class MintReportVariantDefaultsTests(IsolatedExportConfigTest):
    """"mint_preview_theme" (visualização Light/Dark) e "mint_print_mode"
    (impressão padrão/econômica) — ver core/mint_report.py. Instalações
    existentes e novas sempre começam em Light/padrão, mesmo padrão de
    `report_style` acima."""

    def test_fresh_install_defaults_to_light_and_standard(self):
        cfg = load_export_cfg()
        self.assertEqual(cfg["mint_preview_theme"], "light")
        self.assertEqual(cfg["mint_print_mode"], "standard")

    def test_old_config_without_mint_keys_still_resolves_to_defaults(self):
        module_path = self._module_path()
        module_path.write_text(
            json.dumps({"report_style": REPORT_STYLE_MINT}), encoding="utf-8",
        )
        cfg = load_export_cfg()
        self.assertEqual(cfg["mint_preview_theme"], "light")
        self.assertEqual(cfg["mint_print_mode"], "standard")

    def test_explicit_dark_and_economic_choices_persist_across_reload(self):
        cfg = load_export_cfg()
        cfg["mint_preview_theme"] = "dark"
        cfg["mint_print_mode"] = "economic"
        save_export_cfg(cfg)

        reloaded = load_export_cfg()
        self.assertEqual(reloaded["mint_preview_theme"], "dark")
        self.assertEqual(reloaded["mint_print_mode"], "economic")


class ThumbnailWidthDefaultsTests(IsolatedExportConfigTest):
    """Largura do JPG ROLO (miniatura visual do rolo) é uma configuração
    própria, separada da largura do JPG espelhado (achado do usuário,
    23/11/2026) — antes a miniatura reaproveitava `mirror_jpg_width_mode`
    sem que isso fosse uma escolha."""

    def test_fresh_install_defaults_to_17cm(self):
        cfg = load_export_cfg()
        self.assertEqual(cfg["thumb_jpg_width_mode"], "17")
        self.assertEqual(cfg["thumb_jpg_width_cm_custom"], 17.0)

    def test_old_config_without_thumb_width_key_still_resolves_to_default(self):
        """Simula uma instalação existente, que salvou Exportacao.json
        antes deste campo existir (já com uma largura de espelhado
        diferente do padrão)."""
        module_path = self._module_path()
        module_path.write_text(
            json.dumps({"mirror_jpg_width_mode": "21"}), encoding="utf-8",
        )
        cfg = load_export_cfg()
        self.assertEqual(cfg["thumb_jpg_width_mode"], "17")
        self.assertEqual(cfg["mirror_jpg_width_mode"], "21")

    def test_custom_thumb_width_independent_from_mirror_width(self):
        cfg = load_export_cfg()
        cfg["mirror_jpg_width_mode"] = "21"
        cfg["thumb_jpg_width_mode"] = "custom"
        cfg["thumb_jpg_width_cm_custom"] = 9.5
        save_export_cfg(cfg)

        reloaded = load_export_cfg()
        self.assertEqual(reloaded["mirror_jpg_width_mode"], "21")
        self.assertEqual(reloaded["thumb_jpg_width_mode"], "custom")
        self.assertEqual(reloaded["thumb_jpg_width_cm_custom"], 9.5)


if __name__ == "__main__":
    unittest.main()
