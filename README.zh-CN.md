# CAD Workbench

[English](README.md) · **简体中文** · [MIT 许可证](LICENSE)

用一份 JSON 描述板件尺寸和孔位，同时生成 DXF 俯视图和 STEP 实体。你可以在命令行检查孔边净距、对照明细表清点装配图中的零件，或计算两个实体之间的间隙和重叠体积。所有命令都直接处理本地文件，无需启动 CAD 软件。

![160 × 90 × 12 毫米五孔板。左侧为带尺寸标注的 DXF 俯视图，右侧为 STEP 实体投影。四角孔直径 8 毫米，中心孔直径 20 毫米。](docs/images/plate.png)

[输入参数](examples/plate.json) · [DXF 图纸](examples/plate.dxf) · [STEP 实体](examples/plate.step) · [原始 SVG 预览](examples/plate.svg)

上图按示例 DXF 和 STEP 文件回读的几何数据绘制。尺寸、中心标记和材质效果用于说明，实际导出的 DXF 包含一条闭合板框和五个圆。

## 从一块五孔板开始

下载源码或克隆仓库，在项目根目录打开终端。以下示例使用 Python 3.12 和虚拟环境。如果 Windows 上的 `python` 命令不可用，第一步可以改用 `py -3.12`。

```sh
python -m venv .venv
```

PowerShell 下执行 `.\.venv\Scripts\Activate.ps1`，Bash 下执行 `source .venv/bin/activate`。激活虚拟环境后，从当前项目安装。

```sh
python -m pip install .
cad-workbench doctor
cad-workbench plate examples/plate.json demo.dxf
cad-workbench inspect demo.dxf
cad-workbench render demo.dxf demo.svg
```

用浏览器打开 `demo.svg` 即可查看板件。生成结果中，孔边到板边的最小净距为 **11 mm**，两孔边缘之间的最小净距为 **52 mm**。检查结果应有 1 条闭合多段线（`LWPOLYLINE`）和 5 个圆（`CIRCLE`）。再次运行时请换一个新文件名，输出目录需要提前建好。

如果需要三维实体和装配干涉检查，在同一虚拟环境中安装 STEP 扩展。

```sh
python -m pip install ".[step]"
cad-workbench plate examples/plate.json solid.dxf --step solid.step
cad-workbench interference examples/assembly.json
```

程序会回读 STEP，核对实体有效性和体积。示例板的实体体积约为 **166,617.35 mm³**。装配示例引用仓库随附的 [plate.step](examples/plate.step)，不依赖上一步生成的文件。

## 把上板下移 4 mm，会发生什么？

![沿中心孔剖切后的局部示意。上板沿 Z 轴平移 15 毫米时保留 3 毫米间隙，平移 11 毫米时重叠 1 毫米。](docs/images/clearance.png)

两块板各厚 12 mm。下面两份装配文件只改了上板的 Z 向位移。图中展示经过中心孔的局部剖面，重叠体积按两个完整实体计算。

| 输入文件 | 上板 Z 向位移 | 检查结果 | 退出码 |
| --- | ---: | --- | ---: |
| [assembly.json](examples/assembly.json) | 15 mm | `separate`，间隙 3 mm | 0 |
| [overlap.json](examples/overlap.json) | 11 mm | `overlap`，重叠体积 13,884.78 mm³ | 2 |

```sh
cad-workbench interference examples/overlap.json
```

这条命令预期返回 **2**，表示程序发现了实体重叠。把位移改为 12 mm 时，两板表面刚好接触，程序将该零件对标记为 `contact_or_close`，供人工复核。

## 换成自己的参数

### 修改孔位或套用模板

先复制一份 [plate.json](examples/plate.json)。长度统一用毫米。`origin` 表示板件左下角在图上的位置，孔心坐标相对这个角点填写。例如，左下角在 `[40, 20]`，第一个孔的局部坐标为 `[15, 15]`，实际孔心就落在 `[55, 35]`。

