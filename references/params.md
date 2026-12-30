# `hand-drawn-clock-photo` 参数与配置说明

本文件规定 `scripts/render.py` 接受的完整 JSON 参数、时刻计算规则、错误码与随包资产清单。

## 1. JSON 字段规范

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `photos` | `string[]` | 是 | — | 1 张背景照片的工作区相对路径（亦兼容 `photo` 字符串）。 |
| `text` | `string[]` | 否 | `["TickTape", "10:40"]` | `[底部签名, "HH:MM"]`；亦支持独立字段 `signature` 与 `time`。 |
| `focus` | `number[]` | 否 | `[0.50, 0.50]` | 全幅底图 cover 裁切焦点 `[fx, fy]`（0～1）。 |
| `dial_center` | `number[]` | 否 | `[540, 681]` | 表盘中心坐标（1080×1440 像素基准；若两值均在 `0..1` 则按画布比例解析；亦兼容 `dialCenter`）。 |
| `dial_scale` | `number` | 否 | `1.0` | 表盘缩放倍数，范围 `[0.65, 1.25]`（亦兼容 `dialScale`）。 |
| `tint_alpha` | `number` | 否 | `0.22` | 底图暗调压色不透明度（默认 `#131017` 22% 配轻度暗角），提升手绘线条对比度。 |
| `hand_mode` | `string` | 否 | `"continuous"` | `"continuous"` 时针按 `30*(h%12) + 0.5*m` 连续偏转；`"step"` 时针仅按整点 `30*(h%12)` 指向（亦兼容 `handMode`）。 |
| `stroke_palette` | `object` | 否 | `{"frame":"#5fc7ed","numbers":"#f3fc88","hands":"#f3fc88","pivot":"#59c8f0","signature":"#ffffff","tint":"#131017"}` | 表盘轮廓、手绘数字、指针、轴心圆点与签名配色（亦兼容 `strokePalette` / `palette`）。 |
| `width` / `height` | `integer` | 否 | `1080` / `1440` | 输出 PNG 尺寸（3:4 竖版）。 |
| `seed` | `integer` | 否 | `303` | 确定性随机种子（控制手绘表盘与数字笔画的轻微有机抖动）。 |
| `output_name` | `string` | 否 | `"hand_drawn_clock_photo.png"` | 输出目录内的 PNG 文件名。 |

## 2. 时刻解析与角度公式

- 仅解析用户传入或默认的静态 `HH:MM`（小时 `0–23`、分钟 `0–59`），绝不读取系统实时时钟。
- 以正上方 12 点为 `0°` 顺时针计量：分针角 `6 * m`，时针角默认 `30 * (h % 12) + 0.5 * m`。

## 3. CLI 调用与 stdout 返回

```text
python3 '<包路径>/scripts/render.py' --out '<输出目录>' --config-json '{"photos":["input/scene.jpg"],"text":["TickTape","10:40"]}'
```

同时支持 `--config <path>`（或 `--config -`）。成功时 `stdout` 输出单行 JSON：

```json
{
  "status": "success",
  "artifact": {"relative_path": "out/hand_drawn_clock_photo.png", "format": "png", "width": 1080, "height": 1440},
  "checks": {"glyph_coverage": "ok", "external_network_urls": 0},
  "visual_review": "not_performed"
}
```

## 4. 常见错误码与内置字体许可

- `INVALID_TIME_FORMAT`：传入时刻不符合 `HH:MM` 或超出有效范围，请修正为合法时刻如 `"10:40"`。
- `INVALID_CONFIG_JSON` / `MISSING_PHOTO` / `PHOTO_NOT_FOUND` / `PHOTO_DECODE_ERROR`：核对 JSON 语法及照片相对路径后最多修正重跑 1 次。
- 内置字体 `assets/fonts/Schoolbell-Regular.ttf`、`assets/fonts/IndieFlower-Regular.ttf`、`assets/fonts/ZCOOLKuaiLe-Regular.ttf` 均采用 SIL Open Font License 1.1（完整协议见 `assets/fonts/OFL.txt`）。
