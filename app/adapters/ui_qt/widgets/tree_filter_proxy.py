from __future__ import annotations

from qtpy import QtCore

ROLE_EXCLUDED = int(QtCore.Qt.UserRole + 50)
ROLE_HAS_VISIBLE_DESC = int(QtCore.Qt.UserRole + 51)
ROLE_IS_DIR = int(QtCore.Qt.UserRole + 2)


class TreeFilterProxyModel(QtCore.QSortFilterProxyModel):
    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.setFilterCaseSensitivity(QtCore.Qt.CaseInsensitive)

        self._hide_excluded = True
        self._hide_empty_dirs = True

    def set_hide_excluded(self, hide: bool) -> None:
        self._hide_excluded = bool(hide)
        self.invalidateFilter()

    def set_hide_empty_dirs(self, hide: bool) -> None:
        self._hide_empty_dirs = bool(hide)
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QtCore.QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return True

        idx = model.index(source_row, 0, source_parent)
        if not idx.isValid():
            return False

        is_dir = bool(model.data(idx, ROLE_IS_DIR) or False)
        is_excluded = bool(model.data(idx, ROLE_EXCLUDED) or False)

        # 1) esconder excluídos
        if self._hide_excluded and is_excluded:
            return False

        # 2) esconder dirs vazios (mesmo quando mostrando excluídos)
        # "vazio" = não tem descendente visível (não-excluído).
        if is_dir and self._hide_empty_dirs:
            has_visible = bool(model.data(idx, ROLE_HAS_VISIBLE_DESC) or False)
            # diretório sem descendente visível e também ele mesmo excluído => some
            # (se ele não for excluído mas não tem filhos visíveis, você pode querer esconder também;
            # aqui escondemos de qualquer forma se não tem visible desc)
            if not has_visible:
                return False

        # 3) filtro por texto
        patt = self.filterRegularExpression().pattern()
        if not patt:
            return True

        text = str(model.data(idx, QtCore.Qt.DisplayRole) or "")
        if self.filterRegularExpression().match(text).hasMatch():
            return True

        # 4) mantém pai se qualquer filho passar
        for i in range(model.rowCount(idx)):
            if self.filterAcceptsRow(i, idx):
                return True

        return False
