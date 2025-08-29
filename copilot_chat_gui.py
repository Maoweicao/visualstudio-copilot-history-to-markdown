#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Copilot/VS .vs 日志提取 GUI

功能：
- 扫描选定根目录下的 .vs/**/copilot-chat/** 目录中以 GUID 命名的文件
- 通过 text_tools 的修复+格式化，生成可读 Markdown，按创建日期归档到输出目录的子文件夹
- 按需将所有生成的 Markdown 聚合为一个总文档（aggregate_markdown）
- 支持按文件创建日期筛选（开始/结束日期）

依赖：PyQt5（pip install PyQt5）
"""

from __future__ import annotations

import os
import re
import sys
from datetime import datetime, date
from typing import List, Tuple

try:
    from PyQt5.QtWidgets import (
        QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
        QTextEdit, QCheckBox, QComboBox, QFileDialog, QMessageBox, QGroupBox, QFormLayout,
        QProgressBar, QDateEdit
    )
    from PyQt5.QtCore import QThread, pyqtSignal, QDate
except ImportError:
    print("[ERROR] 未安装 PyQt5, 请先执行: pip install PyQt5")
    sys.exit(1)

# 将当前脚本目录加入 sys.path 以便导入本地模块
CURRENT_DIR = os.path.abspath(os.path.dirname(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

import text_tools  # noqa: E402
import aggregate_markdown  # noqa: E402


GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def find_copilot_guid_files(root: str) -> List[str]:
    """在 root 下寻找 .vs/**/*copilot*/* 目录中的 GUID 命名文件。"""
    root = os.path.abspath(root)
    hits: List[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        # 仅深入 .vs 目录；若当前层不是 .vs 且路径中不含 ".vs"，可以跳过一部分层级以提速
        if os.path.basename(dirpath).lower() == '.git':
            continue
        # 仅当路径包含 .vs 时继续
        if f"{os.sep}.vs{os.sep}" not in (dirpath + os.sep).lower() and os.path.basename(dirpath).lower() != '.vs':
            # 但允许进入到 .vs 之前的层级
            pass
        # 只对包含 copilot 的路径进一步匹配文件
        path_lower = dirpath.lower()
        if 'copilot' not in path_lower:
            continue
        for fn in filenames:
            name, _ext = os.path.splitext(fn)
            if GUID_RE.match(name):
                hits.append(os.path.join(dirpath, fn))
    return hits


def file_ctime_date(p: str) -> date:
    try:
        ts = os.path.getctime(p)
    except Exception:
        ts = os.path.getmtime(p)
    return datetime.fromtimestamp(ts).date()


def ensure_dir(p: str) -> None:
    os.makedirs(p, exist_ok=True)


def make_output_md_path(base_dir: str, file_date: date, guid: str) -> str:
    subdir = os.path.join(base_dir, file_date.strftime("%Y-%m-%d"))
    ensure_dir(subdir)
    return os.path.join(subdir, f"{guid}.md")


def build_md_from_formatted(formatted_text: str, src_path: str, d: date) -> str:
    """为格式化文本加上简单的 Markdown 头信息。"""
    header = [
        f"# 会话记录 {d.strftime('%Y-%m-%d')}",
        "",
        f"- Source: `{src_path}`",
        f"- CreatedDate: {d.strftime('%Y-%m-%d')}",
        "",
        "---",
        "",
    ]
    return "\n".join(header) + formatted_text.rstrip() + "\n"


class WorkerThread(QThread):
    log = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)  # done, total, current
    done = pyqtSignal(bool, str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            ok, msg = self.fn(self.log, self.progress, *self.args, **self.kwargs)
            self.done.emit(ok, msg)
        except Exception as e:
            self.done.emit(False, f"异常: {e}")


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Copilot/VS .vs 提取与聚合')
        self.resize(960, 720)
        self._thread: WorkerThread | None = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # 根路径 + 输出路径
        path_box = QHBoxLayout()
        path_box.addWidget(QLabel('根路径:'))
        self.root_edit = QLineEdit('')
        btn_browse = QPushButton('浏览…')
        btn_browse.clicked.connect(self._choose_root)
        path_box.addWidget(self.root_edit, 1)
        path_box.addWidget(btn_browse)
        layout.addLayout(path_box)

        out_box = QHBoxLayout()
        out_box.addWidget(QLabel('输出目录:'))
        self.out_edit = QLineEdit('')
        btn_out = QPushButton('选择…')
        btn_out.clicked.connect(self._choose_out)
        out_box.addWidget(self.out_edit, 1)
        out_box.addWidget(btn_out)
        layout.addLayout(out_box)

        # 选择聚合输出文件名
        agg_box = QHBoxLayout()
        agg_box.addWidget(QLabel('聚合输出(文件):'))
        self.agg_file_edit = QLineEdit('AGGREGATED.md')
        agg_box.addWidget(self.agg_file_edit, 1)
        layout.addLayout(agg_box)

        # 选项
        opt_group = QGroupBox('选项')
        opt_form = QFormLayout()
        self.prefer_combo = QComboBox(); self.prefer_combo.addItems(['utf8', 'gbk'])
        self.filter_chk = QCheckBox('过滤不可读字符 (-F)')
        self.sort_combo = QComboBox(); self.sort_combo.addItems(['name', 'mtime'])
        opt_form.addRow(QLabel('编码偏好:'), self.prefer_combo)
        opt_form.addRow(self.filter_chk, QLabel(''))
        opt_form.addRow(QLabel('聚合排序:'), self.sort_combo)
        opt_group.setLayout(opt_form)
        layout.addWidget(opt_group)

        # 日期范围
        date_group = QGroupBox('文件创建日期范围')
        date_form = QFormLayout()
        self.start_date = QDateEdit(); self.start_date.setCalendarPopup(True)
        self.end_date = QDateEdit(); self.end_date.setCalendarPopup(True)
        today = QDate.currentDate()
        self.end_date.setDate(today)
        self.start_date.setDate(today.addMonths(-1))
        date_form.addRow(QLabel('开始日期:'), self.start_date)
        date_form.addRow(QLabel('结束日期:'), self.end_date)
        date_group.setLayout(date_form)
        layout.addWidget(date_group)

        # 按钮
        btn_box = QHBoxLayout()
        self.btn_scan = QPushButton('扫描并转换')
        self.btn_scan.clicked.connect(self._run_scan_convert)
        self.btn_agg = QPushButton('聚合 Markdown')
        self.btn_agg.clicked.connect(self._run_aggregate)
        self.btn_all = QPushButton('一键处理')
        self.btn_all.clicked.connect(self._run_all)
        btn_box.addWidget(self.btn_scan)
        btn_box.addWidget(self.btn_agg)
        btn_box.addWidget(self.btn_all)
        layout.addLayout(btn_box)

        # 进度
        prog_box = QHBoxLayout()
        self.prog = QProgressBar(); self.prog.setRange(0, 100)
        self.prog_label = QLabel('0/0')
        prog_box.addWidget(QLabel('进度:'))
        prog_box.addWidget(self.prog, 1)
        prog_box.addWidget(self.prog_label)
        layout.addLayout(prog_box)

        # 日志
        self.log = QTextEdit(); self.log.setReadOnly(True)
        layout.addWidget(self.log, 1)

        self.setLayout(layout)

    # UI helpers
    def _append_log(self, s: str):
        if not s.endswith('\n'):
            s += '\n'
        self.log.moveCursor(self.log.textCursor().End)
        self.log.insertPlainText(s)
        self.log.moveCursor(self.log.textCursor().End)

    def _choose_root(self):
        d = QFileDialog.getExistingDirectory(self, '选择根目录', self.root_edit.text() or os.path.expanduser('~'))
        if d:
            self.root_edit.setText(d)

    def _choose_out(self):
        d = QFileDialog.getExistingDirectory(self, '选择输出目录', self.out_edit.text() or self.root_edit.text() or os.path.expanduser('~'))
        if d:
            self.out_edit.setText(d)

    def _set_busy(self, busy: bool):
        for b in (self.btn_scan, self.btn_agg, self.btn_all):
            b.setEnabled(not busy)

    # Actions
    def _run_scan_convert(self):
        root = self.root_edit.text().strip()
        out_dir = self.out_edit.text().strip()
        if not root or not os.path.exists(root):
            QMessageBox.warning(self, '提示', '请选择有效的根路径')
            return
        if not out_dir:
            QMessageBox.warning(self, '提示', '请选择输出目录')
            return
        args = dict(
            root=root,
            out_dir=out_dir,
            prefer=self.prefer_combo.currentText(),
            filt=self.filter_chk.isChecked(),
            start=self.start_date.date().toPyDate(),
            end=self.end_date.date().toPyDate(),
        )
        self._start_thread(self._task_scan_convert, **args)

    def _run_aggregate(self):
        out_dir = self.out_edit.text().strip()
        if not out_dir or not os.path.exists(out_dir):
            QMessageBox.warning(self, '提示', '请选择有效的输出目录')
            return
        agg_file = self.agg_file_edit.text().strip() or 'AGGREGATED.md'
        agg_path = agg_file if os.path.isabs(agg_file) else os.path.join(out_dir, agg_file)
        args = dict(
            out_dir=out_dir,
            agg_path=agg_path,
            sort_mode=self.sort_combo.currentText(),
        )
        self._start_thread(self._task_aggregate, **args)

    def _run_all(self):
        root = self.root_edit.text().strip()
        out_dir = self.out_edit.text().strip()
        if not root or not os.path.exists(root):
            QMessageBox.warning(self, '提示', '请选择有效的根路径')
            return
        if not out_dir:
            QMessageBox.warning(self, '提示', '请选择输出目录')
            return
        agg_file = self.agg_file_edit.text().strip() or 'AGGREGATED.md'
        agg_path = agg_file if os.path.isabs(agg_file) else os.path.join(out_dir, agg_file)
        args = dict(
            root=root,
            out_dir=out_dir,
            prefer=self.prefer_combo.currentText(),
            filt=self.filter_chk.isChecked(),
            start=self.start_date.date().toPyDate(),
            end=self.end_date.date().toPyDate(),
            agg_path=agg_path,
            sort_mode=self.sort_combo.currentText(),
        )
        self._start_thread(self._task_all, **args)

    def _start_thread(self, fn, **kwargs):
        if self._thread and self._thread.isRunning():
            QMessageBox.information(self, '提示', '任务进行中…')
            return
        self._set_busy(True)
        self.prog.setValue(0)
        self.prog_label.setText('0/0')
        th = WorkerThread(fn, **kwargs)
        th.log.connect(self._append_log)
        th.progress.connect(self._on_progress)
        th.done.connect(self._on_done)
        self._thread = th
        th.start()

    def _on_progress(self, done: int, total: int, current: str):
        self.prog_label.setText(f"{done}/{total}")
        self.prog.setValue(0 if total == 0 else int(done * 100 / total))

    def _on_done(self, ok: bool, msg: str):
        self._set_busy(False)
        self._append_log(msg)

    # ---------- Task impl ----------
    @staticmethod
    def _task_scan_convert(log_sig, prog_sig, *, root: str, out_dir: str, prefer: str, filt: bool, start: date, end: date) -> Tuple[bool, str]:
        hits = find_copilot_guid_files(root)
        # 日期过滤
        hits = [p for p in hits if start <= file_ctime_date(p) <= end]
        total = len(hits)
        if total == 0:
            return True, '未找到匹配的 GUID 文件'
        done = 0
        for path in hits:
            done += 1
            prog_sig.emit(done, total, path)
            log_sig.emit(f"处理: {path}")
            name = os.path.splitext(os.path.basename(path))[0]
            cdate = file_ctime_date(path)
            # 修复为文本
            with open(path, 'rb') as fr:
                raw = fr.read()
            fixed, _stats = text_tools.fix_mixed_utf8_gbk(raw, prefer=prefer)
            if filt:
                fixed, _removed = text_tools.filter_nonreadable(fixed, keep_newlines_tabs=True)
            # 格式化为可读结构
            stripped = text_tools.strip_noise(fixed)
            pairs = text_tools.parse_key_values(stripped)
            groups = text_tools.groups_by_file(pairs) if pairs else []
            formatted = text_tools.format_groups(groups) if groups else stripped
            # 包装为 Markdown
            md = build_md_from_formatted(formatted, path, cdate)
            out_md = make_output_md_path(out_dir, cdate, name)
            with open(out_md, 'w', encoding='utf-8', newline='\n') as fw:
                fw.write(md)
            log_sig.emit(f"-> {out_md}")
        return True, f"完成: {done}/{total} 个文件已转换"

    @staticmethod
    def _task_aggregate(log_sig, prog_sig, *, out_dir: str, agg_path: str, sort_mode: str) -> Tuple[bool, str]:
        try:
            ensure_dir(os.path.dirname(agg_path) or '.')
            out = aggregate_markdown.aggregate(out_dir, agg_path, sort_mode, None, None)
            return True, f"已聚合: {out}"
        except SystemExit as e:
            return False, str(e)
        except Exception as e:
            return False, f"聚合失败: {e}"

    @staticmethod
    def _task_all(log_sig, prog_sig, **kwargs) -> Tuple[bool, str]:
        ok, msg = MainWindow._task_scan_convert(log_sig, prog_sig,
                                                root=kwargs['root'], out_dir=kwargs['out_dir'],
                                                prefer=kwargs['prefer'], filt=kwargs['filt'],
                                                start=kwargs['start'], end=kwargs['end'])
        if not ok:
            return ok, msg
        ok2, msg2 = MainWindow._task_aggregate(log_sig, prog_sig,
                                               out_dir=kwargs['out_dir'], agg_path=kwargs['agg_path'],
                                               sort_mode=kwargs['sort_mode'])
        return ok2, msg + "\n" + msg2


def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
