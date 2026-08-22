"""
MAIN - PONTO DE ENTRADA DO ROBÔ
=================================
Junta tudo: o popup de controle (Falar / Finalizar Fala), a captura de áudio
(Captura.py), o cérebro (cerebro.py) e a comunicação de estados/emoções com
o Unity (controlador_unity.py).

Fluxo:
  Clique em "Falar"          -> Unity: OUVINDO   -> inicia a gravação
  Clique em "Finalizar Fala" -> captura o texto
                              -> Unity: PENSANDO  -> cérebro decide a resposta
                              -> Unity: FALANDO   -> fala a resposta (TTS)
                              -> Unity: <emoção escolhida pelo cérebro>
                              -> Unity: PARADO    -> popup volta pro estado de espera

Se o usuário clicar em "Falar" de novo enquanto uma pergunta anterior ainda
está sendo processada, a pergunta anterior é descartada silenciosamente.
"""

import sys
import threading

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QObject, Signal

import Captura
import controlador_unity
from cerebro import cerebro_responder, falar
from popup_gravacao import AvisoGravacao
from modo_standby import iniciar_modo_standby


# Controla qual é a pergunta mais recente -- perguntas antigas que terminarem
# de processar depois de uma nova ter começado são descartadas.
sessao_atual = 0
lock_sessao = threading.Lock()

# Indica se o robô está no meio de uma interação real com alguém agora
# (usado pelo modo standby pra saber quando NÃO interromper).
ocupado = False


class Sinalizador(QObject):
    """Ponte segura entre a thread de processamento e a interface Qt (thread principal)."""
    voltar_ao_standby = Signal()


sinalizador = Sinalizador()


def ao_iniciar():
    """Chamado (na thread principal/Qt) quando o usuário clica em 'Falar'."""
    global sessao_atual, ocupado
    with lock_sessao:
        sessao_atual += 1
    ocupado = True

    controlador_unity.enviar_estado("OUVINDO")
    Captura.iniciar_gravacao()


def ao_finalizar():
    """Chamado (na thread principal/Qt) quando o usuário clica em 'Finalizar Fala'.
    Dispara o processamento pesado numa thread separada, pra não travar o popup."""
    with lock_sessao:
        id_sessao = sessao_atual

    thread = threading.Thread(target=pipeline_pergunta, args=(id_sessao,), daemon=True)
    thread.start()


def pipeline_pergunta(id_sessao):
    """Roda em uma thread separada: captura o texto, consulta o cérebro, e fala a resposta."""
    global ocupado
    try:
        texto_capturado = Captura.finalizar_gravacao()

        with lock_sessao:
            if id_sessao != sessao_atual:
                print(f"[main] Sessão {id_sessao} cancelada (nova pergunta iniciada). Descartando.")
                return

        if not texto_capturado:
            print(f"[main] Sessão {id_sessao}: nenhum texto foi capturado.")
            controlador_unity.enviar_estado("PARADO")
            sinalizador.voltar_ao_standby.emit()
            return

        print(f"[main] Sessão {id_sessao} - Texto capturado:", texto_capturado)
        controlador_unity.enviar_estado("PENSANDO")

        resposta_texto, emocao = cerebro_responder(texto_capturado)

        with lock_sessao:
            if id_sessao != sessao_atual:
                print(f"[main] Sessão {id_sessao} cancelada antes da fala. Descartando resposta.")
                return

        print(f"[main] Sessão {id_sessao} - Resposta: {resposta_texto} | Emoção: {emocao}")

        controlador_unity.enviar_estado("FALANDO")
        falar(resposta_texto)

        controlador_unity.enviar_estado(emocao)
        controlador_unity.enviar_estado("PARADO")

        # Avisa a interface (de forma thread-safe) que pode voltar ao estado de espera
        sinalizador.voltar_ao_standby.emit()

        print(f"[main] Sessão {id_sessao} concluída.")
    except Exception as erro:
        # Proteção: qualquer erro inesperado não deve deixar o popup travado
        # em "Processando..." para sempre.
        print(f"[main] Erro inesperado na sessão {id_sessao}:", erro)
        controlador_unity.enviar_estado("ERRO")
        sinalizador.voltar_ao_standby.emit()
    finally:
        # Só libera o modo standby se essa ainda for a sessão mais recente --
        # se já foi substituída por uma nova pergunta, deixa a nova controlar isso.
        with lock_sessao:
            if id_sessao == sessao_atual:
                ocupado = False


if __name__ == "__main__":
    app = QApplication(sys.argv)

    print("[main] Conectando ao Unity (abrindo o executável se necessário)...")
    controlador_unity.iniciar_unity_e_conectar()

    print("[main] Inicializando navegador de captura...")
    if not Captura.iniciar_worker():
        print("[main] Falha ao inicializar o navegador de captura. Encerrando.")
        sys.exit(1)

    popup = AvisoGravacao(ao_iniciar=ao_iniciar, ao_finalizar=ao_finalizar)
    sinalizador.voltar_ao_standby.connect(popup.voltar_para_standby)
    popup.show()

    # Inicia as interações espontâneas (modo standby) em segundo plano
    iniciar_modo_standby(
        esta_ocupado=lambda: ocupado,
        enviar_estado=controlador_unity.enviar_estado,
        falar_func=falar
    )

    codigo_saida = app.exec()

    print("[main] Encerrando...")
    Captura.encerrar_navegador()
    controlador_unity.encerrar()
    sys.exit(codigo_saida)
