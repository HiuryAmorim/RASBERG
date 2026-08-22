"""
CÉREBRO DO ROBÔ (versão com IA LOCAL)
=======================================
A base de dados local é SEMPRE consultada primeiro, automaticamente, para
cada pergunta -- o modelo local não precisa "decidir" chamar essa consulta,
o que evita que ele responda com prioridades genéricas (ex: identidade)
ignorando a base. O modelo só decide UMA coisa: se o que veio da base (ou
o que ele já sabe) é suficiente, ou se precisa acionar a internet (via API).

Instalação necessária:
    1. Instalar o Ollama: https://ollama.com/download
    2. Baixar um modelo com suporte a tool calling:
           ollama pull llama3.1:8b
    3. pip install ollama google-genai edge-tts playsound==1.2.2

Configuração necessária (só é usada quando o cérebro local decide buscar na internet):
    Defina a variável de ambiente GEMINI_API_KEY com sua chave gratuita do Google AI Studio
    (https://aistudio.google.com/apikey -- não precisa de cartão de crédito).

--------------------------------------------------------------------------------------
NOTAS DESTA REVISÃO (corrige o bug de "não gera resposta ao buscar na internet"):
--------------------------------------------------------------------------------------
1. A GEMINI_API_KEY agora é validada no início do programa, com um aviso claro no
   console caso não esteja definida (em vez de falhar silenciosamente lá na frente).
2. Os argumentos de tool_call às vezes vêm como string JSON em vez de dict,
   dependendo da versão do pacote `ollama` -- isso agora é tratado.
3. Toda chamada de ferramenta (inclusive a busca no Gemini) está protegida por
   try/except, com mensagens de erro específicas impressas no console, então se
   algo falhar você vai VER o motivo no terminal em vez de só não receber áudio.
4. Depois que a ferramenta roda, o resultado é reinjetado na conversa e o modelo
   é chamado de novo SEM oferecer a ferramenta de novo (evita loop de tool call
   repetido indefinidamente com alguns modelos locais).
"""

import os
import json
import asyncio
import uuid
import ollama
from google import genai
from google.genai import types
import edge_tts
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
- Você SEMPRE recebe, junto da pergunta, um trecho chamado "Informação da base de dados local".
  Se esse trecho responder à pergunta (inclusive perguntas sobre você mesmo, como quem te criou,
  seu nome, ou sua origem), USE ESSA INFORMAÇÃO como verdade absoluta -- ignore qualquer suposição
  que você teria naturalmente sobre ser "apenas um modelo de IA genérico".
- Só use a ferramenta buscar_na_internet se a informação da base disser claramente que nada foi
  encontrado E você também não souber responder com confiança.
- Nunca invente informação.
- Ao dar a resposta FINAL (não ao pedir uma ferramenta), termine SEMPRE com uma linha extra
  no formato "EMOCAO: <nome>", escolhendo o nome que melhor combina com a resposta, dentre:
  Feliz, Confuso, Alerta, Apaixonado, Empolgado, Entediado, Erro, Musica, Zangado, Acenando.
  Exemplo de resposta completa:
  "A gravidade é a força que atrai os corpos entre si.
  EMOCAO: Feliz"
