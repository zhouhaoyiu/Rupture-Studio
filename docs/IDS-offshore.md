# IDS 海域格林函数库

[下载 IDS-offshore.zip](https://github.com/zhouhaoyiu/Rupture-Studio/releases/download/v1.0.0/IDS-offshore.zip) · [返回震源工坊](../README.md)

这是为张勇团队 IDS 2020 随包算例计算的速度格林函数。原包提供了 `green/offshore.inp`。这里用 [PyGRNwang 2.1.5](https://pypi.org/project/pygrnwang/2.1.5/) 中的 SPGRN2012 在 Apple 芯片 Mac 上重新建库。建库时保留完整的震源深度表，在外层循环按深度索引分配计算。单独建一层可能改变地球模型的分层，不能直接拼进这套库。

## 在震源工坊中打开

1. 将压缩包完整解压。把 `IDS-offshore` 文件夹放在 Mac 应用或 Windows 的 `RuptureStudio.exe` 旁边。
2. 选择「IDS 自动反演」，进入「模型与观测」。如果没有自动识别，在「格林函数库」中选 `IDS-offshore/green_func`。选到能看见 `GreenInfo.dat` 的那一层。
3. 点「查看」，切换震源深度、震中距和分量。可先选 43 km，再切换距离，观察到时和振幅如何变化。

| 参数 | 取值 |
|---|---|
| 震源深度 | 1 至 99 km，每隔 2 km 一层，共 50 层 |
| 距离 | 0 至 1500 km，共 501 个非等距采样点 |
| 每个距离点 | 10 道基本速度响应，每道 2048 个单精度样点 |
| 时间采样间隔 | 0.25 s |
| 截止频率 | 0.60 Hz |

## 核对下载

单个 ZIP 文件共 2,054,456,743 字节。macOS 可用 `shasum -a 256 IDS-offshore.zip`，Windows PowerShell 可用 `Get-FileHash IDS-offshore.zip -Algorithm SHA256`。两者应得到相同的 SHA-256 值。

```text
850e5f2f4ffeb8ecd09f90cf8d760e18bab523146454c66dc4be9cb0507a2300
```

压缩包里的 `manifest.json` 列出了分层校验值。`original_offshore.inp` 保留原作者示例中的路径，重建时用相对路径版 `offshore.inp`。完整的 50 个深度文件共 513,024,000 个响应样点，均为有限数。零距离处每层有 6 道全零记录，详见 `verification.json`。

## 适用范围

这套库对应 IDS 示例的速度模型、距离和频带。换研究区时要重新检查震源深度、所有子断层到台站的距离以及地下结构。联合反演 2026 使用的远震缓存需要单独准备。

建库时，50 层都出现过无效运算、除零和下溢标志。与原版 EXE 的对照只覆盖少量试算，尚未逐层验证物理精度。文件校验用于确认传输完整性。
