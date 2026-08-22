"""
POPUP DE CONTROLE DE GRAVAÇÃO
==============================
Widget flutuante (PySide6) no canto inferior esquerdo da tela, com um botão
que alterna entre "Falar" (inicia a gravação) e "Finalizar Fala" (encerra e
processa). Adaptado do widget de avisos do próprio usuário.

Este arquivo é um TESTE ISOLADO -- só mostra o popup e imprime no console
quando cada botão é clicado. O próximo passo é ligar `ao_iniciar` e
`ao_finalizar` na automação de verdade (Captura.py) e no cérebro (cerebro.py).

Instalação necessária:
    pip install PySide6
"""

import sys
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QHBoxLayout, QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

CORES = {
    "verde": "#2ecc71",
    "amarelo": "#f39c12",
    "vermelho": "#e74c3c",
    "azul": "#3498db"
}


class BotaoAcao(QLabel):
    """Botão clicável que alterna entre 'Falar' e 'Finalizar Fala'."""

    def __init__(self, parent=None):
        super().__init__("Falar", parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedSize(180, 40)
        self.setFont(QFont("Arial", 13, QFont.Weight.Bold))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._callback = None
        self._atualizar_estilo(CORES["azul"])

    def _atualizar_estilo(self, cor_hex):
        self.setStyleSheet(f"color: white; background-color: {cor_hex}; border-radius: 6px;")

    def mousePressEvent(self, event):
        if self._callback:
            self._callback()

    def clicked_connect(self, callback):
        self._callback = callback

    def definir_texto(self, texto, cor_hex):
        self.setText(texto)
        self._atualizar_estilo(cor_hex)


class AvisoGravacao(QWidget):
    """
    Widget flutuante de controle de gravação.

    ao_iniciar: função chamada quando o usuário clica em "Falar"
                (aqui é onde entra o clique no botão "Iniciar ditado" do Captura.py)
    ao_finalizar: função chamada quando o usuário clica em "Finalizar Fala"
                  (aqui é onde entra o clique no "Enviar ditado" + captura do texto)
    """

    def __init__(self, ao_iniciar=None, ao_finalizar=None):
        super().__init__()

        self.ao_iniciar = ao_iniciar
        self.ao_finalizar = ao_finalizar
        self.gravando = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setFixedSize(220, 110)

        # Posiciona no canto inferior esquerdo da tela.
        # Ajuste a "margem" e o "folga_barra_tarefas" se quiser mais perto da borda.
        tela = QApplication.primaryScreen().geometry()
        margem = 20
        folga_barra_tarefas = 40
        self.move(margem, tela.height() - self.height() - margem - folga_barra_tarefas)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)

        self.label = QLabel("Robô em espera")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout_botao = QHBoxLayout()
        self.botao_acao = BotaoAcao()
        self.botao_acao.clicked_connect(self._ao_clicar)

        layout_botao.addStretch()
        layout_botao.addWidget(self.botao_acao)
        layout_botao.addStretch()

        layout.addWidget(self.label)
        layout.addLayout(layout_botao)

        self._atualizar_estado("Robô em espera", "azul")

    def _atualizar_estado(self, mensagem, cor):
        cor_hex = CORES.get(cor, "#3498db")
        self.label.setText(mensagem)
        self.setStyleSheet(f"""
            QWidget {{
                background-color: {cor_hex};
                border-radius: 8px;
            }}
            QLabel {{
                color: #ffffff;
                font-size: 13px;
                font-weight: bold;
                font-family: Arial;
                background-color: transparent;
            }}
        """)

    def _ao_clicar(self):
        if not self.gravando:
            # Estado: começar a gravar
            self.gravando = True
            self.botao_acao.definir_texto("Finalizar Fala", CORES["vermelho"])
            self._atualizar_estado("Ouvindo...", "verde")
            if self.ao_iniciar:
                self.ao_iniciar()
        else:
            # Estado: encerrar a gravação
            self.gravando = False
            self.botao_acao.definir_texto("Falar", CORES["azul"])
            self._atualizar_estado("Processando...", "amarelo")
            if self.ao_finalizar:
                self.ao_finalizar()

    def voltar_para_standby(self):
        """Chame isso de fora quando o robô terminar de falar, pra voltar ao estado inicial."""
        self._atualizar_estado("Robô em espera", "azul")


if __name__ == "__main__":
    # Teste isolado: só mostra o popup e imprime no console quando os botões são clicados.
    app = QApplication(sys.argv)

    def iniciar():
        print("[popup] Iniciar gravação clicado")

    def finalizar():
        print("[popup] Finalizar gravação clicado")

    popup = AvisoGravacao(ao_iniciar=iniciar, ao_finalizar=finalizar)
    popup.show()

    sys.exit(app.exec())
