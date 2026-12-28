from __future__ import annotations

import os
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional

from core import theme
from core.export_config import MINT_VIEW_DARK, load_export_cfg, report_filename_tag
from core.fabrics import canonical_fabric_name, load_fabrics, register_fabric_name
from core.format import fmt_m
from core.logging_config import get_logger, log_exception
from core.operators import normalize_operators, operator_name_for_code
from core.ui import ask_pick_from_list, card, dialog_header, info_banner, page_heading, run_async
from core.printers import find_printer_by_display_name, load_printers
from core.print_types import (
    DEFAULT_RULES,
    DEFAULT_SUBTYPES,
    all_type_options,
    classify_document,
    normalize_rules,
    pedido_override_for_type,
)
from core.order_files import folder_for_vendor, load_order_index
from core.order_pdfs import (
    PDF_LINK_ORIGIN_MANUAL,
    PDF_LINK_STATUS_ACTIVE,
    PDF_RESOLUTION_AMBIGUOUS,
    PDF_RESOLUTION_AUTO,
    PDF_RESOLUTION_MANUAL,
    open_order_folder,
    open_order_pdf,
    preview_order_pdf,
)
from core.order_vendor_resolution import RESOLUTION_AMBIGUOUS, RESOLUTION_AUTO, RESOLUTION_MANUAL, preview_order_vendor
from core.printlogs_db import (
    TEST_ROLL_SUFFIX,
    VENDOR_LINK_ORIGIN_MANUAL,
    VENDOR_LINK_STATUS_ACTIVE,
    OrderRow,
    get_pdf_link,
    get_roll_orders,
    get_vendor_link,
    is_test_roll_name,
    next_roll_sequence,
    save_export_transactional,
    update_roll_orders,
)
from core.roll_naming import build_roll_name
from core.roll_thumbnail import render_roll_thumbnail_to_file, render_roll_thumbnail_to_pdf
from core.vendedores import load_vendedores
from core.version import APP_VERSION

_logger = get_logger(__name__)

# DPI do Gabarito mobile — igual ao padrão do Gabarito normal
# (mirror_jpg_dpi). O Gabarito mobile virou um PDF, uma página por item
# (pedido do usuário, 01/12/2026, ver core/roll_thumbnail.py:
# render_roll_thumbnail_to_pdf) — cada página já é leve por si só (nunca
# mais uma imagem única gigante), não tem motivo pra cortar o DPI em
# cima disso.
_MOBILE_THUMB_DPI = 300

from .config import load_cfg
from .exporters import (
    export_mint_preview_pdf,
    export_pdf,
    export_pdf_continuous,
    mirror_and_normal_to_jpg_scaled,
    pdf_all_pages_to_jpg_scaled,
)
from .m1_check import STATUS_ERROR as M1_STATUS_ERROR
from .m1_check import STATUS_LABELS as M1_STATUS_LABELS
from .m1_check import STATUS_NOT_FOUND as M1_STATUS_NOT_FOUND
from .m1_check import STATUS_UNKNOWN_FORMAT as M1_STATUS_UNKNOWN_FORMAT
from .m1_check import clear_cache as m1_clear_cache
from .print_check import STATUS_INCOMPLETE as PRINT_STATUS_INCOMPLETE
from .print_check import STATUS_LABELS as PRINT_STATUS_LABELS
from .models import Block, Job, PedidoSummary
from .parser import (
    build_auto_gap_job,
    build_blocks,
    build_pedido_summary,
    build_thumbnail_items,
    canonicalize_fabric_name,
    check_reimported_jobs,
    detect_machine_from_logs,
    fabric_from_document,
    find_cross_roll_duplicates,
    format_duplicate_message,
    format_reimport_warning,
    import_log_files,
    normalize_space_entries,
    operator_code_from_document,
    parse_log_txt,
    pedido_from_document,
    refresh_secondary_check,
    resolve_default_import_dir,
    resolve_mirror_jpg_path,
    resolve_mirror_target_cm,
    resolve_mobile_comprovante_dir,
    resolve_thumbnail_mobile_target_cm,
    resolve_thumbnail_output_path,
    resolve_thumbnail_target_cm,
    split_dnd_files,
)
from .paths import MODULE_NAME, jpg_dir, pdf_dir, sanitize_filename, temp_dir, versioned_path
from .vendor_pdf_apply import PedidoSessionDecision, apply_session_decisions

try:
    from tkinterdnd2 import DND_FILES  # type: ignore
    _HAS_DND = True
except Exception:
    DND_FILES = None
    _HAS_DND = False


def _distinct_documents(jobs: List[Job]) -> List[str]:
    """Lista arquivos de origem distintos (nome do documento), com
    contagem quando repetido — usada pra mostrar ao operador QUAIS
    arquivos formam um grupo antes de renomear tecido/pedido, já que um
    nome tipo "DESCONHECIDO" pode juntar vários arquivos com erro de
    digitação diferentes."""
    from collections import Counter

    counts = Counter(j.document for j in jobs)
    return [f"{doc}  ({n}x)" if n > 1 else doc for doc, n in sorted(counts.items())]


def _vendor_status_text(preview: Optional[PedidoSessionDecision]) -> str:
    """Texto curto pra coluna "Vendedor" / painel de detalhe da aba
    "Pedidos no rolo" (painel de pré-visualização, Parte 1 da conclusão do
    recurso de identificação de vendedor/PDF) — nunca mostra um palpite
    quando o estado é ambíguo ou não encontrado."""
    if preview is None or not preview.vendor_state:
        return "…"
    if preview.vendor_confirmed and preview.vendor_name:
        return f"{preview.vendor_name} (confirmado)"
    if preview.vendor_state == RESOLUTION_AUTO:
        return preview.vendor_name
    if preview.vendor_state == RESOLUTION_AMBIGUOUS:
        return f"Ambíguo ({len(preview.candidates_vendor)})"
    return "Não identificado"


def _pdf_status_text(preview: Optional[PedidoSessionDecision]) -> str:
    if preview is None:
        return "—"
    if preview.pdf_confirmed and preview.pdf_path:
        return f"{Path(preview.pdf_path).name} (escolhido)"
    if not preview.pdf_state:
        return "—"
    if preview.pdf_state == PDF_RESOLUTION_AUTO and preview.pdf_path:
        return Path(preview.pdf_path).name
    if preview.pdf_state == PDF_RESOLUTION_AMBIGUOUS:
        return f"Ambíguo ({len(preview.candidates_pdf)})"
    return "Não encontrado"


# Status do cruzamento com o "log adicional" (M1_check) que merecem destaque
# visual nas tabelas — tudo que não é "confirmado" nem "não configurado"
# (este último fica em branco, não é um problema, só não se aplica).
_M1_WARN_STATUSES = frozenset({M1_STATUS_ERROR, M1_STATUS_NOT_FOUND, M1_STATUS_UNKNOWN_FORMAT})


def _row_needs_warning(job: Job) -> bool:
    """Linha que merece destaque visual (cor de "perigo" do tema) — pelo
    cruzamento com o log adicional (só M1, ver m1_check.py), pela
    verificação de impressão incompleta (M1/M2/M3, ver print_check.py),
    por ser um avanço (ESPAÇO) ou por ter observação anotada pelo
    operador (pedido do usuário, 23/11/2026: espaços, avisos e
    observações sempre destacados em vermelho nas listagens, mesmo
    destaque já usado no comprovante — ver core/prisma_report.py:
    _SPACE_TEXT/_OBSERVACAO_TEXT e
    modules/operacao/exporters.py:_WARN_RED)."""
    return (
        job.m1_status in _M1_WARN_STATUSES
        or job.print_status == PRINT_STATUS_INCOMPLETE
        or job.is_gap
        or bool(job.observacao)
    )


