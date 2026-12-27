from __future__ import annotations

# pyright: reportAttributeAccessIssue=false
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, cast

from PySide6 import QtCore, QtGui, QtWidgets

from ctxsnap.constants import DEFAULT_TAGS
from ctxsnap.core.logging import get_logger
from ctxsnap.i18n import tr
from ctxsnap.utils import safe_parse_datetime

LOGGER = get_logger()


class MainWindowListViewSection:
    def _build_tag_menu(self) -> None:
        parent_widget = cast(QtWidgets.QWidget, self)
        parent_obj = cast(QtCore.QObject, self)
        menu = QtWidgets.QMenu(parent_widget)
        clear_action = QtGui.QAction(tr("All tags"), parent_obj)
        clear_action.triggered.connect(self._clear_tag_filter)
        menu.addAction(clear_action)
        menu.addSeparator()
        tags = self.settings.get("tags", DEFAULT_TAGS)
        self.selected_tags.intersection_update(tags)
        for tag in tags:
            action = QtGui.QAction(str(tag).replace("&", "&&"), parent_obj)
            action.setData(tag)
            action.setCheckable(True)
            action.setChecked(tag in self.selected_tags)
            action.triggered.connect(self._toggle_tag_filter)
            menu.addAction(action)
        self.tag_filter_btn.setMenu(menu)
        self._update_tag_button()

    def _update_tag_button(self) -> None:
        count = len(self.selected_tags)
        self.tag_filter_btn.setText(f"{tr('Tags')} ({count})" if count else tr("Tags"))

    def _toggle_tag_filter(self) -> None:
        action = self.sender()
        if isinstance(action, QtGui.QAction):
            tag = str(action.data())
            if action.isChecked():
                self.selected_tags.add(tag)
            else:
                self.selected_tags.discard(tag)
        self._update_tag_button()
        self._reset_pagination_and_refresh()

    def _clear_tag_filter(self) -> None:
        self.selected_tags.clear()
        self._build_tag_menu()
        self._reset_pagination_and_refresh()

    # ----- index helpers -----
    def _clear_search(self) -> None:
        self.search.clear()

    def _reset_pagination_and_refresh(self) -> None:
        self._current_page = 1
        self.refresh_list(reset_page=False)

    def _update_pagination_controls(self) -> None:
        self.page_prev_btn.setEnabled(self._current_page > 1)
        self.page_next_btn.setEnabled(self._current_page < self._total_pages)
        self.page_label.setText(f"{self._current_page} / {self._total_pages}")
        paged = self._total_pages > 1
        for widget in (self.page_prev_btn, self.page_label, self.page_next_btn):
            widget.setVisible(paged)

    def _prev_page(self) -> None:
        if self._current_page > 1:
            self._current_page -= 1
            self.refresh_list(reset_page=False)

    def _next_page(self) -> None:
        if self._current_page < self._total_pages:
            self._current_page += 1
            self.refresh_list(reset_page=False)

    def refresh_list(self, *, reset_page: bool = False) -> None:
        query_raw = self.search.text().strip()
        field_query_enabled = bool(
            self.settings.get("dev_flags", {}).get("advanced_search_enabled", False)
            and self.settings.get("search", {}).get("enable_field_query", True)
        )
        parsed_query = self.search_service.parse(
            query_raw, field_enabled=field_query_enabled
        )
        if field_query_enabled and parsed_query.fields:
            LOGGER.info("search_field_query query=%s", query_raw)
        pinned_only = (
            bool(self.pinned_only.isChecked())
            if hasattr(self, "pinned_only")
            else False
        )
        show_archived = (
            bool(self.show_archived.isChecked())
            if hasattr(self, "show_archived")
            else False
        )

        items = list(self.index.get("snapshots", []))
        view_items: List[Dict[str, Any]] = []

        sort_mode = (
            self.sort_combo.currentData() if hasattr(self, "sort_combo") else "newest"
        )

        if sort_mode == "pinned":
            # Stable two-pass sort: newest first inside each group.
            items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
            items.sort(key=lambda x: not bool(x.get("pinned", False)))
        elif sort_mode == "oldest":
            items.sort(key=lambda x: x.get("created_at", ""))
        elif sort_mode == "title":
            items.sort(
                key=lambda x: (x.get("title", "").lower(), x.get("created_at", ""))
            )
        else:  # newest or default
            items.sort(key=lambda x: x.get("created_at", ""), reverse=True)

        days_filter = (
            self.days_filter.currentData() if hasattr(self, "days_filter") else "all"
        )
        now = datetime.now()
        day_cutoff = None
        # Logic based on "1", "3", "7", "30", "all"
        if days_filter and days_filter != "all":
            try:
                days = int(days_filter)
                day_cutoff = now - timedelta(days=days)
            except Exception:
                day_cutoff = None

        for it in items:
            tags = it.get("tags", []) or []
            if self.selected_tags and not self.selected_tags.intersection(tags):
                continue
            if bool(it.get("archived", False)) and not show_archived:
                continue
            if query_raw:
                if not self.search_service.matches_item(
                    it,
                    parsed_query,
                    load_snapshot=self.load_snapshot,
                ):
                    continue

            if pinned_only and not bool(it.get("pinned", False)):
                continue

            if day_cutoff:
                created_at = safe_parse_datetime(it.get("created_at", ""))
                if created_at and created_at < day_cutoff:
                    continue

            view_items.append(it)
        page_size = max(1, int(self.settings.get("list_page_size", 200)))
        total = len(view_items)
        self._total_pages = max(1, (total + page_size - 1) // page_size)
        if reset_page:
            self._current_page = 1
        if self._current_page > self._total_pages:
            self._current_page = self._total_pages
        start = (self._current_page - 1) * page_size
        end = start + page_size
        previous_id = self.selected_id()
        page_items = view_items[start:end]
        self.list_model.set_items(page_items)
        total_all = len(self.index.get("snapshots", []))
        key = "Snapshot count" if total == total_all else "Filtered count"
        self.result_label.setText(tr(key).format(count=total, total=total_all))
        self._update_pagination_controls()

        if page_items:
            self.list_stack.setCurrentWidget(self.listw)
            row = max(0, self.list_model.row_for_id(previous_id or ""))
            self.listw.setCurrentIndex(self.list_model.index(row, 0))
        else:
            self._update_empty_state()
            self.list_stack.setCurrentWidget(self.empty_state)
            self.on_select(QtCore.QModelIndex(), QtCore.QModelIndex())

    def select_snapshot(self, sid: str) -> None:
        row = self.list_model.row_for_id(sid)
        if row >= 0:
            self.listw.setCurrentIndex(self.list_model.index(row, 0))

    def selected_id(self) -> Optional[str]:
        idx = self.listw.currentIndex()
        if not idx.isValid():
            return None
        sid = self.list_model.id_for_index(idx)
        if not sid:
            return None
        return sid
