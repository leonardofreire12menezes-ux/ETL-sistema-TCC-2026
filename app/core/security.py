"""Limite de tentativas em memória para login, código de verificação e reenvio.

Suficiente para um único processo (uvicorn sem vários workers). Em produção com
vários processos, trocar por um armazenamento compartilhado (ex.: Redis).
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

_tentativas: dict[str, deque] = defaultdict(deque)
_trava = threading.Lock()


def excedeu_limite(chave: str, maximo: int, janela_segundos: int) -> bool:
    """Registra uma tentativa e devolve True se a chave passou do limite na janela."""
    agora = time.monotonic()
    with _trava:
        fila = _tentativas[chave]
        while fila and agora - fila[0] > janela_segundos:
            fila.popleft()
        if len(fila) >= maximo:
            return True
        fila.append(agora)
        return False


def limpar(chave: str) -> None:
    """Zera as tentativas (ex.: após login bem-sucedido)."""
    with _trava:
        _tentativas.pop(chave, None)
