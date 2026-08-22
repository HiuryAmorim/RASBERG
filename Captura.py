"""
CAPTURA DE ÁUDIO (via ditado do ChatGPT)
==========================================
O Playwright (modo síncrono) só pode ser usado pela MESMA thread que o
inicializou. Como o resto do programa (Qt + processamento em background)
usa várias threads, este módulo roda todo o trabalho do Playwright numa
única thread dedicada, e expõe funções seguras de chamar de QUALQUER
thread (iniciar_worker, iniciar_gravacao, finalizar_gravacao, encerrar_navegador)
que só conversam com essa thread através de filas.
"""

import subprocess
import time
import requests as req
import psutil
import tempfile
import os
import queue
import threading
from playwright.sync_api import sync_playwright

_fila_comandos = queue.Queue()
_fila_respostas = queue.Queue()
_thread_worker = None

# Estas variáveis só são acessadas de dentro da thread worker -- nunca de fora.
_playwright = None
_navegador = None
_pagina = None


def encontrar_edge():
    caminhos = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for caminho in caminhos:
        if os.path.exists(caminho):
            return caminho
    return None


def _inicializar_navegador_interno():
    """Só deve ser chamada de dentro da thread worker."""
    global _playwright, _navegador, _pagina

    print("[captura] Inicializando navegador...")
    _playwright = sync_playwright().start()

    try:
        req.get("http://localhost:9222/json", timeout=1)
        print("[captura] Edge já está aberto com porta de debug.")
    except Exception:
        for processo in psutil.process_iter():
            try:
                if processo.name() == "msedge.exe":
                    processo.kill()
            except Exception:
                pass

        time.sleep(1)

        caminho_edge = encontrar_edge()
        if not caminho_edge:
            print("[captura] ERRO: Edge não encontrado!")
            return False

        user_data = os.path.join(tempfile.gettempdir(), "edge_autocadastro")

        subprocess.Popen([
            caminho_edge,
            "--remote-debugging-port=9222",
            "--user-data-dir=" + user_data,
            "--no-first-run",
            "--no-default-browser-check",
        ])

        print("[captura] Aguardando porta 9222...")
        for tentativa in range(20):
            try:
                req.get("http://localhost:9222/json", timeout=1)
                print("[captura] Porta 9222 OK!")
                break
            except Exception:
                print(f"[captura] Tentativa {tentativa + 1}/20...")
                time.sleep(1)
        else:
            print("[captura] ERRO: Porta 9222 não respondeu!")
            return False

    for tentativa in range(10):
        try:
            _navegador = _playwright.chromium.connect_over_cdp("http://localhost:9222")
            print(f"[captura] Conectado na tentativa {tentativa + 1}")
            break
        except Exception as e:
            print(f"[captura] Tentativa {tentativa + 1} falhou: {e}")
            time.sleep(2)

    if _navegador is None:
        print("[captura] ERRO: Não conseguiu conectar ao Edge!")
        return False

    contexto = _navegador.contexts[0]
    _pagina = contexto.new_page()
    _pagina.on("dialog", lambda dialog: dialog.accept())
    _pagina.goto("https://chatgpt.com/")
    _pagina.wait_for_load_state("networkidle")

    print("[captura] Navegador pronto.")
    return True


def _iniciar_gravacao_interno():
    if _pagina is None:
        print("[captura] ERRO: navegador não inicializado.")
        return
    print("[captura] Iniciando gravação...")
    _pagina.locator('button[aria-label="Iniciar ditado"]').click()


def _finalizar_gravacao_interno() -> str:
    if _pagina is None:
        print("[captura] ERRO: navegador não inicializado.")
        return ""

    print("[captura] Finalizando gravação...")
    try:
        _pagina.locator('button[aria-label="Enviar ditado"]').click()

        caixa_texto = _pagina.locator('#prompt-textarea')
        caixa_texto.wait_for(state="visible")
        time.sleep(0.5)

        texto = caixa_texto.inner_text().strip()
        print("[captura] Texto capturado:", texto)

        caixa_texto.click()
        _pagina.keyboard.press("Control+A")
        _pagina.keyboard.press("Delete")

        return texto
    except Exception as erro:
        print("[captura] Erro ao finalizar gravação:", erro)
        return ""


def _encerrar_navegador_interno():
    global _playwright, _navegador, _pagina
    try:
        if _playwright is not None:
            _playwright.stop()
    except Exception:
        pass
    _playwright = None
    _navegador = None
    _pagina = None
    print("[captura] Conexão com o navegador encerrada (Edge continua aberto).")


def _worker():
    """Única thread que toca em qualquer objeto do Playwright."""
    sucesso = _inicializar_navegador_interno()
    _fila_respostas.put(("inicializado", sucesso))

    while True:
        comando = _fila_comandos.get()

        if comando == "encerrar":
            _encerrar_navegador_interno()
            _fila_respostas.put(("encerrado", None))
            break

        elif comando == "iniciar_gravacao":
            _iniciar_gravacao_interno()
            _fila_respostas.put(("gravacao_iniciada", None))

        elif comando == "finalizar_gravacao":
            texto = _finalizar_gravacao_interno()
            _fila_respostas.put(("gravacao_finalizada", texto))


# =========================================================
# FUNÇÕES PÚBLICAS -- seguras de chamar de QUALQUER thread
# =========================================================

def iniciar_worker() -> bool:
    """Sobe a thread dedicada do Playwright e inicializa o navegador. Chame uma vez, no início do programa."""
    global _thread_worker
    _thread_worker = threading.Thread(target=_worker, daemon=True)
    _thread_worker.start()
    _tipo, sucesso = _fila_respostas.get()  # espera a inicialização terminar
    return sucesso


def iniciar_gravacao():
    """Pede pra thread worker clicar em 'Iniciar ditado'. Bloqueia até o clique terminar (é rápido)."""
    _fila_comandos.put("iniciar_gravacao")
    _fila_respostas.get()


def finalizar_gravacao() -> str:
    """Pede pra thread worker clicar em 'Enviar ditado', capturar e limpar o texto. Retorna o texto capturado."""
    _fila_comandos.put("finalizar_gravacao")
    _tipo, texto = _fila_respostas.get()
    return texto


def encerrar_navegador():
    """Encerra a thread worker e a conexão do Playwright (o Edge em si continua aberto)."""
    _fila_comandos.put("encerrar")
    try:
        _fila_respostas.get(timeout=5)
    except Exception:
        pass


if __name__ == "__main__":
    # Teste isolado
    if iniciar_worker():
        input("Pressione Enter para iniciar a gravação...")
        iniciar_gravacao()
        input("Pressione Enter para finalizar a gravação...")
        texto = finalizar_gravacao()
        print("Resultado final:", texto)
        encerrar_navegador()
