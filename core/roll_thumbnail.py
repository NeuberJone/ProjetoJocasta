"""Miniatura visual do que foi impresso num rolo (pedido do usuário,
22/11/2026): monta um JPG empilhando a arte original de cada item na
ordem de impressão, na mesma largura configurada pro comprovante — um
retrato do rolo físico, não do relatório em texto (isso já existe, ver
modules/operacao/exporters.py:mirror_and_normal_to_jpg_scaled/
pdf_all_pages_to_jpg_scaled, que renderizam o PDF do COMPROVANTE, nunca a
arte impressa).

A arte original não fica guardada em lugar nenhum acessível pela Operação
nem pelo Planejador depois de importada — só o NOME do arquivo (gravado
no log .txt da impressora, campo "Document"/"Name"; no Planejador, em
memória, só numa exportação nova — ver modules/planejador.py:Job.path).
Confirmado com o usuário (22/11/2026): os arquivos ficam disponíveis por
alguns dias/semanas numa pasta compartilhada (mesma pra M1/M2/M3, nunca
por impressora — configurável em Configurações · Exportação,
`core.export_config.EXPORT_DEFAULTS["artwork_rodar_dir"]`), organizada por
dia de impressão:

    <raiz>/<DD-MM>/...                              — pedidos normais
    <raiz>/_Reposições/<DD-MM>/...                  — reposições

<DD-MM> é a data em que o item foi IMPRESSO (end_time do log da Operação),
nunca a data de importação pro Nexor — pode ser dias depois. O arquivo
pode estar direto na pasta do dia OU numa subpasta dela (ex.: organizada
por cliente/pedido — achado do usuário, 22/11/2026): `resolve_artwork_path`
busca pelo NOME EXATO recursivamente dentro da pasta do dia, nunca só no
nível direto. O Planejador não tem esse conceito de tipo
(Pedido/Reposição) nem uma data por item ao reabrir um rolo já salvo (só
a imagem em memória numa exportação nova); nesse caso o chamador passa
`tipo=""`, e as duas pastas são tentadas, na ordem acima.

Se o nome exato não estiver em nenhuma das pastas do dia de impressão, a
busca ainda tenta as mesmas duas pastas dos ARTWORK_LOOKBACK_DAYS-1 dias
anteriores (ver candidate_artwork_folders) antes de desistir — o operador
pode ter organizado o arquivo num dia anterior ao da impressão.

Item sem arquivo encontrado (renomeado, já limpo, caminho não configurado)
vira a borda de um retângulo de altura FIXA (ver NOT_FOUND_BLOCK_HEIGHT_CM)
com o nome do arquivo e o comprimento real escritos dentro — nunca
interrompe a montagem dos outros itens nem falha a exportação inteira
(mesma filosofia de "avisar, nunca bloquear" já usada no resto do Nexor).
Um avanço (ESPAÇO) nunca tem arquivo — vira sempre a borda de um
retângulo de altura FIXA (ver GAP_BLOCK_HEIGHT_CM) com o texto "ESPAÇO DE
<comprimento>m" centralizado dentro.

**Nenhuma arte real é esticada nem repetida pra "bater" com o
comprimento real do item** (pedido do usuário, 25/11/2026, revertendo uma
decisão de 23/11/2026 — ver 1.6.68/1.6.72/1.6.74 no CHANGELOG: tentar
fazer a altura do bloco seguir `length_m` levava a esticar uma amostra
quase quadrada numa faixa fininha, depois a repeti-la (tile) várias
vezes, depois a colunas gigantes quando esse tile multiplicado passava
do limite — três correções em cima do mesmo problema de raiz). O jeito
certo, mais simples e mais fiel ao que foi impresso de verdade: cada JPG
real entra na miniatura do jeito que ele é — só escalado pra bater a
LARGURA da coluna (preservando a proporção original, nunca distorce),
na ordem de impressão — como se fosse literalmente colar, um atrás do
outro, os arquivos reais que passaram pela máquina. `length_m` nunca
determina o tamanho de um bloco de arte real; só aparece como texto nos
blocos sintéticos (ESPAÇO e "Arquivo não encontrado"), que não têm
nenhum JPG de verdade pra mostrar.

Ao passar de uma altura máxima acumulada (175cm por padrão — pedido do
usuário), a coluna atual se encerra e uma nova começa à direita,
continuando a sequência, em vez de um JPG só cada vez mais alto. Só um
item sozinho maior que o limite (ex.: uma arte real de proporção bem
alta, ou mesmo um PDF de página comprida) continua inteiro na coluna
mesmo passando do limite — não há como dividir uma imagem real no meio,
e isso nunca mais acontece por causa do COMPRIMENTO REAL do item (só
pela proporção do próprio arquivo), já que `length_m` deixou de
influenciar o tamanho de qualquer bloco de arte.

Entre dois itens empilhados na mesma coluna entra uma linha fina e
escura (ver SEPARATOR_HEIGHT_CM) — pedido do usuário (26/11/2026): duas
artes reais sem nenhuma moldura, coladas uma na outra, ficavam
impossíveis de diferenciar a olho onde uma termina e a próxima começa.
Nunca aparece antes do primeiro item de uma coluna nem conta como parte
de nenhum bloco (não afeta a altura fixa do avanço/ESPAÇO nem do aviso
"Arquivo não encontrado" — só o espaço ENTRE blocos).

Toda arte real encontrada também ganha uma faixa com o NOME do arquivo
original colada em cima dela (ver LABEL_BAND_HEIGHT_CM) — pedido do
usuário (26/11/2026): sem isso não dava pra saber de qual arquivo cada
pedaço veio sem abrir o log. A faixa é sempre a primeira coisa do bloco
(fica junto da arte que ela identifica, separada da arte ANTERIOR pela
linha separadora), nunca nos blocos sintéticos (ESPAÇO/"Arquivo não
encontrado"), que já mostram o nome do jeito deles.

Quando o item tem uma observação do operador (`Job.observacao`, texto
livre editável na tela da Operação/Planejador — ver `ThumbnailItem.note`
abaixo), ela aparece numa linha extra em VERMELHO + NEGRITO, destacada
de qualquer outro texto do bloco (pedido do usuário, 02/12/2026:
"seria bom também as anotações e observações de cada arquivo aparecerem
na miniatura abaixo do nome do arquivo em questão"; reforçado em
03/12/2026 depois de um caso real — observação num avanço/ESPAÇO saiu no
comprovante mas não apareceu na miniatura, e a observação em geral
precisava "ficar mais aparente" — "preciso que a observação fique mais
aparente na miniatura"). Vale pra arte real encontrada (faixa do nome,
ver `_label_band`), pro aviso "Arquivo não encontrado"
(`_placeholder_block`) E pro avanço/ESPAÇO (`_gap_block`) — os três
lugares onde o item pode cair.

O Gabarito MOBILE (pedido do usuário, 01/12/2026, substituindo as
tentativas de 30/11/2026 de fazer isso com um JPG único — colunas lado
a lado, depois uma coluna só contínua com teto em
`_JPEG_MAX_DIMENSION_PX`) é um PDF, não mais um JPG: achado real do
usuário — "o gabarito mobile não abriu no telefone, ficou grande pra
mandar pelo whatsapp e compartilhado pelo drive não funcionou". Uma
imagem única (de qualquer altura) de um rolo real, com várias artes
pesadas empilhadas, sempre bate num dos dois lados dessa mesma faixa:
ou fica grande demais pra WhatsApp/Drive, ou precisa de algum teto de
altura que, passado, espreme a imagem toda pra uma resolução
ilegível (ver histórico de 30/11/2026 no CHANGELOG). Ver
`render_roll_thumbnail_to_pdf`: uma página por item, na ordem de
impressão, cada uma do tamanho exato do seu próprio bloco (arte real +
faixa do nome, ou os blocos sintéticos de avanço/"não encontrado") —
abre nativamente em qualquer celular, sem app extra, mantendo a MESMA
resolução por página (nunca o espremido de uma imagem única), com o
arquivo final bem mais leve que uma imagem gigante. Troca "rolar
contínuo" por "passar de página".

**Nunca mantém mais de uma arte real decodificada em memória por vez**
(achado real do usuário, 30/11/2026: um rolo de produção gerou as
miniaturas certinho até certo ponto e então TODAS as seguintes viraram
"Arquivo não encontrado" — a versão antiga desta função guardava a
imagem CHEIA já decodificada de CADA item numa lista até o fim, só pra
colar tudo no final; um rolo real com várias artes pesadas o bastante
esgotava a memória no meio do caminho, e daí pra frente todo
Image.open/convert seguinte também falhava por falta de RAM, caindo no
mesmo "except" genérico de "não encontrado" — sem nunca mais se
recuperar pro resto do rolo). `build_roll_thumbnail` agora faz duas
passadas: a 1ª decide só o LAYOUT (altura de cada bloco, cm a partir só
das dimensões/cabeçalho do arquivo — nunca decodificando a imagem
inteira) pra já saber o tamanho final do canvas; a 2ª desenha um bloco
real de cada vez DIRETO nesse canvas já alocado, fechando cada um antes
de passar pro próximo. O tamanho do rolo deixa de ser limitado pela RAM
disponível da máquina.
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

try:
    from PIL import Image, ImageDraw, ImageFont
    _HAS_PIL = True
    # Arte de produção de verdade pode passar fácil de 180 milhões de
    # pixels (prints de ~10m em DPI alto) — sem isso, Pillow levanta
    # DecompressionBombError pra um arquivo real e legítimo, e o item
    # vira "Arquivo não encontrado" por engano (achado real do usuário,
    # 26/11/2026: 3 DRYFIT de ~10m, 54-55MB cada, viraram esse aviso
    # mesmo encontrados certinho — a exceção genérica em
    # build_roll_thumbnail tratava DecompressionBombError igual a
    # "não achei o arquivo"). Mesma mitigação já usada em
    # modules/planejador.py pro mesmo motivo.
    Image.MAX_IMAGE_PIXELS = None
except Exception:
    Image = None
    ImageDraw = None
    ImageFont = None
    _HAS_PIL = False

from core.format import fmt_m

try:
    import fitz  # PyMuPDF
    _HAS_PYMUPDF = True
except Exception:
    fitz = None
    _HAS_PYMUPDF = False

REPOSICOES_SUBDIR = "_Reposições"
DEFAULT_MAX_LENGTH_CM = 175.0
GAP_BLOCK_HEIGHT_CM = 2.0
NOT_FOUND_BLOCK_HEIGHT_CM = 8.0
# Só pro Gabarito MOBILE (`_build_item_image`, usado por
# render_roll_thumbnail_to_pdf): ali cada bloco vira a PRÓPRIA PÁGINA do
# PDF, com o tamanho exato do bloco — os dois blocos sintéticos acima
# (altura fixa em cm, pensada pro Gabarito normal, onde ficam só um
# trecho curto dentro de uma coluna bem mais larga e alta) viravam uma
# página individual mais larga que alta (ex.: 9cm largura x 8cm altura
# do "não encontrado") — a página saía "deitada" em vez de "em pé"
# (achado do usuário, 02/12/2026). A altura mínima de qualquer bloco
# sintético no mobile agora acompanha a largura escolhida (9/12/
# personalizado cm), garantindo uma página sempre vertical. Deixou de
# valer pro avanço/ESPAÇO e pro cabeçalho de tecido (ver constantes
# abaixo, pedido do usuário, 04/12/2026) — continua valendo só pro
# aviso "Arquivo não encontrado".
_MOBILE_SYNTHETIC_MIN_ASPECT = 1.3

# Proporção PRÓPRIA do avanço/ESPAÇO e do cabeçalho de tecido no
# Gabarito mobile — pedido do usuário, 04/12/2026: "O retângulo da
# miniatura do espaço está muito grande, hoje ele está 0,09x0,12m
# [altura imposta pelo mínimo "em pé" acima, _MOBILE_SYNTHETIC_MIN_
# ASPECT=1,3 numa largura de 9cm], faz ele na proporção de 0,09x0,05m,
# o tecido pode ter a proporção de 0,09x0,02m" — as duas saem DEITADAS
# de propósito (largura > altura), nunca mais forçadas "em pé".
_MOBILE_GAP_ASPECT = 5.0 / 9.0
_MOBILE_FABRIC_HEADER_ASPECT = 2.0 / 9.0

# Linha fina entre um item empilhado e o próximo (pedido do usuário,
# 26/11/2026): duas artes reais coladas uma na outra, sem nenhuma borda
# (só os blocos sintéticos — ESPAÇO/não encontrado — tinham moldura),
# ficavam impossíveis de diferenciar onde uma termina e a próxima começa.
SEPARATOR_HEIGHT_CM = 0.05
_SEPARATOR_COLOR = (0, 0, 0)

# Faixa com o nome do arquivo original, em cima de CADA arte real
# encontrada (pedido do usuário, 26/11/2026, complementando a linha
# separadora acima): sem isso, não dava pra saber de qual arquivo cada
# pedaço empilhado veio sem abrir o log original. Fundo sólido (nunca
# escrito por cima da própria imagem, onde o texto podia sumir contra um
# fundo parecido) e sempre a PRIMEIRA coisa do bloco — fica colada em
# cima da arte que ela identifica, nunca encostada na arte ANTERIOR (que
# já tem a linha separadora delimitando o fim dela antes da faixa
# começar) — pedido explícito do usuário pra não confundir o rótulo com
# a arte de cima.
LABEL_BAND_HEIGHT_CM = 0.4
_LABEL_BAND_BG = (255, 255, 255)
_LABEL_BAND_TEXT = (90, 90, 90)

# 2ª linha da mesma faixa, só quando o item tem observação do operador
# (`ThumbnailItem.note`) — pedido do usuário, 02/12/2026. Mesmo fundo
# branco sólido da linha do nome (continuação da mesma faixa, nunca uma
# faixa separada). Vermelho + negrito (pedido do usuário, 03/12/2026: "a
# observação saiu no comprovante mas não saiu na miniatura... preciso
# que a observação fique mais aparente na miniatura") — mesmo tom de
# vermelho já usado em todo o resto do app pra observação/aviso
# (`_WARN_RED` em modules/operacao/exporters.py, convertido de 0-1 pra
# 0-255), nunca um vermelho novo e ligeiramente diferente pro mesmo tipo
# de destaque.
NOTE_BAND_HEIGHT_CM = 0.45
_NOTE_BAND_TEXT = (191, 0, 0)

# Duas linhas com as dimensões reais do próprio arquivo (nunca a largura
# da coluna/rolo), sempre dentro da mesma faixa do nome — pedido do
# usuário, 04/12/2026: "abaixo do nome do arquivo precisa ter as
# dimensões daquele arquivo", explicitamente "1.2 metros de largura" /
# "5 metros de comprimento", uma embaixo da outra. A de comprimento
# aparece sempre (todo item real tem `length_m`); a de largura só
# quando `ThumbnailItem.width_m` é conhecida (> 0) — um rolo reaberto
# pelo Planejador a partir do banco só guarda o comprimento, nunca a
# largura original do arquivo. Mesma cor neutra do nome — nunca a
# vermelha reservada pra observação do operador.
DIMENSIONS_LINE_HEIGHT_CM = 0.35

# Limite real do encoder JPEG (libjpeg) pra largura/altura — ultrapassar
# isso faz Image.save levantar OSError ("encoder error -2...") e deixar
# um arquivo de 0 bytes no disco, sem avisar o operador (achado do
# usuário, 23/11/2026: aconteceu de verdade num rolo de produção — a
# miniatura some sem erro visível, só "Roll thumbnail generation failed"
# no log). Ao fechar cada coluna em `max_height_px` (175cm por padrão), a
# ALTURA nunca chega perto disso sozinha, mas a LARGURA cresce um
# `target_width_px` inteiro por coluna nova — um rolo longo o bastante
# pra precisar de muitas colunas (comum: rolos de produção passam de
# 50-60m de metragem somada) ultrapassa o limite na largura.
_JPEG_MAX_DIMENSION_PX = 65500

_PLACEHOLDER_BORDER = (120, 120, 120)
_PLACEHOLDER_BORDER_WIDTH = 2
_GAP_BG = (255, 255, 255)

_ROTATION_TRANSPOSE = {0: None, 90: "ROTATE_90", 180: "ROTATE_180", 270: "ROTATE_270"}

# O bitmap padrão do Pillow (ImageFont.load_default) não cobre acentos
# (ex.: "Ç" de "ESPAÇO" vira um quadrado de glifo ausente) — usa uma fonte
# de verdade do Windows pro texto do bloco de avanço, caindo pro padrão só
# se nenhuma delas existir nessa máquina (Nexor é Windows-only).
_GAP_FONT_CANDIDATES = (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\segoeui.ttf")

# Variante em negrito das mesmas fontes, só pra observação do operador
# (ver NOTE_BAND_HEIGHT_CM abaixo) — pedido do usuário, 03/12/2026: a
# observação precisa "ficar mais aparente" na miniatura, nunca se
# confundir com o resto do texto ao redor.
_GAP_FONT_BOLD_CANDIDATES = (r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf")


def _load_gap_font(size: int):
    for candidate in _GAP_FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return ImageFont.load_default(size=size)


def _load_gap_font_bold(size: int):
    for candidate in _GAP_FONT_BOLD_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return _load_gap_font(size)


def _cm_to_px(cm: float, dpi: int) -> int:
    return max(1, int(round((float(cm) / 2.54) * int(dpi))))


def _apply_rotation(img, rotation: int):
    """Mesma lógica de modules/operacao/exporters.py:_apply_rotation —
    duplicada de propósito (core/ não pode depender de modules/, mesma
    regra já documentada em core/fabrics.py/core/printlogs_db.py)."""
    rotation = int(rotation) % 360
    transpose_name = _ROTATION_TRANSPOSE.get(rotation)
    if transpose_name is None:
        return img
    return img.transpose(getattr(Image, transpose_name))


ARTWORK_LOOKBACK_DAYS = 7


def candidate_artwork_folders(rodar_root: str, when: datetime, tipo: str) -> List[Path]:
    """Pasta(s) do dia onde o arquivo original desse item pode estar, na
    pasta compartilhada "de rodar" (ver docstring do módulo) — o arquivo
    pode estar direto nela ou numa subpasta (ex.: organizada por
    cliente), por isso resolve_artwork_path busca recursivamente dentro
    da pasta, nunca só no nível direto. Sempre tenta a pasta do dia
    PRIMEIRO, e só se o arquivo não estiver lá tenta "_Reposições" do
    mesmo dia — pra TODO `tipo`, não só os custom/vazio (pedido do
    usuário, 25/11/2026: `tipo="Pedido"` restringia a busca só à pasta do
    dia, sem nenhum fallback — um item "Pedido" de verdade pode ter sido
    arquivado em "_Reposições" por engano, ou só ainda não ter sido
    organizado na pasta do dia no momento em que o rolo foi exportado,
    virando "Arquivo não encontrado" por um problema de ORGANIZAÇÃO/
    TIMING, nunca porque o arquivo não existisse em lugar nenhum — ver
    achado do usuário de 24/11/2026 abaixo, que já valia só pros tipos
    custom/vazio e agora vale sempre). "Reposição" não inverte a ordem:
    mesmo um item marcado como reposição pode ter sido filed na pasta do
    dia; tentar lá primeiro nunca atrapalha, e cobre o caso de organização
    inconsistente igual ao resto.

    Depois do dia exato (e seu "_Reposições"), tenta os mesmos dois tipos
    de pasta dos ARTWORK_LOOKBACK_DAYS-1 dias anteriores, do mais recente
    pro mais antigo (achado do usuário, 02/12/2026: o operador organizou
    um pedido de verdade numa subpasta de CLIENTE dentro da pasta do dia
    ANTERIOR ao dia em que ele de fato foi impresso — mesma causa raiz de
    ORGANIZAÇÃO/TIMING dos fallbacks acima, só que entre dias em vez de
    entre "Pedido"/"_Reposições"; sem esse fallback, "Arquivo não
    encontrado" se repetia pra qualquer item cuja arte tivesse sido
    deixada na pasta errada por um dia ou mais)."""
    rodar_root = (rodar_root or "").strip()
    if not rodar_root:
        return []

    root = Path(rodar_root)
    folders: List[Path] = []
    for days_back in range(ARTWORK_LOOKBACK_DAYS):
        day_month = (when - timedelta(days=days_back)).strftime("%d-%m")
        folders.append(root / day_month)
        folders.append(root / REPOSICOES_SUBDIR / day_month)
    return folders


def _find_by_exact_name(folder: Path, filename: str) -> Optional[Path]:
    """Busca recursiva por NOME EXATO (nunca por padrão/glob — um nome de
    arquivo real pode ter caracteres como "[", "]" que o glob trataria
    como curinga) dentro de `folder`, incluindo subpastas. Primeiro
    resultado em ordem alfabética de caminho, se houver mais de um —
    miniatura é um auxílio visual, não uma decisão de dados; nunca pede
    desambiguação ao operador como a localização do PDF original faz."""
    try:
        if not folder.is_dir():
            return None
        matches = sorted(p for p in folder.rglob("*") if p.is_file() and p.name == filename)
    except OSError:
        return None
    return matches[0] if matches else None


def resolve_artwork_path(rodar_root: str, filename: str, when: datetime, tipo: str) -> Optional[Path]:
    """Primeira pasta candidata (ver candidate_artwork_folders) onde o
    nome exato existir de verdade no disco, direto nela ou numa
    subpasta — None se nenhuma tiver (item vira o aviso "Arquivo não
    encontrado", nunca levanta)."""
    filename = (filename or "").strip()
    if not filename:
        return None
    for folder in candidate_artwork_folders(rodar_root, when, tipo):
        found = _find_by_exact_name(folder, filename)
        if found is not None:
            return found
    return None


@dataclass
class ThumbnailItem:
    """Um item da miniatura, na ordem de impressão.

    `artwork_path` já resolvido por quem chama — None = não encontrado,
    vira um retângulo de altura fixa (ver NOT_FOUND_BLOCK_HEIGHT_CM) com
    `label` e o comprimento real escritos dentro. `is_gap=True` nunca
    abre nenhum arquivo, mesmo que `artwork_path` tenha sido informado
    por acidente — vira sempre um retângulo de altura fixa (ver
    GAP_BLOCK_HEIGHT_CM) com "ESPAÇO DE <length_m>m" centralizado
    dentro. Em nenhum dos dois casos `length_m` determina o tamanho do
    bloco — só aparece como texto, quando não há arte real pra mostrar.

    `note` é a observação livre do operador sobre esse item (`Job.
    observacao`), opcional — quando não vazia, aparece em destaque
    (vermelho + negrito) abaixo do nome do arquivo, do aviso "Arquivo
    não encontrado" ou do próprio "ESPAÇO DE ...m" quando `is_gap=True`
    (03/12/2026: até então nunca aparecia no avanço — um caso real do
    usuário mostrou que isso também precisa valer).

    `width_m` é a largura real do próprio arquivo (nunca a largura do
    rolo/coluna da miniatura) — pedido do usuário, 04/12/2026: "abaixo
    do nome do arquivo precisa ter as dimensões daquele arquivo".
    Aparece só na faixa do nome (`_label_band`, arte real encontrada);
    `length_m` já é o comprimento. Zero/não informado = linha de largura
    não aparece (ex.: avanço/ESPAÇO, que não representa um arquivo).

    `is_fabric_header=True` marca um item sintético (sem arquivo, nunca
    `is_gap` ao mesmo tempo) que vira uma faixa do tamanho do avanço
    (ver GAP_BLOCK_HEIGHT_CM) com o nome do tecido e o total até o
    próximo avanço — pedido do usuário, 04/12/2026: "logo depois de um
    espaço e antes de começar um tecido, quero um texto... escrito o
    nome do tecido e o tamanho até o próximo espaço". `label` = nome do
    tecido, `length_m` = soma do trecho; ver
    modules/operacao/parser.py:build_thumbnail_items."""
    label: str
    length_m: float
    artwork_path: Optional[Path] = None
    is_gap: bool = False
    note: str = ""
    width_m: float = 0.0
    is_fabric_header: bool = False


def _scale_to_width_px(img, target_width_px: int):
    """Redimensiona só pra bater a largura da coluna, preservando a
    proporção original (nunca distorce)."""
    if img.width == target_width_px:
        return img
    scale = target_width_px / img.width
    new_height = max(1, round(img.height * scale))
    resized = img.resize((target_width_px, new_height), Image.LANCZOS)
    img.close()
    return resized


def _open_artwork_image(path: Path, target_width_px: int):
    """Abre a arte real e escala SÓ pra bater a LARGURA da coluna,
    preservando a proporção original (_scale_to_width_px) — nunca
    estica nem repete pra "bater" com o comprimento real do item (ver
    docstring do módulo). A altura final é a da própria arte, escalada;
    quem chama empilha isso na ordem de impressão, igual aos arquivos
    reais foram impressos.

    Sempre gira a arte (só a arte — nunca a faixa do nome/informações,
    que fica no topo do jeito que está) 180 graus antes de devolver
    (pedido do usuário, 15/12/2026: "preciso que as imagens da miniatura
    girem individualmente 180 graus, pra ficar fiel ao que sai impresso,
    mais mantenha as informações no topo") — a arte sai impressa virada
    em relação ao arquivo original; a miniatura precisa refletir isso
    pra ficar fiel ao rolo físico. Não muda largura/altura (180 graus
    preserva as duas), então não afeta o layout calculado por
    _artwork_block_height_px."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        if not _HAS_PYMUPDF or fitz is None:
            raise RuntimeError("PyMuPDF não instalado.")
        doc = fitz.open(str(path))
        try:
            if doc.page_count == 0:
                raise RuntimeError("PDF sem páginas.")
            page = doc.load_page(0)
            page_width_pt = float(page.rect.width)
            if page_width_pt <= 0:
                raise RuntimeError("Página inválida para renderizar.")
            zoom = target_width_px / page_width_pt
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        finally:
            doc.close()
    else:
        with Image.open(str(path)) as source:
            # JPEG não suporta transparência. Compõe sobre o mesmo fundo
            # branco do rolo antes de converter, inclusive PNG com paleta.
            if source.mode in ("RGBA", "LA") or "transparency" in source.info:
                with source.convert("RGBA") as rgba:
                    img = Image.new("RGB", source.size, "white")
                    with rgba.getchannel("A") as alpha:
                        img.paste(rgba, mask=alpha)
            else:
                img = source.convert("RGB")

    return _apply_rotation(_scale_to_width_px(img, target_width_px), 180)


def _artwork_block_height_px(path: Path, target_width_px: int) -> int:
    """Altura final do bloco de arte (só a arte, sem a faixa do nome) que
    `_open_artwork_image` vai produzir pra esse mesmo `path`/
    `target_width_px`, lida só das DIMENSÕES do arquivo (cabeçalho da
    imagem, ou o retângulo da página pra PDF) — nunca decodificando os
    pixels inteiros. Usada na 1ª passada de build_roll_thumbnail pra
    decidir o layout (altura de cada bloco, coluna de cada item) sem
    precisar segurar nenhuma arte real decodificada em memória ainda
    (ver docstring do módulo). Levanta nos mesmos casos que
    _open_artwork_image trataria como "não encontrado" — quem chama
    decide o fallback (vira o aviso de "Arquivo não encontrado")."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        if not _HAS_PYMUPDF or fitz is None:
            raise RuntimeError("PyMuPDF não instalado.")
        doc = fitz.open(str(path))
        try:
            if doc.page_count == 0:
                raise RuntimeError("PDF sem páginas.")
            page = doc.load_page(0)
            page_width_pt = float(page.rect.width)
            page_height_pt = float(page.rect.height)
            if page_width_pt <= 0:
                raise RuntimeError("Página inválida para renderizar.")
            return max(1, round(target_width_px * (page_height_pt / page_width_pt)))
        finally:
            doc.close()
    with Image.open(str(path)) as source:
        if source.width <= 0:
            raise RuntimeError("Imagem inválida.")
        scale = target_width_px / source.width
        return max(1, round(source.height * scale))


def _label_band_height_px(dpi: int, has_note: bool, has_width: bool = False) -> int:
    """Altura total da faixa do nome (ver _label_band) — nome, a linha
    de comprimento (sempre), a linha de largura (só quando
    `has_width`) e a observação (só quando `has_note`, ver NOTE_BAND_
    HEIGHT_CM). Nunca decodifica nada; usada também pela 1ª passada de
    build_roll_thumbnail pra planejar o layout sem abrir a arte real."""
    dim_line_px = max(1, _cm_to_px(DIMENSIONS_LINE_HEIGHT_CM, dpi))
    height_px = max(1, _cm_to_px(LABEL_BAND_HEIGHT_CM, dpi)) + dim_line_px
    if has_width:
        height_px += dim_line_px
    if has_note:
        height_px += max(1, _cm_to_px(NOTE_BAND_HEIGHT_CM, dpi))
    return height_px


def _draw_band_line(
    draw, text: str, target_width_px: int, height_px: int, y_offset: int, color, bold: bool = False,
) -> None:
    """Escreve `text` centralizado verticalmente numa faixa de altura
    `height_px` começando em `y_offset`, encolhendo a fonte até caber na
    largura da coluna e, se mesmo assim não couber, truncando com "…" no
    fim — mesma lógica compartilhada entre a linha do nome e a linha da
    observação (ver _label_band), só o texto/cor/altura mudam.

    `bold` (só a observação do operador, pedido do usuário, 03/12/2026:
    precisa "ficar mais aparente" na miniatura) usa a fonte em negrito
    (ver _load_gap_font_bold) em vez da normal."""
    max_text_width = max(1, target_width_px - 8)
    font_size = max(6, min(int(height_px * 0.7), target_width_px // 8))
    load_font = _load_gap_font_bold if bold else _load_gap_font

    def _text_width(candidate: str, font) -> float:
        bbox = draw.textbbox((0, 0), candidate, font=font)
        return bbox[2] - bbox[0]

    font = load_font(font_size)
    while _text_width(text, font) > max_text_width and font_size > 6:
        font_size -= 1
        font = load_font(font_size)

    shown = text
    while _text_width(shown + "…", font) > max_text_width and len(shown) > 1:
        shown = shown[:-1]
    if shown != text:
        shown += "…"

    bbox = draw.textbbox((0, 0), shown, font=font)
    text_h = bbox[3] - bbox[1]
    y = y_offset + max(0, (height_px - text_h) // 2 - bbox[1])
    draw.text((4, y), shown, fill=color, font=font)


def _label_band(
    label: str, target_width_px: int, dpi: int, note: str = "", length_m: float = 0.0, width_m: float = 0.0,
):
    """Faixa com o nome do arquivo original (ver LABEL_BAND_HEIGHT_CM),
    sempre colada em cima da arte real que ela identifica. Fundo sólido
    branco — nunca escrito por cima da própria arte — com o nome
    encolhido até caber na largura da coluna e, se mesmo assim não
    couber (ex.: coluna bem estreita do Gabarito mobile), truncado com
    "…" no fim em vez de estourar a faixa.

    Abaixo do nome, sempre uma linha com o comprimento real (`length_m`)
    e, quando `width_m` é conhecida (> 0), uma linha com a largura real
    antes dela — pedido do usuário, 04/12/2026 (ver DIMENSIONS_LINE_
    HEIGHT_CM).

    `note` (observação do operador, `ThumbnailItem.note`) é opcional —
    quando não vazia, ganha uma última linha, dentro da mesma faixa (ver
    NOTE_BAND_HEIGHT_CM/_label_band_height_px), numa cor diferente pra
    não confundir com o resto (pedido do usuário, 02/12/2026)."""
    note = (note or "").strip()
    has_width = width_m > 0
    label_height_px = max(1, _cm_to_px(LABEL_BAND_HEIGHT_CM, dpi))
    dim_line_px = max(1, _cm_to_px(DIMENSIONS_LINE_HEIGHT_CM, dpi))
    band_height_px = _label_band_height_px(dpi, bool(note), has_width)
    band = Image.new("RGB", (target_width_px, band_height_px), _LABEL_BAND_BG)
    draw = ImageDraw.Draw(band)

    y = 0
    _draw_band_line(draw, label, target_width_px, label_height_px, y, _LABEL_BAND_TEXT)
    y += label_height_px

    if has_width:
        width_text = f"{fmt_m(width_m, suffix=False)} metros de largura"
        _draw_band_line(draw, width_text, target_width_px, dim_line_px, y, _LABEL_BAND_TEXT)
        y += dim_line_px

    length_text = f"{fmt_m(length_m, suffix=False)} metros de comprimento"
    _draw_band_line(draw, length_text, target_width_px, dim_line_px, y, _LABEL_BAND_TEXT)
    y += dim_line_px

    if note:
        note_height_px = band_height_px - y
        _draw_band_line(draw, f"OBS: {note}", target_width_px, note_height_px, y, _NOTE_BAND_TEXT, bold=True)

    return band


def _placeholder_block(label: str, target_width_px: int, height_px: int, length_m: float, note: str = ""):
    """Item sem arquivo encontrado: nunca um bloco cinza sólido (fácil de
    confundir com um avanço de verdade de longe) — só a borda de um
    retângulo em branco, com o aviso, o nome do arquivo e o comprimento
    real escritos dentro (pedido do usuário, 22/11/2026, estendido
    25/11/2026). Altura sempre FIXA (NOT_FOUND_BLOCK_HEIGHT_CM) — sem
    arte real pra mostrar, não há motivo pro bloco crescer com
    `length_m` (mesmo raciocínio já aplicado ao avanço/ESPAÇO).

    `note` (observação do operador) é opcional — quando não vazia, ganha
    sua própria linha, em vermelho + negrito, abaixo do aviso/nome
    (pedido do usuário, 02/12/2026, destaque reforçado em 03/12/2026:
    mesmo sem arte real pra mostrar, a observação continua valendo, e
    precisa se destacar das outras duas linhas, bem mais neutras)."""
    height_px = max(1, height_px)
    block = Image.new("RGB", (target_width_px, height_px), "white")
    draw = ImageDraw.Draw(block)
    draw.rectangle(
        [(0, 0), (target_width_px - 1, height_px - 1)],
        outline=_PLACEHOLDER_BORDER, width=_PLACEHOLDER_BORDER_WIDTH,
    )

    text = f"Arquivo não encontrado ({fmt_m(length_m, suffix=False)}m):\n{label}"
    note = (note or "").strip()
    max_text_width = max(1, target_width_px - 20)
    font_size = max(8, min(target_width_px // 10, (height_px - 20) // 2))

    def _longest_line_width(font) -> float:
        return max(draw.textbbox((0, 0), line, font=font)[2] for line in text.split("\n"))

    font = _load_gap_font(font_size)
    while _longest_line_width(font) > max_text_width and font_size > 8:
        font_size -= 2
        font = _load_gap_font(font_size)

    draw.multiline_text((10, 10), text, fill=_PLACEHOLDER_BORDER, font=font)

    if note:
        bbox = draw.multiline_textbbox((10, 10), text, font=font)
        note_y = bbox[3] + max(4, font_size // 3)
        note_text = f"OBS: {note}"
        note_font_size = font_size
        note_font = _load_gap_font_bold(note_font_size)
        bbox_note = draw.textbbox((0, 0), note_text, font=note_font)
        while (bbox_note[2] - bbox_note[0]) > max_text_width and note_font_size > 8:
            note_font_size -= 2
            note_font = _load_gap_font_bold(note_font_size)
            bbox_note = draw.textbbox((0, 0), note_text, font=note_font)
        draw.text((10, note_y), note_text, fill=_NOTE_BAND_TEXT, font=note_font)
    return block


def _arrow_band_height_px(height_px: int) -> int:
    """Altura de CADA faixa de seta (topo e base, ver _draw_down_arrow) —
    uma fração pequena da altura total do bloco, com um teto absoluto
    pra nunca dominar um bloco bem mais alto (ex.: o Gabarito normal, em
    DPI alto)."""
    return max(6, min(height_px // 5, 40))


def _draw_down_arrow(draw, cx: int, top_y: int, band_height_px: int, max_width_px: int, color) -> None:
    """Seta simples apontando pra baixo (linha + triângulo), centrada em
    `cx`, dentro da faixa [top_y, top_y+band_height_px) — pedido do
    usuário, 04/12/2026: "coloca uma seta pra baixo antes e depois do
    tecido e espaço pra indicar de onde é a metragem". Uma antes (no
    topo) e outra depois (na base) de cada bloco de avanço/cabeçalho de
    tecido, pra marcar visualmente o trecho a que aquele número se
    refere, já que os dois blocos agora são bem mais baixos (ver
    _MOBILE_GAP_ASPECT/_MOBILE_FABRIC_HEADER_ASPECT)."""
    band_height_px = max(4, band_height_px)
    head_h = max(3, int(band_height_px * 0.5))
    shaft_h = band_height_px - head_h
    head_w = max(3, min(max_width_px // 2, int(band_height_px * 0.6)))
    shaft_bottom = top_y + shaft_h
    if shaft_h > 0:
        draw.line([(cx, top_y), (cx, shaft_bottom)], fill=color, width=max(1, band_height_px // 8))
    draw.polygon(
        [(cx - head_w, shaft_bottom), (cx + head_w, shaft_bottom), (cx, top_y + band_height_px)],
        fill=color,
    )


def _gap_block(target_width_px: int, height_px: int, length_m: float, note: str = ""):
    """Bloco do avanço (ESPAÇO): altura sempre FIXA (GAP_BLOCK_HEIGHT_CM
    no Gabarito normal, `_MOBILE_GAP_ASPECT` no mobile — nunca o
    `length_m` real: pedido do usuário, 24/11/2026, um avanço de vários
    metros ocupava a miniatura inteira sem acrescentar nenhuma
    informação nova). O comprimento real vira o texto "ESPAÇO DE
    <length_m>m", centralizado dentro do retângulo (encolhe a fonte até
    caber na largura da coluna, se precisar), entre uma seta pra baixo
    no topo e outra na base (ver _draw_down_arrow).

    `note` (observação do operador) é opcional — até 03/12/2026 o avanço
    nunca mostrava observação nenhuma (não representa um arquivo/pedido
    de verdade); um caso real do usuário mostrou que uma observação posta
    num avanço aparecia no comprovante mas não na miniatura, então agora
    também ganha sua própria linha, em vermelho + negrito, abaixo do
    texto "ESPAÇO DE ...", dividindo a MESMA altura fixa (nunca cresce o
    bloco, só reparte o espaço que já existe)."""
    height_px = max(1, height_px)
    block = Image.new("RGB", (target_width_px, height_px), _GAP_BG)
    draw = ImageDraw.Draw(block)
    draw.rectangle(
        [(0, 0), (target_width_px - 1, height_px - 1)],
        outline=_PLACEHOLDER_BORDER, width=_PLACEHOLDER_BORDER_WIDTH,
    )

    arrow_band_px = _arrow_band_height_px(height_px)
    cx = target_width_px // 2
    _draw_down_arrow(draw, cx, 0, arrow_band_px, target_width_px, _PLACEHOLDER_BORDER)
    _draw_down_arrow(draw, cx, height_px - arrow_band_px, arrow_band_px, target_width_px, _PLACEHOLDER_BORDER)
    content_top = arrow_band_px
    content_height_px = max(1, height_px - 2 * arrow_band_px)

    label = f"ESPAÇO DE {fmt_m(length_m, suffix=False)}m"
    note = (note or "").strip()
    max_text_width = max(1, target_width_px - 20)

    note_band_px = max(1, min(content_height_px - 10, int(content_height_px * 0.35))) if note else 0
    label_area_px = content_height_px - note_band_px

    font_size = max(8, min(target_width_px // 8, label_area_px - 20))
    font = _load_gap_font(font_size)
    bbox = draw.textbbox((0, 0), label, font=font)
    while (bbox[2] - bbox[0]) > max_text_width and font_size > 8:
        font_size -= 2
        font = _load_gap_font(font_size)
        bbox = draw.textbbox((0, 0), label, font=font)

    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = max(0, (target_width_px - text_w) // 2 - bbox[0])
    y = content_top + max(0, (label_area_px - text_h) // 2 - bbox[1])
    draw.text((x, y), label, fill=_PLACEHOLDER_BORDER, font=font)

    if note:
        note_text = f"OBS: {note}"
        note_font_size = max(8, min(target_width_px // 8, note_band_px - 6))
        note_font = _load_gap_font_bold(note_font_size)
        bbox_note = draw.textbbox((0, 0), note_text, font=note_font)
        while (bbox_note[2] - bbox_note[0]) > max_text_width and note_font_size > 8:
            note_font_size -= 2
            note_font = _load_gap_font_bold(note_font_size)
            bbox_note = draw.textbbox((0, 0), note_text, font=note_font)

        note_w, note_h = bbox_note[2] - bbox_note[0], bbox_note[3] - bbox_note[1]
        nx = max(0, (target_width_px - note_w) // 2 - bbox_note[0])
        ny = content_top + label_area_px + max(0, (note_band_px - note_h) // 2 - bbox_note[1])
        draw.text((nx, ny), note_text, fill=_NOTE_BAND_TEXT, font=note_font)

    return block


def _fabric_header_block(fabric: str, target_width_px: int, height_px: int, total_m: float):
    """Faixa anunciando o início de um tecido, logo depois de um avanço
    (ESPAÇO) e antes do primeiro item desse tecido — pedido do usuário,
    04/12/2026: "logo depois de um espaço e antes de começar um tecido,
    quero um texto do mesmo tamanho do espaço, escrito o nome do tecido
    e o tamanho até o próximo espaço". Mesma altura FIXA do avanço no
    Gabarito normal (GAP_BLOCK_HEIGHT_CM) e proporção própria no mobile
    (`_MOBILE_FABRIC_HEADER_ASPECT`) — é um item sintético
    (`ThumbnailItem.is_fabric_header`), nunca um arquivo de verdade;
    `total_m` é a soma de `real_m` de todos os itens desse tecido até o
    próximo avanço (ver modules/operacao/parser.py:
    build_thumbnail_items). Negrito pra se diferenciar à primeira vista
    do texto normal do avanço, com uma seta pra baixo no topo e outra na
    base (mesmo pedido do usuário, ver _draw_down_arrow)."""
    height_px = max(1, height_px)
    block = Image.new("RGB", (target_width_px, height_px), _GAP_BG)
    draw = ImageDraw.Draw(block)
    draw.rectangle(
        [(0, 0), (target_width_px - 1, height_px - 1)],
        outline=_PLACEHOLDER_BORDER, width=_PLACEHOLDER_BORDER_WIDTH,
    )

    arrow_band_px = _arrow_band_height_px(height_px)
    cx = target_width_px // 2
    _draw_down_arrow(draw, cx, 0, arrow_band_px, target_width_px, _PLACEHOLDER_BORDER)
    _draw_down_arrow(draw, cx, height_px - arrow_band_px, arrow_band_px, target_width_px, _PLACEHOLDER_BORDER)
    content_top = arrow_band_px
    content_height_px = max(1, height_px - 2 * arrow_band_px)

    label = f"{fabric} — {fmt_m(total_m, suffix=False)}m"
    max_text_width = max(1, target_width_px - 20)

    font_size = max(8, min(target_width_px // 8, content_height_px - 20))
    font = _load_gap_font_bold(font_size)
    bbox = draw.textbbox((0, 0), label, font=font)
    while (bbox[2] - bbox[0]) > max_text_width and font_size > 8:
        font_size -= 2
        font = _load_gap_font_bold(font_size)
        bbox = draw.textbbox((0, 0), label, font=font)

    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = max(0, (target_width_px - text_w) // 2 - bbox[0])
    y = content_top + max(0, (content_height_px - text_h) // 2 - bbox[1])
    draw.text((x, y), label, fill=_PLACEHOLDER_BORDER, font=font)

    return block


def build_roll_thumbnail(
    items: List[ThumbnailItem], *, target_width_px: int, max_height_px: int, dpi: int = 300,
):
    """Monta a miniatura: empilha verticalmente a arte de cada item (ou
    um bloco branco/cinza — avanço/não encontrado), na ordem recebida.
    Ao passar de `max_height_px` de altura acumulada numa coluna, fecha
    ela e abre uma nova à direita, continuando a sequência. Devolve uma
    PIL.Image (RGB) — quem chama decide formato/qualidade/DPI ao salvar
    (ver render_roll_thumbnail_to_file). Usada só pelo Gabarito NORMAL —
    o mobile virou um PDF de uma página por item, sem nenhuma coluna
    (ver render_roll_thumbnail_to_pdf).

    Duas passadas (ver docstring do módulo pro motivo): a 1ª (abaixo)
    decide só o layout — altura de cada bloco e em que coluna/posição
    cada item cai — lendo só as DIMENSÕES de cada arte (nunca o pixel
    inteiro); a 2ª desenha um bloco real de cada vez direto no canvas
    final já alocado no tamanho certo, nunca mais de um decodificado em
    memória ao mesmo tempo."""
    if not _HAS_PIL or Image is None:
        raise RuntimeError("Pillow não instalado.")
    if target_width_px <= 0:
        raise ValueError("target_width_px deve ser > 0")
    if max_height_px <= 0:
        raise ValueError("max_height_px deve ser > 0")

    separator_px = _cm_to_px(SEPARATOR_HEIGHT_CM, dpi)
    gap_height_px = _cm_to_px(GAP_BLOCK_HEIGHT_CM, dpi)
    not_found_height_px = _cm_to_px(NOT_FOUND_BLOCK_HEIGHT_CM, dpi)

    # 1ª passada: só o layout, sem decodificar nenhuma arte real.
    plan: List[dict] = []
    column_heights = [0]
    col_index = 0

    for item in items:
        if item.is_fabric_header:
            kind = "fabric_header"
            height_px = gap_height_px
        elif item.is_gap:
            kind = "gap"
            height_px = gap_height_px
        elif item.artwork_path is not None:
            try:
                label_band_height_px = _label_band_height_px(
                    dpi, bool((item.note or "").strip()), item.width_m > 0,
                )
                height_px = label_band_height_px + _artwork_block_height_px(item.artwork_path, target_width_px)
                kind = "artwork"
            except Exception:
                kind, height_px = "not_found", not_found_height_px
        else:
            kind, height_px = "not_found", not_found_height_px

        # A linha separadora só existe ENTRE itens da mesma coluna — soma
        # na conta de quanto esse item custa de altura pra decidir se
        # ainda cabe, mas não antes do primeiro item de uma coluna nova.
        has_prior_in_column = column_heights[col_index] > 0
        needed_height = height_px + (separator_px if has_prior_in_column else 0)

        # Só quebra coluna se já houver algo nela — um item sozinho maior
        # que o limite (ex.: uma arte real de proporção bem alta) entra
        # inteiro na coluna mesmo assim; não há como dividir uma imagem
        # real no meio.
        if (
            has_prior_in_column
            and column_heights[col_index] + needed_height > max_height_px
        ):
            col_index += 1
            column_heights.append(0)
            has_prior_in_column = False
            needed_height = height_px  # primeiro item da coluna nova — sem separador antes

        y_px = column_heights[col_index] + (separator_px if has_prior_in_column else 0)
        plan.append({
            "item": item, "kind": kind, "height_px": height_px,
            "col_index": col_index, "y_px": y_px, "is_first_in_col": not has_prior_in_column,
        })
        column_heights[col_index] += needed_height

    total_width = target_width_px * len(column_heights)
    total_height = max(column_heights) if column_heights else 1
    combined = Image.new("RGB", (max(1, total_width), max(1, total_height)), "white")
    draw = ImageDraw.Draw(combined)

    # 2ª passada: um bloco real de cada vez, direto no canvas final.
    for entry in plan:
        item = entry["item"]
        x = entry["col_index"] * target_width_px
        y = entry["y_px"]

        if not entry["is_first_in_col"]:
            draw.rectangle(
                [(x, y - separator_px), (x + target_width_px - 1, y - 1)],
                fill=_SEPARATOR_COLOR,
            )

        if entry["kind"] == "fabric_header":
            block = _fabric_header_block(item.label, target_width_px, entry["height_px"], item.length_m)
        elif entry["kind"] == "gap":
            block = _gap_block(target_width_px, entry["height_px"], item.length_m, note=item.note)
        elif entry["kind"] == "not_found":
            block = _placeholder_block(item.label, target_width_px, entry["height_px"], item.length_m, note=item.note)
        else:
            try:
                artwork_img = _open_artwork_image(item.artwork_path, target_width_px)
            except Exception:
                # A 1ª passada conseguiu ler as dimensões, mas a
                # decodificação de verdade falhou agora (raro — ex.:
                # cabeçalho válido, conteúdo corrompido) — cai pro aviso
                # de "não encontrado", mas do MESMO tamanho já reservado
                # pra esse bloco no layout, nunca o tamanho padrão, senão
                # desalinha o resto da coluna.
                block = _placeholder_block(item.label, target_width_px, entry["height_px"], item.length_m, note=item.note)
            else:
                label_band = _label_band(
                    item.label, target_width_px, dpi, note=item.note,
                    length_m=item.length_m, width_m=item.width_m,
                )
                block = Image.new("RGB", (target_width_px, label_band.height + artwork_img.height), "white")
                block.paste(label_band, (0, 0))
                block.paste(artwork_img, (0, label_band.height))
                label_band.close()
                artwork_img.close()

        combined.paste(block, (x, y))
        block.close()

    return combined


def _scale_to_fit_dimension_limit(image, dpi: int, max_dimension_px: int):
    """Reduz a imagem inteira (proporcional, preservando os dois eixos
    juntos — nunca só um) quando a maior dimensão ultrapassa
    `max_dimension_px`, devolvendo também o DPI efetivo já ajustado na
    mesma proporção, pra que a escala física (cm impressos = px / dpi)
    continue batendo mesmo reduzida. Sem ultrapassar, devolve a imagem e
    o DPI originais, sem nenhuma cópia."""
    longest = max(image.width, image.height)
    if longest <= max_dimension_px:
        return image, dpi

    scale = max_dimension_px / float(longest)
    new_size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    resized = image.resize(new_size, Image.LANCZOS)
    image.close()
    return resized, max(1, round(dpi * scale))


def render_roll_thumbnail_to_file(
    items: List[ThumbnailItem],
    output_path: str | Path,
    *,
    target_width_cm: float,
    dpi: int = 300,
    quality: int = 95,
    rotation: int = 0,
    max_length_cm: float = DEFAULT_MAX_LENGTH_CM,
) -> None:
    """Monta a miniatura (ver build_roll_thumbnail) e salva como JPEG,
    mesmo padrão de metadata/qualidade/rotação já usado pro JPG espelhado
    do comprovante. Usada só pelo Gabarito NORMAL (quebra em colunas de
    `max_length_cm`) — o mobile usa render_roll_thumbnail_to_pdf."""
    if target_width_cm <= 0:
        raise ValueError("target_width_cm deve ser > 0")
    if dpi <= 0:
        raise ValueError("dpi deve ser > 0")
    if max_length_cm <= 0:
        raise ValueError("max_length_cm deve ser > 0")

    target_width_px = _cm_to_px(target_width_cm, dpi)
    max_height_px = _cm_to_px(max_length_cm, dpi)

    combined = build_roll_thumbnail(
        items, target_width_px=target_width_px, max_height_px=max_height_px, dpi=dpi,
    )
    combined = _apply_rotation(combined, rotation)
    combined, effective_dpi = _scale_to_fit_dimension_limit(combined, dpi, _JPEG_MAX_DIMENSION_PX)

    # Salva num arquivo temporário e só move pro destino final depois de
    # um save completo (achado do usuário, 23/11/2026): salvar direto no
    # destino deixava um arquivo de 0 bytes lá se o encoder falhasse no
    # meio (ex.: dimensão passando do limite do JPEG, antes do ajuste
    # acima) — o `output_path` nunca fica num estado quebrado, mesmo numa
    # falha inesperada.
    output_path = Path(output_path)
    tmp_path = output_path.with_name(output_path.name + ".tmp")
    try:
        combined.save(str(tmp_path), "JPEG", dpi=(effective_dpi, effective_dpi), quality=int(quality))
        os.replace(tmp_path, output_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _build_item_image(item: ThumbnailItem, target_width_px: int, dpi: int):
    """O bloco de UM item isolado (arte real + faixa do nome, ou os
    blocos sintéticos de avanço/"não encontrado"/cabeçalho de tecido) —
    usado só pelo Gabarito mobile (render_roll_thumbnail_to_pdf), onde
    cada item vira a sua própria página, sem nenhum empacotamento em
    coluna. Por isso não precisa da altura "planejada" que
    build_roll_thumbnail preserva pra não desalinhar o resto de uma
    coluna quando a decodificação falha depois de um peek de dimensão
    bem-sucedido — aqui, se falhar, vira direto o placeholder de altura
    padrão, sem afetar nenhuma outra página.

    Avanço/ESPAÇO e cabeçalho de tecido usam proporção PRÓPRIA (ver
    _MOBILE_GAP_ASPECT/_MOBILE_FABRIC_HEADER_ASPECT), nunca forçada "em
    pé" como o resto — pedido do usuário, 04/12/2026: "O retângulo da
    miniatura do espaço está muito grande, hoje ele está 0,09x0,12m"
    (a largura:altura mínima "em pé" de 1,3 numa largura de 9cm dava
    quase 12cm de altura) "faz ele na proporção de 0,09x0,05m, o tecido
    pode ter a proporção de 0,09x0,02m" — por isso essas duas páginas
    agora saem DEITADAS de propósito (largura > altura), ao contrário
    de "Arquivo não encontrado", que continua com a altura mínima "em
    pé" de sempre (`_MOBILE_SYNTHETIC_MIN_ASPECT`, achado do usuário,
    02/12/2026 — nunca revertido, só não vale mais pros dois blocos
    acima)."""
    if item.is_fabric_header:
        header_height_px = max(1, round(target_width_px * _MOBILE_FABRIC_HEADER_ASPECT))
        return _fabric_header_block(item.label, target_width_px, header_height_px, item.length_m)

    if item.is_gap:
        gap_height_px = max(1, round(target_width_px * _MOBILE_GAP_ASPECT))
        return _gap_block(target_width_px, gap_height_px, item.length_m, note=item.note)

    min_synthetic_height_px = int(target_width_px * _MOBILE_SYNTHETIC_MIN_ASPECT)
    not_found_height_px = max(_cm_to_px(NOT_FOUND_BLOCK_HEIGHT_CM, dpi), min_synthetic_height_px)
    if item.artwork_path is None:
        return _placeholder_block(item.label, target_width_px, not_found_height_px, item.length_m, note=item.note)

    try:
        artwork_img = _open_artwork_image(item.artwork_path, target_width_px)
    except Exception:
        return _placeholder_block(item.label, target_width_px, not_found_height_px, item.length_m, note=item.note)

    label_band = _label_band(
        item.label, target_width_px, dpi, note=item.note, length_m=item.length_m, width_m=item.width_m,
    )
    block = Image.new("RGB", (target_width_px, label_band.height + artwork_img.height), "white")
    block.paste(label_band, (0, 0))
    block.paste(artwork_img, (0, label_band.height))
    label_band.close()
    artwork_img.close()
    return block


def render_roll_thumbnail_to_pdf(
    items: List[ThumbnailItem],
    output_path: str | Path,
    *,
    target_width_cm: float,
    dpi: int = 300,
    rotation: int = 0,
) -> None:
    """Gabarito MOBILE (ver docstring do módulo pro motivo da troca de
    JPG único pra PDF, pedido do usuário, 01/12/2026): uma página por
    item, na ordem de impressão, cada uma do tamanho exato do seu
    próprio bloco (arte real + faixa do nome, ou os blocos sintéticos de
    avanço/"não encontrado") — nunca empacotado em coluna nenhuma, só
    passado de página em página. Processa um item de cada vez — igual a
    build_roll_thumbnail, nunca mantém mais de uma arte real decodificada
    em memória ao mesmo tempo, já que cada página é desenhada e inserida
    no documento (comprimida) antes de passar pra próxima."""
    if target_width_cm <= 0:
        raise ValueError("target_width_cm deve ser > 0")
    if dpi <= 0:
        raise ValueError("dpi deve ser > 0")
    if not _HAS_PIL or Image is None:
        raise RuntimeError("Pillow não instalado.")
    if not _HAS_PYMUPDF or fitz is None:
        raise RuntimeError("PyMuPDF não instalado.")

    target_width_px = _cm_to_px(target_width_cm, dpi)
    px_to_pt = 72.0 / dpi

    doc = fitz.open()
    try:
        for item in items:
            block = _build_item_image(item, target_width_px, dpi)
            block = _apply_rotation(block, rotation)

            page = doc.new_page(width=block.width * px_to_pt, height=block.height * px_to_pt)
            buffer = io.BytesIO()
            block.save(buffer, "JPEG", quality=90)
            block.close()
            page.insert_image(page.rect, stream=buffer.getvalue())

        output_path = Path(output_path)
        tmp_path = output_path.with_name(output_path.name + ".tmp")
        try:
            doc.save(str(tmp_path))
            os.replace(tmp_path, output_path)
        finally:
            tmp_path.unlink(missing_ok=True)
    finally:
        doc.close()
