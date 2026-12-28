# calibre-epub2kfx

把一本或多本无 DRM 的可重排 EPUB 文字书转换为 KFX。默认在本机用 Python 生成，保留源文件。也可以选用 Calibre 的 KFX Output 插件。

## 快速开始

在项目目录打开终端，建议使用 Python 3.11。

```powershell
python -m pip install -r requirements.txt
python convert.py "D:\书籍\选集.epub" -o "D:\Kindle 书库"
```

输出为 `D:\Kindle 书库\选集.kfx`。省略 `-o` 时保存到当前目录。批量转换时把多个文件路径依次写在命令里。

```powershell
python convert.py "甲.epub" "乙.epub" --use-calibre false -o .\output\python
python convert.py "甲.epub" "乙.epub" --use-calibre true  -o .\output\calibre
```

| 参数 | 转换方式 | 适用场景 |
| --- | --- | --- |
| `false`（默认） | Python 与依赖包，直接写入 KFX | 不安装 Calibre、插件或 Kindle Previewer，优先保留文字、图片和链接 |
| `true` | 调用本机的 KFX Output 和 Kindle Previewer | 沿用 Calibre 转换流程，或对照复杂排版和 Kindle 实机效果 |

两种模式不会自动切换。输出目录不存在时自动创建。同名文件已存在时跳过，批量转换会继续。退出码 `0` 表示全部成功，`1` 表示至少一本失败或跳过，`2` 表示参数有误。

## 配置 Calibre 模式

仅使用 `true` 时，Python 入口只用标准库。安装 [Calibre](https://calibre-ebook.com/download_windows)，在「首选项 → 插件 → 获取新插件」中安装 [KFX Output](https://www.mobileread.com/forums/showthread.php?t=272407)，重启 Calibre，再安装 [Kindle Previewer](https://kdp.amazon.com/en_US/help/topic/G202131170)。在新终端里检查插件是否可用。

```powershell
calibre-debug -r "KFX Output" -- --help
```

找不到 `calibre-debug` 时，将 Calibre 的安装目录加入 PATH。插件的错误信息会直接显示在终端。

## 转换边界

- 仅处理 EPUB 文字书。漫画、固定版式、音视频和交互内容不在支持范围内。
- Python 模式依照 EPUB 阅读顺序解析 XHTML，优先读取 EPUB 3 导航，也支持 NCX。写入前比对去除空白及部分格式字符的文字、图片引用数、书内链接文字和目标。缺图、目标丢失或正文不一致时停止该书，避免保存残缺成品。
- Python 模式支持常用 CSS、JPEG、PNG 和基础表格。复杂 CSS、嵌入字体和表格布局可能变化。复杂 SVG、MathML 或不规范的 XHTML 可能导致转换失败，可另选 Calibre 模式测试。
- 程序只做转换。已有的 `epub:type="noteref"` 和 `footnote` 用于识别注释，不会自动补回链、修订目录层级或统一字号。表格可能超出脚注弹窗的显示范围，实际效果取决于设备与固件。

## 测试与来源

```powershell
python -m unittest discover -s test -v
```

测试使用临时 EPUB，实际运行 Python 转换并模拟 Calibre 调用，无需安装桌面应用。随仓库提供的 [kfxgen 和 cssselect2 源码、版本及许可](vendor/README.md) 位于 `vendor/`。