| 字段 | 填写方法 |
| --- | --- |
| `units`、`width`、`height`、`thickness` | 单位填 `"mm"`，宽度、高度和厚度均为正数。 |
| `holes` | 至少一个圆形通孔，每个孔填写 `x`、`y` 和直径 `diameter`。 |
| `min_edge_clearance` | 孔边到板边的最小允许净距。 |
| `min_hole_clearance` | 任意两孔边缘之间的最小允许净距。 |
| `layer` | 新图默认为 `"0"`。套用模板时必须指定已有、可见、未锁定且可打印的图层。 |

两个净距限制默认均为零。孔与孔相切或相交、孔接触板边或越界时，程序仍会拒绝输出。向现有图纸添加板件时，在 `plate` 命令后加 `--template template.dxf`，输出另存为新文件。模板需为 R2000 至 R2018 文本 DXF，`$INSUNITS` 明确为 4，图层引用有效，同时保留 `0` 和 `Defpoints` 图层。请自行确认插入位置与模板原有内容是否冲突。

### 核对明细表与装配图

```sh
cad-workbench bom examples/bom.csv --assembly examples/assembly.dxf
```

[明细表](examples/bom.csv)列了两块板。[装配图](examples/assembly.dxf)中有两个并排放置的 `PLATE` 图块，便于核对数量。前面的 STEP 干涉示例采用上下叠放的另一种布置。

CSV 表头保留 `图号`、`名称`、`数量`、`零件图` 四列，可增加 `块名`。支持 UTF-8 和 GB18030 编码，零件图相对路径从 CSV 所在目录算起。程序会检查图号、数量和零件图文件是否存在且非空。加上 `--assembly` 后，还会按块名核对装配 DXF 模型空间的顶层插入数量，矩形阵列按行列数相乘。嵌套块不会展开。

### 描述 STEP 装配

一份装配文件可包含 2 至 64 个实例。每个实例填写唯一的 `id`、装配目录内的 STEP 相对路径 `file` 和平移量 `xyz`。可选的 `rxyz` 是角度值，先绕过世界原点的固定 X、Y、Z 轴依次旋转，再平移。JSON 报告列出距离最近的分离零件对，以及最多 40 对重叠或接近的零件。批量处理时请查看 `truncated` 是否为真。

## 命令速查

用 `cad-workbench --help` 查看命令列表，或用 `cad-workbench plate --help` 查看单条命令。也可使用 `python -m cad_workbench`。Windows 用户可以使用附带的 `Cad.ps1`。检查结果以 JSON 输出，下表列出非零退出码的含义。

| 命令 | 用途 | 非零退出码 |
| --- | --- | --- |
| `plate` | 生成 DXF，可选 STEP | 1 表示参数或导出错误 |
| `inspect` | 读取 DXF 单位、图层和图元数量 | 2 表示图层异常，1 表示读取失败 |
| `render` | 将模型空间或 `--layout NAME` 指定的布局转为 SVG | 1 表示渲染失败 |
| `bom` | 核对 CSV 明细及可选的装配块数量 | 1 表示发现差异，2 表示输入错误 |
| `interference` | 检查一个 STEP 装配姿态 | 2 表示实体重叠，1 表示输入或几何错误 |
| `doctor` | 列出 Python 和 CAD 依赖版本 | 1 表示缺少基础依赖 |

公开版直接读取 DXF。使用 DWG 时，请先在 CAD 软件中另存一份 DXF。SVG 仅用于预览。检查范围限于输入的几何和单一装配姿态，加工前仍需分别核对公差、配合、运动行程与正式图纸。

## 开发与测试

在仓库根目录运行 `python -m unittest discover -s tests -v`。测试使用合成零件和临时目录。基础版会跳过需要三维依赖的测试，安装 `".[step]"` 后即可运行完整测试。报告问题时，请附上复现命令、`doctor` 输出和最小合成样例，避免上传客户图纸。

采用 [MIT 许可证](LICENSE)。
