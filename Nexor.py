from __future__ import annotations

import importlib
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from core.version import __version__
from core.release_notes import load_release_notes
from core.config import load_config as load_pxcore_config, save_config as save_pxcore_config
from core.logging_config import configure_logging, get_logger, log_exception
from core import theme
from core.ui import card, dialog_header, page_heading, page_scroll_container, status_bar
from core.printers import (
    Printer,
    load_printers,
    save_printers,
    add_or_update_printer,
    remove_printer,
)
from core.station import (
    load_station_id,
    load_station_operator,
    save_station_id,
    save_station_operator,
)

_logger = get_logger(__name__)

# Root precisa ser TkinterDnD.Tk para drag & drop
try:
    from tkinterdnd2 import TkinterDnD  # type: ignore
    RootBase = TkinterDnD.Tk
except Exception:
    RootBase = tk.Tk


# Módulos do app, na ordem em que aparecem no menu lateral.
MODULES: list[tuple[str, str]] = [
    ("Operação", "modules.operacao"),
    ("Planejador", "modules.planejador"),
    ("Registros", "modules.registros"),
]

SETTINGS_TITLE = "Configurações"
MANUAL_TITLE = "Manual"
RELEASE_NOTES_TITLE = "Notas da versão"


def _safe_import(name: str):
    try:
        return importlib.import_module(name)
    except Exception as e:
        log_exception(_logger, "Module import failed", e)
        return e


