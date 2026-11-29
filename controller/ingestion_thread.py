from PySide6 import QtCore

from config.locales import languages
from controller.ingestion_controller import IngestionController


class IngestionThread(QtCore.QThread):
    """
    QThread que executa o IngestionController de ponta a ponta sem travar a UI,
    emitindo os sinais esperados pela tela Loading.
    """

    started_steps = QtCore.Signal(list)
    step_changed = QtCore.Signal(int, int, str)
    finished_success = QtCore.Signal(str)
    failed = QtCore.Signal(int)

    def __init__(
        self,
        file_path: str,
        lang_code: str = "pt_BR",
        controller: IngestionController | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.file_path = file_path
        lang_data = languages.get(lang_code, languages["pt_BR"])
        self.etapas = lang_data.get("loading_steps", [])
        self._controller = controller or IngestionController()

    def run(self):
        self.started_steps.emit(self.etapas)
        etapa_em_execucao = 0

        def ao_progredir(step: int, percentage: int, message: str):
            nonlocal etapa_em_execucao
            etapa_em_execucao = step + 1
            if percentage < 100:
                self.step_changed.emit(step, percentage, message)

        try:
            resultado = self._controller.executar(
                file_path=self.file_path,
                on_progress=ao_progredir,
            )
            self.finished_success.emit(resultado["id"])
            self.step_changed.emit(2, 100, "Criação dos gráficos")
        except Exception as exc:
            print(f"[IngestionThread] Erro na etapa {etapa_em_execucao}: {exc}")
            indice_erro = min(etapa_em_execucao, max(0, len(self.etapas) - 1))
            self.failed.emit(indice_erro)