"""

CAMINHO_BASE_DADOS = "base_conhecimento.json"

MAX_ITERACOES_FERRAMENTAS = 3  # evita loop infinito caso o modelo insista em pedir ferramentas


def verificar_configuracao():
    """Checagem simples na inicialização, pra avisar cedo se algo essencial
    está faltando (evita descobrir isso só quando a busca na internet falhar)."""
    if not os.environ.get("GEMINI_API_KEY"):
        print(
            "[cerebro][AVISO] A variável de ambiente GEMINI_API_KEY não está definida. "
            "A busca na internet vai falhar até você configurá-la "
            "(https://aistudio.google.com/apikey)."
        )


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
    """Busca por palavras-chave na base de dados local. Chamada automaticamente
    para TODA pergunta, antes de envolver o modelo -- não é mais uma tool opcional."""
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


def buscar_na_internet(pergunta: str) -> str:
    """
    Ferramenta acionada pelo modelo LOCAL quando ele decide que precisa de internet.
    Usa a API gratuita do Gemini (Google AI Studio), com busca no Google habilitada
    (grounding), só nesse caso específico, e devolve a resposta pronta pro modelo local repassar.

    Protegida por try/except: qualquer falha (chave ausente/inválida, rede fora do
    ar, quota excedida, etc.) é registrada no console e devolve uma mensagem curta
    em vez de deixar a exceção subir e travar o fluxo inteiro.
    """
    print("[cerebro] Acionando busca na internet (Gemini)...")

    if not os.environ.get("GEMINI_API_KEY"):
        print("[cerebro][ERRO] GEMINI_API_KEY não configurada.")
        return "Não consigo buscar na internet agora porque a chave de API não está configurada."

    try:
        cliente_nuvem = genai.Client()  # usa GEMINI_API_KEY do ambiente

        resposta = cliente_nuvem.models.generate_content(
            model="gemini-2.5-flash",
            contents=pergunta,
            config=types.GenerateContentConfig(
                system_instruction="Responda de forma curta e direta (1-4 frases), em português.",
                tools=[types.Tool(google_search=types.GoogleSearch())]
            )
        )

        texto = (resposta.text or "").strip()
        return texto if texto else "Não consegui encontrar essa informação na internet."

    except Exception as erro:
        print("[cerebro][ERRO] Falha na busca via Gemini:", repr(erro))
        return "Tive um problema para buscar isso na internet agora. Pode tentar de novo mais tarde?"


# =========================================================
# 2. FERRAMENTA DISPONÍVEL PRO MODELO LOCAL (só a internet agora)
# =========================================================

FERRAMENTAS_LOCAIS = [
    {
        "type": "function",
        "function": {
            "name": "buscar_na_internet",
            "description": (
                "Busca a resposta na internet através de uma IA externa conectada. "
                "Use SOMENTE se a informação da base de dados local (já fornecida no "
                "contexto) disser que nada foi encontrado, e você também não souber "
                "responder com confiança."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pergunta": {
                        "type": "string",
                        "description": "A pergunta original do usuário."
                    }
                },
                "required": ["pergunta"]
            }
        }
    }
]

FUNCOES_DISPONIVEIS = {
    "buscar_na_internet": buscar_na_internet,
}


def _normalizar_argumentos(argumentos):
    """Alguns provedores/versões do pacote `ollama` retornam os argumentos da
    tool call como string JSON em vez de dict. Isso normaliza os dois casos."""
    if isinstance(argumentos, str):
        try:
            return json.loads(argumentos)
        except json.JSONDecodeError:
            print("[cerebro][ERRO] Argumentos da ferramenta vieram em formato inesperado:", repr(argumentos))
            return {}
    return argumentos or {}


# =========================================================
# 3. LÓGICA PRINCIPAL: CONVERSA COM O MODELO LOCAL + TOOL CALLING
# =========================================================

def cerebro_responder(pergunta_usuario: str):
    """
    1. Consulta a base de dados local automaticamente (sempre).
    2. Manda a pergunta + esse contexto pro modelo local.
    3. O modelo responde direto, ou aciona buscar_na_internet se precisar.
    Retorna uma tupla (texto_resposta, nome_emocao).
    """
    print("[cerebro] Consultando base de dados local...")
    contexto_base = consultar_base_dados(pergunta_usuario)
    print("[cerebro] Resultado da base:", contexto_base[:120])

    # Só oferece a ferramenta de busca na internet como opção se a base de dados
    # REALMENTE não tiver encontrado nada -- assim o modelo não pode "escolher errado"
    # e ignorar uma informação que já está disponível.
    base_encontrou_algo = not contexto_base.startswith("Nada encontrado")
    ferramentas_disponiveis = [] if base_encontrou_algo else FERRAMENTAS_LOCAIS

    mensagens = [
        {"role": "system", "content": PERSONALIDADE},
        {"role": "user", "content": (
            f"Pergunta do usuário: {pergunta_usuario}\n\n"
            f"Informação da base de dados local:\n{contexto_base}"
        )}
    ]

    for tentativa in range(MAX_ITERACOES_FERRAMENTAS):
        print(f"[cerebro] Chamando modelo local ({MODELO_LOCAL})... tentativa {tentativa + 1}")

        try:
            resposta = ollama.chat(
                model=MODELO_LOCAL,
                messages=mensagens,
                tools=ferramentas_disponiveis
            )
        except Exception as erro:
            print("[cerebro][ERRO] Falha ao chamar o modelo local via Ollama:", repr(erro))
            return "Desculpa, tive um problema para pensar agora. Pode tentar de novo?", "Erro"

        mensagem = resposta["message"]
        chamadas_ferramentas = mensagem.get("tool_calls")

        if not chamadas_ferramentas:
            print("[cerebro] Resposta final recebida do modelo local.")
            texto_bruto = (mensagem.get("content") or "").strip()

            # Proteção: se o modelo devolver algo vazio ou um JSON cru (sinal de que
            # ele tentou uma tool_call mas não formatou certo), usa uma resposta padrão
            # em vez de mandar isso pro TTS (o que quebraria com "No audio was received").
            if not texto_bruto or texto_bruto.startswith("{"):
                print("[cerebro] Resposta do modelo veio vazia ou mal formatada:", repr(texto_bruto))
                return "Desculpa, não consegui pensar em uma resposta agora. Pode repetir a pergunta?", "Confuso"

            texto_final, emocao = extrair_emocao(texto_bruto)
            if not texto_final:
                return "Desculpa, não consegui pensar em uma resposta agora. Pode repetir a pergunta?", "Confuso"

            return texto_final, emocao

        mensagens.append(mensagem)

        # Depois de rodar a(s) ferramenta(s) desta rodada, não oferece a ferramenta
        # de novo -- evita o modelo pedir buscar_na_internet em loop.
        ferramentas_disponiveis = []

        for chamada in chamadas_ferramentas:
            nome_funcao = chamada["function"]["name"]
            argumentos = _normalizar_argumentos(chamada["function"].get("arguments"))
            print(f"[cerebro] Modelo pediu a ferramenta: {nome_funcao}({argumentos})")

            funcao = FUNCOES_DISPONIVEIS.get(nome_funcao)

            if not funcao:
                resultado = f"Ferramenta desconhecida: {nome_funcao}"
            else:
                try:
                    resultado = funcao(**argumentos)
                except TypeError as erro:
                    print("[cerebro][ERRO] Argumentos inválidos para a ferramenta:", repr(erro))
                    resultado = "Não consegui usar essa ferramenta com os dados recebidos."
                except Exception as erro:
                    print("[cerebro][ERRO] Falha inesperada ao executar a ferramenta:", repr(erro))
                    resultado = "Tive um problema ao usar essa ferramenta agora."

            mensagens.append({"role": "tool", "content": resultado})

    print("[cerebro] Limite de tentativas atingido.")
    return "Desculpa, não consegui elaborar uma resposta completa agora.", "Confuso"


# =========================================================
# 4. TEXTO -> ÁUDIO (edge-tts)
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
# 5. FLUXO COMPLETO (exemplo de uso isolado)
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