# 随仓库提供的源码

| 目录 | 上游版本 | 许可 |
| --- | --- | --- |
| [kfxgen](kfxgen/) | [jloutsch/kfxgen · cbdec7b](https://github.com/jloutsch/kfxgen/tree/cbdec7b720eb8de40f3031b22621f74677a0476b) 的 Python 模块子集 | [GPL v3](kfxgen/LICENSE) · [版权声明](kfxgen/NOTICE) |
| [cssselect2](cssselect2/) | [Kozea/cssselect2 · 0.8.0](https://github.com/Kozea/cssselect2/tree/0.8.0) | [BSD 3-Clause](cssselect2/LICENSE) |

kfxgen 内含源自 John Howell 的 KFX 插件的 [kfxlib_minimal](kfxgen/kfxlib_minimal/README.md)。本项目直接使用其内容提取和 KFX 写入功能。上游模块包含供插件环境使用的其他函数，独立转换路径不调用 Calibre 或 Qt。

2026-12-28 的本地改动

- 增加包入口，使用本地命名空间加载模块。
- `kfxgen/kfxlib_minimal/utilities.py` 改用标准库临时目录，不探测 Calibre。
- `kfxgen/native_generator.py` 按每段链接的原始标记判断脚注，避免普通链接共享同一目标时变成脚注。行内样式继承段落缩进和对齐。生成器元数据标为 kfxgen 和上游提交短号。
