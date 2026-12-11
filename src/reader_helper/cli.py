"""Command line interface for reader-helper."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from .config import Settings
from .pipeline import ArticleImportError, ImportResult, import_article
from .store import Store
from .watch import watch

EPILOG = """\
示例:
  rh https://example.com/article          抓取一篇文章并存成 EPUB
  rh --watch                              监听剪贴板，复制到链接即自动导入
  rh --list                               查看已导入的书
  rh --out ~/Desktop/微信读书 --title 书名   自定义输出目录与标题
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rh",
        description="把文章链接转成 EPUB，存进 iCloud 供微信读书导入朗读。",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("urls", nargs="*", help="要导入的文章链接")
    parser.add_argument(
        "--collection",
        metavar="URL",
        default=None,
        help="抓取一个目录页里的所有文章，合并成一本 md/epub",
    )
    parser.add_argument("-w", "--watch", action="store_true", help="监听剪贴板自动导入")
    parser.add_argument("--list", dest="list_books", action="store_true", help="列出已导入的书")
    parser.add_argument("--open", dest="open_dir", action="store_true", help="在 Finder 中打开输出目录")
    parser.add_argument("--out", type=Path, default=None, help="覆盖输出目录")
    parser.add_argument("--title", default=None, help="覆盖文章标题")
    parser.add_argument(
        "--render", action="store_true", help="强制用浏览器渲染（适合需要 JS 的站点）"
    )
    parser.add_argument(
        "--no-render", action="store_true", help="禁用浏览器兜底，只用 HTTP 抓取"
    )
    parser.add_argument(
        "--format",
        default=None,
        help="输出格式，逗号分隔：md / txt / epub / all（默认 md,txt）",
    )
    parser.add_argument("--no-images", action="store_true", help="不下载文章图片")
    parser.add_argument(
        "--image-width", type=int, default=None, help="图片最大宽度（像素），默认 1400"
    )
    parser.add_argument("--force", action="store_true", help="已导入过也重新生成")
    parser.add_argument("--dry-run", action="store_true", help="只抓取不写文件")
    parser.add_argument("--timeout", type=float, default=None, help="网络超时秒数")
    parser.add_argument(
        "--limit", type=int, default=None, help="合集模式下只抓前 N 篇（调试用）"
    )
    parser.add_argument("--interval", type=float, default=1.0, help="剪贴板轮询间隔秒数")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 输出结果")
    parser.add_argument("-q", "--quiet", action="store_true", help="只输出错误")
    return parser


def _parse_formats(value: str | None) -> list[str] | None:
    """Turn a --format string into a list of output formats."""
    if not value:
        return None
    parts = [part.strip().lower() for part in value.split(",") if part.strip()]
    if "all" in parts:
        return ["md", "txt", "epub"]
    valid = [part for part in parts if part in {"md", "txt", "epub"}]
    if not valid:
        raise SystemExit(f"无效的格式：{value}（可选 md / txt / epub / all）")
    return list(dict.fromkeys(valid))


def _settings_from_args(args: argparse.Namespace) -> Settings:
    settings = Settings.load()
    formats = _parse_formats(args.format)
    if formats:
        settings.formats = formats
    if args.out:
        settings.output_dir = Path(args.out).expanduser()
    if args.render:
        settings.force_render = True
        settings.render_fallback = True
    if args.no_render:
        settings.render_fallback = False
        settings.force_render = False
    if args.no_images:
        settings.keep_images = False
    if args.timeout:
        settings.request_timeout = args.timeout
    if args.image_width:
        settings.max_image_width = args.image_width
    return settings


def _report(result: ImportResult, quiet: bool) -> None:
    if quiet:
        return
    if result.skipped:
        print(f"· 跳过（已导入）：{result.title}")
        return
    print(f"✓ {result.title}")
    if result.markdown_path:
        print(f"  Markdown: {result.markdown_path}")
    if result.txt_path:
        print(f"  TXT     : {result.txt_path}")
    if result.epub_path:
        print(f"  EPUB    : {result.epub_path}")
    print(f"  字数 : {result.word_count}，图片 : {result.image_count}")


def _run_import(args: argparse.Namespace, settings: Settings) -> int:
    failures = 0
    results: list[ImportResult] = []
    for url in args.urls:
        try:
            result = import_article(
                url,
                settings,
                force=args.force,
                dry_run=args.dry_run,
                title_override=args.title,
                progress=None if (args.quiet or args.as_json) else _progress,
            )
        except ArticleImportError as exc:
            failures += 1
            print(f"✗ {url}: {exc}", file=sys.stderr)
            continue
        results.append(result)
        _report(result, args.quiet or args.as_json)

    if args.as_json:
        print(
            json.dumps(
                [
                    {
                        "url": r.url,
                        "title": r.title,
                        "markdown": str(r.markdown_path) if r.markdown_path else "",
                        "txt": str(r.txt_path) if r.txt_path else "",
                        "epub": str(r.epub_path) if r.epub_path else "",
                        "word_count": r.word_count,
                        "image_count": r.image_count,
                        "skipped": r.skipped,
                    }
                    for r in results
                ],
                ensure_ascii=False,
                indent=2,
            )
        )
    elif results and not args.quiet:
        print()
        if any(r.txt_path for r in results):
            print("下一步：iPhone / iPad 上打开微信读书 → 书架 → 右上角 + → 导入 → 选 iCloud Drive 里的同名 .txt")
        elif any(r.epub_path for r in results):
            print("下一步：iPhone / iPad 上打开微信读书 → 书架 → 右上角 + → 导入 → 选 iCloud Drive 里的同名 .epub")
    return 1 if failures else 0


def _progress(message: str) -> None:
    print(f"  … {message}")


