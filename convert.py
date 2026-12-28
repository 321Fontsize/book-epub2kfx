"""将一本或多本 EPUB 文字书转换为 KFX。"""

import argparse
import sys
from pathlib import Path

from converter import convert_to_kfx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("books", nargs="+", type=Path, metavar="EPUB", help="一个或多个 EPUB 文件")
    parser.add_argument(
        "-o", "--output", type=Path, default=Path.cwd(), metavar="DIR",
        help="输出目录（默认当前目录）",
    )
    parser.add_argument(
        "--use-calibre", choices=("true", "false"), default="false", type=str.lower,
        help="true 调用 Calibre 和 Kindle Previewer，false 使用独立 Python 模式（默认）",
    )
    args = parser.parse_args(argv)
    use_calibre = args.use_calibre == "true"
    print("转换模式", "Calibre" if use_calibre else "Python", flush=True)

    total = len(args.books)
    failed = 0
    for index, book in enumerate(args.books, 1):
        print(f"[{index}/{total}] {book}", flush=True)
        try:
            target = convert_to_kfx(book, args.output, use_calibre=use_calibre)
        except Exception as exc:  # 每本书独立失败，Ctrl+C 仍能终止整批转换。
            failed += 1
            print(f"未转换 {book.name}，{exc}", file=sys.stderr)
        else:
            print(f"已保存 {target}", flush=True)

    print(f"共 {total} 本，成功 {total - failed} 本，未转换 {failed} 本。")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