# =========================
# Main App
# =========================
class Nexor(RootBase):
    def __init__(self) -> None:
        super().__init__()
        # PXCore config (cria dirs e config automaticamente)
        try:
            self.px_cfg = load_pxcore_config()
        except Exception as e:
            log_exception(_logger, "Application configuration failed to load", e)
            self.px_cfg = None
            messagebox.showwarning(
                "PXCore",
                f"Falha ao carregar configurações do PXCore.\n\n{type(e).__name__}: {e}",
                parent=self,
            )

        self.title(f"Nexor v{__version__}")
        self.geometry("1280x800")
        self.minsize(980, 600)

        self._pages: dict[str, ttk.Frame] = {}
        self._page_uis: dict[str, object] = {}
        self._nav_buttons: dict[str, ttk.Button] = {}
        self._theme_buttons: dict[str, ttk.Button] = {}
        self.current_module: str | None = None
        self._status_var = tk.StringVar(value="Pronto · Nexor carregado")

        # Tema: aplica o salvo (ou o padrão) e garante que diálogos novos,
        # de qualquer módulo, já nasçam com o tema atual aplicado.
        theme.install_toplevel_autotheme()
        theme.apply_theme(self, getattr(self.px_cfg, "theme_name", theme.DEFAULT_THEME))
        # Mantém a grade de temas coerente mesmo quando o tema é aplicado por
        # outro caminho que não o clique no cartão.
        theme.on_theme_changed(lambda _key: self._mark_active_theme())

        # Menu
        self._build_menu()

        # Layout: menu lateral fixo à esquerda + área de conteúdo à direita
        self._build_sidebar_layout()

        # abre no primeiro módulo
        self.load_module(MODULES[0][0])

    def report_callback_exception(self, exc_type, exc_value, exc_traceback) -> None:
        """Mantém a interface aberta e torna falhas de callbacks visíveis."""
        log_exception(_logger, "Interface action failed", exc_value)
        messagebox.showerror(
            "Não foi possível concluir a ação",
            f"{exc_type.__name__}: {exc_value}\n\nA ação não foi concluída. "
            "Confira a mensagem acima antes de tentar novamente.",
            parent=self,
        )

    # =========================
    # Menu
    # =========================
    def _build_menu(self) -> None:
        menubar = tk.Menu(self)

        menu_config = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Configurações", menu=menu_config)
        menu_config.add_command(label="Abrir Configurações", command=self.open_settings)
        menu_config.add_command(label="Gerenciar Impressoras…", command=self.open_printers_dialog)
        menu_config.add_separator()
        menu_config.add_command(label="Abrir Pasta do PXCore", command=self.open_pxcore_folder)

        self.config(menu=menubar)

    # =========================
    # Menu lateral + conteúdo
    # =========================
    def _build_sidebar_layout(self) -> None:
        # Estilos "Nav.TButton"/"NavSelected.TButton"/"Tool.TButton"/
        # "Kicker.TLabel" são configurados centralmente por core/theme.py
        # (já aplicados pela chamada a theme.apply_theme em __init__).
        container = ttk.Frame(self)
        container.pack(fill="both", expand=True)

        # Menu lateral sobre --n-panel, como .nx-side do protótipo.
        sidebar = ttk.Frame(container, width=202, padding=(14, 24), style="Panel.TFrame")
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        logo_row = ttk.Frame(sidebar, style="Panel.TFrame", padding=(10, 0))
        logo_row.pack(fill="x", pady=(0, 28))
        ttk.Label(logo_row, text="N", style="Logo.TLabel").pack(side="left", padx=(0, 10))
        ttk.Label(logo_row, text="nexor.", style="SideLogo.TLabel").pack(side="left")

        ttk.Label(sidebar, text="PRODUÇÃO TÊXTIL", style="Kicker.TLabel").pack(
            anchor="w", pady=(0, 8)
        )
        for title, _module_path in MODULES:
            btn = ttk.Button(
                sidebar, text=title, style="Nav.TButton",
                command=lambda t=title: self.load_module(t),
            )
            btn.pack(fill="x", pady=(0, 6))
            self._nav_buttons[title] = btn

        ttk.Label(sidebar, text="GERENCIAMENTO", style="Kicker.TLabel").pack(
            anchor="w", pady=(22, 8)
        )
        for text, command in (
            ("Impressoras", self.open_printers_dialog),
            ("Tecidos", self.open_fabrics_shortcut),
            ("Pedaços de tecido", self.open_scraps_shortcut),
        ):
            ttk.Button(sidebar, text=text, style="Nav.TButton", command=command).pack(
                fill="x", pady=(0, 6)
            )
        ttk.Label(sidebar, text="AJUDA", style="Kicker.TLabel").pack(
            anchor="w", pady=(22, 8)
        )
        manual_btn = ttk.Button(
            sidebar, text="Manual", style="Nav.TButton",
            command=lambda: self.load_module(MANUAL_TITLE),
        )
        manual_btn.pack(fill="x", pady=(0, 6))
        self._nav_buttons[MANUAL_TITLE] = manual_btn

        release_notes_btn = ttk.Button(
            sidebar, text=RELEASE_NOTES_TITLE, style="Nav.TButton",
            command=lambda: self.load_module(RELEASE_NOTES_TITLE),
        )
        release_notes_btn.pack(fill="x", pady=(0, 6))
        self._nav_buttons[RELEASE_NOTES_TITLE] = release_notes_btn

        settings_btn = ttk.Button(
            sidebar, text="Configurações", style="Nav.TButton",
            command=lambda: self.load_module(SETTINGS_TITLE),
        )
        settings_btn.pack(fill="x", pady=(0, 6))
        self._nav_buttons[SETTINGS_TITLE] = settings_btn

        ttk.Separator(container, orient="vertical").pack(side="left", fill="y")

        content_wrap = ttk.Frame(container)
        content_wrap.pack(side="left", fill="both", expand=True)

        header = ttk.Frame(content_wrap, padding=(26, 16), style="Top.TFrame")
        header.pack(fill="x")
        ttk.Label(header, text="Produção  /", style="TopMuted.TLabel").pack(side="left")
        self._breadcrumb_var = tk.StringVar(value="")
        ttk.Label(header, textvariable=self._breadcrumb_var, style="Top.TLabel").pack(
            side="left", padx=(6, 0)
        )
        ttk.Label(header, text="Produção · ambiente local", style="Badge.TLabel").pack(side="right")
        ttk.Separator(content_wrap).pack(fill="x")

        # A barra de status precisa ser empacotada antes do conteúdo: com o
        # conteúdo em side="left"+expand, ela sobrava só numa fresta à direita.
        status_bar(content_wrap, self._status_var).pack(side="bottom", fill="x")
        ttk.Separator(content_wrap).pack(side="bottom", fill="x")
        self.content = ttk.Frame(content_wrap)
        self.content.pack(side="top", fill="both", expand=True)

    def _ensure_module_built(self, title: str) -> None:
        """Garante que a página exista em self._pages/self._page_uis, sem
        trocar a página visível — usado pelos atalhos de Tecidos/Pedaços de
        tecido, que precisam da UI do Planejador montada só para acessar seus
        diálogos, não para navegar até lá."""
        if title in self._pages:
            return
        page = ttk.Frame(self.content)
        try:
            if title == SETTINGS_TITLE:
                self._build_settings_page(page)
            elif title == MANUAL_TITLE:
                self._build_manual_page(page)
            elif title == RELEASE_NOTES_TITLE:
                self._build_release_notes_page(page)
            else:
                module_path = dict(MODULES).get(title)
                if module_path is None:
                    messagebox.showerror("Nexor", f"Módulo desconhecido: {title}")
                    return
                self._build_module_page(page, title, module_path)
        except Exception as exc:
            log_exception(_logger, "Page initialization failed", exc)
            for child in page.winfo_children():
                child.destroy()
            self._render_error(page, f"Não foi possível carregar {title}.\n\n{type(exc).__name__}: {exc}")
        self._pages[title] = page
        # A página é construída depois da aplicação inicial do tema.
        # Reaplicar aqui é essencial para widgets Tk clássicos (Text,
        # Listbox e Canvas), que não herdam ttk.Style automaticamente.
        theme.apply_theme(self, theme.current_key())

    def load_module(self, title: str) -> None:
        self._ensure_module_built(title)

        if self.current_module is not None and self.current_module in self._pages:
            self._pages[self.current_module].pack_forget()
            if self.current_module in self._nav_buttons:
                self._nav_buttons[self.current_module].configure(style="Nav.TButton")

        self._pages[title].pack(fill="both", expand=True)
        if title in self._nav_buttons:
            self._nav_buttons[title].configure(style="NavSelected.TButton")
        self.current_module = title
        self._breadcrumb_var.set(title)
        self.title(f"Nexor v{__version__} — {title}")

    def _build_module_page(self, page: ttk.Frame, title: str, module_path: str) -> None:
        mod = _safe_import(module_path)
        if isinstance(mod, Exception):
            self._render_error(page, f"Falha ao importar {module_path}:\n\n{type(mod).__name__}: {mod}")
            return

        build_ui = getattr(mod, "build_ui", None)
        if not callable(build_ui):
            self._render_error(page, f"O módulo {module_path} não possui build_ui(parent).")
            return

        try:
            ui = build_ui(page)
            if isinstance(ui, tk.Widget) and not ui.winfo_manager():
                ui.pack(fill="both", expand=True)
            self._page_uis[title] = ui
        except Exception as e:
            log_exception(_logger, "Production module initialization failed", e)
            self._render_error(page, f"Falha ao montar UI de {title}:\n\n{type(e).__name__}: {e}")

    def _build_manual_page(self, page: ttk.Frame) -> None:
        mod = _safe_import("modules.manual")
        if isinstance(mod, Exception):
            self._render_error(page, f"Falha ao carregar o manual:\n\n{type(mod).__name__}: {mod}")
            return

        try:
            ui = mod.build_ui(page)
            if isinstance(ui, tk.Widget) and not ui.winfo_manager():
                ui.pack(fill="both", expand=True)
            self._page_uis[MANUAL_TITLE] = ui
        except Exception as e:
            self._render_error(page, f"Falha ao montar o manual:\n\n{type(e).__name__}: {e}")

    def _build_release_notes_page(self, page: ttk.Frame) -> None:
        subtitle = f"Nexor v{__version__}"
        error = ""
        try:
            notes = load_release_notes(__version__)
        except (OSError, UnicodeError):
            notes = None
            error = "Não foi possível carregar as notas desta versão."

        if notes and notes.date:
            subtitle += f" · Publicada em {notes.date}"
        page_heading(page, RELEASE_NOTES_TITLE, subtitle).pack(
            fill="x", padx=22, pady=(22, 10),
        )

        body = ttk.Frame(page)
        body.pack(fill="both", expand=True, padx=22, pady=(0, 18))
        text = tk.Text(
            body, wrap="word", padx=16, pady=14,
            relief="flat", borderwidth=0, highlightthickness=0,
        )
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        text.tag_configure("heading", font=("", 12, "bold"), spacing1=12, spacing3=6)
        text.tag_configure("item", lmargin1=12, lmargin2=26, spacing3=8)

        if notes is None:
            text.insert("end", error or "Ainda não há notas registradas para esta versão.")
        else:
            for title, items in notes.sections.items():
                text.insert("end", title + "\n", "heading")
                if items:
                    for item in items:
                        text.insert("end", "•  " + item.replace("`", "") + "\n", "item")
                else:
                    text.insert("end", "Nenhum item nesta versão.\n", "item")
        text.configure(state="disabled")

    def _render_error(self, parent: ttk.Frame, text: str) -> None:
        t = tk.Text(parent, wrap="word")
        t.insert("1.0", text)
        t.configure(state="disabled")
        t.pack(fill="both", expand=True, padx=10, pady=10)

    # =========================
    # Atalhos pro Planejador (Tecidos / Pedaços de tecido)
    # =========================
    def open_fabrics_shortcut(self) -> None:
        self._ensure_module_built("Planejador")
        hook = getattr(self._page_uis.get("Planejador"), "open_fabrics_dialog", None)
        if callable(hook):
            hook()
        else:
            messagebox.showerror("Tecidos", "Não foi possível abrir o cadastro de tecidos.")

    def open_scraps_shortcut(self) -> None:
        self._ensure_module_built("Planejador")
        hook = getattr(self._page_uis.get("Planejador"), "open_scraps_dialog", None)
        if callable(hook):
            hook()
        else:
            messagebox.showerror("Pedaços de tecido", "Não foi possível abrir o cadastro de pedaços.")

    # =========================
    # Settings / PXCore
    # =========================
    def open_pxcore_folder(self) -> None:
        try:
            from core.paths import open_in_explorer

            base_dir = getattr(self.px_cfg, "base_dir", None)
            if not base_dir:
                messagebox.showerror("PXCore", "Diretório base não encontrado.")
                return

            open_in_explorer(Path(str(base_dir)))
        except Exception as e:
            messagebox.showerror(
                "Configurações",
                f"Não foi possível abrir a pasta.\n\n{type(e).__name__}: {e}",
            )

    def open_settings(self) -> None:
        """Mantido por compatibilidade (menu "Configurações" → "Abrir
        Configurações") — agora navega pra página em vez de abrir um popup."""
        self.load_module(SETTINGS_TITLE)

    def _build_settings_page(self, page: ttk.Frame) -> None:
        if self.px_cfg is None:
            self._render_error(page, "Config do PXCore não carregou.")
            return

        # A grade de temas com prévias empurra os demais cartões para baixo
        # da dobra em 800 px; a página rola como Planejador e Operação.
        outer, canvas = page_scroll_container(page)
        canvas.master.pack(fill="both", expand=True)

        page_heading(outer, "Configurações",
                     "Aparência, pastas, cadastros e padrões de cada módulo.").pack(fill="x")

        # Aparência vem primeiro no protótipo: as escolhas ficam visíveis sem
        # obrigar o usuário a atravessar o formulário de diretório.
        self._build_appearance_box(outer)

        # ---- Diretório de trabalho ----
        base_box = card(outer, "Diretório de trabalho", padding=14)
        base_box.pack(fill="x", pady=(0, 12))

        ttk.Label(base_box, text="Diretório base do PXCore:").pack(anchor="w")
        base_var = tk.StringVar(value=str(getattr(self.px_cfg, "base_dir", "")))
        base_row = ttk.Frame(base_box)
        base_row.pack(fill="x", pady=(4, 2))
        ttk.Entry(base_row, textvariable=base_var).pack(side="left", fill="x", expand=True)

        def browse_base_dir() -> None:
            chosen = filedialog.askdirectory(title="Selecionar diretório base do PXCore")
            if chosen:
                base_var.set(chosen)

        ttk.Button(base_row, text="Procurar…", command=browse_base_dir).pack(side="left", padx=(6, 0))

        ttk.Label(
            base_box,
            text=(
                "Para usar o mesmo banco de dados (Registros, números sequenciais\n"
                "de rolo) e as mesmas pastas de PDF/JPG em vários computadores, aponte\n"
                "todos eles para a mesma pasta de rede compartilhada aqui."
            ),
            justify="left",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 6))

        def save_base_dir() -> None:
            new_dir = base_var.get().strip()
            if not new_dir:
                messagebox.showerror("Configurações", "Informe um diretório base.")
                return
            previous = self.px_cfg.base_dir
            self.px_cfg.base_dir = new_dir
            try:
                save_pxcore_config(self.px_cfg)
            except Exception:
                self.px_cfg.base_dir = previous
                raise
            messagebox.showinfo(
                "Configurações",
                "Diretório base salvo. Reinicie o aplicativo para aplicar as alterações.",
            )

        btn_row = ttk.Frame(base_box)
        btn_row.pack(fill="x")
        ttk.Button(btn_row, text="Salvar diretório base", command=save_base_dir).pack(side="left")
        ttk.Button(btn_row, text="📁 Abrir pasta", command=self.open_pxcore_folder).pack(
            side="left", padx=(6, 0)
        )

        ttk.Separator(base_box).pack(fill="x", pady=(12, 10))

        ttk.Label(base_box, text="Identificador deste computador:").pack(anchor="w")
        station_var = tk.StringVar(value=load_station_id())
        station_row = ttk.Frame(base_box)
        station_row.pack(fill="x", pady=(4, 2))
        ttk.Entry(station_row, textvariable=station_var, width=18).pack(side="left")

        ttk.Label(
            base_box,
            text=(
                "Se mais de um computador aponta pro mesmo diretório de rede acima, dê um "
                "nome curto a cada um aqui (ex.: PC1, PC2). Esse nome entra no nome do rolo, "
                "logo depois da máquina (ex.: M1_PC1_26-10-2026_0046), como reforço extra "
                "contra dois computadores gerarem rolos com o mesmo número — o que já é raro, "
                "mas pode acontecer se a pasta de rede cair bem na hora de gerar o número num "
                "dos PCs. Fica salvo só neste computador; deixe em branco se usar só um PC."
            ),
            justify="left", wraplength=680, style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 6))

        ttk.Label(base_box, text="Nome do operador deste computador:").pack(anchor="w", pady=(8, 0))
        operator_var = tk.StringVar(value=load_station_operator())
        operator_row = ttk.Frame(base_box)
        operator_row.pack(fill="x", pady=(4, 2))
        ttk.Entry(operator_row, textvariable=operator_var, width=28).pack(side="left")

        ttk.Label(
            base_box,
            text=(
                "Quem fecha/atualiza rolos neste computador — entra no comprovante (PDF e JPG) "
                "como \"Operador de fechamento\". Diferente do operador por iniciais no nome "
                "do arquivo (Configurações → Operação); este aqui é fixo por computador, não "
                "por arquivo. Deixe em branco pra não imprimir essa linha."
            ),
            justify="left", wraplength=680, style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 6))

        def save_station_cb() -> None:
            save_station_id(station_var.get())
            save_station_operator(operator_var.get())
            station_var.set(load_station_id())
            operator_var.set(load_station_operator())
            messagebox.showinfo("Configurações", "Identificador e operador do computador salvos.")

        ttk.Button(base_box, text="Salvar identificador", command=save_station_cb).pack(
            anchor="w"
        )

        # Cadastros de Impressoras/Tecidos/Pedaços de tecido já ficam sempre
        # visíveis no menu lateral ("Gerenciamento") — não duplica os cartões
        # aqui, só aponta pra lá.
        ttk.Label(
            outer,
            text="Cadastros de Impressoras, Tecidos e Pedaços de tecido: menu lateral → Gerenciamento.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 12))

        # ---- Configurações fixas dos módulos (antes espalhadas nas telas) ----
        try:
            from modules import configuracoes
        except Exception as e:  # noqa: BLE001
            self._render_error(outer, f"Falha ao carregar configurações dos módulos:\n\n{type(e).__name__}: {e}")
            return
        section_boxes = []
        for build in (
            configuracoes.build_print_types_section,
            configuracoes.build_exportacao_section,
            configuracoes.build_operacao_section,
            configuracoes.build_planejador_section,
            configuracoes.build_registros_section,
            configuracoes.build_backup_section,
            configuracoes.build_vendedores_section,
        ):
            section_box = build(outer, self._on_module_settings_saved)
            section_box.pack(fill="x", pady=(12, 0))
            section_boxes.append(section_box)

        save_all_row = ttk.Frame(outer)
        save_all_row.pack(fill="x", pady=(16, 24))
        ttk.Button(
            save_all_row,
            text="Salvar todas as configurações",
            style="Accent.TButton",
            command=lambda: self._save_all_settings(section_boxes),
        ).pack(anchor="w")

    def _save_all_settings(self, section_boxes: list) -> None:
        """Salva de uma vez as seções de Configurações que têm algo a
        persistir (Tipos de impressão, Operação, Planejador — Registros só
        tem a ação de reclassificar, que já age na hora). Cada seção valida
        os próprios campos e avisa o erro específico; esta função só agrega
        o resultado final."""
        any_section = False
        all_ok = True
        for section_box in section_boxes:
            save_fn = getattr(section_box, "save", None)
            if not callable(save_fn):
                continue
            any_section = True
            try:
                if save_fn() is False:
                    all_ok = False
            except Exception as e:  # noqa: BLE001
                all_ok = False
                log_exception(_logger, "Settings section failed to save", e)
                messagebox.showerror(
                    "Configurações", f"Falha ao salvar uma das seções.\n\n{type(e).__name__}: {e}"
                )

        if not any_section:
            return

        if all_ok:
            self._status_var.set("Todas as configurações foram salvas")
            messagebox.showinfo("Configurações", "Todas as configurações foram salvas.")
        else:
            messagebox.showwarning(
                "Configurações",
                "Algumas seções não foram salvas — corrija o que foi indicado e clique em "
                "\"Salvar todas as configurações\" de novo.",
            )

    def _on_module_settings_saved(self, module_title: str) -> None:
        """Repassa a configuração nova para a página já aberta, sem reiniciar."""
        hook = getattr(self._page_uis.get(module_title), "reload_settings", None)
        if callable(hook):
            try:
                hook()
            except Exception as e:  # noqa: BLE001
                messagebox.showwarning(
                    module_title,
                    f"Configuração salva, mas a tela aberta não recarregou.\n\n{type(e).__name__}: {e}",
                )
        self._status_var.set(f"Configurações de {module_title} salvas")

    def _build_appearance_box(self, outer: ttk.Frame) -> None:
        box = card(outer, "Aparência", padding=14)
        box.pack(fill="x", pady=(0, 12))

        self._theme_current_var = tk.StringVar(value="")
        ttk.Label(box, textvariable=self._theme_current_var, style="Muted.TLabel").pack(
            anchor="w", pady=(0, 6)
        )

        # Escolha de tema é ocasional (normalmente só uma vez) — fica
        # recolhida por padrão pra não empurrar o resto da página pra baixo.
        self._theme_grid_state = {"open": False}
        grid_wrap = ttk.Frame(box)

        def toggle_theme_grid() -> None:
            self._theme_grid_state["open"] = not self._theme_grid_state["open"]
            if self._theme_grid_state["open"]:
                grid_wrap.pack(fill="x", pady=(4, 0))
                btn_toggle_theme.configure(text="Mudar tema ▾")
            else:
                grid_wrap.pack_forget()
                btn_toggle_theme.configure(text="Mudar tema ▸")

        btn_toggle_theme = ttk.Button(box, text="Mudar tema ▸", command=toggle_theme_grid)
        btn_toggle_theme.pack(anchor="w")

        grid = ttk.Frame(grid_wrap)
        grid.pack(fill="x", pady=(10, 0))

        self._theme_check_vars: dict[str, tk.StringVar] = {}
        for i, key in enumerate(theme.theme_keys_for_picker()):
            spec = theme.get_spec(key)
            # Cartão = .nx-theme-choice; a borda vira highlight do Frame para
            # poder ficar com 2 px da cor de destaque quando ativo.
            choice = tk.Frame(grid, highlightthickness=1, borderwidth=0, cursor="hand2")
            choice.grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0, 14), pady=(0, 14))

            preview = tk.Canvas(choice, height=74, highlightthickness=0, borderwidth=0, cursor="hand2")
            preview._nx_static = True  # cores do tema exibido, não do tema ativo
            preview.pack(fill="x", padx=9, pady=(9, 9))
            preview.bind("<Configure>", lambda e, c=preview, s=spec: self._draw_theme_preview(c, s))

            label_row = ttk.Frame(choice)
            label_row.pack(fill="x", padx=9)
            name = ttk.Label(label_row, text=spec.label, style="PanelStrong.TLabel")
            name.pack(side="left")
            check_var = tk.StringVar(value="")
            check = ttk.Label(label_row, textvariable=check_var, style="Panel.TLabel")
            check.pack(side="right")
            self._theme_check_vars[key] = check_var
            desc = ttk.Label(choice, text=spec.description, style="PanelMuted.TLabel")
            desc.pack(anchor="w", padx=9, pady=(2, 9))

            for widget in (choice, preview, label_row, name, check, desc):
                widget.bind("<Button-1>", lambda _e, k=key: self._select_theme(k))
            self._theme_buttons[key] = choice

        for c in range(3):
            grid.columnconfigure(c, weight=1, uniform="theme")

        ttk.Label(
            grid_wrap, text="Aplicação imediata em todas as telas. A escolha fica salva neste computador.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(6, 0))

        self._mark_active_theme()

    @staticmethod
    def _draw_theme_preview(canvas: tk.Canvas, spec: "theme.ThemeSpec") -> None:
        w = max(canvas.winfo_width(), 60)
        h = 74
        side = int(w * 0.25)
        canvas.delete("all")
        canvas.configure(background=spec.bg)
        canvas.create_rectangle(0, 0, side, h, fill=spec.panel, outline="")
        canvas.create_rectangle(10, 10, side - 10, 13, fill=spec.brand, outline="")
        for y in (21, 29, 37):
            canvas.create_rectangle(10, y, side - 10, y + 2, fill=spec.muted, outline="")
        canvas.create_rectangle(side + 10, 10, side + int((w - side) * 0.55), 13,
                                fill=spec.text, outline="")
        canvas.create_rectangle(side + 10, 21, w - 10, 39, fill=spec.panel, outline="")
        canvas.create_rectangle(w - 10 - int((w - side) * 0.22), 58, w - 10, 63,
                                fill=spec.brand, outline="")

    def _select_theme(self, key: str) -> None:
        if self.px_cfg is not None:
            previous = self.px_cfg.theme_name
            self.px_cfg.theme_name = key
            try:
                save_pxcore_config(self.px_cfg)
            except Exception:
                self.px_cfg.theme_name = previous
                raise
        theme.apply_theme(self, key)
        self._mark_active_theme()

    def _mark_active_theme(self) -> None:
        if not self._theme_buttons:
            return
        active = theme.current_key()
        current = theme.get_spec(active)
        if hasattr(self, "_theme_current_var"):
            self._theme_current_var.set(f"Tema atual: {current.label}")
        for key, choice in self._theme_buttons.items():
            is_active = key == active
            choice.configure(
                background=current.panel,
                highlightthickness=2 if is_active else 1,
                highlightbackground=current.brand if is_active else current.line,
                highlightcolor=current.brand if is_active else current.line,
            )
            self._theme_check_vars[key].set("✓" if is_active else "")

    # =========================
    # Impressoras
    # =========================
    def open_printers_dialog(self) -> None:
        printers: list[Printer] = load_printers()
        selected_key: dict[str, str | None] = {"value": None}

        win = tk.Toplevel(self)
        win.title("Gerenciar Impressoras")
        win.geometry("760x480")
        win.transient(self)
        win.grab_set()

        frm = ttk.Frame(win, padding=12)
        frm.pack(fill="both", expand=True)
        dialog_header(frm, "Impressoras", "Máquinas disponíveis e destino dos JPGs espelhados.").pack(fill="x")

        cols = (
            "display_name", "name", "computer", "speed", "log_dir", "jpg_dir", "jpg_filename",
            "thumb_dir", "thumb_filename", "jpg_rot", "sec_log", "notes",
        )
        tree = ttk.Treeview(frm, columns=cols, show="headings", height=8)
        for col, txt, w in [
            ("display_name", "Nome de exibição", 100),
            ("name", "Nome completo", 150),
            ("computer", "Computador", 130),
            ("speed", "Velocidade (m/min)", 100),
            ("log_dir", "Pasta dos logs", 190),
            ("jpg_dir", "Pasta do JPG espelhado", 190),
            ("jpg_filename", "Nome do arquivo", 120),
            ("thumb_dir", "Pasta da miniatura", 190),
            ("thumb_filename", "Nome da miniatura", 120),
            ("jpg_rot", "Orientação", 80),
            ("sec_log", "Log adicional", 110),
            ("notes", "Observações", 120),
        ]:
            tree.heading(col, text=txt)
            tree.column(col, width=w, anchor="w")
        tree.pack(fill="both", expand=True, pady=(0, 10))

        form = ttk.Frame(frm)
        form.pack(fill="x")

        ttk.Label(form, text="Nome completo:").grid(row=0, column=0, sticky="w")
        var_name = tk.StringVar()
        ttk.Entry(form, textvariable=var_name, width=28).grid(row=0, column=1, sticky="w", padx=6, pady=2)

        ttk.Label(form, text="Nome de exibição (ex.: M1):").grid(row=0, column=2, sticky="w", padx=(12, 0))
        var_display = tk.StringVar()
        ttk.Entry(form, textvariable=var_display, width=14).grid(row=0, column=3, sticky="w", padx=6, pady=2)

        ttk.Label(form, text="Velocidade (m/min):").grid(row=1, column=0, sticky="w")
        var_speed = tk.StringVar(value="1.50")
        ttk.Entry(form, textvariable=var_speed, width=10).grid(row=1, column=1, sticky="w", padx=6, pady=2)

        ttk.Label(form, text="Observações:").grid(row=1, column=2, sticky="w", padx=(12, 0))
        var_notes = tk.StringVar()
        ttk.Entry(form, textvariable=var_notes, width=28).grid(row=1, column=3, sticky="w", padx=6, pady=2)

        def on_detect_speed() -> None:
            paths = filedialog.askopenfilenames(
                title="Selecionar log(s) .txt desta impressora",
                filetypes=[("Log de impressão", "*.txt"), ("Todos os arquivos", "*.*")],
            )
            if not paths:
                return

            from modules.operacao.parser import parse_log_txt, read_log_general_fields
            from modules.operacao.m1_check import extract_speed_samples

            this_computer = var_computer_name.get().strip()
            accepted: list[tuple[str, float, float, float]] = []
            skipped: list[tuple[str, str]] = []

            for p in paths:
                name = Path(p).name
                job = parse_log_txt(p)
                if job is None:
                    # Não é um log por-arquivo (Mimaki) reconhecido — tenta
                    # como log diário físico (M1/JetPrime): um arquivo só
                    # pode conter vários lotes, cada um vira uma amostra
                    # própria na conferência (sem filtro de ComputerName,
                    # que não existe nesse formato).
                    samples, recognized = extract_speed_samples(Path(p))
                    if recognized <= 0:
                        skipped.append((name, "log inválido (sem EndTime ou formato não reconhecido)"))
                    elif not samples:
                        skipped.append((name, "log diário reconhecido, mas sem lote físico concluído sem erro"))
                    else:
                        for label, length_m, elapsed_min in samples:
                            accepted.append((f"{name} — {label}", length_m, elapsed_min, length_m / elapsed_min))
                    continue
                if job.start_time is None:
                    skipped.append((name, "sem horário inicial (StartTime) no log"))
                    continue
                elapsed_min = (job.end_time - job.start_time).total_seconds() / 60.0
                if elapsed_min <= 0:
                    skipped.append((name, "tempo decorrido inválido"))
                    continue
                if job.height_mm <= 0:
                    skipped.append((name, "sem comprimento impresso (HeightMM) no log"))
                    continue
                if this_computer:
                    cn = (read_log_general_fields(p).get("ComputerName") or "").strip()
                    if cn and cn.lower() != this_computer.lower():
                        skipped.append((name, f'log é do computador "{cn}", não de "{this_computer}"'))
                        continue
                length_m = job.height_mm / 1000.0
                accepted.append((name, length_m, elapsed_min, length_m / elapsed_min))

            if not accepted:
                detail = "\n".join(f"- {n}: {r}" for n, r in skipped[:12])
                messagebox.showwarning(
                    "Detectar velocidade",
                    "Nenhum log utilizável para calcular a velocidade.\n\n"
                    + (detail or "Nenhum arquivo selecionado tinha os dados necessários."),
                )
                return

            self._open_speed_review_dialog(
                win, accepted, skipped, on_accept=lambda v: var_speed.set(f"{v:.2f}")
            )

        ttk.Button(form, text="Detectar velocidade de log(s)…", command=on_detect_speed).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(0, 2)
        )
        ttk.Label(
            form,
            text=(
                "Calcula a velocidade real a partir de um ou mais logs .txt — log por-arquivo "
                "(comprimento ÷ tempo entre início e fim) ou log diário físico, tipo M1/JetPrime "
                "(uma amostra por lote concluído sem erro). Mostra uma conferência antes de "
                "preencher o campo — nunca aplica sozinho."
            ),
            style="Muted.TLabel", wraplength=680, justify="left",
        ).grid(row=3, column=0, columnspan=4, sticky="w", pady=(0, 6))

        ttk.Label(form, text="Pasta do JPG espelhado:").grid(row=4, column=0, sticky="w", pady=(2, 0))
        var_jpg_dir = tk.StringVar()
        ttk.Entry(form, textvariable=var_jpg_dir, width=46).grid(
            row=4, column=1, columnspan=2, sticky="we", padx=6, pady=(2, 0)
        )

        def on_browse_jpg_dir() -> None:
            folder = filedialog.askdirectory(title="Pasta para salvar o JPG espelhado desta impressora")
            if folder:
                var_jpg_dir.set(folder)

        ttk.Button(form, text="Procurar…", command=on_browse_jpg_dir).grid(
            row=4, column=3, sticky="w", padx=6, pady=(2, 0)
        )

        ttk.Label(form, text="Nome do arquivo do JPG:").grid(row=5, column=0, sticky="w", pady=(2, 0))
        var_jpg_filename = tk.StringVar()
        ttk.Entry(form, textvariable=var_jpg_filename, width=28).grid(
            row=5, column=1, sticky="w", padx=6, pady=(2, 0)
        )
        ttk.Label(
            form,
            text="(opcionais — cada módulo decide se usa isso ou a pasta padrão)",
            style="Muted.TLabel",
        ).grid(row=6, column=1, columnspan=3, sticky="w", padx=6)

        ttk.Label(form, text="Pasta da miniatura do rolo:").grid(row=7, column=0, sticky="w", pady=(2, 0))
        var_thumb_dir = tk.StringVar()
        ttk.Entry(form, textvariable=var_thumb_dir, width=46).grid(
            row=7, column=1, columnspan=2, sticky="we", padx=6, pady=(2, 0)
        )

        def on_browse_thumb_dir() -> None:
            folder = filedialog.askdirectory(title="Pasta para salvar a miniatura do rolo desta impressora")
            if folder:
                var_thumb_dir.set(folder)

        ttk.Button(form, text="Procurar…", command=on_browse_thumb_dir).grid(
            row=7, column=3, sticky="w", padx=6, pady=(2, 0)
        )

        ttk.Label(form, text="Nome do arquivo da miniatura:").grid(row=8, column=0, sticky="w", pady=(2, 0))
        var_thumb_filename = tk.StringVar()
        ttk.Entry(form, textvariable=var_thumb_filename, width=28).grid(
            row=8, column=1, sticky="w", padx=6, pady=(2, 0)
        )
        ttk.Label(
            form,
            text=(
                "(opcionais — miniatura do rolo impresso, ver Configurações · Exportação; "
                "sem a pasta da origem das artes configurada ali, nada é gerado)"
            ),
            style="Muted.TLabel", wraplength=500,
        ).grid(row=8, column=2, columnspan=2, sticky="w", padx=6)

        ttk.Label(form, text="Orientação do JPG espelhado:").grid(row=9, column=0, sticky="w", pady=(10, 0))
        rot_row = ttk.Frame(form)
        rot_row.grid(row=9, column=1, columnspan=3, sticky="w", pady=(10, 0))
        var_jpg_rotation = tk.IntVar(value=0)
        for text, value in (("0°", 0), ("90°", 90), ("180°", 180), ("270°", 270)):
            ttk.Radiobutton(rot_row, text=text, value=value, variable=var_jpg_rotation).pack(
                side="left", padx=(0, 10)
            )

        var_sec_enabled = tk.BooleanVar(value=False)
        var_sec_folder = tk.StringVar()

        ttk.Checkbutton(
            form, text="Log adicional (cruza com outro log pra confirmar a impressão real)",
            variable=var_sec_enabled,
        ).grid(row=10, column=0, columnspan=4, sticky="w", pady=(8, 0))

        ttk.Label(form, text="Pasta do log adicional:").grid(row=11, column=0, sticky="w", pady=(2, 0))
        ent_sec_folder = ttk.Entry(form, textvariable=var_sec_folder, width=46)
        ent_sec_folder.grid(row=11, column=1, columnspan=2, sticky="we", padx=6, pady=(2, 0))

        def on_browse_sec_folder() -> None:
            folder = filedialog.askdirectory(title="Pasta do log adicional (log diário da impressão real)")
            if folder:
                var_sec_folder.set(folder)

        btn_sec_folder = ttk.Button(form, text="Procurar…", command=on_browse_sec_folder)
        btn_sec_folder.grid(row=11, column=3, sticky="w", padx=6, pady=(2, 0))

        def _update_sec_folder_state(*_a) -> None:
            state = "normal" if var_sec_enabled.get() else "disabled"
            ent_sec_folder.configure(state=state)
            btn_sec_folder.configure(state=state)

        var_sec_enabled.trace_add("write", _update_sec_folder_state)
        _update_sec_folder_state()

        ttk.Label(form, text="Computador desta impressora:").grid(
            row=12, column=0, sticky="w", pady=(10, 0)
        )
        var_computer_name = tk.StringVar()
        ttk.Entry(form, textvariable=var_computer_name, width=28).grid(
            row=12, column=1, sticky="w", padx=6, pady=(10, 0)
        )

        def on_detect_computer_name() -> None:
            path = filedialog.askopenfilename(
                title="Selecionar um log .txt desta impressora",
                filetypes=[("Log de impressão", "*.txt"), ("Todos os arquivos", "*.*")],
            )
            if not path:
                return
            from modules.operacao.parser import read_log_general_fields

            cn = (read_log_general_fields(path).get("ComputerName") or "").strip()
            if not cn:
                messagebox.showwarning(
                    "Impressoras", "Esse arquivo não tem o campo ComputerName."
                )
                return
            var_computer_name.set(cn)

        ttk.Button(form, text="Detectar de um log…", command=on_detect_computer_name).grid(
            row=12, column=2, columnspan=2, sticky="w", padx=6, pady=(10, 0)
        )
        ttk.Label(
            form,
            text=(
                "Nome do PC que gera os logs desta impressora (campo \"ComputerName\" no "
                "log .txt) — a Operação usa isso pra sugerir automaticamente a máquina certa "
                "ao importar, sem precisar escolher na mão. Opcional; deixe em branco se não "
                "souber."
            ),
            style="Muted.TLabel", wraplength=680, justify="left",
        ).grid(row=13, column=0, columnspan=4, sticky="w", pady=(2, 0))

        ttk.Label(form, text="Pasta dos logs desta impressora:").grid(
            row=14, column=0, sticky="w", pady=(10, 0)
        )
        var_log_dir = tk.StringVar()
        ttk.Entry(form, textvariable=var_log_dir, width=46).grid(
            row=14, column=1, columnspan=2, sticky="we", padx=6, pady=(10, 0)
        )

        def on_browse_log_dir() -> None:
            folder = filedialog.askdirectory(title="Pasta onde esta impressora grava os logs .txt")
            if folder:
                var_log_dir.set(folder)

        ttk.Button(form, text="Procurar…", command=on_browse_log_dir).grid(
            row=14, column=3, sticky="w", padx=6, pady=(10, 0)
        )
        ttk.Label(
            form,
            text=(
                "Opcional — quando preenchida, a Operação já abre o diálogo de "
                "\"Importar logs\" direto nessa pasta, bastando selecionar os arquivos."
            ),
            style="Muted.TLabel", wraplength=680, justify="left",
        ).grid(row=15, column=0, columnspan=4, sticky="w", pady=(2, 0))

        def refresh_tree(select_key: str | None = None) -> None:
            tree.delete(*tree.get_children())
            for pr in printers:
                tree.insert(
                    "", "end", iid=pr.key,
                    values=(
                        pr.display_name, pr.name, pr.computer_name, f"{pr.speed_m_min:.2f}",
                        pr.log_import_dir,
                        pr.jpg_output_dir, pr.jpg_output_filename,
                        pr.thumb_output_dir, pr.thumb_output_filename,
                        f"{pr.jpg_rotation}°",
                        "Sim" if pr.secondary_log_enabled else "Não",
                        pr.notes,
                    ),
                )
            if select_key:
                tree.selection_set(select_key)

        def clear_form() -> None:
            selected_key["value"] = None
            var_name.set("")
            var_display.set("")
            var_speed.set("1.50")
            var_notes.set("")
            var_computer_name.set("")
            var_log_dir.set("")
            var_jpg_dir.set("")
            var_jpg_filename.set("")
            var_thumb_dir.set("")
            var_thumb_filename.set("")
            var_jpg_rotation.set(0)
            var_sec_enabled.set(False)
            var_sec_folder.set("")
            tree.selection_remove(*tree.selection())

        def on_select(_evt=None) -> None:
            sel = tree.selection()
            if not sel:
                return
            key = sel[0]
            pr = next((p for p in printers if p.key == key), None)
            if pr is None:
                return
            selected_key["value"] = pr.key
            var_name.set(pr.name)
            var_display.set(pr.display_name)
            var_speed.set(f"{pr.speed_m_min:.2f}")
            var_notes.set(pr.notes)
            var_computer_name.set(pr.computer_name)
            var_log_dir.set(pr.log_import_dir)
            var_jpg_dir.set(pr.jpg_output_dir)
            var_jpg_filename.set(pr.jpg_output_filename)
            var_thumb_dir.set(pr.thumb_output_dir)
            var_thumb_filename.set(pr.thumb_output_filename)
            var_jpg_rotation.set(pr.jpg_rotation)
            var_sec_enabled.set(pr.secondary_log_enabled)
            var_sec_folder.set(pr.secondary_log_folder)

        tree.bind("<<TreeviewSelect>>", on_select)

        def on_save() -> None:
            nonlocal printers
            try:
                speed = float(var_speed.get().strip().replace(",", "."))
            except Exception:
                messagebox.showerror("Impressoras", "Velocidade inválida.")
                return

            try:
                printers = add_or_update_printer(
                    printers,
                    key=selected_key["value"],
                    name=var_name.get(),
                    display_name=var_display.get(),
                    speed_m_min=speed,
                    notes=var_notes.get().strip(),
                    computer_name=var_computer_name.get().strip(),
                    log_import_dir=var_log_dir.get().strip(),
                    jpg_output_dir=var_jpg_dir.get().strip(),
                    jpg_output_filename=var_jpg_filename.get().strip(),
                    thumb_output_dir=var_thumb_dir.get().strip(),
                    thumb_output_filename=var_thumb_filename.get().strip(),
                    jpg_rotation=int(var_jpg_rotation.get()),
                    secondary_log_enabled=bool(var_sec_enabled.get()),
                    secondary_log_folder=var_sec_folder.get().strip(),
                )
            except ValueError as e:
                messagebox.showerror("Impressoras", str(e))
                return

            save_printers(printers)
            new_key = selected_key["value"] or next(
                (p.key for p in printers if p.display_name == var_display.get().strip()), None
            )
            refresh_tree(select_key=new_key)
            selected_key["value"] = new_key

        def on_remove() -> None:
            nonlocal printers
            key = selected_key["value"]
            if not key:
                messagebox.showwarning("Impressoras", "Selecione uma impressora na lista.")
                return
            pr = next((p for p in printers if p.key == key), None)
            label = pr.display_name if pr else key
            if not messagebox.askyesno("Remover impressora", f"Remover a impressora '{label}'?"):
                return
            printers = remove_printer(printers, key)
            save_printers(printers)
            clear_form()
            refresh_tree()

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Nova", command=clear_form).pack(side="left")
        ttk.Button(btns, text="Salvar", command=on_save).pack(side="left", padx=6)
        ttk.Button(btns, text="Remover", command=on_remove).pack(side="left", padx=6)
        ttk.Button(btns, text="Fechar", command=win.destroy).pack(side="right")

        refresh_tree()

    def _open_speed_review_dialog(
        self,
        parent: tk.Misc,
        accepted: list[tuple[str, float, float, float]],
        skipped: list[tuple[str, str]],
        on_accept,
    ) -> None:
        """accepted: [(nome, comprimento_m, tempo_min, velocidade_m_min), ...],
        já filtrados (log válido, com StartTime, tempo/comprimento positivos e
        computador compatível). skipped: [(nome, motivo), ...] — nunca entram
        na média a menos que o usuário magicamente não os veja aqui; eles só
        aparecem listados pra transparência. on_accept(valor_m_min) só é
        chamado quando o usuário confirma — nunca aplica o valor sozinho."""
        dlg = tk.Toplevel(parent)
        dlg.title("Velocidade detectada dos logs")
        dlg.transient(parent)
        dlg.grab_set()
        dlg.geometry("620x480")

        frm = ttk.Frame(dlg, padding=12)
        frm.pack(fill="both", expand=True)
        dialog_header(
            frm, "Velocidade detectada",
            "Desmarque algum log se o tempo ou comprimento parecer errado.",
        ).pack(fill="x")

        list_frame = ttk.Frame(frm)
        list_frame.pack(fill="both", expand=True, pady=(10, 6))

        canvas = tk.Canvas(list_frame, highlightthickness=0)
        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        inner = ttk.Frame(canvas)
        inner_window = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _on_inner_configure(_evt=None) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas_configure(evt) -> None:
            canvas.itemconfig(inner_window, width=evt.width)

        inner.bind("<Configure>", _on_inner_configure)
        canvas.bind("<Configure>", _on_canvas_configure)

        check_rows: list[tuple[tk.BooleanVar, float, float]] = []
        for name, length_m, elapsed_min, speed in accepted:
            var = tk.BooleanVar(value=True)
            check_rows.append((var, length_m, elapsed_min))
            ttk.Checkbutton(
                inner, variable=var,
                text=f"{name} — {length_m:.2f} m em {elapsed_min:.1f} min — {speed:.2f} m/min",
            ).pack(anchor="w", pady=2)

        if skipped:
            ttk.Separator(inner).pack(fill="x", pady=(8, 4))
            ttk.Label(inner, text="Ignorados (não entram na conta):", style="Muted.TLabel").pack(anchor="w")
            for name, reason in skipped:
                ttk.Label(
                    inner, text=f"  {name} — {reason}",
                    style="Muted.TLabel", wraplength=540, justify="left",
                ).pack(anchor="w")

        lbl_suggestion = ttk.Label(frm, text="")
        lbl_suggestion.pack(anchor="w", pady=(4, 10))

        def _recompute(*_a) -> float:
            marked = [(l, t) for v, l, t in check_rows if v.get()]
            total_len = sum(l for l, _ in marked)
            total_time = sum(t for _, t in marked)
            if total_time <= 0:
                lbl_suggestion.config(text="Nenhum log marcado.")
                return 0.0
            value = total_len / total_time
            lbl_suggestion.config(
                text=(
                    f"Valor sugerido: {value:.2f} m/min "
                    f"({len(marked)} log(s), {total_len:.2f} m em {total_time:.1f} min)"
                )
            )
            return value

        for var, _, _ in check_rows:
            var.trace_add("write", _recompute)
        _recompute()

        btns = ttk.Frame(frm)
        btns.pack(fill="x")

        def _use() -> None:
            value = _recompute()
            if value <= 0:
                messagebox.showwarning("Velocidade detectada", "Marque ao menos um log.")
                return
            on_accept(value)
            dlg.destroy()

        ttk.Button(btns, text="Usar este valor", command=_use).pack(side="left")
        ttk.Button(btns, text="Cancelar", command=dlg.destroy).pack(side="left", padx=6)


def main() -> None:
    logging_error = None
    try:
        configure_logging()
    except OSError as exc:
        logging_error = exc
    try:
        app = Nexor()
    except Exception as exc:
        log_exception(_logger, "Application startup failed", exc)
        messagebox.showerror("Inicialização", f"Não foi possível iniciar o Nexor.\n\n{type(exc).__name__}: {exc}")
        raise SystemExit(1) from exc
    if logging_error is not None:
        messagebox.showwarning(
            "Diagnóstico técnico", f"Não foi possível abrir o arquivo de log técnico.\n\n"
            f"{type(logging_error).__name__}: {logging_error}", parent=app,
        )
    _logger.info("Nexor started; version %s", __version__)
    app.mainloop()


if __name__ == "__main__":
    main()
