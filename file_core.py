"""Preview and copy local files without overwriting existing files."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import stat
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


@dataclass
class CopyPlan:
    source: Path
    destination: Path
    files: list[Path]
    skipped_links: int
    errors: list[str]


@dataclass
class CopyResult:
    copied: int
    existing: int
    errors: list[str]


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def folder(path):
    info = path.lstat()
    if is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError(f'通常のフォルダーを選択してください。\n{path}')
    return path.resolve(strict=True)


def make_plan(source, destination):
    source = folder(Path(source))
    destination = folder(Path(destination))
    if source == destination or source in destination.parents or destination in source.parents:
        raise ValueError('コピー元・コピー先には、互いに含まれない別々のフォルダーを選択してください。')

    plan = CopyPlan(source, destination, [], 0, [])

    def plain_entry(entry, directory):
        try:
            info = entry.lstat()
        except OSError as exc:
            plan.errors.append(str(exc))
            return False
        if is_link(info):
            plan.skipped_links += 1
            return False
        return (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)

    for current, directories, files in os.walk(source, onerror=lambda exc: plan.errors.append(str(exc))):
        directory = Path(current)
        directories[:] = sorted(name for name in directories if plain_entry(directory / name, True))
        plan.files.extend((directory / name).relative_to(source) for name in sorted(files)
                          if plain_entry(directory / name, False))
    return plan


def checked_parent(root, relative, *, create=False):
    current = root
    for part in relative.parts:
        if part == '..':
            raise ValueError('フォルダーの外にあるパスです。')
        current /= part
        if create:
            try:
                current.mkdir()
            except FileExistsError:
                pass
        info = current.lstat()
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError(f'リンクまたは通常のフォルダーではないため処理できません。\n{current}')
    return current


def copy_one(plan, relative):
    source = checked_parent(plan.source, relative.parent) / relative.name
    info = source.lstat()
    if is_link(info) or not stat.S_ISREG(info.st_mode):
        raise ValueError('通常のファイルではありません。')
    destination = checked_parent(plan.destination, relative.parent, create=True) / relative.name
    written = None
    try:
        with source.open('rb') as reader:
            with destination.open('xb') as writer:
                written = os.fstat(writer.fileno())
                shutil.copyfileobj(reader, writer)
    except BaseException:
        if written is not None:
            try:
                if os.path.samestat(destination.lstat(), written):
                    destination.unlink()
            except OSError:
                pass
        raise


def run_copy(plan):
    if folder(plan.source) != plan.source or folder(plan.destination) != plan.destination:
        raise ValueError('コピー元・コピー先のフォルダーが変更されました。')
    result = CopyResult(0, 0, [])
    for relative in plan.files:
        try:
            copy_one(plan, relative)
        except FileExistsError:
            result.existing += 1
        except (OSError, ValueError) as exc:
            result.errors.append(f'{relative}\n{exc}')
        else:
            result.copied += 1
    return result


def main():
    root = tk.Tk()
    root.title('File Core')
    root.geometry('780x520')
    root.minsize(520, 370)
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill='both', expand=True)
    frame.columnconfigure(1, weight=1)
    frame.rowconfigure(4, weight=1)
    executor = ThreadPoolExecutor(max_workers=1)
    source = tk.StringVar(root)
    destination = tk.StringVar(root)
    status = tk.StringVar(root, value='コピー元とコピー先を選択してください。')
    plan = None
    picking = []
    running = False

    def display(lines):
        preview.configure(state='normal')
        preview.delete('1.0', 'end')
        preview.insert('1.0', '\n'.join(lines))
        preview.configure(state='disabled')

    def pick(value):
        nonlocal plan
        selected = filedialog.askdirectory(parent=root, mustexist=True)
        if selected:
            value.set(selected)
            plan = None
            copy_button.configure(state='disabled')
            display([])
            status.set('フォルダーを選び直しました。プレビューを押してください。')

    def refresh_controls():
        for button in [*picking, preview_button]:
            button.configure(state='disabled' if running else 'normal')
        copy_button.configure(state='normal' if not running and plan and plan.files else 'disabled')

    def run(work, finish, message):
        nonlocal running
        running = True
        refresh_controls()
        status.set(message)
        future = executor.submit(work)

        def check():
            nonlocal running
            if not future.done():
                root.after(80, check)
                return
            running = False
            try:
                finish(future.result())
            except (OSError, ValueError) as exc:
                status.set('処理できませんでした。')
                messagebox.showerror('File Core', str(exc), parent=root)
            finally:
                refresh_controls()

        root.after(80, check)

    def show_plan(result):
        nonlocal plan
        plan = result
        status.set(f'対象 {len(plan.files)} 件　リンク除外 {plan.skipped_links} 件　読み取りエラー {len(plan.errors)} 件')
        lines = [str(file) for file in plan.files[:1000]]
        if len(plan.files) > 1000:
            lines.append(f'ほか {len(plan.files) - 1000} 件')
        lines.extend(plan.errors)
        display(lines)

    def scan():
        nonlocal plan
        if not source.get() or not destination.get():
            status.set('コピー元とコピー先を選択してください。')
            return
        plan = None
        display([])
        origins = (source.get(), destination.get())
        run(lambda: make_plan(*origins), show_plan, 'ファイルを確認しています。')

    def show_result(result):
        status.set(f'コピー {result.copied} 件　既存のためスキップ {result.existing} 件　失敗 {len(result.errors)} 件')
        if result.errors:
            display(result.errors)

    def start_copy():
        chosen = plan
        if chosen and messagebox.askyesno('File Core', f'{len(chosen.files)} 件をコピーしますか？', parent=root):
            run(lambda: run_copy(chosen), show_result, 'コピーしています。')

    def close():
        if running:
            status.set('処理が終了してから閉じてください。')
            return
        executor.shutdown(wait=False)
        root.destroy()

    for row, (label, value) in enumerate((('コピー元', source), ('コピー先', destination))):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', pady=4)
        ttk.Entry(frame, textvariable=value, state='readonly').grid(row=row, column=1, padx=8, sticky='ew')
        button = ttk.Button(frame, text='選択', command=lambda selected=value: pick(selected))
        button.grid(row=row, column=2)
        picking.append(button)
    preview_button = ttk.Button(frame, text='プレビュー', command=scan)
    preview_button.grid(row=2, column=1, sticky='w', padx=8, pady=(10, 4))
    copy_button = ttk.Button(frame, text='コピーする', command=start_copy)
    copy_button.grid(row=2, column=2, pady=(10, 4))
    ttk.Label(frame, textvariable=status).grid(row=3, column=0, columnspan=3, sticky='w', pady=8)
    preview = tk.Text(frame, wrap='word', state='disabled')
    preview.grid(row=4, column=0, columnspan=3, sticky='nsew')
    scrollbar = ttk.Scrollbar(frame, orient='vertical', command=preview.yview)
    scrollbar.grid(row=4, column=3, sticky='ns')
    preview.configure(yscrollcommand=scrollbar.set)
    refresh_controls()
    root.protocol('WM_DELETE_WINDOW', close)
    root.mainloop()


if __name__ == '__main__':
    main()
