# 震源工坊 · Rupture Studio

**地震破裂过程反演与应力变化分析**　[下载 Mac 版](https://github.com/zhouhaoyiu/Rupture-Studio/releases/download/v1.0.0/Rupture-Studio-macOS-arm64.zip)　[下载 Windows 版](https://github.com/zhouhaoyiu/Rupture-Studio/releases/download/v1.0.0/Rupture-Studio-Windows-x64.zip)　[IDS 格林函数库](docs/IDS-offshore.md)

震源工坊为张勇团队发布的五套程序提供中文桌面界面。可以在表格里检查断层几何与观测权重，运行反演，沿时间轴查看断层各处的滑移，再把带有破裂时程的结果传给 [CGFD3D Desk](https://github.com/zhouhaoyiu/CGFD3D-Desk)。

![联合反演 2026 随包算例的两段断层，颜色表示滑移量，单位为米](docs/images/fault.png)

## 先看一次破裂过程

打开软件，点左下角的「运动学反演」。图中的两段断层共划分为 468 个子断层。点「播放」，或者把时间条拖到 40 s 左右，再缓慢向右移动，观察第二段断层上的滑移怎样累积。

![上图为断层展开后的滑移分布，下图为随时间变化的地震矩释放速率](docs/images/slip.png)

虚线标出两段断层的交界。**上图的颜色表示累计滑移量，下图的峰值表示地震矩释放最快的时刻。** 下方曲线越过峰值后，只要局部断层仍在滑动，上方的颜色就还会变化。

点图左上角的下拉框切换到「三维断层」。左键旋转，右键平移，滚轮缩放，双击复位。断层接近侧对视线时会显得很窄，选择「正对断层」可以看清滑移区。

## 安装与计算环境

| 使用场景 | 准备工作 |
| --- | --- |
| macOS · Apple 芯片 | 解压后打开 `Rupture Studio.app`。应用采用本地签名，未做 Apple 公证 |
| Windows x64 | 完整解压，运行 `RuptureStudio.exe`。保留旁边的 `app` 和 `runtime` 文件夹 |
| 浏览随包结果 | 电脑安装宋体（SimSun）和 Times New Roman，无需 MATLAB |
| 运行联合反演或 IDS | 从[张勇团队程序发布页](https://pku-geophysics-source.group/htmls/models.html)取得原程序，在「计算环境」里选择程序目录和已授权的 MATLAB |
| 计算应力变化 | 指定 [DynCFS](https://github.com/Zhou-Jiangcheng/dyncfs) 目录及其 Python 解释器，按原程序要求安装 PyGRNwang 等依赖 |

[Releases](https://github.com/zhouhaoyiu/Rupture-Studio/releases/tag/v1.0.0) 中有平台安装包和 SHA-256 校验值。Mac 上已试运行桌面端、算例和联动导出。Windows 包已检查文件完整性，尚未完成 Windows 实机计算测试。

## 配置一次联合反演

![联合反演 2026 的双断层几何设置，包含震中位置、深度、走向、倾角和起破点](docs/images/geometry.png)

1. 在「计算模块」选择「联合反演 2026」，进入「模型与观测」。震中坐标先纬度、后经度。起破点的行沿倾向，列沿走向，编号从 1 开始。
2. 在「观测与权重」里选择要使用的数据，权重为 0 的分量不参与反演。换地震时先核对断层锚点、采样率、时间窗和格林函数缓存。
3. 点「检查输入」，用「保存参数」保存 `.rupture` 工程。工程记录参数和路径，迁移到另一台电脑时要一起带上输入文件。
4. 点「开始计算」，在「计算记录」查看日志。完成后进入「结果分析」。读入的结果含有配套观测与合成值时，可逐道查看波形拟合，或对照 GNSS、InSAR 的观测和残差。

| 模块 | 原程序入口 | 主要输入与结果 |
| --- | --- | --- |
| 联合反演 2026 | `mainInversion.m` | 单段或双段断层、波形与地表形变，求运动学或静态滑移 |
| 单断层 2024 | `joint_invt.m` | 单个断层面和起破点，查看滑移与破裂时程 |
| 多断层 2024 | `joint_invt_pro.m` | 分段几何与对应的格林函数，查看各段滑移 |
| IDS 自动反演 | `main_autoinv.m` | 事件清单、强震动记录和格林函数库，求破裂过程 |
| DynCFS | `dyncfs/main.py` | 震源断层、接收断层及介质参数，计算静态或动态库仑应力变化 |

| 两段断层各自在何时释放地震矩 | 鲁甸算例在 5 km 深度的静态应力变化 |
| :--- | :--- |
| [![震源时间函数](docs/images/moment-rate.png)](docs/images/moment-rate.png) | [![定深应力变化](docs/images/stress.png)](docs/images/stress.png) |

## IDS 格林函数库

[下载完整库 · IDS-offshore.zip](https://github.com/zhouhaoyiu/Rupture-Studio/releases/download/v1.0.0/IDS-offshore.zip)　[建库参数、验证范围和校验值](docs/IDS-offshore.md)

按 IDS 2020 原包的 `offshore.inp` 重新计算，包含 50 个震源深度、501 个距离点，每个距离点有 10 道基本速度响应。解压后在「IDS 自动反演」中选中 `IDS-offshore/green_func`。这套库用于对应的 IDS 算例，联合反演 2026 需要另备匹配的远震缓存。

![深度 43 km，指定距离 200 km 时的格林函数及各分量时程](docs/images/greens.png)

距离网格并非等距。上图输入 200 km，右下角显示实际读取的是 199.257 km。核对两套波形时，先看两边是否取到了相同的距离点和起始时间。建库时出现过浮点告警，尚未与原版 EXE 做全库逐层对照。

## 把破裂过程传给 CGFD3D

打开一份运动学或 IDS 结果，进入「CGFD3D 联动」。点「导出计算文件」会写出 `case.json`、分布式震源 `distributed.nc`、子断层清单 `sources.csv` 和核对记录 `conversion.json`。点「传入 CGFD3D」可继续设置正演模型。

静态滑移只给出破裂结束后的位移，缺少各子断层随时间的变化，无法直接生成动态震源。通用算例使用均匀介质和三个示范点，运行新模型前请重新设置介质与台站。

<details>
<summary>从 Python 源码运行</summary>

使用 Python 3.12，在仓库根目录用已激活的虚拟环境运行。

```sh
python -m pip install -r requirements.txt
python prepare_examples.py "/path/to/Rupture-Studio-macOS-arm64.zip"
python app/launcher.py
```

源码方式可查看结果并设置原程序。Mac 版内置的 SPGRN2012 建库工具随应用包提供，使用该工具需要 Apple 芯片和 macOS 26 或更新版本。也可以直接读取预计算库。

源码仓库不重复存放较大的合成波场文件和 43 km 单层对照记录。第二条命令从同版本的桌面 ZIP 导入这些示例，Mac 和 Windows 包任选一个。请将示例路径换成实际下载位置。直接使用桌面版时可以跳过这一步。

</details>

## 算例与署名

桌面端由 [Haoyu Zhou](https://github.com/zhouhaoyiu) 维护。反演算例取自[张勇团队发布包](https://pku-geophysics-source.group/htmls/models.html)，鲁甸示例采用 [DynCFS](https://github.com/Zhou-Jiangcheng/dyncfs) 随包模型。公开示例保留复算得到的震源和应力结果，未附原始观测、个人工程或完整的第三方程序包。示例中的误差值对应原算例，不能据此判断新事件的反演精度。

原程序、数值方法与数据归各自作者和提供方所有。使用时请按所用版本引用。SPGRN2012 与 [PyGRNwang](https://github.com/Zhou-Jiangcheng/pygrnwang) 的来源及随包组件许可见 [notices](app/notices)。
