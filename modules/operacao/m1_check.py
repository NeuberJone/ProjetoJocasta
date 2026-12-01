"""Verificação de impressão real da M1.

A M1 gera o mesmo formato de log .txt por arquivo que a M2/M3, mas esse log
só registra o PROCESSAMENTO (RIP) do arquivo — ela entrega o trabalho a um
outro programa, que comanda a impressora física e grava um log diário
único (formato chinês, em "Log/main/Log[AAAA_MM_DD].txt", encoding
gb18030). Só esse log diário sabe se a impressão física terminou e se
houve erro.

O log diário não conhece o nome do arquivo original (só o nome interno
"~section0.prn") nem imprime um arquivo por vez — vários arquivos
processados em sequência pela M1 são agrupados num único envio físico à
impressora (um "lote"). Por isso a correspondência não é 1 para 1 por
tamanho: cada arquivo pertence ao PRÓXIMO lote físico que a impressora
envia depois que o processamento daquele arquivo termina (fila FIFO) — e
o resultado desse lote (campo "错误码": 0 = sem erro) vale para todos os
arquivos que entraram nele. Validado contra dados reais de produção (ver
CHANGELOG): a atribuição por "próximo lote após o fim do processamento"
bate 100% dos arquivos da M1 fornecidos como referência, com tamanhos de
lote e atrasos (processamento -> envio) plausíveis. Reconfirmado depois
com um lote bem maior de dados reais (163 logs diários, ~9 meses de
produção, 10.140 lotes físicos reconhecidos): os 156 logs por-arquivo da
M1 disponíveis nesse período bateram 100% com "✓ Impressão confirmada".

Limitação conhecida: em nenhum dos dois conjuntos de logs reais
disponíveis (nem os 3 dias originais, nem os ~9 meses depois) apareceu um
lote com código de erro diferente de 0, então o caminho de "erro na
impressão" continua não validado contra um caso real — só documentado a
partir do formato do campo.

Bug real encontrado e corrigido (2026-11-12): o "作业ID" (id do lote) do
log diário pode ficar NEGATIVO — visto em produção real no log do dia
11/11/2026, logo depois da validação dos ~9 meses acima (que não tinha
nenhum id negativo). As regexes de fila/resultado final só aceitavam
dígitos sem sinal (`\\d+`) nesse campo; um id negativo fazia a linha
inteira não bater com a regex, então TODOS os lotes daquele dia viravam
"sem correspondência" mesmo com o arquivo certo presente — só a regex de
tamanho de imagem (que não depende do id) continuava reconhecendo
alguma coisa. Corrigido para `-?\\d+`; ver `tests/test_m1_check.py` para
o teste de regressão com id negativo.

Achado de revisão de código (2026-11-20): a regex de fila (`_RE_QUEUED`)
aceitava "作业状态 :10" seguido de qualquer coisa, inclusive outro dígito —
um código de status "100"/"101" (nunca visto nos dados reais disponíveis,
mas não descartado pelo formato) bateria como se fosse "10" (fila) por
coincidência de prefixo. Adicionado `(?!\\d)` depois do "10" pra exigir que
o campo termine ali; não muda nada no comportamento validado contra os
dados reais já conferidos (nenhum deles tem um código começando com "10"
que não seja o próprio "10").
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_RE_DATE_IN_NAME = re.compile(r"(\d{4})_(\d{2})_(\d{2})")
_RE_QUEUED = re.compile(r"\[(\d{2}:\d{2}:\d{2})\].*作业ID:\s*(-?\d+),\s*作业状态\s*:\s*10(?!\d)")
_RE_IMAGE_SIZE = re.compile(r"\[(\d{2}:\d{2}:\d{2})\].*图像大小\s*:\s*([\d.]+)mm\s*X\s*([\d.]+)mm")
_RE_FINAL = re.compile(
    r"\[(\d{2}:\d{2}:\d{2})\].*发送打印结果到RIP.*作业ID\s*:\s*(-?\d+),\s*错误码\s*:\s*(-?\d+)"
)
# "Concluído, sem relatório de erro próprio" (ver docstring de find_physical_job
# e a nota de 23/11/2026 abaixo) — um lote pode chegar no "作业状态:1" ou
# "作业状态:0" (os dois vistos em dados reais levando a uma conclusão de verdade,
# sem nunca ganhar a linha completa "发送打印结果到RIP...错误码" que `_RE_FINAL`
# espera) — tratado como concluído sem erro (nunca fica "preso" bloqueando a busca
# de `find_physical_job`), diferente de um lote que fica girando em outros códigos
# (ex.: 11, 12 — vistos no caso real que motivou essa investigação) sem nunca
# chegar a "0" ou "1": esse sim fica pendente de verdade.
_RE_JOB_DONE = re.compile(r"\[(\d{2}:\d{2}:\d{2})\].*作业ID:\s*(-?\d+),\s*作业状态\s*:\s*[01](?!\d)")
# Limpeza do arquivo temporário do lote ("删除TCP文件") — visto em dados reais
# como outro sinal de conclusão de verdade, inclusive em lotes que nunca
# chegam a um "作业状态:0"/"1" explícito antes dela (ex.: 10 -> 11 -> limpeza
# direto). O lote genuinamente preso do caso real ("Sacolão ABC") nunca
# chega a este ponto — nenhuma limpeza registrada pra ele em nenhum
# momento do dia.
_RE_JOB_CLEANUP = re.compile(r"作业ID:\s*(-?\d+),\s*删除TCP文件")

STATUS_OK = "ok"
STATUS_ERROR = "erro"
STATUS_NOT_FOUND = "sem_correspondencia"
STATUS_NOT_CONFIGURED = "nao_configurado"
STATUS_UNKNOWN_FORMAT = "formato_desconhecido"

STATUS_LABELS = {
    STATUS_OK: "✓ Impressão confirmada",
    STATUS_ERROR: "⚠ Erro na impressão",
    STATUS_NOT_FOUND: "? Sem correspondência no log adicional",
    STATUS_NOT_CONFIGURED: "",
    STATUS_UNKNOWN_FORMAT: "⚠ Formato do log adicional não reconhecido",
}

# Tamanho mínimo (bytes) pra um arquivo "sem nenhuma linha reconhecida"
# ser tratado como formato errado em vez de só um dia sem jobs — um log
# do formato certo mas vazio normalmente é só um cabeçalho, bem menor que
# isso; um arquivo de outro programa tende a ter bastante conteúdo mesmo
# sem nenhuma linha no formato esperado.
_MIN_SIZE_FOR_FORMAT_WARNING = 2000


@dataclass
class DailyPrintJob:
    job_id: str
    queued_time: datetime
    width_mm: float = 0.0
    height_mm: float = 0.0
    final_time: Optional[datetime] = None
    error_code: Optional[int] = None


@dataclass
class M1CheckResult:
    status: str
    detail: str = ""


def _date_from_filename(path: Path) -> Optional[datetime]:
    m = _RE_DATE_IN_NAME.search(path.stem)
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except Exception:
        return None


def locate_daily_log_file(folder: str, day: datetime) -> Optional[Path]:
    """Encontra o Log[AAAA_MM_DD].txt do dia pedido dentro da pasta
    configurada — aceita tanto a pasta "Log" (do programa) quanto já a
    "Log/main" diretamente, e os dois formatos de nome vistos (com "_" ou
    "-" separando ano/mês/dia)."""
    if not folder:
        return None
    base = Path(folder)
    search_dirs = [base]
    if (base / "main").is_dir():
        search_dirs.insert(0, base / "main")

    names = [f"Log[{day:%Y_%m_%d}].txt", f"Log[{day:%Y-%m-%d}].txt"]
    for d in search_dirs:
        if not d.is_dir():
            continue
        for name in names:
            candidate = d / name
            if candidate.exists():
                return candidate
    return None


def parse_daily_log(path: Path) -> Tuple[List[DailyPrintJob], int]:
    """Lê o log diário (encoding gb18030) e devolve (jobs físicos
    encontrados, quantidade de linhas reconhecidas no formato esperado).

    A contagem de linhas reconhecidas serve pra distinguir "dia sem nenhum
    job" de "pasta/arquivo no formato errado" — ver `check_job`."""
    day = _date_from_filename(path)
    try:
        lines = path.read_text(encoding="gb18030", errors="ignore").splitlines()
    except Exception:
        return [], 0

    def _ts(hhmmss: str) -> Optional[datetime]:
        if not day:
            return None
        try:
            h, mi, s = (int(x) for x in hhmmss.split(":"))
            return day.replace(hour=h, minute=mi, second=s)
        except Exception:
            return None

    pending: Dict[str, DailyPrintJob] = {}
    awaiting_size: List[str] = []
    completed: List[DailyPrintJob] = []
    recognized = 0

    for line in lines:
        m = _RE_QUEUED.search(line)
        if m:
            recognized += 1
            ts = _ts(m.group(1))
            job_id = m.group(2)
            if ts:
                pending[job_id] = DailyPrintJob(job_id=job_id, queued_time=ts)
                awaiting_size.append(job_id)
            continue

        m = _RE_IMAGE_SIZE.search(line)
        if m:
            recognized += 1
            while awaiting_size and awaiting_size[0] not in pending:
                awaiting_size.pop(0)
            if awaiting_size:
                job_id = awaiting_size.pop(0)
                job = pending.get(job_id)
                if job is not None:
                    try:
                        job.width_mm = float(m.group(2))
                        job.height_mm = float(m.group(3))
                    except Exception:
                        pass
            continue

        m = _RE_FINAL.search(line)
        if m:
            recognized += 1
            ts = _ts(m.group(1))
            job_id = m.group(2)
            try:
                err = int(m.group(3))
            except Exception:
                err = None
            job = pending.pop(job_id, None)
            if job is None:
                job = DailyPrintJob(job_id=job_id, queued_time=ts or datetime.min)
            job.final_time = ts
            job.error_code = err
            completed.append(job)
            continue

        m = _RE_JOB_DONE.search(line)
        if m:
            recognized += 1
            job_id = m.group(2)
            job = pending.get(job_id)
            # Só marca "concluído sem erro" quem já estava na fila (`pending`,
            # via _RE_QUEUED) — nunca cria uma entrada nova aqui: sem o "作业状态
            # :10" antes, não dá pra confiar que isto é de fato um lote físico
            # (pode ser ruído de outro tipo de linha com a mesma forma).
            # Fica em `pending` mesmo depois disso (nunca é retirado aqui) —
            # se a linha final de verdade (`_RE_FINAL`) aparecer depois pra
            # este mesmo lote, ela sobrescreve com o código de erro real.
            if job is not None and job.error_code is None:
                job.error_code = 0
            continue

        m = _RE_JOB_CLEANUP.search(line)
        if m:
            recognized += 1
            job_id = m.group(1)
            job = pending.get(job_id)
            if job is not None and job.error_code is None:
                job.error_code = 0
            continue

    # Jobs sem linha final (log cortado no fim do dia, fila interrompida
    # etc.) também entram, sem erro definido — ficam "sem correspondência"
    # na comparação porque não têm error_code.
    completed.extend(pending.values())
    return completed, recognized


