"""
CONTROLADOR UNITY
==================
Cliente TCP simples que manda comandos de estado/emoção pro servidor
Python-Unity (porta 5005, conforme o documento de especificação).

Cada estado/emoção é mandado como uma string simples, terminada em nova linha.
Ajuste o formato exato da mensagem aqui, caso o lado do Unity espere algo
diferente (ex: JSON em vez de texto puro).
"""

import socket
import subprocess
import time
import os

HOST_UNITY = "127.0.0.1"
PORTA_UNITY = 5005

# Caminho do executável do Unity. Ajuste se mover a pasta RASBERG.
CAMINHO_UNITY_EXE = r"C:\Users\hiury\OneDrive\Área de Trabalho\RASBERG\My project.exe"

# Estados e emoções válidos, conforme o documento de especificação
ESTADOS_VALIDOS = {
    "PARADO", "OUVINDO", "PENSANDO", "PROCESSANDO", "FALANDO",
    "FELIZ", "CONFUSO", "ALERTA", "APAIXONADO", "EMPOLGADO",
    "ENTEDIADO", "ERRO", "MUSICA", "ZANGADO", "ACENANDO"
}

_conexao = None


def conectar():
    """Abre a conexão TCP com o Unity. Chame uma vez no início do programa."""
    global _conexao
    try:
        _conexao = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        _conexao.settimeout(2)
        _conexao.connect((HOST_UNITY, PORTA_UNITY))
        _conexao.settimeout(None)
        print("[unity] Conectado ao servidor Unity.")
        return True
    except Exception as erro:
        _conexao = None
        return False


def iniciar_unity_e_conectar(tentativas=15, intervalo=1.0):
    """
    Tenta conectar direto (caso o Unity já esteja aberto). Se não conseguir,
    abre o executável do Unity e tenta conectar de novo repetidamente,
    já que o servidor TCP do lado do Unity demora alguns segundos pra subir.
    """
    if conectar():
        return True

    if not os.path.exists(CAMINHO_UNITY_EXE):
        print(f"[unity] ERRO: executável não encontrado em '{CAMINHO_UNITY_EXE}'. "
              f"Ajuste CAMINHO_UNITY_EXE em controlador_unity.py.")
        return False

    print("[unity] Abrindo o executável do Unity...")
    try:
        subprocess.Popen([CAMINHO_UNITY_EXE])
    except Exception as erro:
        print("[unity] Não foi possível abrir o executável:", erro)
        return False

    for tentativa in range(tentativas):
        time.sleep(intervalo)
        print(f"[unity] Tentativa {tentativa + 1}/{tentativas} de conectar ao Unity...")
        if conectar():
            return True

    print("[unity] Não foi possível conectar ao Unity após abrir o executável.")
    return False


def enviar_estado(nome_estado: str):
    """Manda um estado/emoção pro Unity. Reconecta automaticamente se a conexão caiu."""
    global _conexao
    nome_estado = nome_estado.upper()

    if nome_estado not in ESTADOS_VALIDOS:
        print(f"[unity] Aviso: estado '{nome_estado}' não está na lista de estados válidos.")

    if _conexao is None:
        if not conectar():
            print(f"[unity] Ignorando envio de '{nome_estado}' (sem conexão com o Unity).")
            return

    try:
        mensagem = (nome_estado + "\n").encode("utf-8")
        _conexao.sendall(mensagem)
        print(f"[unity] Estado enviado: {nome_estado}")
    except Exception as erro:
        print("[unity] Erro ao enviar estado, tentando reconectar:", erro)
        _conexao = None
        if conectar():
            try:
                _conexao.sendall((nome_estado + "\n").encode("utf-8"))
            except Exception as erro2:
                print("[unity] Falha ao reenviar após reconectar:", erro2)


def encerrar():
    """Fecha a conexão TCP. Chame ao encerrar o programa."""
    global _conexao
    if _conexao is not None:
        try:
            _conexao.close()
        except Exception:
            pass
        _conexao = None
        print("[unity] Conexão encerrada.")
