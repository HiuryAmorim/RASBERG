"""
MODO STANDBY
=============
Enquanto ninguém está interagindo com o robô, de tempos em tempos (intervalo
aleatório entre INTERVALO_MIN e INTERVALO_MAX segundos) ele faz uma pequena
interação espontânea: uma emoção/estado + uma fala curta, convidando as
pessoas a conversar ou reagindo ao tédio de ninguém aparecer.

Uso (a partir do main.py):
    from modo_standby import iniciar_modo_standby
    iniciar_modo_standby(esta_ocupado=lambda: ocupado, enviar_estado=controlador_unity.enviar_estado, falar_func=falar)
"""

import random
import threading
import time

INTERVALO_MIN_SEGUNDOS = 30
INTERVALO_MAX_SEGUNDOS = 60

# Quantos segundos a emoção continua "no ar" depois que a fala terminar,
# antes de voltar pra PARADO.
SEGUNDOS_EXTRAS_APOS_FALA = 5

# Emoções apropriadas para interações espontâneas (fora do fluxo de pergunta/resposta)
EMOCOES_STANDBY = ["Feliz", "Empolgado", "Acenando", "Entediado", "Zangado", "Musica"]

# Frases de exemplo do documento de especificação, associadas ao clima de cada interação
FRASES_STANDBY = {
    "Feliz": ["Pode perguntar qualquer coisa!",
              "Essa Rio inovation week é grande mesmo",
              "100 por cento carregado e funcionando"],
    "Empolgado": ["Eu adoro falar sobre tecnologia!",
                  "Vocês viram meu amigo Prudêncio?"],
    "Acenando": ["Olá! Venha conversar comigo!",
                 "Olá pessoal, venham conversar comigo!,"
                 "Oláaaa, eu to aqui, vem falar comigo também"],
    "Entediado": ["Será que ninguém vai conversar comigo?",
                  "Se o Hiury tivesse me dado pernas eu poderia explorar o evento também"],
    "Zangado": ["Ninguém quer vir falar comigo hoje?",
                "Que pessoal desanimado, vamos conversar gente",
                "Todo mundo pode sair por ai andando menos eu",
                "Já pode ir embora?"],
    "Musica": ["Enquanto ninguém chega, vou aproveitar para dançar um pouco!",
               "Música boa mesmo era na época do Pagode Raiz"],
}


def iniciar_modo_standby(esta_ocupado, enviar_estado, falar_func):
    """
    esta_ocupado: função (sem argumentos) que retorna True se o robô está no
                  meio de uma interação real com alguém (não deve ser interrompido)
    enviar_estado: função pra mandar o estado/emoção pro Unity (controlador_unity.enviar_estado)
    falar_func: função de texto-pra-áudio (cerebro.falar)

    Roda em uma thread separada (daemon), continuamente, enquanto o programa existir.
    """

    def loop():
        while True:
            tempo_espera = random.randint(INTERVALO_MIN_SEGUNDOS, INTERVALO_MAX_SEGUNDOS)
            time.sleep(tempo_espera)

            if esta_ocupado():
                continue  # alguém está interagindo agora, não atrapalha

            emocao = random.choice(EMOCOES_STANDBY)
            frase = random.choice(FRASES_STANDBY[emocao])

            print(f"[standby] Interação espontânea: {emocao} - \"{frase}\"")
            enviar_estado(emocao)

            # Confere de novo antes de falar, caso uma pergunta real tenha começado
            # bem no meio da escolha da interação espontânea.
            if not esta_ocupado():
                falar_func(frase)

            # Mantém a mesma emoção por mais alguns segundos depois da fala terminar,
            # em vez de voltar pra PARADO imediatamente.
            time.sleep(SEGUNDOS_EXTRAS_APOS_FALA)

            enviar_estado("PARADO")

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    return thread