def find_physical_job(
    daily_jobs: List[DailyPrintJob], end_time: datetime
) -> Optional[DailyPrintJob]:
    """Lote físico (já com resultado final) que inclui o arquivo cujo
    processamento terminou em `end_time` — o primeiro lote, em ordem de
    fila, enviado à impressora depois desse horário.

    Bug real encontrado e corrigido (2026-11-23, caso real do usuário —
    "Sacolão ABC", log diário de 20/11/2026): a versão anterior filtrava
    só os lotes JÁ COM RESULTADO FINAL antes de procurar "o primeiro
    depois de end_time" — um lote que entrou na fila (作业状态 :10,
    reconhecido) mas nunca chegou a ter uma linha final reconhecida
    (preso na fila, ex.: parado esperando o operador trocar o papel —
    exatamente o que aconteceu nesse caso real: o lote imediatamente
    seguinte ao "Sacolão ABC" ficou mais de 1h20 na fila sem resultado
    final) era simplesmente IGNORADO pela busca, que pulava direto pro
    PRÓXIMO lote que já tinha resultado — um lote de quase 50 MINUTOS
    depois, sem relação nenhuma com o arquivo verificado — e aquele
    resultado (coincidentemente sem erro) era reportado como "impressão
    confirmada" pro Sacolão ABC inteiro, quando a fila real estava
    efetivamente travada logo em seguida.

    Corrigido pra nunca pular um lote: agora procura o PRIMEIRO lote (com
    ou sem resultado) em ordem de fila depois de `end_time` e NUNCA
    continua pra um lote posterior quando esse ainda não resolveu —
    "resolvido" inclui chegar num "作业状态:0"/"1" OU na limpeza do
    arquivo temporário (`_RE_JOB_DONE`/`_RE_JOB_CLEANUP`, ver
    `parse_daily_log`), que juntos cobrem os caminhos de conclusão reais
    vistos nos dados de validação (~9 meses) sem nunca ganhar a linha
    "发送打印结果到RIP...错误código" que `_RE_FINAL` espera. Validado: com
    essas duas linhas reconhecidas, nenhum dos 277 arquivos de referência
    já conferidos muda de resultado — só o lote genuinamente preso do
    caso real ("Sacolão ABC", nunca chega em nenhum desses dois) passa a
    ficar corretamente "sem correspondência" em vez de confirmado contra
    um lote muito mais tarde e sem relação nenhuma."""
    candidates = sorted(daily_jobs, key=lambda j: j.queued_time)
    for j in candidates:
        if j.queued_time < end_time:
            continue
        return j if j.error_code is not None else None
    return None


