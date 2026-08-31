"""
CÉREBRO DO ROBÔ (versão com IA LOCAL + BUSCA NA INTERNET PRIMÁRIA)
==================================================================
A busca na internet (DuckDuckGo, sem chave de API) é a FONTE PRIMÁRIA de
informação para cada pergunta. O modelo local (Ollama) só decide UMA coisa:
como sintetizar a resposta e qual emoção usar. Se a internet falhar (rede
fora do ar, bloqueio/rate-limit do DuckDuckGo, etc.), o sistema cai
automaticamente para a base de conhecimento local (base_conhecimento.json)
como fallback.

O Ollama continua sendo o "cérebro" que gera a fala, então a personalidade
e as emoções funcionam exatamente como antes.

Instalação necessária:
    1. Instalar o Ollama: https://ollama.com/download
    2. Baixar um modelo com suporte a geração de texto:
            ollama pull llama3.1:8b
    3. pip install ollama duckduckgo-search edge-tts playsound==1.2.2
"""

import os
import json
import asyncio
import uuid
import ollama
from duckduckgo_search import DDGS
from playsound import playsound

# =========================================================
# 1. CONFIGURAÇÃO DA PERSONALIDADE + BASE DE CONHECIMENTO
# =========================================================

MODELO_LOCAL = "llama3.1:8b"  # ajuste para o nome exato que aparece no "ollama list"

# Emoções/estados de interação do robô (conforme o documento de especificação),
# sem contar os estados de fluxo técnico (Ouvindo/Pensando/Processando/Falando/Parado),
# que são controlados pelo main.py, não escolhidos pelo cérebro.
EMOCOES_VALIDAS = [
    "Feliz", "Confuso", "Alerta", "Apaixonado",
    "Empolgado", "Entediado", "Erro", "Musica", "Zangado", "Acenando"
]

PERSONALIDADE = """
Você é o cérebro de um robô assistente físico. Regras:
- Respostas curtas (no máximo 2-3 frases), pois serão faladas em voz alta por um robô.
- Tom simpático, direto, sem formalidade excessiva.
- Você SEMPRE recebe, junto da pergunta, um trecho chamado "Informação disponível".
  Essa informação vem PRINCIPALMENTE de uma busca na internet (DuckDuckGo) e, quando
  a internet não está disponível, vem da base de dados local. Trate esse trecho como
  verdade absoluta e base para a resposta -- ignore suposições genéricas que você teria
  naturalmente sobre ser "apenas um modelo de IA".
- Nunca invente informação que não esteja no trecho fornecido.
- Ao dar a resposta FINAL (não ao pedir uma ferramenta), termine SEMPRE com uma linha extra
  no formato "EMOCAO: <nome>", escolhendo o nome que melhor combina com a resposta, dentre:
  Feliz, Confuso, Alerta, Apaixonado, Empolgado, Entediado, Erro, Musica, Zangado, Acenando.
  Exemplo de resposta completa:
  "A gravidade é a força que atrai os corpos entre si.
  EMOCAO: Feliz"
"""

CAMINHO_BASE_DADOS = "base_conhecimento.json"


def verificar_configuracao():
    """Checagem simples na inicialização. A busca na internet (DuckDuckGo) não
    exige chave de API, então não há segredos obrigatórios a validar aqui."""
    print("[cerebro] Busca na internet via DuckDuckGo (sem chave de API).")
    print("[cerebro] Certifique-se de que o Ollama está rodando e o modelo está baixado.")


def extrair_emocao(texto_bruto: str):
    """
    Separa a linha 'EMOCAO: <nome>' do resto do texto.
    Retorna (texto_sem_a_linha_de_emocao, nome_da_emocao).
    Se não encontrar uma emoção válida, usa 'Alerta' como padrão neutro.
    """
    linhas = texto_bruto.strip().splitlines()
    emocao_encontrada = None
    linhas_restantes = []

    for linha in linhas:
        linha_limpa = linha.strip()
        if linha_limpa.upper().startswith("EMOCAO:"):
            candidata = linha_limpa.split(":", 1)[1].strip()
            for valida in EMOCOES_VALIDAS:
                if valida.lower() == candidata.lower():
                    emocao_encontrada = valida
                    break
        else:
            linhas_restantes.append(linha)

    texto_final = "\n".join(linhas_restantes).strip()
    return texto_final, (emocao_encontrada or "Alerta")


