# RASBERG

Robô assistente interativo físico que combina reconhecimento de voz, uma base
de conhecimento local, inteligência artificial (modelo local + busca opcional na
internet), síntese de voz e um personagem animado desenvolvido na Unity.

O sistema foi desenvolvido para conversar, explicar temas de ciência e
tecnologia, apresentar o IEEE e demonstrar a integração entre IA, automação, voz
e animação.

---

## Pré-requisitos

- **Python 3.10+**
- **Microsoft Edge** instalado (usado para a captação de voz via ditado do ChatGPT)
- **Ollama** instalado (https://ollama.com/download) com o modelo baixado:
  ```
  ollama pull llama3.1:8b
  ```
- **Unity** (executável do personagem animado) para a parte visual. Opcional para
  testar a lógica, mas o programa tenta abri-lo/conectar na porta 5005.

### Sobre a busca de informações
O robô usa a **internet (DuckDuckGo) como fonte primária** de conhecimento, sem
necessidade de chave de API. Se a busca na web falhar (sem rede, bloqueio do
DuckDuckGo etc.), ele recorre automaticamente à **base de conhecimento local**
(`base_conhecimento.json`) como fallback. Nenhuma variável de ambiente de API é
necessária para a busca.

---

## Instalação

```bash
pip install -r requirements.txt
playwright install
ollama pull llama3.1:8b
```

---

## Configuração

1. **Chave de API (opcional):** defina a variável de ambiente `GEMINI_API_KEY`.
   Se não definida, a busca na internet simplesmente falha com aviso no console
   (o robô ainda responde com a base local / conhecimento do modelo).

2. **Caminho do Unity:** em `controlador_unity.py`, ajuste `CAMINHO_UNITY_EXE`
   para o local do executável do seu personagem (atualmente aponta para um
   caminho de outra máquina).
3. **Busca na internet:** nenhuma configuração extra — o DuckDuckGo é usado sem
   chave de API. Opcionalmente, se houver muito bloqueio, ajuste `backend` em
   `buscar_na_internet` (`cerebro.py`).

---

## Como executar

```bash
python main.py
```

Ao iniciar, o programa:
1. Conecta ao Unity (ou abre o executável) via TCP na porta 5005.
2. Inicializa o navegador de captação (Edge + ChatGPT ditado via Playwright).
3. Exibe um popup flutuante no canto inferior esquerdo da tela.

**Uso:** clique em **"Falar"** para iniciar a gravação, fale a pergunta e clique
em **"Finalizar Fala"** para processar e ouvir a resposta.

---

## Fluxo de funcionamento

```
Clique "Falar"
  -> Unity: OUVINDO
  -> inicia a gravação (ditado do ChatGPT)

Clique "Finalizar Fala"
  -> texto capturado
  -> Unity: PENSANDO
  -> cérebro decide a resposta (base local + IA + busca web opcional)
  -> Unity: FALANDO
  -> fala a resposta (TTS)
  -> Unity: <emoção escolhida pelo cérebro>
  -> Unity: PARADO
  -> popup volta ao estado de espera
```

### Modo standby
Enquanto ninguém interage, o robô faz intervenções espontâneas (emoção + fala
curta) a cada 30–60 segundos, convidando as pessoas a conversar. Esse modo não
interrompe interações em andamento.

---

## Estrutura de arquivos

| Arquivo | Responsabilidade |
|---|---|
| `main.py` | Orquestrador: popup, threads, máquina de estados e pipeline pergunta→resposta |
| `Captura.py` | Captação de voz via ditado do ChatGPT (Edge + Playwright, thread dedicada) |
| `cerebro.py` | IA local (Ollama), tool calling (internet/Gemini), TTS (edge-tts), emoção |
| `controlador_unity.py` | Cliente TCP (porta 5005) que envia estados/emoções ao Unity |
| `popup_gravacao.py` | Widget flutuante PySide6 de controle (Falar / Finalizar Fala) |
| `modo_standby.py` | Interações espontâneas quando o robô está ocioso |
| `base_conhecimento.json` | Base de Q&A local (IEEE, IFF, ciência, tecnologia etc.) |

---

## Observações

- A **captação de voz** depende da automação da interface web do ChatGPT
  (seletores de botões e caixa de texto). Mudanças nessa interface podem
  exigir ajustes em `Captura.py`.
- O modelo local `llama3.1:8b` roda na máquina; sem ele, o cérebro retorna
  mensagens de erro controladas.
- A **busca na internet (DuckDuckGo) é a fonte primária** e não exige chave de
  API. Se falhar, o robô usa a base local (`base_conhecimento.json`) como fallback.
- Nenhuma alteração é feita em repositórios Git por este projeto.