def _run_list(args: argparse.Namespace, settings: Settings) -> int:
    store = Store(settings.output_dir).load()
    if not store.entries:
        print(f"还没有导入任何文章。输出目录：{settings.output_dir}")
        return 0
    if args.as_json:
        print(json.dumps([entry.__dict__ for entry in store.entries], ensure_ascii=False, indent=2))
        return 0
    print(f"输出目录：{settings.output_dir}\n")
    for entry in store.entries:
        print(f"· {entry.title}")
        files = [
            ("Markdown", entry.markdown),
            ("TXT", entry.txt),
            ("EPUB", entry.epub),
        ]
        for label, name in files:
            if name:
                print(f"  {label:8s}: {name}")
        if entry.author:
            print(f"  作者: {entry.author}")
        if entry.date:
            print(f"  日期: {entry.date}")
        print(f"  字数: {entry.word_count}  图片: {entry.image_count}  导入于: {entry.imported_at}")
        print()
    return 0


def _run_open(args: argparse.Namespace, settings: Settings) -> int:
    target = settings.output_dir
    if not target.is_dir():
        print(f"目录不存在：{target}", file=sys.stderr)
        return 1
    subprocess.run(["open", str(target)], check=False)
    return 0


def _run_watch(args: argparse.Namespace, settings: Settings) -> int:
    print(f"监听剪贴板中，复制文章链接即可自动导入（Ctrl+C 退出）。输出目录：{settings.output_dir}")

    def _on_result(result: ImportResult) -> None:
        if result.skipped:
            print(f"· 跳过（已导入）：{result.title}")
        else:
            target = result.markdown_path or result.txt_path or result.epub_path
            print(f"✓ {result.title}  →  {target}")

    def _on_error(url: str, exc: Exception) -> None:
        print(f"✗ {url}: {exc}", file=sys.stderr)

    try:
        watch(
            settings,
            interval=args.interval,
            force=args.force,
            on_result=_on_result,
            on_error=_on_error,
        )
    except KeyboardInterrupt:
        print("\n已退出。")
    return 0



def _run_collection(args: argparse.Namespace, settings: Settings) -> int:
    """Fetch every article of an index page and assemble one book."""
    from .book import Book
    from .collect import (
        collect_articles,
        download_chapter_images,
        fetch_outline,
        prune_images,
        write_book,
    )
    from .store import safe_stem

    def notify(message: str) -> None:
        if not args.quiet:
            print(message)

    try:
        outline = fetch_outline(args.collection, settings, notify=notify)
    except RuntimeError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1

    notify(
        f"目录：{outline.title}\n"
        f"共 {len(outline.entries)} 篇，分 {len(outline.groups)} 期"
    )

    # The cache stays out of iCloud: it is large, regenerable, and would
    # otherwise be synced on every run.
    cache_root = Path(
        os.environ.get("READER_HELPER_CACHE", Path.home() / ".cache" / "reader-helper")
    )
    cache_dir = cache_root / "collections" / hashlib.sha1(
        args.collection.encode("utf-8")
    ).hexdigest()[:12]
    try:
        chapters, fetched, cached, failed = collect_articles(
            outline,
            settings,
            cache_dir=cache_dir,
            progress=notify,
            limit=args.limit,
        )
    except KeyboardInterrupt:
        print("\n已中断。已抓取的文章保存在缓存中，重新运行可以继续。", file=sys.stderr)
        return 1

    if not chapters:
        print("✗ 没有抓到任何文章", file=sys.stderr)
        return 1

    notify(f"\n抓取完成：新抓 {fetched}，命中缓存 {cached}，失败 {len(failed)}")
    if failed:
        preview = "、".join(failed[:5])
        print(f"  失败：{preview}{'…' if len(failed) > 5 else ''}", file=sys.stderr)

    image_count = 0
    images_dir = settings.output_dir / "images"
    if settings.keep_images:
        notify("下载图片…")
        image_count, used_images = download_chapter_images(chapters, images_dir, settings)
        stale = prune_images(images_dir, used_images)
        notify(f"  图片 {image_count} 张" + (f"（清理 {stale} 张旧图）" if stale else ""))

    book = Book(
        title=outline.title,
        source_url=args.collection,
        chapters=chapters,
    )
    formats = args.format.split(",") if args.format else ["md", "epub"]
    formats = [f.strip().lower() for f in formats if f.strip().lower() in {"md", "txt", "epub"}]
    if not formats:
        formats = ["md", "epub"]

    stem = safe_stem(outline.title)
    markdown_path, epub_path = write_book(
        book,
        settings.output_dir,
        formats=formats,
        stem=stem,
        settings=settings,
        progress=notify,
        images_dir=settings.output_dir / "images",
    )

    print(f"✓ {book.title}")
    if markdown_path:
        print(f"  Markdown: {markdown_path}")
    if epub_path:
        print(f"  EPUB    : {epub_path}")
    print(f"  篇数 : {len(chapters)}，图片 : {image_count}")
    print()
    print("下一步：iPhone / iPad 上打开微信读书 → 书架 → 右上角 + → 导入 → 选 iCloud Drive 里的同名 .epub")
    return 0


def main(argv: list[str] | None = None) -> int:
    # The watcher runs for hours; make sure progress shows up immediately even
    # when stdout is a pipe rather than a terminal.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(line_buffering=True)
        except (AttributeError, ValueError):
            pass

    parser = build_parser()
    args = parser.parse_args(argv)
    settings = _settings_from_args(args)

    if args.collection:
        return _run_collection(args, settings)
    if args.list_books:
        return _run_list(args, settings)
    if args.open_dir:
        return _run_open(args, settings)
    if args.watch:
        return _run_watch(args, settings)
    if args.urls:
        return _run_import(args, settings)

    parser.print_help()
    return 0