class PXPrintLogsUI(ttk.Frame):
    def __init__(self, parent, *, preload: Optional[dict] = None):
        super().__init__(parent)

        self.mcfg = load_cfg()
        self.machine: Optional[str] = None
        self.Jobs: List[Job] = []
        self.blocks: List[Block] = []
        self.pedidos: List[PedidoSummary] = []
        self._detail_jobs: List[Job] = []
        self.edit_roll_id: Optional[int] = None

        # Painel de pré-visualização de vendedor/PDF (Parte 1 da conclusão
        # do recurso de identificação de vendedor/PDF original) — estado de
        # SESSÃO, chaveado pelo nome do pedido (PedidoSummary já agrupa por
        # nome dentro de um único rolo; ver módulo modules/operacao/
        # vendor_pdf_apply.py). Nada aqui grava no banco até o rolo ser
        # salvo (self.on_export chama apply_session_decisions depois).
        self._pedido_previews: Dict[str, PedidoSessionDecision] = {}
        self._pdf_preview_inflight: set = set()
        self._preview_index = None
        self._preview_vendedores = None
        self.var_close_roll_text = tk.StringVar(value="Fechar Rolo")
        # Caminho do PDF gerado no último Fechar/Atualizar Rolo desta sessão
        # — alimenta o botão "Abrir comprovante" (fica desativado até fechar
        # ou atualizar o rolo, e é limpo/desativado de novo em "Limpar").
        self._last_pdf_path: Optional[str] = None

        # Container rolável: em telas pequenas o conteúdo (em especial o
        # painel "Pedidos no rolo", no fim) não cabia na altura da janela.
        canvas = tk.Canvas(self, highlightthickness=0)
        vsb = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        body = ttk.Frame(canvas, padding=(28, 22, 28, 18))
        body_window = canvas.create_window((0, 0), window=body, anchor="nw")

        def _on_body_configure(_evt=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas_configure(evt):
            canvas.itemconfig(body_window, width=evt.width)

        body.bind("<Configure>", _on_body_configure)
        canvas.bind("<Configure>", _on_canvas_configure)

        def _on_mousewheel(event):
            # Enquanto um diálogo modal (Editar pedido, Editar tecido etc.)
            # está aberto, o mouse não necessariamente "sai" do canvas (o
            # diálogo só aparece por cima, sem o cursor se mover), então o
            # bind_all abaixo continuava ativo e um scroll sobre o diálogo
            # rolava a página por trás dele também — ao fechar o diálogo,
            # sobrava um espaço em branco no topo. Ignora o scroll enquanto
            # algum diálogo tiver o grab do Tk.
            if self.grab_current() is not None:
                return
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        def _bind_mousewheel(_evt=None):
            canvas.bind_all("<MouseWheel>", _on_mousewheel)

        def _unbind_mousewheel(_evt=None):
            canvas.unbind_all("<MouseWheel>")

        canvas.bind("<Enter>", _bind_mousewheel)
        canvas.bind("<Leave>", _unbind_mousewheel)

        page_heading(body, "Confira o que foi impresso",
                     "Importe os logs reais e gere o comprovante do rolo.",
                     action=self.on_import_files, action_text="⇧ Importar logs").pack(
                     fill="x", pady=(0, 14)
                     )
        info_banner(
            body,
            "A ordem do rolo mostra o último arquivo impresso primeiro. "
            "Avanços aparecem como ESPAÇO, separados da metragem real.",
        ).pack(fill="x", pady=(0, 14))

        top = card(body, "Rolo", padding=12)
        top.pack(fill="x", pady=(0, 14))
        top.columnconfigure(4, weight=1)

        ttk.Label(top, text="Nome do rolo").grid(row=0, column=0, sticky="w", padx=(10, 4))
        self.var_roll = tk.StringVar(value="")
        self.ent_roll = ttk.Entry(top, textvariable=self.var_roll, width=24)
        self.ent_roll.grid(row=0, column=1, padx=(0, 6), sticky="w")

        ttk.Button(top, text="Atualizar nome", command=self.on_refresh_roll_name).grid(
            row=0, column=2, padx=(0, 16), sticky="w"
        )

        self.var_is_test = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            top, text="Rolo de teste", variable=self.var_is_test,
            command=self.on_toggle_test_roll,
        ).grid(row=0, column=4, sticky="w", padx=(0, 16))

        self.lbl_machine = ttk.Label(top, text="Máquina do lote: (não definida)")
        self.lbl_machine.grid(row=0, column=3, sticky="w")

        more_menu = tk.Menu(self, tearoff=0)
        more_menu.add_command(label="Importar pasta…", command=self.on_import_folder)
        more_menu.add_separator()
        more_menu.add_command(label="Abrir pasta PDF (comprovantes)", command=self.open_pdf_folder)
        more_menu.add_command(label="Abrir pasta JPG (operação)", command=self.open_jpg_folder)
        more_menu.add_command(
            label="Abrir pasta Mobile (comprovante + Gabarito)", command=self.open_mobile_folder,
        )
        more_menu.add_separator()
        # Pré-visualização do tema Mint (seção 13 da especificação) — só
        # tem efeito visual quando "Estilo do comprovante" está em Mint
        # (Configurações · Exportação), mas fica sempre disponível no menu,
        # mesmo padrão de outras ações auxiliares desta lista.
        more_menu.add_command(label="Pré-visualizar Mint…", command=self.on_preview_mint)
        more_menu.add_separator()
        more_menu.add_command(label="Limpar", command=self.on_clear)
        ttk.Menubutton(top, text="Mais ações ▾", menu=more_menu).grid(
            row=0, column=5, sticky="e", padx=(0, 10)
        )

        ttk.Button(
            top, textvariable=self.var_close_roll_text, style="Accent.TButton",
            command=lambda: self.on_export(which="both"),
        ).grid(row=0, column=6, sticky="e", padx=(0, 10))

        self.btn_open_comprovante = ttk.Button(
            top, text="Abrir comprovante", command=self.on_open_comprovante, state="disabled"
        )
        self.btn_open_comprovante.grid(row=0, column=7, sticky="e", padx=(0, 10))

        # Gerar Gabarito (miniatura do rolo) sob demanda, a qualquer momento
        # — pedido do usuário (26/11/2026), independente de "Fechar Rolo" e
        # da opção "gerar automaticamente" em Configurações · Exportação:
        # útil pra regenerar depois de mover/organizar os arquivos originais
        # na pasta compartilhada, sem precisar fechar o rolo de novo.
        ttk.Button(
            top, text="Gerar Gabarito", command=self.on_generate_gabarito,
        ).grid(row=0, column=8, sticky="e", padx=(0, 10))

        # Re-cruza com o log adicional (M1) sob demanda — pedido do usuário
        # (04/12/2026): "Coloca um botão pra atualizar os logs, ele deverá
        # ler os logs novamente caso tenha sido importado antes de terminar
        # de processar os logs adicionais". O log .txt por-arquivo já
        # importado não é relido (não muda); só a comparação contra o log
        # diário físico da M1 é refeita (ver parser.refresh_secondary_check),
        # pro caso desse log diário ter sido completado DEPOIS da
        # importação original.
        ttk.Button(
            top, text="Atualizar logs adicionais", command=self.on_refresh_secondary_logs,
        ).grid(row=0, column=9, sticky="e", padx=(0, 10))

        # Modo do PDF e JPG espelhado são padrões globais definidos em
        # Configurações (Operação e Planejador usam os mesmos); aqui só
        # mostramos um resumo.
        export_cfg = load_export_cfg()
        self.var_mode = tk.StringVar(value=export_cfg.get("report_mode_default", "full"))
        self.var_jpg_mode = tk.StringVar(value=export_cfg.get("mirror_jpg_width_mode", "17"))
        self.var_jpg_custom = tk.StringVar(
            value=str(export_cfg.get("mirror_jpg_width_cm_custom", 17.0))
        )
        self.var_thumb_jpg_mode = tk.StringVar(value=export_cfg.get("thumb_jpg_width_mode", "17"))
        self.var_thumb_jpg_custom = tk.StringVar(
            value=str(export_cfg.get("thumb_jpg_width_cm_custom", 17.0))
        )

        self.drop_label = ttk.Label(
            top, text="Arraste e solte arquivos .txt aqui para importar", style="Muted.TLabel"
        )
        self.drop_label.grid(row=1, column=0, columnspan=6, sticky="w", padx=10, pady=(8, 2))

        if _HAS_DND:
            try:
                self.drop_label.drop_target_register(DND_FILES)  # type: ignore
                self.drop_label.dnd_bind("<<Drop>>", self.on_drop_files)  # type: ignore
            except Exception:
                pass
        else:
            self.drop_label.configure(
                text="Drag & Drop indisponível (tkinterdnd2 não carregou). Use \"Importar logs\"."
            )

        self.var_fixed_summary = tk.StringVar()
        ttk.Label(
            top, textvariable=self.var_fixed_summary, style="Muted.TLabel", justify="left"
        ).grid(row=2, column=0, columnspan=6, sticky="w", padx=10, pady=(2, 2))
        self._update_fixed_summary()

        self.var_edit_banner = tk.StringVar(value="")
        self.lbl_edit_banner = ttk.Label(
            top, textvariable=self.var_edit_banner, foreground="#8a4b00"
        )
        self.lbl_edit_banner.grid(row=3, column=0, columnspan=6, sticky="w", padx=10, pady=(4, 6))

        ops_tabs = ttk.Notebook(body)
        ops_tabs.pack(fill="both", expand=True, pady=(0, 14))
        details_tab = ttk.Frame(ops_tabs, padding=10)
        blocks_tab = ttk.Frame(ops_tabs, padding=10)
        orders_tab = ttk.Frame(ops_tabs, padding=10)
        list_tab = ttk.Frame(ops_tabs, padding=10)
        ops_tabs.add(blocks_tab, text="Ordem do rolo")
        ops_tabs.add(details_tab, text="Detalhes do bloco")
        ops_tabs.add(orders_tab, text="Pedidos no rolo")
        ops_tabs.add(list_tab, text="Lista do rolo")

        details = card(details_tab, "Detalhes do bloco selecionado", padding=10)
        details.pack(fill="both", expand=True)

        self.var_detail_title = tk.StringVar(value="Selecione um tecido na lista abaixo...")
        ttk.Label(details, textvariable=self.var_detail_title).pack(
            anchor="w", padx=10, pady=(8, 6)
        )

        self.tree_Jobs = ttk.Treeview(
            details,
            columns=("end", "doc", "pedido", "tipo", "h", "v", "real_m", "print_complete", "m1", "obs"),
            show="headings",
            height=6,
        )
        for col, txt, w in [
            ("end", "EndTime", 140),
            ("doc", "Documento", 300),
            ("pedido", "Pedido", 150),
            ("tipo", "Tipo", 110),
            ("h", "HeightMM", 90),
            ("v", "VPosMM", 90),
            ("real_m", "Real (m)", 90),
            ("print_complete", "Impressão completa", 170),
            ("m1", "Impressão (log adicional)", 200),
            ("obs", "Observação", 200),
        ]:
            self.tree_Jobs.heading(col, text=txt)
            self.tree_Jobs.column(col, width=w, anchor="w")

        sbj = ttk.Scrollbar(details, orient="vertical", command=self.tree_Jobs.yview)
        self.tree_Jobs.configure(yscrollcommand=sbj.set)
        self.tree_Jobs.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=(0, 10))
        self.tree_Jobs.bind("<Double-1>", self._on_double_click_detail_job)
        self.tree_Jobs.bind("<Button-3>", self._show_job_context_menu)
        self.tree_Jobs.bind("<Delete>", self._on_delete_key_detail)
        sbj.pack(side="right", fill="y", padx=(0, 10), pady=(0, 10))

        blocks_box = card(
            blocks_tab, "Último impresso primeiro · duplo clique ou botão direito para editar o tecido",
            padding=10,
        )
        blocks_box.pack(fill="both", expand=True)

        self.tree_blocks = ttk.Treeview(
            blocks_box,
            columns=("#", "fabric", "total_m", "Jobs", "last"),
            show="headings",
            height=8,
        )
        for col, txt, w, anchor in [
            ("#", "#", 40, "w"),
            ("fabric", "Tecido", 180, "w"),
            ("total_m", "Total (m)", 110, "e"),
            ("Jobs", "Arquivos", 90, "e"),
            ("last", "Último EndTime", 160, "w"),
        ]:
            self.tree_blocks.heading(col, text=txt)
            self.tree_blocks.column(col, width=w, anchor=anchor)

        sbb = ttk.Scrollbar(blocks_box, orient="vertical", command=self.tree_blocks.yview)
        self.tree_blocks.configure(yscrollcommand=sbb.set)
        self.tree_blocks.pack(side="left", fill="both", expand=True)
        sbb.pack(side="right", fill="y")

        self.tree_blocks.bind("<<TreeviewSelect>>", self.on_select_block)
        self.tree_blocks.bind("<Double-1>", self.on_edit_fabric)
        self.tree_blocks.bind("<Button-3>", self._show_block_context_menu)

        pedidos_box = card(
            orders_tab, "Duplo clique ou botão direito para editar o pedido/tipo", padding=10
        )

        vendor_detail = card(orders_tab, "Vendedor e PDF do pedido selecionado", padding=10)
        vendor_detail.pack(side="bottom", fill="x", pady=(10, 0))
        pedidos_box.pack(fill="both", expand=True)

        self.tree_pedidos = ttk.Treeview(
            pedidos_box,
            columns=("#", "pedido", "tipo", "total_m", "Jobs", "last", "vendor", "pdf"),
            show="headings",
            height=8,
        )
        for col, txt, w, anchor in [
            ("#", "#", 36, "w"),
            ("pedido", "Pedido", 170, "w"),
            ("tipo", "Tipo", 90, "w"),
            ("total_m", "Total (m)", 90, "e"),
            ("Jobs", "Arquivos", 75, "e"),
            ("last", "Último EndTime", 140, "w"),
            ("vendor", "Vendedor", 130, "w"),
            ("pdf", "PDF", 150, "w"),
        ]:
            self.tree_pedidos.heading(col, text=txt)
            self.tree_pedidos.column(col, width=w, anchor=anchor)

        sbp = ttk.Scrollbar(pedidos_box, orient="vertical", command=self.tree_pedidos.yview)
        self.tree_pedidos.configure(yscrollcommand=sbp.set)
        self.tree_pedidos.pack(side="left", fill="both", expand=True)
        sbp.pack(side="right", fill="y")

        self.tree_pedidos.bind("<Double-1>", self.on_edit_pedido)
        self.tree_pedidos.bind("<Button-3>", self._show_pedido_context_menu)
        self.tree_pedidos.bind("<<TreeviewSelect>>", self.on_select_pedido_preview)

        # Painel de pré-visualização (Parte 1 da conclusão do recurso de
        # identificação de vendedor/PDF): nenhuma janela obrigatória por
        # pedido — fica embutido aqui, mostrando o estado do pedido
        # selecionado na tabela acima, com ações explícitas pra confirmar
        # ou corrigir (mesmo padrão de modules/registros/ui.py, mas sem
        # order_id ainda — ver modules/operacao/vendor_pdf_apply.py).
        self.var_pedido_detail = tk.StringVar(value="Selecione um pedido na lista acima.")
        ttk.Label(
            vendor_detail, textvariable=self.var_pedido_detail, wraplength=680, justify="left",
        ).pack(anchor="w", padx=4, pady=(0, 8))

        detail_btns = ttk.Frame(vendor_detail)
        detail_btns.pack(anchor="w", padx=4)
        ttk.Button(detail_btns, text="Escolher vendedor...", command=self.on_choose_vendor_preview).pack(side="left")
        ttk.Button(detail_btns, text="Escolher PDF...", command=self.on_choose_pdf_preview).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(detail_btns, text="Abrir PDF", command=self.on_open_pdf_preview).pack(side="left", padx=(8, 0))
        ttk.Button(detail_btns, text="Abrir pasta", command=self.on_open_pdf_folder_preview).pack(
            side="left", padx=(8, 0)
        )

        list_box = card(
            list_tab,
            "Mesma ordem do comprovante · duplo clique ou botão direito para editar o item "
            "· Delete ou botão direito para remover",
            padding=10,
        )
        list_box.pack(fill="both", expand=True)

        self.tree_roll_list = ttk.Treeview(
            list_box,
            columns=("#", "end", "doc", "tecido", "pedido", "tipo", "real_m", "print_complete", "m1", "obs"),
            show="headings",
            height=10,
        )
        for col, txt, w, anchor in [
            ("#", "#", 40, "w"),
            ("end", "EndTime", 140, "w"),
            ("doc", "Arquivo", 260, "w"),
            ("tecido", "Tecido", 140, "w"),
            ("pedido", "Pedido", 150, "w"),
            ("tipo", "Tipo", 100, "w"),
            ("real_m", "Real (m)", 80, "e"),
            ("print_complete", "Impressão completa", 170, "w"),
            ("m1", "Impressão (log adicional)", 200, "w"),
            ("obs", "Observação", 180, "w"),
        ]:
            self.tree_roll_list.heading(col, text=txt)
            self.tree_roll_list.column(col, width=w, anchor=anchor)

        sbl = ttk.Scrollbar(list_box, orient="vertical", command=self.tree_roll_list.yview)
        self.tree_roll_list.configure(yscrollcommand=sbl.set)
        self.tree_roll_list.pack(side="left", fill="both", expand=True)
        sbl.pack(side="right", fill="y")

        self.tree_roll_list.bind("<Double-1>", self.on_edit_roll_item)
        self.tree_roll_list.bind("<Button-3>", self._show_roll_list_context_menu)
        self.tree_roll_list.bind("<Delete>", self._on_delete_key_roll_list)
        self._roll_list_jobs: List[Job] = []

        self._configure_warn_tag()
        theme.on_theme_changed(lambda _key: self._configure_warn_tag())

        self.status = ttk.Label(body, text="Pronto.")
        self.status.pack(fill="x", pady=(0, 0))

        if preload:
            self._apply_preload(preload)

    def _apply_preload(self, preload: dict) -> None:
        self.edit_roll_id = int(preload["edit_roll_id"])
        self.machine = str(preload.get("machine") or "") or None
        roll_name = str(preload.get("roll_name") or "")
        self.var_roll.set(roll_name)
        self.var_is_test.set(is_test_roll_name(roll_name))
        self.Jobs = list(preload.get("jobs") or [])

        if self.machine:
            self.lbl_machine.configure(text=f"Máquina do lote: {self.machine}")

        self.blocks = build_blocks(self.Jobs, self.machine or "")
        self.pedidos = build_pedido_summary(self.Jobs)
        self._seed_previews_from_existing_links()
        self.refresh_blocks()
        self.refresh_pedidos()
        self.clear_details()
        self.refresh_roll_list()

        self.var_edit_banner.set(
            f"✏ Editando rolo já registrado (ID {self.edit_roll_id}) — ao exportar, "
            "este rolo será ATUALIZADO (não cria um novo registro)."
        )
        self.var_close_roll_text.set("Atualizar Rolo")

        self.status.configure(
            text=f"Rolo carregado para edição: {len(self.Jobs)} log(s) já registrados."
        )

    def _seed_previews_from_existing_links(self) -> None:
        """Ao reabrir um rolo já salvo pra editar, um vínculo MANUAL já
        confirmado (vendedor ou PDF) é preservado como está — o painel
        nunca mostra isto como se fosse só uma sugestão nova, nem deixa
        `_refresh_vendor_previews` recalcular por conta própria (Parte 1 da
        conclusão do recurso: "preservar vínculos quando um rolo existente
        for editado", "não sobrescrever vínculos confirmados sem decisão
        explícita"). Vínculos automáticos (não manuais) não são semeados
        aqui — continuam sendo recalculados normalmente, como sempre."""
        self._pedido_previews = {}
        if self.edit_roll_id is None:
            return
        try:
            order_rows = get_roll_orders(self.edit_roll_id)
        except Exception as e:
            log_exception(_logger, "Could not load existing orders to seed vendor/PDF previews", e)
            return

        for row in order_rows:
            if not row.get("tipo"):
                continue  # avanço/espaço — nunca tem vendedor nem PDF
            pedido_name = str(row["pedido"])
            order_id = int(row["id"])
            vendor_link = get_vendor_link(order_id)
            pdf_link = get_pdf_link(order_id)
            if not vendor_link and not pdf_link:
                continue

            preview = self._pedido_previews.setdefault(pedido_name, PedidoSessionDecision(pedido=pedido_name))
            if (
                vendor_link
                and vendor_link["status"] == VENDOR_LINK_STATUS_ACTIVE
                and vendor_link["origin"] == VENDOR_LINK_ORIGIN_MANUAL
            ):
                preview.vendor_confirmed = True
                preview.vendor_key = vendor_link["vendor_key"]
                preview.vendor_name = vendor_link["vendor_name_snapshot"]
                preview.vendor_state = RESOLUTION_MANUAL
            if (
                pdf_link
                and pdf_link["status"] == PDF_LINK_STATUS_ACTIVE
                and pdf_link["origin"] == PDF_LINK_ORIGIN_MANUAL
            ):
                preview.pdf_confirmed = True
                preview.pdf_path = pdf_link["pdf_path"]
                preview.pdf_state = PDF_RESOLUTION_MANUAL

    # --------------------------
    # Config helpers
    # --------------------------
    def open_pdf_folder(self):
        try:
            folder = pdf_dir(datetime.now())
            os.startfile(str(folder))
        except Exception:
            messagebox.showerror("Erro", "Não foi possível abrir a pasta de PDFs.")

    def open_jpg_folder(self):
        try:
            folder = jpg_dir(datetime.now())
            os.startfile(str(folder))
        except Exception:
            messagebox.showerror("Erro", "Não foi possível abrir a pasta de JPGs.")

    def open_mobile_folder(self):
        """Pasta do comprovante mobile + Gabarito mobile (pedido do
        usuário, 03/12/2026) — mesma pasta resolvida por
        resolve_mobile_comprovante_dir (subpasta "Mobile" separada dos
        comprovantes normais por padrão, ou a pasta configurada em
        Configurações · Exportação). Cria a pasta se ainda não existir
        (ex.: nenhum rolo fechado ainda hoje) — abrir não deveria exigir
        ter fechado um rolo antes."""
        try:
            default_dir = pdf_dir(datetime.now())
            folder = resolve_mobile_comprovante_dir(
                str(load_export_cfg().get("mobile_comprovante_output_dir", "") or ""), default_dir,
            )
            os.startfile(str(folder))
        except Exception:
            messagebox.showerror("Erro", "Não foi possível abrir a pasta mobile.")

    def on_open_comprovante(self):
        if not self._last_pdf_path:
            return
        if not Path(self._last_pdf_path).exists():
            messagebox.showerror(
                "Abrir comprovante", f"Arquivo não encontrado:\n{self._last_pdf_path}"
            )
            return
        try:
            os.startfile(self._last_pdf_path)
        except Exception as e:
            messagebox.showerror(
                "Abrir comprovante", f"Falha ao abrir o PDF.\n\n{type(e).__name__}: {e}"
            )

    def _get_mirror_target_cm(self) -> float:
        return resolve_mirror_target_cm(self.var_jpg_mode.get(), self.var_jpg_custom.get())

    def _get_thumbnail_target_cm(self) -> float:
        return resolve_thumbnail_target_cm(self.var_thumb_jpg_mode.get(), self.var_thumb_jpg_custom.get())

    # --------------------------
    # Machine / naming
    # --------------------------
    def _detect_machine_from_logs(self, paths: List[str]) -> Optional[str]:
        """Sugestão automática de máquina a partir do ComputerName dos logs
        — lógica real em `modules/operacao/parser.py:detect_machine_from_logs`
        (sem Tkinter, testável sem abrir a interface)."""
        return detect_machine_from_logs(paths)

    def ask_machine(self) -> Optional[str]:
        # Só é chamado quando o computador de origem do log não bate com
        # nenhuma impressora cadastrada (ver _detect_machine_from_logs) —
        # com detecção certa, a máquina é usada direto, sem perguntar.
        win = tk.Toplevel(self)
        win.title("Selecionar máquina")
        win.resizable(False, False)
        win.transient(self.winfo_toplevel())
        win.grab_set()
        dialog_header(win, "Selecionar máquina", "Escolha a origem dos logs importados.").pack(
            fill="x", padx=12, pady=(12, 0)
        )

        ttk.Label(win, text="Esses logs são de qual máquina?").pack(
            padx=12, pady=(12, 6), anchor="w"
        )

        machines = [p.display_name for p in load_printers()] or ["M1", "M2"]

        var = tk.StringVar(value=machines[0])
        frm = ttk.Frame(win)
        frm.pack(padx=12, pady=6, anchor="w")
        for machine in machines:
            ttk.Radiobutton(frm, text=machine, value=machine, variable=var).pack(anchor="w")

        out = {"val": None}

        def ok():
            out["val"] = var.get()
            win.destroy()

        def cancel():
            out["val"] = None
            win.destroy()

        btn = ttk.Frame(win)
        btn.pack(padx=12, pady=(6, 12), fill="x")
        ttk.Button(btn, text="OK", command=ok).pack(side="right", padx=4)
        ttk.Button(btn, text="Cancelar", command=cancel).pack(side="right", padx=4)

        win.wait_window()
        return out["val"]

    def _auto_roll_name(self) -> str:
        # Número sequencial atômico (banco compartilhado) em vez do horário —
        # evita duplicar entre computadores diferentes. Se não conseguir
        # (ex.: pasta de rede fora do ar), propaga o erro — não cai de volta
        # pro horário, que reintroduziria o risco de duplicata. O
        # identificador deste computador (Configurações → Diretório de
        # trabalho), quando configurado, entra no fim do nome como reforço
        # extra contra colisão entre PCs diferentes.
        seq = next_roll_sequence()
        name = build_roll_name(self.machine or "M?", seq)
        if self.var_is_test.get() and not is_test_roll_name(name):
            name += TEST_ROLL_SUFFIX
        return name

    def on_toggle_test_roll(self) -> None:
        """Rolo de teste: a marca é o próprio nome terminando em "_TESTE"
        (ver core.printlogs_db.TEST_ROLL_SUFFIX) — sem isso o rolo seria
        registrado e aparecer em comprovante/Registros/filename exatamente
        igual a um rolo real, inclusive contando como "já impresso" para
        avisos de duplicidade contra rolos futuros."""
        name = self.var_roll.get().strip()
        if not name:
            return
        if self.var_is_test.get():
            if not is_test_roll_name(name):
                self.var_roll.set(f"{name}{TEST_ROLL_SUFFIX}")
        else:
            if is_test_roll_name(name):
                stripped = name[: -len(TEST_ROLL_SUFFIX)].rstrip("_").strip()
                self.var_roll.set(stripped)

    def on_refresh_roll_name(self):
        if not self.machine:
            messagebox.showwarning("Sem máquina", "Importe logs primeiro para definir a máquina.")
            return
        try:
            self.var_roll.set(self._auto_roll_name())
        except Exception as e:
            messagebox.showerror(
                "Número sequencial",
                f"Não foi possível gerar o nome do rolo.\n\n{type(e).__name__}: {e}",
            )

    def _get_roll_name(self) -> str:
        name = self.var_roll.get().strip()
        if not name:
            name = self._auto_roll_name()
            self.var_roll.set(name)
        # Reforço defensivo: cobre o caso de digitar um nome manualmente
        # depois de marcar "Rolo de teste" (ou editar o nome depois de já
        # marcado) sem reusar on_toggle_test_roll.
        if self.var_is_test.get() and not is_test_roll_name(name):
            name = f"{name}{TEST_ROLL_SUFFIX}"
            self.var_roll.set(name)
        return sanitize_filename(name)

    # --------------------------
    # Drag & drop
    # --------------------------
    def on_drop_files(self, event):
        raw = getattr(event, "data", "") or ""
        files = self._split_dnd_files(raw)
        self._import_paths(files)

    def _split_dnd_files(self, data: str) -> List[str]:
        """Parsing real em `modules/operacao/parser.py:split_dnd_files`
        (sem Tkinter, testável sem um evento de drag-and-drop real)."""
        return split_dnd_files(data)

    # --------------------------
    # Import
    # --------------------------
    def _default_import_dir(self) -> Optional[str]:
        """Pasta inicial pro diálogo de importar logs. Com a máquina do
        lote já definida (rolo em andamento), usa a pasta cadastrada pra
        ela (Gerenciar Impressoras → "Pasta dos logs desta impressora");
        sem isso — ou na primeira importação do rolo, quando a máquina
        ainda não é conhecida — cai pra "Pasta de logs (geral)"
        (Configurações → Operação)."""
        return resolve_default_import_dir(self.machine, self.mcfg)

    def on_import_files(self):
        initial_dir = self._default_import_dir()
        kwargs = {"initialdir": initial_dir} if initial_dir and Path(initial_dir).is_dir() else {}
        paths = filedialog.askopenfilenames(
            title="Selecionar logs .txt",
            filetypes=[("Logs TXT", "*.txt")],
            **kwargs,
        )
        self._import_paths(list(paths))

    def on_import_folder(self):
        initial_dir = self._default_import_dir()
        kwargs = {"initialdir": initial_dir} if initial_dir and Path(initial_dir).is_dir() else {}
        folder = filedialog.askdirectory(title="Selecionar pasta com logs .txt", **kwargs)
        if not folder:
            return
        p = Path(folder)
        paths = [str(x) for x in p.glob("*.txt")]
        self._import_paths(paths)

    def _import_paths(self, paths: List[str]):
        if not paths:
            return

        txts = [p for p in paths if p.lower().endswith(".txt")]
        if not txts:
            messagebox.showwarning("Sem .txt", "Solte/selecione apenas arquivos .txt.")
            return

        auto_detected = False
        if self.machine:
            machine = self.machine
        else:
            suggested = self._detect_machine_from_logs(txts)
            if suggested:
                # Computador de origem do log bate com uma única impressora
                # cadastrada (sem ambiguidade) — usa direto, sem perguntar.
                machine = suggested
                auto_detected = True
            else:
                machine = self.ask_machine()
                if not machine:
                    self.status.configure(text="Importação cancelada.")
                    return

            self.machine = machine
            self.lbl_machine.configure(text=f"Máquina do lote: {machine}")

            if not self.var_roll.get().strip():
                try:
                    self.var_roll.set(self._auto_roll_name())
                except Exception as e:
                    messagebox.showerror(
                        "Número sequencial",
                        f"Não foi possível gerar o nome do rolo.\n\n{type(e).__name__}: {e}",
                    )

        existing_src = {j.src_file for j in self.Jobs} if self.Jobs else set()

        space_entries = normalize_space_entries(self.mcfg.get("space_filenames", []))
        type_rules = normalize_rules(self.mcfg.get("print_type_rules", DEFAULT_RULES))
        operators = normalize_operators(self.mcfg.get("operators", []))
        fabrics_map = load_fabrics()

        printer = find_printer_by_display_name(machine)
        sec_enabled = bool(printer and printer.secondary_log_enabled)

        outcome = import_log_files(
            txts,
            existing_src=existing_src,
            space_entries=space_entries,
            type_rules=type_rules,
            operators=operators,
            fabrics_map=fabrics_map,
            secondary_log_enabled=sec_enabled,
            secondary_log_folder=printer.secondary_log_folder if printer else None,
        )
        parsed = outcome.jobs
        skipped_invalid = outcome.skipped_invalid
        files_added = outcome.files_added
        sec_alerts = outcome.sec_alerts
        sec_unknown_format = outcome.sec_unknown_format
        reimport_check = check_reimported_jobs(parsed, machine)

        if not parsed and not self.Jobs:
            messagebox.showerror("Falha", "Nenhum log válido encontrado.")
            return

        if parsed:
            self.Jobs.extend(parsed)

        self.blocks = build_blocks(self.Jobs, machine)
        self.pedidos = build_pedido_summary(self.Jobs)

        self.refresh_blocks()
        self.refresh_pedidos()
        self.clear_details()
        self.refresh_roll_list()

        extra = f" | Ignorados: {skipped_invalid}" if skipped_invalid else ""
        added = f" | +{files_added} novos" if files_added else " | +0 novos"
        machine_extra = " (detectada automaticamente)" if auto_detected else ""
        sec_extra = ""
        if sec_enabled and parsed:
            sec_folder = str(printer.secondary_log_folder or "").strip()
            if not sec_folder:
                sec_extra = " | Log adicional: configure a pasta em Gerenciar Impressoras para verificar a impressão"
            elif sec_unknown_format:
                sec_extra = (
                    " | Log adicional: ⚠ a pasta configurada não parece ser do log esperado "
                    "— confira em Gerenciar Impressoras"
                )
            elif sec_alerts:
                sec_extra = f" | Log adicional: ⚠ {sec_alerts} log(s) com possível erro de impressão — veja \"Detalhes do bloco\""

        incomplete_count = sum(1 for job in parsed if job.print_status == PRINT_STATUS_INCOMPLETE)
        incomplete_extra = (
            f" | ⚠ {incomplete_count} impressão(ões) incompleta(s) detectada(s) — veja \"Detalhes do bloco\""
            if incomplete_count
            else ""
        )

        reimport_extra = ""
        if reimport_check.already_imported:
            reimport_extra += f" | Já importados antes: {len(reimport_check.already_imported)}"
        if reimport_check.changed:
            reimport_extra += f" | ⚠ Alterados desde a última importação: {len(reimport_check.changed)}"

        self.status.configure(
            text=(
                f"Importado total: {len(self.Jobs)} logs{added} | "
                f"Blocos: {len(self.blocks)} | Máquina: {machine}{machine_extra}{extra}{sec_extra}"
                f"{incomplete_extra}{reimport_extra}"
            )
        )

        self._warn_duplicates_on_import()
        self._warn_reimported_changes(reimport_check)

    # --------------------------
    # Clear / refresh
    # --------------------------
    def on_clear(self):
        self.machine = None
        self.Jobs = []
        self.blocks = []
        self.pedidos = []
        self.edit_roll_id = None
        self._pedido_previews = {}
        self._pdf_preview_inflight = set()
        self.var_close_roll_text.set("Fechar Rolo")
        self.var_roll.set("")
        self.var_is_test.set(False)
        self.lbl_machine.configure(text="Máquina do lote: (não definida)")
        self.tree_blocks.delete(*self.tree_blocks.get_children())
        self.tree_pedidos.delete(*self.tree_pedidos.get_children())
        self.tree_Jobs.delete(*self.tree_Jobs.get_children())
        self.tree_roll_list.delete(*self.tree_roll_list.get_children())
        self._roll_list_jobs = []
        self.var_detail_title.set("Selecione um tecido na lista abaixo...")
        self.var_pedido_detail.set("Selecione um pedido na lista acima.")
        self._last_pdf_path = None
        self.btn_open_comprovante.configure(state="disabled")
        self.status.configure(text="Limpo.")

    def refresh_blocks(self):
        self.tree_blocks.delete(*self.tree_blocks.get_children())
        for idx, block in enumerate(self.blocks, start=1):
            self.tree_blocks.insert(
                "",
                "end",
                iid=str(idx - 1),
                values=(
                    idx,
                    block.fabric,
                    fmt_m(block.total_m),
                    block.job_count,
                    block.newest_end.strftime("%d/%m/%Y %H:%M:%S"),
                ),
            )

    def refresh_pedidos(self):
        current_names = {p.pedido for p in self.pedidos}
        for name in list(self._pedido_previews.keys()):
            if name not in current_names:
                del self._pedido_previews[name]
        self._refresh_vendor_previews()

        self.tree_pedidos.delete(*self.tree_pedidos.get_children())
        for idx, pedido in enumerate(self.pedidos, start=1):
            preview = self._pedido_previews.get(pedido.pedido)
            self.tree_pedidos.insert(
                "",
                "end",
                iid=str(idx - 1),
                values=(
                    idx,
                    pedido.pedido,
                    pedido.tipo,
                    fmt_m(pedido.total_m),
                    pedido.job_count,
                    pedido.newest_end.strftime("%d/%m/%Y %H:%M:%S"),
                    _vendor_status_text(preview),
                    _pdf_status_text(preview),
                ),
            )
        self._update_pedido_detail_panel()

    def _refresh_vendor_previews(self) -> None:
        """Sugestão automática de vendedor pra todos os pedidos do rolo em
        edição — só lê o índice já carregado localmente (sem rede), por
        isso pode rodar de forma síncrona a cada mudança (ver Parte 1 da
        conclusão do recurso de identificação de vendedor/PDF: "consultar o
        índice já existente, sem varrer toda a rede"). Uma decisão
        confirmada pelo operador nesta sessão (`vendor_confirmed`) nunca é
        recalculada por conta própria."""
        vendedores = load_vendedores()
        index = load_order_index()
        self._preview_vendedores = vendedores
        self._preview_index = index
        for pedido in self.pedidos:
            existing = self._pedido_previews.get(pedido.pedido)
            if existing and existing.vendor_confirmed:
                continue
            result = preview_order_vendor(pedido.pedido, index=index)
            preview = existing or PedidoSessionDecision(pedido=pedido.pedido)
            new_folder = folder_for_vendor(pedido.pedido, index, result.vendor_key) if result.vendor_key else ""
            # Achado de revisão de código: se o vendedor sugerido mudar
            # entre duas chamadas (ex.: índice atualizado em Configurações
            # enquanto este rolo está sendo editado), um PDF já descoberto
            # na pasta do vendedor ANTERIOR ficava preso no preview,
            # mostrado como se fosse da pasta nova — só não limpa se já foi
            # confirmado manualmente (precedência do operador).
            if not preview.pdf_confirmed and preview.folder != new_folder:
                preview.pdf_state = ""
                preview.pdf_path = ""
                preview.candidates_pdf = []
            preview.vendor_state = result.state
            preview.vendor_key = result.vendor_key
            preview.vendor_name = result.vendor_name
            preview.candidates_vendor = result.candidates
            preview.folder = new_folder
            self._pedido_previews[pedido.pedido] = preview

    def _selected_pedido_summary(self) -> Optional[PedidoSummary]:
        sel = self.tree_pedidos.selection()
        if not sel:
            return None
        try:
            idx = int(sel[0])
        except ValueError:
            return None
        if idx < 0 or idx >= len(self.pedidos):
            return None
        return self.pedidos[idx]

    def _tree_iid_for_pedido(self, pedido_name: str) -> Optional[str]:
        for idx, p in enumerate(self.pedidos):
            if p.pedido == pedido_name:
                return str(idx)
        return None

    def _update_pedido_row(self, pedido_name: str) -> None:
        iid = self._tree_iid_for_pedido(pedido_name)
        if iid is None or not self.tree_pedidos.exists(iid):
            return
        preview = self._pedido_previews.get(pedido_name)
        self.tree_pedidos.set(iid, "vendor", _vendor_status_text(preview))
        self.tree_pedidos.set(iid, "pdf", _pdf_status_text(preview))

    def _update_pedido_detail_panel(self) -> None:
        pedido = self._selected_pedido_summary()
        if pedido is None:
            self.var_pedido_detail.set("Selecione um pedido na lista acima.")
            return
        preview = self._pedido_previews.get(pedido.pedido)
        extra = "  (consultando pasta do vendedor...)" if pedido.pedido in self._pdf_preview_inflight else ""
        self.var_pedido_detail.set(
            f"Pedido: {pedido.pedido}\n"
            f"Vendedor: {_vendor_status_text(preview)}\n"
            f"PDF: {_pdf_status_text(preview)}{extra}"
        )

    def on_select_pedido_preview(self, _evt=None) -> None:
        """Disparado ao selecionar uma linha em "Pedidos no rolo" — a
        sugestão de vendedor já está disponível (calculada em
        `_refresh_vendor_previews`, só com o índice local); a descoberta de
        PDF é que só acontece aqui, sob demanda, pra não varrer a pasta de
        rede de todos os pedidos de uma vez (Parte 1 da especificação)."""
        self._update_pedido_detail_panel()
        pedido = self._selected_pedido_summary()
        if pedido is None:
            return
        preview = self._pedido_previews.get(pedido.pedido)
        if preview is None or preview.pdf_confirmed or preview.pdf_state:
            return
        if not preview.folder:
            return  # sem vendedor resolvido ainda — nada pra consultar
        if pedido.pedido in self._pdf_preview_inflight:
            return

        pedido_name = pedido.pedido
        folder = preview.folder
        self._pdf_preview_inflight.add(pedido_name)
        self._update_pedido_detail_panel()

        def work():
            return preview_order_pdf(folder)

        def on_done(result) -> None:
            self._pdf_preview_inflight.discard(pedido_name)
            current = self._pedido_previews.get(pedido_name)
            if current is None or current.pdf_confirmed:
                return  # pedido removido ou confirmado manualmente enquanto a consulta rodava
            current.pdf_state = result.state
            current.pdf_path = result.pdf_path
            current.candidates_pdf = result.candidates
            self._update_pedido_row(pedido_name)
            self._update_pedido_detail_panel()

        def on_error(exc: BaseException) -> None:
            self._pdf_preview_inflight.discard(pedido_name)
            log_exception(_logger, "PDF preview discovery failed", exc)
            self._update_pedido_detail_panel()

        run_async(self, work, on_done=on_done, on_error=on_error)

    def on_choose_vendor_preview(self) -> None:
        pedido = self._selected_pedido_summary()
        if pedido is None:
            messagebox.showinfo("Escolher vendedor", "Selecione um pedido na lista acima.")
            return
        vendedores = [v for v in (self._preview_vendedores or load_vendedores()) if v.active]
        if not vendedores:
            messagebox.showwarning("Escolher vendedor", "Nenhum vendedor ativo cadastrado (ver Configurações).")
            return

        clear_sentinel = object()
        items = list(vendedores) + [clear_sentinel]

        def label(item: object) -> str:
            return "— Remover escolha (voltar à sugestão automática) —" if item is clear_sentinel else item.name  # type: ignore[union-attr]

        chosen = ask_pick_from_list(
            self, "Escolher vendedor", f'Escolha o vendedor para o pedido "{pedido.pedido}":', items, label,
        )
        if chosen is None:
            return

        preview = self._pedido_previews.setdefault(pedido.pedido, PedidoSessionDecision(pedido=pedido.pedido))
        if chosen is clear_sentinel:
            preview.vendor_confirmed = False
            preview.vendor_key = ""
            preview.vendor_name = ""
            preview.vendor_state = ""
            preview.folder = ""
        else:
            preview.vendor_confirmed = True
            preview.vendor_key = chosen.key
            preview.vendor_name = chosen.name
            preview.vendor_state = RESOLUTION_MANUAL
            preview.folder = folder_for_vendor(pedido.pedido, self._preview_index or load_order_index(), chosen.key) or ""
        # Achado de revisão de código: mudar o vendedor (ou removê-lo) sem
        # limpar um PDF já descoberto automaticamente deixava o painel
        # mostrando o PDF da pasta do vendedor ANTERIOR como se fosse do
        # novo — e bloqueava `on_select_pedido_preview` de descobrir de
        # novo (sua guarda só dispara quando `pdf_state` está vazio). Só
        # não limpa se o PDF já foi confirmado manualmente (precedência do
        # operador, independente do vendedor — ver docstring do módulo).
        if not preview.pdf_confirmed:
            preview.pdf_state = ""
            preview.pdf_path = ""
            preview.candidates_pdf = []
        self._refresh_vendor_previews()
        self._update_pedido_row(pedido.pedido)
        self._update_pedido_detail_panel()

    def on_choose_pdf_preview(self) -> None:
        pedido = self._selected_pedido_summary()
        if pedido is None:
            messagebox.showinfo("Escolher PDF", "Selecione um pedido na lista acima.")
            return
        preview = self._pedido_previews.setdefault(pedido.pedido, PedidoSessionDecision(pedido=pedido.pedido))

        if preview.pdf_state == PDF_RESOLUTION_AMBIGUOUS and preview.candidates_pdf:
            chosen_pdf = ask_pick_from_list(
                self, "Escolher PDF",
                "Mais de um PDF foi encontrado na pasta deste pedido. Escolha qual é o arquivo impresso:",
                preview.candidates_pdf, lambda f: f"{f.name}  ({f.page_count or '?'} pág. · {f.modified_at})",
            )
            if chosen_pdf is None:
                return
            preview.pdf_path = chosen_pdf.path
        else:
            path = filedialog.askopenfilename(
                title="Escolher o PDF original deste pedido",
                filetypes=[("PDF", "*.pdf")],
                initialdir=(preview.folder or None),
            )
            if not path:
                return
            preview.pdf_path = path

        preview.pdf_confirmed = True
        preview.pdf_state = PDF_RESOLUTION_MANUAL
        self._update_pedido_row(pedido.pedido)
        self._update_pedido_detail_panel()

    def on_open_pdf_preview(self) -> None:
        pedido = self._selected_pedido_summary()
        preview = self._pedido_previews.get(pedido.pedido) if pedido else None
        if not preview or not preview.pdf_path:
            messagebox.showinfo("Abrir PDF", "Nenhum PDF conhecido para este pedido ainda.")
            return
        try:
            open_order_pdf(preview.pdf_path)
        except Exception as e:
            messagebox.showerror("Abrir PDF", f"Falha ao abrir o PDF.\n\n{type(e).__name__}: {e}")

    def on_open_pdf_folder_preview(self) -> None:
        pedido = self._selected_pedido_summary()
        preview = self._pedido_previews.get(pedido.pedido) if pedido else None
        if not preview or not preview.pdf_path:
            messagebox.showinfo("Abrir pasta", "Nenhum PDF conhecido para este pedido ainda.")
            return
        try:
            open_order_folder(str(Path(preview.pdf_path).parent))
        except Exception as e:
            messagebox.showerror("Abrir pasta", f"Falha ao abrir a pasta.\n\n{type(e).__name__}: {e}")

    def refresh_roll_list(self):
        """Lista achatada de todos os arquivos do rolo, na mesma ordem em
        que saem no comprovante (ver export_pdf): blocos na ordem de
        self.blocks, e dentro de cada bloco os arquivos do mais recente pro
        mais antigo."""
        self.tree_roll_list.delete(*self.tree_roll_list.get_children())
        self._roll_list_jobs = []
        for block in self.blocks:
            for job in sorted(block.Jobs, key=lambda j: j.end_time, reverse=True):
                self._roll_list_jobs.append(job)

        for idx, job in enumerate(self._roll_list_jobs):
            doc_txt = f"— {job.fabric or 'ESPAÇO'} —" if job.is_gap else job.document
            fabric_txt = "" if job.is_gap else job.fabric
            pedido_txt = "" if job.is_gap else job.pedido
            tipo_txt = "" if job.is_gap else job.tipo
            print_complete_txt = PRINT_STATUS_LABELS.get(job.print_status, "") if job.print_status else ""
            m1_txt = M1_STATUS_LABELS.get(job.m1_status, "") if job.m1_status else ""
            obs_txt = (job.observacao or "").splitlines()[0] if job.observacao else ""
            if job.observacao:
                obs_txt = f"📝 {obs_txt}"
            self.tree_roll_list.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    idx + 1,
                    job.end_time.strftime("%d/%m/%Y %H:%M:%S"),
                    doc_txt,
                    fabric_txt,
                    pedido_txt,
                    tipo_txt,
                    fmt_m(job.real_m, suffix=False),
                    print_complete_txt,
                    m1_txt,
                    obs_txt,
                ),
                tags=("m1_warn",) if _row_needs_warning(job) else (),
            )

    def _get_roll_list_job(self, iid: Optional[str]) -> Optional[Job]:
        if not iid:
            return None
        try:
            idx = int(iid)
        except Exception:
            return None
        if 0 <= idx < len(getattr(self, "_roll_list_jobs", [])):
            return self._roll_list_jobs[idx]
        return None

    def _refresh_after_job_edit(self) -> None:
        """Reconstrói blocos/pedidos a partir de self.Jobs e atualiza as
        quatro visões (Ordem do rolo, Detalhes do bloco, Pedidos no rolo,
        Lista do rolo) — chamado depois de qualquer edição feita em
        qualquer uma delas, pra manter todas sincronizadas entre si."""
        self.blocks = build_blocks(self.Jobs, self.machine or "")
        self.pedidos = build_pedido_summary(self.Jobs)
        self.refresh_blocks()
        self.refresh_pedidos()
        self.refresh_roll_list()
        self.clear_details()

    def _remove_jobs(self, jobs: List[Job]) -> None:
        """Remove da tela (não do banco) um ou mais arquivos importados por
        engano — pede confirmação, já que não tem desfazer, e depois
        reconstrói blocos/pedidos/as quatro abas a partir do que restou."""
        jobs = [j for j in jobs if j is not None]
        if not jobs:
            return

        def name_of(j: Job) -> str:
            return "ESPAÇO" if j.is_gap else j.document

        names = ", ".join(name_of(j) for j in jobs[:5])
        if len(jobs) > 5:
            names += f" e mais {len(jobs) - 5}"

        if not messagebox.askyesno(
            "Remover do rolo",
            f"Remover {len(jobs)} item(ns) do rolo?\n\n{names}\n\n"
            "Isso só afeta esta tela (o rolo ainda não fechado) — nada é "
            "apagado do banco até você fechar/atualizar o rolo de novo.",
        ):
            return

        remove_ids = {id(j) for j in jobs}
        self.Jobs = [j for j in self.Jobs if id(j) not in remove_ids]
        self._refresh_after_job_edit()
        self.status.configure(
            text=self.status.cget("text") + f" | {len(jobs)} item(ns) removido(s) do rolo"
        )

    def _on_delete_key_detail(self, _evt=None):
        sel = list(self.tree_Jobs.selection())
        self._remove_jobs([self._get_detail_job(i) for i in sel])

    def _on_delete_key_roll_list(self, _evt=None):
        sel = list(self.tree_roll_list.selection())
        self._remove_jobs([self._get_roll_list_job(i) for i in sel])

    def _show_roll_list_context_menu(self, event):
        iid = self.tree_roll_list.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree_roll_list.selection():
            self.tree_roll_list.selection_set(iid)
        sel = list(self.tree_roll_list.selection())

        menu = tk.Menu(self, tearoff=0)
        if len(sel) <= 1:
            menu.add_command(
                label="Editar item…", command=lambda: self.on_edit_roll_item_dialog(sel[0] if sel else None)
            )
            menu.add_command(
                label="Observação…",
                command=lambda: self._open_observacao_dialog(
                    [j for j in (self._get_roll_list_job(i) for i in sel) if j is not None]
                ),
            )
        else:
            menu.add_command(
                label=f"Observação (em {len(sel)} arquivos)…",
                command=lambda: self._open_observacao_dialog(
                    [j for j in (self._get_roll_list_job(i) for i in sel) if j is not None]
                ),
            )
        menu.add_separator()
        remove_label = "Remover item…" if len(sel) <= 1 else f"Remover {len(sel)} itens…"
        menu.add_command(
            label=remove_label,
            command=lambda: self._remove_jobs([self._get_roll_list_job(i) for i in sel]),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def on_edit_roll_item(self, event=None):
        if event is not None:
            iid = self.tree_roll_list.identify_row(event.y)
            if not iid:
                return
            self.tree_roll_list.selection_set(iid)
        sel = list(self.tree_roll_list.selection())
        if sel:
            self.on_edit_roll_item_dialog(sel[0])

    def on_edit_roll_item_dialog(self, iid: Optional[str]) -> None:
        self._open_edit_item_dialog(self._get_roll_list_job(iid))

    def _open_edit_item_dialog(self, job: Optional[Job]) -> None:
        """Diálogo único "Editar item" — pedido do usuário (23/11/2026):
        reúne tudo que é editável de UM item (nome do arquivo, tecido,
        pedido, tipo, observação) numa tela só, em vez de ações separadas
        ("Editar tecido"/"Editar pedido"/"Editar tipo" por pedido inteiro,
        "Observação…" à parte). Chamado tanto da aba "Lista do rolo"
        quanto de "Detalhes do bloco" — as duas operam sobre o mesmo
        `Job`, só com telas de origem diferentes."""
        if job is None:
            return
        if job.is_gap:
            messagebox.showinfo("Editar item", "Itens de ESPAÇO não podem ser editados aqui.")
            return

        dlg = tk.Toplevel(self)
        dlg.title("Editar item do rolo")
        dlg.transient(self.winfo_toplevel())
        dlg.grab_set()

        frm = ttk.Frame(dlg, padding=12)
        frm.pack(fill="both", expand=True)
        dialog_header(
            frm,
            "Editar item do rolo",
            "Corrige só este item — não afeta outros arquivos com o mesmo "
            "nome de tecido/pedido no rolo.",
        ).pack(fill="x", pady=(0, 8))

        ttk.Label(frm, text="Nome do arquivo:").pack(anchor="w", pady=(4, 2))
        var_doc = tk.StringVar(value=job.document)
        ent_doc = ttk.Entry(frm, textvariable=var_doc, width=60)
        ent_doc.pack(fill="x")

        ttk.Label(frm, text="Tecido:").pack(anchor="w", pady=(10, 2))
        var_fab = tk.StringVar(value=job.fabric)
        ent_fab = ttk.Entry(frm, textvariable=var_fab, width=60)
        ent_fab.pack(fill="x")

        ttk.Label(frm, text="Pedido:").pack(anchor="w", pady=(10, 2))
        var_ped = tk.StringVar(value=job.pedido)
        ent_ped = ttk.Entry(frm, textvariable=var_ped, width=60)
        ent_ped.pack(fill="x")

        ttk.Label(frm, text="Tipo:").pack(anchor="w", pady=(10, 2))
        tipo_options = all_type_options(
            self.mcfg.get("print_type_rules", DEFAULT_RULES),
            self.mcfg.get("print_type_subtypes", DEFAULT_SUBTYPES),
        )
        var_tipo = tk.StringVar(value=job.tipo)
        cmb_tipo = ttk.Combobox(frm, textvariable=var_tipo, values=tipo_options, width=57)
        cmb_tipo.pack(fill="x")

        ttk.Label(frm, text="Observação:").pack(anchor="w", pady=(10, 2))
        txt_obs = tk.Text(frm, width=60, height=4, wrap="word")
        txt_obs.pack(fill="both", expand=True)
        txt_obs.insert("1.0", job.observacao or "")

        ent_doc.focus_set()
        ent_doc.select_range(0, "end")

        def on_save():
            new_doc = var_doc.get().strip()
            new_fab = var_fab.get().strip().upper()
            new_ped = var_ped.get().strip()
            new_tipo = var_tipo.get().strip()
            new_obs = txt_obs.get("1.0", "end-1c").strip()

            if not new_doc:
                messagebox.showwarning("Editar item", "O nome do arquivo não pode ficar vazio.")
                return
            if not new_fab:
                messagebox.showwarning("Editar item", "O tecido não pode ficar vazio.")
                return
            if not new_ped:
                messagebox.showwarning("Editar item", "O pedido não pode ficar vazio.")
                return
            if not new_tipo:
                messagebox.showwarning("Editar item", "O tipo não pode ficar vazio.")
                return

            if new_fab != job.fabric:
                job.fabric = new_fab
                job.fabric_manual = True
            if new_ped != job.pedido:
                job.pedido = new_ped
                job.pedido_manual = True
            if new_tipo != job.tipo:
                job.tipo = new_tipo
                job.tipo_manual = True
            job.document = new_doc
            job.observacao = new_obs

            dlg.destroy()
            self._refresh_after_job_edit()
            self.status.configure(text=self.status.cget("text") + " | Item do rolo atualizado")

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(12, 0))
        ttk.Button(btns, text="Cancelar", command=dlg.destroy).pack(side="right")
        ttk.Button(btns, text="Salvar", command=on_save).pack(side="right", padx=(0, 8))

        dlg.bind("<Escape>", lambda _e: dlg.destroy())

    def _configure_warn_tag(self) -> None:
        """Destaque visual (texto na cor de 'perigo' do tema atual) pra
        linhas com algum problema de impressão — cruzamento com o log
        adicional que não deu "confirmado" nem "não configurado" (só M1,
        ver m1_check.py) ou impressão incompleta detectada direto no log
        por-arquivo (M1/M2/M3, ver print_check.py)."""
        spec = theme.get_spec()
        for tree in (self.tree_Jobs, self.tree_roll_list):
            tree.tag_configure("m1_warn", foreground=spec.danger)

    def clear_details(self):
        self.var_detail_title.set("Selecione um tecido na lista abaixo...")
        self.tree_Jobs.delete(*self.tree_Jobs.get_children())
        self._detail_jobs = []

    def on_select_block(self, _evt=None):
        sel = self.tree_blocks.selection()
        if not sel:
            return

        block_index = int(sel[0])
        if block_index < 0 or block_index >= len(self.blocks):
            return

        block = self.blocks[block_index]

        title = (
            f"Tecido: {block.fabric} | Máquina: {block.machine} | Arquivos: {block.job_count} | "
            f"Total: {fmt_m(block.total_m)} | "
            f"{block.newest_end:%d/%m/%Y %H:%M:%S} → {block.oldest_end:%d/%m/%Y %H:%M:%S}"
        )
        self.var_detail_title.set(title)

        self.tree_Jobs.delete(*self.tree_Jobs.get_children())
        self._detail_jobs = sorted(block.Jobs, key=lambda item: item.end_time, reverse=True)
        for idx, job in enumerate(self._detail_jobs):
            doc_txt = f"— {job.fabric or 'ESPAÇO'} —" if job.is_gap else job.document
            pedido_txt = "" if job.is_gap else job.pedido
            tipo_txt = "" if job.is_gap else job.tipo
            print_complete_txt = PRINT_STATUS_LABELS.get(job.print_status, "") if job.print_status else ""
            m1_txt = M1_STATUS_LABELS.get(job.m1_status, "") if job.m1_status else ""
            obs_txt = (job.observacao or "").splitlines()[0] if job.observacao else ""
            if job.observacao:
                obs_txt = f"📝 {obs_txt}"
            self.tree_Jobs.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    job.end_time.strftime("%d/%m/%Y %H:%M:%S"),
                    doc_txt,
                    pedido_txt,
                    tipo_txt,
                    f"{job.height_mm:.1f}",
                    f"{job.vpos_mm:.1f}",
                    fmt_m(job.real_m, suffix=False),
                    print_complete_txt,
                    m1_txt,
                    obs_txt,
                ),
                tags=("m1_warn",) if _row_needs_warning(job) else (),
            )

    def _get_detail_job(self, iid: Optional[str]) -> Optional[Job]:
        if not iid:
            return None
        try:
            idx = int(iid)
        except Exception:
            return None
        if 0 <= idx < len(getattr(self, "_detail_jobs", [])):
            return self._detail_jobs[idx]
        return None

    def _show_job_context_menu(self, event):
        iid = self.tree_Jobs.identify_row(event.y)
        if not iid:
            return
        # Preserva uma seleção múltipla já feita (Ctrl/Shift+clique) se o
        # botão direito for dado em cima dela; só troca pra seleção única
        # quando o clique cai fora do que já estava selecionado.
        if iid not in self.tree_Jobs.selection():
            self.tree_Jobs.selection_set(iid)
        sel = list(self.tree_Jobs.selection())

        menu = tk.Menu(self, tearoff=0)
        if len(sel) <= 1:
            menu.add_command(
                label="Editar item…",
                command=lambda: self._open_edit_item_dialog(self._get_detail_job(sel[0]) if sel else None),
            )
            obs_label = "Observação…"
        else:
            obs_label = f"Observação (em {len(sel)} arquivos)…"
        menu.add_command(
            label=obs_label,
            command=lambda: self._open_observacao_dialog(
                [j for j in (self._get_detail_job(i) for i in sel) if j is not None]
            ),
        )
        menu.add_separator()
        remove_label = "Remover item…" if len(sel) <= 1 else f"Remover {len(sel)} itens…"
        menu.add_command(
            label=remove_label,
            command=lambda: self._remove_jobs([self._get_detail_job(i) for i in sel]),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _on_double_click_detail_job(self, event=None):
        """Duplo clique em "Detalhes do bloco" abre o mesmo diálogo
        "Editar item" completo de "Lista do rolo" (ver
        _open_edit_item_dialog) — consistente entre as duas abas, que
        operam sobre o mesmo Job."""
        if event is not None:
            iid = self.tree_Jobs.identify_row(event.y)
            if not iid:
                return
            self.tree_Jobs.selection_set(iid)
        sel = list(self.tree_Jobs.selection())
        if sel:
            self._open_edit_item_dialog(self._get_detail_job(sel[0]))

    def _open_observacao_dialog(self, jobs: List[Job]) -> None:
        if not jobs:
            return

        dlg = tk.Toplevel(self)
        dlg.title("Observação")
        dlg.transient(self.winfo_toplevel())
        dlg.grab_set()

        frm = ttk.Frame(dlg, padding=12)
        frm.pack(fill="both", expand=True)

        def doc_name(j: Job) -> str:
            return "ESPAÇO" if j.is_gap else j.document

        if len(jobs) == 1:
            subtitle = (
                f"{doc_name(jobs[0])} — anotação livre sobre este item "
                "(ex.: \"o papel manchou aqui\"). Fica salva junto do rolo."
            )
        else:
            names = ", ".join(doc_name(j) for j in jobs[:5])
            if len(jobs) > 5:
                names += f" e mais {len(jobs) - 5}"
            subtitle = (
                f"Aplicando a {len(jobs)} arquivos selecionados ({names}). A anotação "
                "digitada abaixo substitui a de todos eles."
            )
        dialog_header(frm, "Observação", subtitle).pack(fill="x", pady=(0, 8))

        txt = tk.Text(frm, width=56, height=6, wrap="word")
        txt.pack(fill="both", expand=True)
        if len(jobs) == 1:
            txt.insert("1.0", jobs[0].observacao or "")
        txt.focus_set()

        def on_save():
            value = txt.get("1.0", "end-1c").strip()
            for job in jobs:
                job.observacao = value
            dlg.destroy()
            self.on_select_block()
            self.refresh_roll_list()

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Cancelar", command=dlg.destroy).pack(side="right")
        ttk.Button(btns, text="Salvar", command=on_save).pack(side="right", padx=(0, 8))

    def _jobs_in_blocks(self, iids: List[str]) -> List[Job]:
        """Todos os Jobs (inclusive itens de ESPAÇO) dos grupos/tecidos
        selecionados em "Ordem do rolo" — usado pra aplicar uma observação
        de uma vez a todas as entradas do(s) grupo(s), sem precisar abrir
        "Detalhes do bloco" e selecionar item por item."""
        jobs: List[Job] = []
        for iid in iids:
            try:
                idx = int(iid)
            except ValueError:
                continue
            if 0 <= idx < len(self.blocks):
                jobs.extend(self.blocks[idx].Jobs)
        return jobs

    def _show_block_context_menu(self, event):
        iid = self.tree_blocks.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree_blocks.selection():
            self.tree_blocks.selection_set(iid)
        sel = list(self.tree_blocks.selection())

        menu = tk.Menu(self, tearoff=0)
        if len(sel) <= 1:
            menu.add_command(label="Editar tecido", command=self.on_edit_fabric)
            obs_label = "Observação (em todo o grupo)…"
        else:
            obs_label = f"Observação (em {len(sel)} grupos)…"
        menu.add_command(
            label=obs_label,
            command=lambda: self._open_observacao_dialog(self._jobs_in_blocks(sel)),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _show_pedido_context_menu(self, event):
        iid = self.tree_pedidos.identify_row(event.y)
        if iid:
            self.tree_pedidos.selection_set(iid)

        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Editar pedido", command=self.on_edit_pedido)
        menu.add_command(label="Editar tipo", command=self.on_edit_tipo)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _ask_rename_dialog(
        self, *, title: str, field_label: str, initial: str, documents: List[str]
    ) -> Optional[str]:
        """Diálogo de renomear com a lista dos arquivos de origem do grupo
        visível junto do campo — pra saber a qual arquivo um nome como
        "DESCONHECIDO" se refere antes de corrigir."""
        dlg = tk.Toplevel(self)
        dlg.title(title)
        dlg.transient(self.winfo_toplevel())
        dlg.grab_set()

        frm = ttk.Frame(dlg, padding=12)
        frm.pack(fill="both", expand=True)
        dialog_header(
            frm, title, f'Arquivo(s) de origem deste grupo ("{initial}"):'
        ).pack(fill="x", pady=(0, 6))

        list_frame = ttk.Frame(frm)
        list_frame.pack(fill="both", expand=True)
        lb = tk.Listbox(list_frame, width=60, height=min(8, max(3, len(documents))))
        sb = ttk.Scrollbar(list_frame, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        for doc in documents:
            lb.insert("end", doc)
        lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        ttk.Label(frm, text=field_label).pack(anchor="w", pady=(10, 2))
        var = tk.StringVar(value=initial)
        entry = ttk.Entry(frm, textvariable=var, width=60)
        entry.pack(fill="x")
        entry.focus_set()
        entry.select_range(0, "end")

        out: Dict[str, Optional[str]] = {"val": None}

        def ok(_evt=None):
            out["val"] = var.get()
            dlg.destroy()

        def cancel(_evt=None):
            out["val"] = None
            dlg.destroy()

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Cancelar", command=cancel).pack(side="right")
        ttk.Button(btns, text="Salvar", command=ok).pack(side="right", padx=(0, 8))

        entry.bind("<Return>", ok)
        dlg.bind("<Escape>", cancel)

        dlg.wait_window()
        return out["val"]

    def _ask_group_rename_dialog(
        self, *, title: str, jobs: List[Job], get_value, set_value
    ) -> bool:
        """Diálogo pra quando o grupo junta mais de um arquivo de origem
        diferente (ex.: vários "DESCONHECIDO" que na verdade são pedidos/
        tecidos diferentes, só agrupados porque o nome do arquivo não tinha
        como identificá-los) — mostra um campo de nome por arquivo distinto
        do grupo, todos de uma vez, e aplica tudo com um único "Salvar".
        Retorna True se algo foi alterado."""
        docs = sorted({j.document for j in jobs})
        changed = {"v": False}

        dlg = tk.Toplevel(self)
        dlg.title(title)
        dlg.transient(self.winfo_toplevel())
        dlg.grab_set()

        frm = ttk.Frame(dlg, padding=12)
        frm.pack(fill="both", expand=True)
        dialog_header(
            frm, title,
            "Este grupo junta mais de um arquivo de origem — são pedidos/tecidos "
            "diferentes que caíram juntos por falta de nome no arquivo. Corrija o "
            "nome de cada um abaixo e clique em \"Salvar\".",
        ).pack(fill="x", pady=(0, 8))

        rows_outer = ttk.Frame(frm)
        rows_outer.pack(fill="both", expand=True)

        row_canvas = tk.Canvas(
            rows_outer, highlightthickness=0, height=min(320, 42 * len(docs) + 10)
        )
        rows_sb = ttk.Scrollbar(rows_outer, orient="vertical", command=row_canvas.yview)
        row_canvas.configure(yscrollcommand=rows_sb.set)
        row_canvas.pack(side="left", fill="both", expand=True)
        rows_sb.pack(side="right", fill="y")

        rows_frame = ttk.Frame(row_canvas)
        rows_window = row_canvas.create_window((0, 0), window=rows_frame, anchor="nw")

        def _on_rows_configure(_evt=None):
            row_canvas.configure(scrollregion=row_canvas.bbox("all"))

        def _on_row_canvas_configure(evt):
            row_canvas.itemconfig(rows_window, width=evt.width)

        rows_frame.bind("<Configure>", _on_rows_configure)
        row_canvas.bind("<Configure>", _on_row_canvas_configure)

        def _on_rows_wheel(event):
            row_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        row_canvas.bind("<Enter>", lambda _e: row_canvas.bind_all("<MouseWheel>", _on_rows_wheel))
        row_canvas.bind("<Leave>", lambda _e: row_canvas.unbind_all("<MouseWheel>"))
        # Se o diálogo fechar com o cursor ainda sobre a lista (ex.: clicou em
        # "Salvar" sem mover o mouse antes), o <Leave> acima não dispara e o
        # bind_all ficaria "pendurado" apontando pra um widget destruído —
        # desfaz explicitamente quando o diálogo é destruído.
        dlg.bind("<Destroy>", lambda _e: row_canvas.unbind_all("<MouseWheel>"))

        entry_vars: Dict[str, tk.StringVar] = {}
        first_entry: Optional[ttk.Entry] = None
        for i, doc in enumerate(docs):
            doc_jobs = [j for j in jobs if j.document == doc]
            current = get_value(doc_jobs[0]) if doc_jobs else ""
            suffix = f"  ({len(doc_jobs)}x)" if len(doc_jobs) > 1 else ""

            row = ttk.Frame(rows_frame)
            row.pack(fill="x", pady=(0 if i == 0 else 8, 0))
            ttk.Label(
                row, text=f"{doc}{suffix}", wraplength=340, justify="left"
            ).pack(anchor="w")

            var = tk.StringVar(value=current)
            entry = ttk.Entry(row, textvariable=var, width=60)
            entry.pack(anchor="w", pady=(2, 0), fill="x")
            entry_vars[doc] = var
            if first_entry is None:
                first_entry = entry

        if first_entry is not None:
            first_entry.focus_set()
            first_entry.select_range(0, "end")

        def save_(_evt=None):
            for doc, var in entry_vars.items():
                if not var.get().strip():
                    messagebox.showwarning(title, "Nenhum nome pode ficar em branco.")
                    return

            for doc, var in entry_vars.items():
                new_val = var.get().strip()
                doc_jobs = [j for j in jobs if j.document == doc]
                current = get_value(doc_jobs[0]) if doc_jobs else ""
                if new_val == current:
                    continue
                for j in jobs:
                    if j.document == doc:
                        set_value(j, new_val)
                changed["v"] = True

            dlg.destroy()

        def cancel_(_evt=None):
            dlg.destroy()

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Cancelar", command=cancel_).pack(side="right")
        ttk.Button(btns, text="Salvar", command=save_).pack(side="right", padx=(0, 8))

        dlg.bind("<Escape>", cancel_)

        dlg.wait_window()
        return changed["v"]

    def _canonicalize_fabric_name(self, typed: str) -> str:
        """Nome final (sempre em caixa alta, convenção já usada pelos
        tecidos extraídos do log — ver fabric_from_document) de um tecido
        digitado à mão em "Editar tecido". Primeiro tenta casar com o
        cadastro COMPARTILHADO (core/fabrics.py, o mesmo que o Planejador
        usa) — assim "dryfit"/"Dry Fit"/"DRIFIT" digitados aqui continuam
        agrupando sob o mesmo tecido que já existe, em vez de criar uma
        variação nova só por causa da caixa/acentuação digitada. Quando o
        nome realmente não existe em lugar nenhum ainda, cadastra ele no
        compartilhado (register_fabric_name) — assim o Planejador já vê
        esse tecido na próxima vez que abrir, em vez de só existir
        localmente dentro deste rolo."""
        return canonicalize_fabric_name(typed)

    def on_edit_fabric(self, _evt=None):
        sel = self.tree_blocks.selection()
        if not sel:
            messagebox.showwarning(
                "Nenhum tecido selecionado", "Selecione um tecido na lista para editar."
            )
            return

        block_index = int(sel[0])
        if block_index < 0 or block_index >= len(self.blocks):
            return

        block = self.blocks[block_index]

        if len({j.document for j in block.Jobs}) > 1:
            def _set_fabric(j: Job, v: str) -> None:
                j.fabric = self._canonicalize_fabric_name(v)
                j.fabric_manual = True

            changed = self._ask_group_rename_dialog(
                title="Editar tecido",
                jobs=block.Jobs,
                get_value=lambda j: j.fabric,
                set_value=_set_fabric,
            )
            if not changed:
                return
        else:
            new_name = self._ask_rename_dialog(
                title="Editar tecido",
                field_label="Novo nome do tecido:",
                initial=block.fabric,
                documents=_distinct_documents(block.Jobs),
            )
            if new_name is None:
                return

            if not new_name.strip():
                messagebox.showwarning("Nome inválido", "O nome do tecido não pode ficar vazio.")
                return

            new_name = self._canonicalize_fabric_name(new_name)
            if new_name == block.fabric:
                return

            for job in block.Jobs:
                job.fabric = new_name
                job.fabric_manual = True

        self.blocks = build_blocks(self.Jobs, self.machine)
        self.refresh_blocks()
        self.clear_details()
        self.refresh_roll_list()
        self.status.configure(
            text=self.status.cget("text") + " | Tecido atualizado"
        )

    def on_edit_pedido(self, _evt=None):
        sel = self.tree_pedidos.selection()
        if not sel:
            messagebox.showwarning(
                "Nenhum pedido selecionado", "Selecione um pedido na lista para editar."
            )
            return

        pedido_index = int(sel[0])
        if pedido_index < 0 or pedido_index >= len(self.pedidos):
            return

        pedido = self.pedidos[pedido_index]
        jobs_in_pedido = [j for j in self.Jobs if j.pedido == pedido.pedido]

        if len({j.document for j in jobs_in_pedido}) > 1:
            def _set_pedido(j: Job, v: str) -> None:
                j.pedido = v
                j.pedido_manual = True

            changed = self._ask_group_rename_dialog(
                title="Editar pedido",
                jobs=jobs_in_pedido,
                get_value=lambda j: j.pedido,
                set_value=_set_pedido,
            )
            if not changed:
                return
        else:
            new_name = self._ask_rename_dialog(
                title="Editar pedido",
                field_label="Novo nome do pedido:",
                initial=pedido.pedido,
                documents=_distinct_documents(jobs_in_pedido),
            )
            if new_name is None:
                return

            new_name = new_name.strip()
            if not new_name:
                messagebox.showwarning("Nome inválido", "O nome do pedido não pode ficar vazio.")
                return

            if new_name == pedido.pedido:
                return

            for job in jobs_in_pedido:
                job.pedido = new_name
                job.pedido_manual = True

        self.pedidos = build_pedido_summary(self.Jobs)
        self.refresh_pedidos()
        self.on_select_block()
        self.refresh_roll_list()
        self.status.configure(
            text=self.status.cget("text") + " | Pedido atualizado"
        )

    # --------------------------
    # Tipos de impressão (Pedido / Reposição / Fora do padrão...)
    # --------------------------
    def _ask_tipo(self, *, initial: str, options: List[str]) -> Optional[str]:
        win = tk.Toplevel(self)
        win.title("Editar tipo")
        win.resizable(False, False)
        win.transient(self.winfo_toplevel())
        win.grab_set()
        dialog_header(win, "Editar tipo", "Escolha ou digite o tipo deste pedido.").pack(
            fill="x", padx=12, pady=(12, 0)
        )

        ttk.Label(win, text="Tipo:").pack(padx=12, pady=(12, 4), anchor="w")
        var = tk.StringVar(value=initial)
        cmb = ttk.Combobox(win, textvariable=var, values=options, width=30)
        cmb.pack(padx=12, pady=(0, 12), anchor="w")

        out: Dict[str, Optional[str]] = {"val": None}

        def ok():
            val = var.get().strip()
            if not val:
                messagebox.showwarning("Editar tipo", "Informe um tipo.")
                return
            out["val"] = val
            win.destroy()

        def cancel():
            out["val"] = None
            win.destroy()

        btn = ttk.Frame(win)
        btn.pack(padx=12, pady=(0, 12), fill="x")
        ttk.Button(btn, text="OK", command=ok).pack(side="right", padx=4)
        ttk.Button(btn, text="Cancelar", command=cancel).pack(side="right", padx=4)

        win.wait_window()
        return out["val"]

    def on_edit_tipo(self, _evt=None):
        sel = self.tree_pedidos.selection()
        if not sel:
            messagebox.showwarning(
                "Nenhum pedido selecionado", "Selecione um pedido na lista para editar."
            )
            return

        pedido_index = int(sel[0])
        if pedido_index < 0 or pedido_index >= len(self.pedidos):
            return

        pedido = self.pedidos[pedido_index]

        options = all_type_options(
            self.mcfg.get("print_type_rules", DEFAULT_RULES),
            self.mcfg.get("print_type_subtypes", DEFAULT_SUBTYPES),
        )
        new_tipo = self._ask_tipo(initial=pedido.tipo, options=options)
        if new_tipo is None or new_tipo == pedido.tipo:
            return

        for job in self.Jobs:
            if job.pedido == pedido.pedido:
                job.tipo = new_tipo
                job.tipo_manual = True

        self.pedidos = build_pedido_summary(self.Jobs)
        self.refresh_pedidos()
        self.on_select_block()
        self.refresh_roll_list()
        self.status.configure(
            text=self.status.cget("text") + f" | Tipo definido como '{new_tipo}'"
        )

    def reload_settings(self) -> None:
        """Chamado pela página Configurações: relê padrões, arquivos de espaço,
        regras de tipo e cadastro de tecidos, e reclassifica os logs abertos
        (exceto tipos/tecidos definidos à mão)."""
        self.mcfg = load_cfg()
        m1_clear_cache()
        export_cfg = load_export_cfg()
        self.var_mode.set(export_cfg.get("report_mode_default", "full"))
        self.var_jpg_mode.set(export_cfg.get("mirror_jpg_width_mode", "17"))
        self.var_jpg_custom.set(str(export_cfg.get("mirror_jpg_width_cm_custom", 17.0)))
        self.var_thumb_jpg_mode.set(export_cfg.get("thumb_jpg_width_mode", "17"))
        self.var_thumb_jpg_custom.set(str(export_cfg.get("thumb_jpg_width_cm_custom", 17.0)))
        self._update_fixed_summary()

        rules = normalize_rules(self.mcfg.get("print_type_rules", DEFAULT_RULES))
        operators = normalize_operators(self.mcfg.get("operators", []))
        fabrics_map = load_fabrics()
        fabric_changed = False
        for job in self.Jobs:
            if job.is_gap:
                continue
            if not job.tipo_manual:
                job.tipo = classify_document(job.document, rules)
            job.operador = operator_name_for_code(operator_code_from_document(job.document), operators)
            if not job.fabric_manual:
                new_fabric = fabric_from_document(job.document, fabrics_map)
                if new_fabric != job.fabric:
                    job.fabric = new_fabric
                    fabric_changed = True
            if not job.pedido_manual:
                pedido_fixed = pedido_override_for_type(job.tipo, rules)
                job.pedido = pedido_fixed if pedido_fixed is not None else pedido_from_document(job.document)

        if fabric_changed:
            self.blocks = build_blocks(self.Jobs, self.machine or "")
            self.refresh_blocks()

        self.pedidos = build_pedido_summary(self.Jobs)
        self.refresh_pedidos()
        self.on_select_block()
        self.refresh_roll_list()

    def _update_fixed_summary(self) -> None:
        """Resumo somente leitura do Modo do PDF e JPG espelhado — os valores
        em si são padrões definidos em Configurações."""
        mode_txt = "Completo" if self.var_mode.get() == "full" else "Resumido"
        jpg_mode = self.var_jpg_mode.get()
        if jpg_mode == "custom":
            jpg_txt = f"{self.var_jpg_custom.get()} cm (personalizado)"
        else:
            jpg_txt = f"{jpg_mode} cm"
        printer = find_printer_by_display_name(self.machine or "")
        printer_txt = "pasta da impressora" if (printer and printer.jpg_output_dir.strip()) else "pasta padrão"
        self.var_fixed_summary.set(
            f"Modo do PDF: {mode_txt} · JPG espelhado: {jpg_txt} ({printer_txt})"
            "  —  altere em Configurações"
        )

    # --------------------------
    # Duplicidade entre rolos
    # --------------------------
    def _find_cross_roll_duplicates(self) -> dict:
        # Rolo de teste marcado (ver on_toggle_test_roll) nunca é produção
        # real — pedido do usuário, 15/12/2026: "Avisos de duplicidade não
        # precisam aparecer quando rolo teste estiver marcado, pois não são
        # rolos de produção real". find_pedido_fabric_rolls já exclui rolos
        # de teste do lado "já impresso" (nunca avisa um rolo real DEPOIS
        # contra um teste anterior); isso aqui cobre o outro lado — o rolo
        # de teste ATUAL testando pedido/tecido já impresso de verdade
        # antes não deve gerar aviso nenhum.
        if self.var_is_test.get():
            return {}
        return find_cross_roll_duplicates(self.Jobs, self.mcfg, exclude_roll_id=self.edit_roll_id)

    def _format_duplicate_message(self, matches: dict) -> str:
        return format_duplicate_message(matches)

    def _warn_duplicates_on_import(self):
        matches = self._find_cross_roll_duplicates()
        if not matches:
            return

        messagebox.showwarning(
            "Possível duplicidade",
            "Os itens abaixo já foram impressos (mesmo pedido + mesmo tecido) em outro rolo:\n\n"
            + self._format_duplicate_message(matches),
        )

    def _warn_reimported_changes(self, check) -> None:
        """Mesmo arquivo físico (log .txt) já importado antes, em qualquer
        rolo salvo (não só nesta sessão) — ver
        `modules/operacao/parser.py:check_reimported_jobs`. Só avisa quando
        o conteúdo mudou desde então (`check.changed`); "já importado sem
        alteração" (`check.already_imported`) não é um alerta, só aparece
        na barra de status como progresso."""
        if not check.changed:
            return

        messagebox.showwarning(
            "Arquivos alterados desde a última importação",
            "Os itens abaixo já foram importados antes, mas o conteúdo do log mudou desde então "
            "(confira antes de continuar):\n\n" + format_reimport_warning(check),
        )

    def _confirm_duplicates_on_export(self) -> bool:
        matches = self._find_cross_roll_duplicates()
        if not matches:
            return True

        return messagebox.askyesno(
            "Possível duplicidade",
            "Os itens abaixo já foram impressos (mesmo pedido + mesmo tecido) em outro rolo:\n\n"
            + self._format_duplicate_message(matches)
            + "\n\nDeseja continuar com a exportação mesmo assim?",
        )

    # --------------------------
    # Export
    # --------------------------
    def _resolve_mirror_jpg_path(self, out_jpg_dir: Path, base_name: str) -> Path:
        return resolve_mirror_jpg_path(self.machine, out_jpg_dir, base_name)

    def _export_roll_thumbnail(
        self, default_dir: Path, roll_name: str, target_cm: float, dpi: int, rotation: int,
        *, generate_normal: bool = True, generate_mobile: bool = True,
    ) -> None:
        """Miniatura visual do rolo/Gabarito (pedido do usuário,
        22/11/2026) — ver core/roll_thumbnail.py pro desenho completo.
        Chamada depois do rolo já salvo no banco (ver on_export), nunca
        antes: se a geração falhar, o fechamento do rolo em si já está
        garantido. `roll_name` (não mais um `base_name` com data/modo)
        nomeia o arquivo de saída (pedido do usuário, 26/11/2026): cada
        rolo vira o seu próprio Gabarito, nunca sobrescrevendo o de outro
        rolo — ver resolve_thumbnail_output_path. `generate_normal`/
        `generate_mobile` (pedido do usuário, 26/11/2026) permitem ligar
        só uma das duas variantes — o botão "Gerar Gabarito" (ver
        on_generate_gabarito) sempre gera as duas (valores padrão); o
        fechamento automático do rolo lê as opções de Configurações ·
        Exportação pra decidir cada uma independente. `default_dir`
        (pedido do usuário, 30/11/2026) é a pasta de PDFs (comprovantes)
        do rolo, não mais a de JPGs — usada pro Gabarito NORMAL só
        quando a impressora não tem `thumb_output_dir` próprio
        configurado (ver resolve_thumbnail_output_path), e como base pro
        Gabarito MOBILE (PDF — ver render_roll_thumbnail_to_pdf), que
        NUNCA vai pra `thumb_output_dir` da impressora (pedido explícito
        do usuário, 01/12/2026). O Gabarito mobile vai pra MESMA pasta
        que o comprovante mobile — `resolve_mobile_comprovante_dir`, uma
        subpasta "Mobile" dentro de `default_dir` por padrão, separada
        dos comprovantes/Gabarito normais (pedido do usuário,
        03/12/2026: "cria uma pasta separada dos comprovantes normais...
        para os comprovantes e miniaturas mobile")."""
        rodar_root = str(load_export_cfg().get("artwork_rodar_dir", "") or "")
        if not rodar_root.strip():
            return  # recurso não configurado — sem aviso, ver docstring do módulo
        if not generate_normal and not generate_mobile:
            return

        items = build_thumbnail_items(self.Jobs, rodar_root)

        if generate_normal:
            output_path = resolve_thumbnail_output_path(self.machine, default_dir, roll_name)
            render_roll_thumbnail_to_file(
                items, output_path, target_width_cm=target_cm, dpi=dpi, quality=95, rotation=rotation,
            )

        if generate_mobile:
            cfg = load_export_cfg()
            mobile_cm = resolve_thumbnail_mobile_target_cm(
                str(cfg.get("thumb_mobile_width_mode", "custom")),
                str(cfg.get("thumb_mobile_width_cm_custom", 9.0)),
            )
            # Nunca em thumb_output_dir da impressora (diferente do
            # Gabarito normal acima) — pedido do usuário, 01/12/2026:
            # mesmo esquema de pastas do comprovante mobile, não
            # espalhado pela pasta própria de cada impressora. Mesma
            # pasta do comprovante mobile (resolve_mobile_comprovante_dir
            # — subpasta "Mobile" separada dos comprovantes/Gabarito
            # normais por padrão, pedido do usuário, 03/12/2026).
            # "_miniatura_mobile" (nunca só "_mobile") pra não colidir
            # com o "{roll}_mobile.pdf" do comprovante mobile, na MESMA
            # pasta.
            mobile_dir = resolve_mobile_comprovante_dir(
                str(cfg.get("mobile_comprovante_output_dir", "") or ""), default_dir,
            )
            mobile_path = mobile_dir / f"{sanitize_filename(roll_name)}_miniatura_mobile.pdf"
            # Nunca usa a rotação da impressora (`rotation`, acima) — essa
            # rotação existe pra orientar o JPG espelhado físico que vai
            # pra RIP/impressora, e aplicada aqui virava a página do PDF
            # mobile de pé pra "de lado" (achado do usuário, 02/12/2026: a
            # miniatura mobile saía na horizontal em vez de vertical). O
            # Gabarito mobile é só pra leitura humana numa tela de
            # celular, sempre na orientação natural de cada bloco.
            render_roll_thumbnail_to_pdf(
                items, mobile_path, target_width_cm=mobile_cm, dpi=_MOBILE_THUMB_DPI, rotation=0,
            )

    def on_generate_gabarito(self):
        """Botão "Gerar Gabarito" (pedido do usuário, 26/11/2026): gera a
        miniatura do rolo (ver core/roll_thumbnail.py) sob demanda, sem
        precisar fechar/atualizar o rolo — útil pra regenerar depois de
        mover/organizar os arquivos originais na pasta compartilhada,
        ou quando "Gerar o Gabarito automaticamente" está desligado em
        Configurações · Exportação. Depende só dos Jobs já importados
        nesta sessão, nunca do rolo estar salvo no banco."""
        if not self.Jobs or not self.machine:
            messagebox.showwarning("Nada para gerar", "Importe logs primeiro.")
            return

        rodar_root = str(load_export_cfg().get("artwork_rodar_dir", "") or "")
        if not rodar_root.strip():
            messagebox.showwarning(
                "Gabarito não configurado",
                "Configure a pasta compartilhada dos arquivos originais "
                "(\"Miniatura do rolo\") em Configurações · Exportação primeiro.",
            )
            return

        try:
            roll = self._get_roll_name()
        except Exception:
            roll = "rolo"

        out_pdf_dir = pdf_dir(datetime.now())
        target_cm = self._get_thumbnail_target_cm()
        dpi = int(load_export_cfg().get("mirror_jpg_dpi", 300))
        printer = find_printer_by_display_name(self.machine or "")
        rotation = printer.jpg_rotation if printer else 0

        try:
            self._export_roll_thumbnail(out_pdf_dir, roll, target_cm, dpi, rotation)
        except Exception as e:
            log_exception(_logger, "Manual roll thumbnail generation failed", e)
            messagebox.showerror("Erro ao gerar Gabarito", f"{type(e).__name__}: {e}")
            return

        self.status.configure(text=self.status.cget("text") + " | Gabarito gerado")
        messagebox.showinfo("Gabarito gerado", "Miniatura do rolo (Gabarito) gerada com sucesso.")

    def on_refresh_secondary_logs(self):
        """Botão "Atualizar logs adicionais" (pedido do usuário,
        04/12/2026: "Coloca um botão pra atualizar os logs, ele deverá
        ler os logs novamente caso tenha sido importado antes de
        terminar de processar os logs adicionais"). Não relê nenhum log
        .txt por-arquivo (eles já foram importados e não mudam) — só
        refaz o cruzamento de cada job já importado com o log adicional
        (M1, ver `m1_check.check_job`/`parser.refresh_secondary_check`),
        pro caso esse log diário físico tenha sido completado/atualizado
        DEPOIS da importação original (ex.: o operador importou o log
        por-arquivo pro Nexor antes da impressora terminar de enviar
        aquele lote físico, e o log diário ainda não tinha a entrada
        correspondente no momento em que o Nexor checou pela primeira
        vez — ficava "sem correspondência" pra sempre, sem essa
        atualização manual)."""
        if not self.Jobs:
            messagebox.showinfo("Atualizar logs adicionais", "Nenhum log importado neste rolo ainda.")
            return

        printer = find_printer_by_display_name(self.machine or "")
        if not printer or not printer.secondary_log_enabled:
            messagebox.showinfo(
                "Atualizar logs adicionais",
                "A máquina deste rolo não tem verificação de log adicional (M1) configurada "
                "(ver Configurações · Impressoras).",
            )
            return

        changed = refresh_secondary_check(self.Jobs, printer.secondary_log_folder)

        self.blocks = build_blocks(self.Jobs, self.machine or "")
        self.refresh_blocks()
        self.on_select_block()
        plural = "item" if changed == 1 else "itens"
        self.status.configure(
            text=f"Logs adicionais atualizados: {changed} {plural} com status mudado."
        )

    def on_preview_mint(self) -> None:
        """Pré-visualização do comprovante Mint (seção 13 da especificação)
        — gera um PDF temporário e abre no visualizador padrão, sem gerar
        nenhum arquivo de produção (nunca passa por `on_export`/
        `export_pdf`/`export_pdf_continuous`). Usa Light ou Dark conforme
        "Mint · Visualização" em Configurações · Exportação — Dark NUNCA é
        usado pelos botões de exportação de verdade (ver
        core/mint_report.py e export_mint_preview_pdf)."""
        if not self.blocks or not self.machine:
            messagebox.showwarning("Nada para pré-visualizar", "Importe logs primeiro.")
            return
        try:
            roll = self._get_roll_name()
        except Exception as e:
            messagebox.showerror(
                "Número sequencial",
                f"Não foi possível gerar o número sequencial do rolo.\n\n{type(e).__name__}: {e}",
            )
            return

        cfg = load_export_cfg()
        dark = str(cfg.get("mint_preview_theme", "light")) == MINT_VIEW_DARK
        mode = self.var_mode.get()
        printer = find_printer_by_display_name(self.machine or "")
        printer_full_name = printer.name if printer else ""

        out_path = temp_dir() / f"{sanitize_filename(roll)}_preview_mint.pdf"
        try:
            export_mint_preview_pdf(
                str(out_path), self.blocks, roll, self.machine,
                mode=mode, pedidos=self.pedidos, printer_name=printer_full_name, dark=dark,
            )
        except Exception as e:
            messagebox.showerror("Pré-visualizar Mint", f"Falha ao gerar a pré-visualização.\n\n{type(e).__name__}: {e}")
            return

        try:
            os.startfile(str(out_path))  # noqa: S606 (Windows-only)
        except Exception:
            messagebox.showinfo("Pré-visualizar Mint", f"Pré-visualização salva em:\n{out_path}")

    def on_export(self, which: str):
        if not self.blocks or not self.machine:
            messagebox.showwarning("Nada para exportar", "Importe logs primeiro.")
            return

        if not self._confirm_duplicates_on_export():
            self.status.configure(text="Exportação cancelada (duplicidade).")
            return

        try:
            roll = self._get_roll_name()
        except Exception as e:
            messagebox.showerror(
                "Número sequencial",
                f"Não foi possível gerar o número sequencial do rolo.\n\n{type(e).__name__}: {e}",
            )
            return
        mode = self.var_mode.get()
        report_style = str(load_export_cfg().get("report_style", "classic"))
        mode_tag = report_filename_tag(mode, report_style)

        dt = datetime.now()
        out_pdf_dir = pdf_dir(dt)
        out_jpg_dir = jpg_dir(dt)
        out_temp_dir = temp_dir()

        roll_safe = sanitize_filename(roll)
        # O nome do rolo (`build_roll_name`, core/roll_naming.py) já começa
        # com a máquina e a data ("M1_N_01-12-2026_0201") — prefixar de novo
        # com data ISO + máquina aqui só duplicava a máquina no nome do
        # arquivo (ex.: "2026-12-01_M1_M1_N_01-12-2026_0201", achado do
        # usuário, 02/12/2026).
        base_name = roll_safe + (f"_{mode_tag}" if mode_tag else "")

        normal_path = str(versioned_path(out_pdf_dir / f"{base_name}.pdf"))
        # Comprovante mobile (pedido do usuário, 26/11/2026): mesmas
        # tabelas do comprovante normal (ver export_pdf_continuous), numa
        # única página contínua, sem quebra — mais fácil de ler rolando
        # numa tela de celular. Só PDF (pedido do usuário, 02/12/2026:
        # "os comprovantes mobile pode ser só pdf, não precisa do jpg" —
        # a versão JPG, de 30/11/2026, foi removida; ver histórico desta
        # mesma seção no CHANGELOG pra detalhe de como era antes). Nome =
        # nome do rolo + "_mobile" — não colide com o
        # "{roll}_miniatura_mobile.pdf" do Gabarito mobile, também nesta
        # MESMA pasta (ver _export_roll_thumbnail). Nunca versionado:
        # fechar/atualizar o MESMO rolo sobrescreve o arquivo desse rolo,
        # nunca um "_v2"/"_v3" acumulando por rolo. Pasta própria
        # configurável (pedido do usuário, 02/12/2026, Configurações ·
        # Exportação); em branco (padrão, pedido do usuário, 03/12/2026:
        # "cria uma pasta separada dos comprovantes normais... para os
        # comprovantes e miniaturas mobile") usa a subpasta "Mobile"
        # dentro de out_pdf_dir — nunca mais junto dos comprovantes
        # normais.
        mobile_dir = resolve_mobile_comprovante_dir(
            str(load_export_cfg().get("mobile_comprovante_output_dir", "") or ""), out_pdf_dir,
        )
        mobile_path = str(mobile_dir / f"{roll_safe}_mobile.pdf")
        mirror_path = str(self._resolve_mirror_jpg_path(out_jpg_dir, base_name))
        tmp_mirror_pdf = str(out_temp_dir / f"{base_name}.tmp.pdf")
        tmp_normal_pdf = str(out_temp_dir / f"{base_name}.normal.tmp.pdf")

        try:
            target_cm = float(self._get_mirror_target_cm())
        except Exception as e:
            messagebox.showerror("JPG", str(e))
            return

        dpi = int(load_export_cfg().get("mirror_jpg_dpi", 300))
        printer = find_printer_by_display_name(self.machine or "")
        rotation = printer.jpg_rotation if printer else 0
        printer_full_name = printer.name if printer else ""

        # Quando a pasta/arquivo da impressora está configurado (cadastro de
        # Impressoras), esse é o único arquivo que ela recebe — por isso ele
        # traz o espelhado seguido do normal (não espelhado), em vez de só o
        # espelhado.
        use_printer_folder = bool(printer and printer.jpg_output_dir.strip())

        for job in self.Jobs:
            if job.height_mm <= 0:
                messagebox.showerror("Dados inválidos", f"Altura inválida no arquivo: {job.document}")
                return
            if abs(job.real_m - (job.height_mm / 1000.0)) > 0.001:
                messagebox.showerror("Dados inválidos", "Inconsistência em real_m detectada.")
                return

        try:
            if which == "normal":
                export_pdf(
                    normal_path, self.blocks, roll, self.machine,
                    mode=mode, mirrored=False, pedidos=self.pedidos,
                    report_style=report_style, printer_name=printer_full_name,
                )

            elif which == "mirror":
                export_pdf_continuous(
                    tmp_mirror_pdf, self.blocks, roll, self.machine,
                    mode=mode, mirrored=True, pedidos=self.pedidos,
                    report_style=report_style, printer_name=printer_full_name,
                )
                if use_printer_folder:
                    export_pdf_continuous(
                        tmp_normal_pdf, self.blocks, roll, self.machine,
                        mode=mode, mirrored=False, pedidos=self.pedidos,
                        report_style=report_style, printer_name=printer_full_name,
                    )
                    mirror_and_normal_to_jpg_scaled(
                        tmp_normal_pdf,
                        tmp_mirror_pdf,
                        mirror_path,
                        target_width_cm=target_cm,
                        dpi=dpi,
                        quality=95,
                        rotation=rotation,
                    )
                    Path(tmp_normal_pdf).unlink(missing_ok=True)
                else:
                    pdf_all_pages_to_jpg_scaled(
                        tmp_mirror_pdf,
                        mirror_path,
                        target_width_cm=target_cm,
                        dpi=dpi,
                        quality=95,
                        rotation=rotation,
                    )
                Path(tmp_mirror_pdf).unlink(missing_ok=True)

            elif which == "both":
                export_pdf(
                    normal_path, self.blocks, roll, self.machine,
                    mode=mode, mirrored=False, pedidos=self.pedidos,
                    report_style=report_style, printer_name=printer_full_name,
                )

                export_pdf_continuous(
                    tmp_mirror_pdf, self.blocks, roll, self.machine,
                    mode=mode, mirrored=True, pedidos=self.pedidos,
                    report_style=report_style, printer_name=printer_full_name,
                )
                if use_printer_folder:
                    export_pdf_continuous(
                        tmp_normal_pdf, self.blocks, roll, self.machine,
                        mode=mode, mirrored=False, pedidos=self.pedidos,
                        report_style=report_style, printer_name=printer_full_name,
                    )
                    mirror_and_normal_to_jpg_scaled(
                        tmp_normal_pdf,
                        tmp_mirror_pdf,
                        mirror_path,
                        target_width_cm=target_cm,
                        dpi=dpi,
                        quality=95,
                        rotation=rotation,
                    )
                    Path(tmp_normal_pdf).unlink(missing_ok=True)
                else:
                    pdf_all_pages_to_jpg_scaled(
                        tmp_mirror_pdf,
                        mirror_path,
                        target_width_cm=target_cm,
                        dpi=dpi,
                        quality=95,
                        rotation=rotation,
                    )
                Path(tmp_mirror_pdf).unlink(missing_ok=True)

            else:
                return

        except Exception as e:
            try:
                Path(tmp_mirror_pdf).unlink(missing_ok=True)
                Path(tmp_normal_pdf).unlink(missing_ok=True)
            except Exception:
                pass
            log_exception(_logger, "Production file export failed", e)
            messagebox.showerror("Erro ao exportar", str(e))
            return

        try:
            # Os avanços (ESPAÇO) ENTRAM como orders (com tipo="", igual
            # ao resto da Operação já espera — ver o comentário real de
            # get_roll_summary em core/printlogs_db.py) — sem isso, eles
            # somem pra sempre ao reabrir o rolo nos Registros (nem editar
            # nem a "Lista do rolo" lá conseguem mostrar o que nunca foi
            # salvo).
            orders = [
                OrderRow(
                    end_time=job.end_time.isoformat(timespec="seconds"),
                    document=job.document,
                    fabric=job.fabric,
                    pedido=job.pedido,
                    height_mm=float(job.height_mm),
                    vpos_mm=float(job.vpos_mm),
                    real_m=float(job.real_m),
                    source_path=job.src_file,
                    tipo=job.tipo,
                    observacao=job.observacao,
                    start_time=job.start_time.isoformat(timespec="seconds") if job.start_time else "",
                )
                for job in self.Jobs
            ]

            payload = {
                "which": which,
                "pdf_dir": str(out_pdf_dir),
                "jpg_dir": str(out_jpg_dir),
                "normal_path": normal_path if which in ("normal", "both") else None,
                "mobile_path": mobile_path if which in ("normal", "both") else None,
                "mirror_path": mirror_path if which in ("mirror", "both") else None,
                "mirror_width_cm": (target_cm if which in ("mirror", "both") else None),
                "mirror_dpi": (dpi if which in ("mirror", "both") else None),
                "module": MODULE_NAME,
            }

            if self.edit_roll_id is not None:
                update_roll_orders(
                    self.edit_roll_id,
                    machine=self.machine,
                    roll_name=roll,
                    export_mode=mode,
                    app_version=APP_VERSION,
                    orders=orders,
                    event_type="UPDATE_ROLL",
                    event_payload=payload,
                )
                roll_id = self.edit_roll_id
                self.status.configure(
                    text=self.status.cget("text") + f" | DB atualizado (roll_id={roll_id})"
                )
            else:
                roll_id, _is_new = save_export_transactional(
                    machine=self.machine,
                    roll_name=roll,
                    export_mode=mode,
                    app_version=APP_VERSION,
                    orders=orders,
                    event_type="EXPORT_ROLL",
                    event_payload=payload,
                )
                self.status.configure(text=self.status.cget("text") + f" | DB ok (roll_id={roll_id})")
                # Esse "Fechar Rolo" já virou um rolo salvo no banco — se o
                # operador importar mais arquivos e fechar de novo NESTA
                # MESMA sessão (sem reabrir pelos Registros), precisa
                # atualizar esse mesmo rolo (update_roll_orders), não criar
                # um rolo novo com conteúdo repetido (o que disparava aviso
                # de duplicidade contra ele mesmo).
                self.edit_roll_id = roll_id
                self.var_close_roll_text.set("Atualizar Rolo")

            # Identificação de vendedor e PDF (Etapa F + Parte 1 da
            # conclusão do recurso): roda pra cada pedido real deste rolo
            # assim que ele é salvo. Uma decisão confirmada no painel de
            # pré-visualização ("Escolher vendedor.../Escolher PDF...",
            # aba "Pedidos no rolo") tem precedência; sem decisão, cai no
            # mesmo comportamento automático de sempre (ver
            # modules/operacao/vendor_pdf_apply.py:apply_session_decisions).
            # Isolado num try próprio — o rolo já foi salvo com sucesso
            # acima; uma falha aqui (ex.: índice de pedidos indisponível)
            # nunca pode aparecer como se o fechamento do rolo tivesse
            # falhado.
            try:
                apply_session_decisions(
                    roll_id, self._pedido_previews,
                    index=self._preview_index or load_order_index(),
                    vendedores=self._preview_vendedores or load_vendedores(),
                )
            except Exception as e:
                log_exception(_logger, "Vendor/PDF resolution after export failed", e)

            # Comprovante mobile (pedido do usuário, 26/11/2026): mesmas
            # tabelas do comprovante normal, renderizadas numa única
            # página contínua (ver export_pdf_continuous) — mais fácil de
            # ler rolando numa tela de celular. Só PDF (pedido do
            # usuário, 02/12/2026: "os comprovantes mobile pode ser só
            # pdf, não precisa do jpg" — a versão JPG, de 30/11/2026, foi
            # removida). Isolado no próprio try pelo mesmo motivo do
            # bloco acima — o rolo já foi salvo com sucesso; uma falha
            # aqui nunca pode aparecer como se o fechamento tivesse
            # falhado. "generate_mobile_comprovante_on_close" deixa
            # desligar essa geração automática.
            if which in ("normal", "both") and bool(
                load_export_cfg().get("generate_mobile_comprovante_on_close", True)
            ):
                try:
                    export_pdf_continuous(
                        mobile_path, self.blocks, roll, self.machine,
                        mode=mode, mirrored=False, pedidos=self.pedidos,
                        report_style=report_style, printer_name=printer_full_name,
                    )
                except Exception as e:
                    log_exception(_logger, "Mobile comprovante generation failed", e)

            # Miniatura visual do rolo (pedido do usuário, 22/11/2026): ver
            # core/roll_thumbnail.py. Isolado no próprio try pelo mesmo
            # motivo do bloco acima — uma falha aqui NUNCA desfaz o
            # fechamento/atualização do rolo, que já está salvo no banco
            # — mas, desde 03/12/2026, avisa o operador (messagebox, ver
            # abaixo) em vez de só logar; antes disso, uma falha (ex.:
            # miniatura aberta em outro programa) passava batido, sem o
            # operador notar que o Gabarito ficou desatualizado. "artwork_
            # rodar_dir" vazio (padrão) desativa a miniatura sem gerar
            # erro nenhum: sem essa pasta não há como localizar nenhum
            # arquivo original.
            # "generate_thumbnail_on_close"/"generate_mobile_thumbnail_
            # on_close" (pedido do usuário, 26/11/2026) deixam desligar
            # cada variante (normal/mobile) independente, só na geração
            # AUTOMÁTICA; o botão "Gerar Gabarito" sempre gera as duas.
            # Pasta de saída padrão é a de PDFs (pedido do usuário,
            # 30/11/2026: Gabarito normal e mobile juntos do comprovante
            # normal/mobile, não mais na pasta de JPGs).
            export_cfg_now = load_export_cfg()
            gen_normal_thumb = bool(export_cfg_now.get("generate_thumbnail_on_close", True))
            gen_mobile_thumb = bool(export_cfg_now.get("generate_mobile_thumbnail_on_close", True))
            if gen_normal_thumb or gen_mobile_thumb:
                try:
                    self._export_roll_thumbnail(
                        out_pdf_dir, roll, self._get_thumbnail_target_cm(), dpi, rotation,
                        generate_normal=gen_normal_thumb, generate_mobile=gen_mobile_thumb,
                    )
                except Exception as e:
                    # Achado do usuário, 03/12/2026 ("quando mandei
                    # atualizar o rolo, atualizou só o comprovante, não
                    # atualizou a miniatura"): essa falha só ia pro log
                    # (nexor.log), sem avisar o operador — na prática, um
                    # PermissionError (arquivo da miniatura aberto em
                    # outro programa, ex.: visualizador de PDF/imagem) é
                    # comum aqui, e o rolo já foi salvo com sucesso acima,
                    # então silencioso deixava o Gabarito ficar
                    # desatualizado sem ninguém notar. Nunca um erro (o
                    # fechamento/atualização do rolo em si funcionou) —
                    # só um aviso, com a mesma saída do botão "Gerar
                    # Gabarito" pra tentar de novo depois.
                    log_exception(_logger, "Roll thumbnail generation failed", e)
                    self.status.configure(
                        text=self.status.cget("text") + " | Gabarito NÃO atualizado"
                    )
                    messagebox.showwarning(
                        "Gabarito não atualizado",
                        "O rolo foi salvo, mas o Gabarito (miniatura) não pôde ser "
                        "atualizado.\n\n"
                        f"{type(e).__name__}: {e}\n\n"
                        "Se o arquivo da miniatura (JPG ou PDF mobile) estiver aberto em "
                        "outro programa, feche-o e gere de novo pelo botão \"Gerar "
                        "Gabarito\".",
                    )

        except Exception as e:
            log_exception(_logger, "Production export database persistence failed", e)
            self.status.configure(text=self.status.cget("text") + f" | DB erro: {type(e).__name__}")
            if which in ("normal", "both"):
                self._last_pdf_path = normal_path
                self.btn_open_comprovante.configure(state="normal")
            messagebox.showwarning(
                "Fechamento não concluído",
                "Os arquivos foram gerados, mas o rolo não foi registrado/atualizado no banco.\n\n"
                f"{type(e).__name__}: {e}\n\n"
                "Confira o acesso ao banco e os arquivos gerados antes de repetir o fechamento.",
            )
            return

        if which in ("normal", "both"):
            self._last_pdf_path = normal_path
            self.btn_open_comprovante.configure(state="normal")

        if which == "both":
            messagebox.showinfo(
                "Exportado",
                f"PDF (comprovante):\n{out_pdf_dir}\n"
                f"JPG (operação):\n{out_jpg_dir}\n\n"
                f"{Path(normal_path).name}\n"
                f"{Path(mirror_path).name}",
            )
        elif which == "normal":
            messagebox.showinfo(
                "Exportado",
                f"PDF (comprovante):\n{out_pdf_dir}\n\n{Path(normal_path).name}",
            )
        else:
            messagebox.showinfo(
                "Exportado",
                f"JPG (operação):\n{out_jpg_dir}\n\n{Path(mirror_path).name}",
            )