_cache: Dict[str, Tuple[List[DailyPrintJob], int]] = {}


def _daily_jobs_for(folder: str, day: datetime) -> Tuple[List[DailyPrintJob], int]:
    """Devolve (jobs, linhas reconhecidas). `linhas reconhecidas` vem -1
    quando o arquivo do dia nem foi encontrado (distinto de 0, que é
    arquivo encontrado mas sem nenhuma linha no formato esperado)."""
    path = locate_daily_log_file(folder, day)
    if not path:
        return [], -1
    key = str(path)
    if key not in _cache:
        _cache[key] = parse_daily_log(path)
    return _cache[key]


def clear_cache() -> None:
    _cache.clear()


def extract_speed_samples(path: Path) -> Tuple[List[Tuple[str, float, float]], int]:
    """"Detectar velocidade de log(s)" (Nexor.py) só sabia ler o log
    por-arquivo (Mimaki) — pedido do usuário: também aceitar o log diário
    físico (M1/JetPrime, mesmo formato lido por `parse_daily_log`). Devolve
    uma amostra por LOTE físico concluído sem erro: (rótulo, comprimento_m,
    tempo_min). `tempo_min` é do instante em que o lote entrou na fila
    (队列, "queued_time") até o resultado final ser reportado à RIP
    ("final_time") — inclui tempo de fila, não só impressão pura, por isso
    cada amostra aparece marcável/desmarcável na conferência de sempre,
    igual aos logs por-arquivo (nunca aplica sozinho). Só lotes com
    `error_code == 0` e `height_mm > 0` entram — lote com erro ou sem
    medida de imagem não é amostra válida de velocidade.

    O segundo valor devolvido é a contagem de linhas reconhecidas no
    formato esperado (ver `parse_daily_log`) — 0 significa que o arquivo
    não é um log diário físico no formato conhecido (nem no formato
    por-arquivo, já descartado por quem chama antes de tentar aqui)."""
    jobs, recognized = parse_daily_log(path)
    samples: List[Tuple[str, float, float]] = []
    for job in jobs:
        if job.error_code != 0 or job.final_time is None or job.height_mm <= 0:
            continue
        elapsed_min = (job.final_time - job.queued_time).total_seconds() / 60.0
        if elapsed_min <= 0:
            continue
        samples.append((f"lote {job.job_id} ({job.queued_time:%H:%M:%S})", job.height_mm / 1000.0, elapsed_min))
    return samples, recognized


