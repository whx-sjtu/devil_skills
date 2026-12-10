# Chart config schema

One config drives all three charts (two interactivity views + TCO). Paths inside
it resolve relative to the config file, so a config can live next to its data.

```jsonc
{
  "out_dir": "out",                  // where PNGs land, relative to this file
  "data": [
    {"file": "kimi_k3_ref.json"},              // dict: {series_key: [points]}
    {"file": "kimi_k3_ours.json", "key": "ours"} // bare list -> this key
  ],

  "y_key": "tput_per_chip",          // which field is the y axis (default)
  "y_label": "Token Throughput per Chip (tok/s/chip)",
  "y_max": 12500,                    // fixed so reruns stay comparable
  "y_tick_step": 1000,
  "y_tick_k": true,                  // 12000 -> "12k"
  "subtitle_extra": "reference series: InferenceX public API",
  "annotate_concurrency": true,
  "figsize": [13, 7.4], "dpi": 170, "legend_loc": "upper right",
  "theme": {"surface": "#0d0f12", "panel": "#14171c",
            "ink": "#e8eaed", "ink_muted": "#9aa0a8", "grid": "#252a31"},

  "series": [
    {
      "key": "b200",                 // must match a key in the data files
      "label": "B200 (Dynamo vLLM)", // printed on the curve AND in the legend
      "color": "#35C05A",
      "ls": "-", "marker": "o", "lw": 2.0, "ms": 6, "z": 3,
      "tco_rate": 1.73               // $/chip/hr, only used by plot_tco.py
    }
  ],

  // "charts" is OPTIONAL. Omit it and you get the two default views --
  // tok/s/chip against each interactivity definition -- titled with
  // "title_prefix" and written as "<out_prefix>tput_vs_e2e_norm_interactivity.png"
  // and "<out_prefix>tput_vs_interactivity.png". Write it only to plot something
  // else; it then replaces the defaults entirely.
  "title_prefix": "Kimi K3 AgentX",
  "out_prefix": "kimik3_",
  "charts": [
    {
      "x_key": "p90_ttft_ms",        // any emitted field
      "x_better": "lower",           // REQUIRED when low is the good end
      "out": "tput_vs_ttft.png",
      "xlabel": "P90 TTFT (ms) — lower is better",
      "title": "… — Token Throughput per Chip vs P90 TTFT",
      "note": "prefill responsiveness: p90(time to first token)"
    }
  ],

  "tco": {                           // OPTIONAL; plot_tco.py needs it, plot_curves.py ignores it
    "x_key": "p90_intvty",           // ONE definition for every series (default: p90_intvty)
    "out": "tco_vs_interactivity.png",
    "xlabel": "P90 Interactivity (tok/s/user)",
    "ylabel": "Total Tokens per $1 TCO (tok/$)",
    "title": "… — Total Tokens per $1 TCO vs P90 Interactivity",
    "y_max": 30, "y_tick_step": 2,   // y in millions of tokens per dollar
    "default_rate": 1.50             // used when a series omits tco_rate
  }
}
```

## Axes

Both axes are free — the scripts do not privilege any field. `x_key` is per chart,
`y_key` is shared by every chart in the config (the TCO chart derives its own y).
Whatever both converters emit can go on either axis:

| Key | Unit | Better |
|---|---|---|
| `p90_intvty` | tok/s/user, decode only | higher |
| `p90_e2e_norm` | tok/s/user, includes TTFT | higher |
| `tput_per_chip` | tok/s/chip, input + output | higher |
| `output_tput_per_chip` | tok/s/chip, generated only | higher |
| `p90_ttft_ms` | ms | **lower** |
| `p90_e2el_s` | s | **lower** |
| `conc` | agent clients | — |

**Declare the direction when the good end is the low one**: `"x_better": "lower"` on
the chart (or `"y_better"` at top level, or inside `tco`). The Pareto reduction
otherwise assumes higher-is-better and would keep exactly the wrong points — a TTFT
chart would show the slowest configuration as "optimal". The snippet above is a
worked case; `examples/kimi_k3_config.json` itself omits `charts` and takes the
defaults.

## Point schema

Both `fetch_reference.py` and `aiperf_to_series.py` emit the same object, so
reference and our-own series are interchangeable in `data`:

```json
{"conc": 12, "p90_intvty": 39.71, "p90_e2e_norm": 28.08, "tput_per_chip": 5474.72,
 "output_tput_per_chip": 42.43, "p90_ttft_ms": 3512.58, "p90_e2el_s": 42.19}
```

Extra fields are carried through and ignored (`id` from the API, `errors` and
`series` from the converter). A point missing the chart's `x_key` or `y_key` is
dropped from that chart, which is how a `--no-derived` fetch still renders the
decode-only view.

## Things worth setting deliberately

- **`y_max` fixed, not auto.** Two charts from different weeks are only comparable
  if the axis did not move under them.
- **`z`** — give our own series the highest value so it draws over the references.
- **A per-series `tco_label_anchor: [index, dx, dy]`** overrides automatic label
  placement in the TCO chart when the auto choice lands badly. `plot_curves.py`
  always places labels automatically (furthest point from every other curve).