def carregar_base_dados():
    if not os.path.exists(CAMINHO_BASE_DADOS):
        return []
    try:
        with open(CAMINHO_BASE_DADOS, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as erro:
        print("[cerebro][ERRO] Não foi possível ler a base de dados local:", repr(erro))
        return []


def consultar_base_dados(pergunta: str) -> str:
    """Busca por palavras-chave na base de dados local. Usado como FALLBACK
    quando a busca na internet não retorna nada ou falha."""
    base = carregar_base_dados()
    pergunta_lower = pergunta.lower()

    trechos_encontrados = []
    for item in base:
        for palavra in item.get("palavras_chave", []):
            if palavra.lower() in pergunta_lower:
                trechos_encontrados.append(item["conteudo"])
                break

    if not trechos_encontrados:
        return "Nada encontrado na base de dados local para essa pergunta."

    return "\n\n".join(trechos_encontrados)


def buscar_na_internet(pergunta: str) -> str | None:
    """
    FONTE PRIMÁRIA de informação. Busca na internet via DuckDuckGo (sem chave
    de API). Retorna um texto concatenado com trechos relevantes, ou None se
    nada foi encontrado ou ocorreu uma falha (rede, rate-limit, etc.).

    Em caso de None, o chamador deve usar a base de dados local como fallback.
    """
    print("[cerebro] Acionando busca na internet (DuckDuckGo)...")
    try:
        ddgs = DDGS(timeout=10)
        resultados = ddgs.text(
            pergunta,
            region="wt-wt",
            safesearch="moderate",
            backend="html",
            max_results=5,
        )

        trechos = []
        for r in (resultados or []):
            titulo = r.get("title", "")
            corpo = r.get("body", "")
            if titulo or corpo:
                trechos.append(f"{titulo}. {corpo}".strip())

        texto = "\n\n".join(trechos).strip()
        return texto or None

    except Exception as erro:
        print("[cerebro][ERRO] Falha na busca DuckDuckGo:", repr(erro))
        return None


# =========================================================
# 2. LÓGICA PRINCIPAL: INTERNET PRIMÁRIA -> OLLAMA SINTETIZA
# =========================================================

def cerebro_responder(pergunta_usuario: str):
    """
    1. Busca na internet (DuckDuckGo) -- FONTE PRIMÁRIA, sempre tentada.
    2. Se a web falhar/vier vazia, usa a base de dados local (fallback).
    3. Manda a pergunta + esse contexto pro modelo local (Ollama), que
       sintetiza a resposta e escolhe a emoção.
    Retorna uma tupla (texto_resposta, nome_emocao).
    """
    contexto_web = buscar_na_internet(pergunta_usuario)

    if contexto_web:
        contexto = contexto_web
        print("[cerebro] Contexto obtido da internet (fonte primária).")
    else:
        contexto = consultar_base_dados(pergunta_usuario)
        print("[cerebro] Web indisponível; usando base local como fallback.")

    mensagens = [
        {"role": "system", "content": PERSONALIDADE},
        {"role": "user", "content": (
            f"Pergunta do usuário: {pergunta_usuario}\n\n"
            f"Informação disponível:\n{contexto}"
        )}
    ]

    try:
        resposta = ollama.chat(model=MODELO_LOCAL, messages=mensagens)
    except Exception as erro:
        print("[cerebro][ERRO] Falha ao chamar o modelo local via Ollama:", repr(erro))
        return "Desculpa, tive um problema para pensar agora. Pode tentar de novo?", "Erro"

    texto_bruto = (resposta["message"].get("content") or "").strip()

    # Proteção: se o modelo devolver algo vazio ou um JSON cru, usa uma resposta
    # padrão em vez de mandar isso pro TTS (que quebraria com "No audio was received").
    if not texto_bruto or texto_bruto.startswith("{"):
        print("[cerebro] Resposta do modelo veio vazia ou mal formatada:", repr(texto_bruto))
        return "Desculpa, não consegui pensar em uma resposta agora. Pode repetir a pergunta?", "Confuso"

    texto_final, emocao = extrair_emocao(texto_bruto)
    if not texto_final:
        return "Desculpa, não consegui pensar em uma resposta agora. Pode repetir a pergunta?", "Confuso"

    return texto_final, emocao


# =========================================================
# 3. TEXTO -> ÁUDIO (edge-tts)
# =========================================================

VOZ_ROBO = "pt-BR-AntonioNeural"  # troque para "pt-BR-FranciscaNeural" se preferir voz feminina


async def _gerar_audio(texto: str, arquivo_saida: str):
    comunicador = edge_tts.Communicate(texto, VOZ_ROBO)
    await comunicador.save(arquivo_saida)


def falar(texto: str, arquivo_saida: str = None):
    """Gera o áudio da resposta e toca imediatamente.
    Usa um nome de arquivo único a cada chamada, pra nunca esbarrar num arquivo
    ainda travado pelo tocador de mídia do Windows de uma resposta anterior."""
    if not texto or not texto.strip():
        print("[cerebro] Texto vazio recebido em falar(), nada será tocado.")
        return

    if arquivo_saida is None:
        arquivo_saida = f"resposta_{uuid.uuid4().hex}.mp3"

    try:
        print("[cerebro] Gerando áudio da resposta...")
        asyncio.run(_gerar_audio(texto, arquivo_saida))
        print("[cerebro] Áudio gerado, tocando...")
        playsound(arquivo_saida)
        print("[cerebro] Áudio finalizado.")
    except Exception as erro:
        print("[cerebro] Erro ao gerar/tocar áudio:", erro)
    finally:
        # Tenta limpar o arquivo depois de tocar. Se ainda estiver travado
        # pelo tocador de mídia, ignora -- não é crítico, só um arquivo temporário.
        try:
            os.remove(arquivo_saida)
        except Exception:
            pass


# =========================================================
# 4. FLUXO COMPLETO (exemplo de uso isolado)
# =========================================================

def processar_pergunta(pergunta_usuario: str):
    print("Pergunta recebida:", pergunta_usuario)
    resposta_texto, emocao = cerebro_responder(pergunta_usuario)
    print("Resposta do cérebro:", resposta_texto, "| Emoção:", emocao)
    falar(resposta_texto)


if __name__ == "__main__":
    verificar_configuracao()
    pergunta_teste = "O que é fotossíntese?"
    processar_pergunta(pergunta_teste)