def check_job(*, folder: str, end_time: datetime) -> M1CheckResult:
    """Verifica um log por-arquivo da M1 (pelo horário em que o
    processamento terminou) contra o log diário configurado em
    Configurações/Impressoras. Não lança exceção — qualquer problema
    (pasta não configurada, arquivo do dia ausente, formato não
    reconhecido, sem lote físico correspondente) vira um status
    informativo."""
    if not folder:
        return M1CheckResult(STATUS_NOT_CONFIGURED)

    daily_jobs, recognized = _daily_jobs_for(folder, end_time)

    if recognized == 0:
        try:
            file_size = (locate_daily_log_file(folder, end_time) or Path("")).stat().st_size
        except Exception:
            file_size = 0
        if file_size >= _MIN_SIZE_FOR_FORMAT_WARNING:
            return M1CheckResult(
                STATUS_UNKNOWN_FORMAT,
                f"O log de {end_time:%d/%m/%Y} foi encontrado na pasta configurada, mas nenhuma linha "
                "bate com o formato esperado — confirme se essa pasta é a do log diário certo.",
            )

    match = find_physical_job(daily_jobs, end_time) if daily_jobs else None

    if match is None:
        # O lote pode ter sido fechado e enviado só depois da virada do dia.
        next_day_jobs, _next_recognized = _daily_jobs_for(folder, end_time + timedelta(days=1))
        match = find_physical_job(next_day_jobs, end_time) if next_day_jobs else None

    if match is None:
        if recognized < 0:
            return M1CheckResult(
                STATUS_NOT_FOUND,
                f"Log diário de {end_time:%d/%m/%Y} não encontrado na pasta configurada.",
            )
        return M1CheckResult(
            STATUS_NOT_FOUND,
            "Nenhum lote físico foi enviado à impressora depois deste arquivo "
            "(pode ainda estar na fila, ou o log do dia foi cortado antes do envio).",
        )

    if match.error_code == 0:
        return M1CheckResult(
            STATUS_OK, f"Lote físico {match.job_id}, erro 0, enviado às {match.queued_time:%H:%M:%S}."
        )

    return M1CheckResult(
        STATUS_ERROR,
        f"Lote físico {match.job_id}, código de erro {match.error_code}, "
        f"enviado às {match.queued_time:%H:%M:%S}.",
    )
