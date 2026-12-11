# Water and energy: the three methods

Anthropic publishes no energy or water figure per token or per reply. The card shows three published methods side by side, because they count different things. The card has no joke line.

| Method | Energy | Water | Source |
|---|---|---|---|
| Measured per reply | replies × 0.24 Wh | replies × 0.26 mL (on-site cooling only) | Google, "Measuring the environmental impact of delivering AI at Google scale", Aug 2025, arXiv 2508.15734. Median Gemini Apps text prompt, full serving stack including idle chips and overhead. |
| Per token | tokens weighted by type × 0.15 / 0.4 / 1.0 Wh per 1,000 weighted tokens (low / mid / high) | kWh × 0.55 L/kWh | Energy: Epoch AI, "How much energy does ChatGPT use?", 2025 (about 0.3 Wh for a typical query, much more for long inputs). Water: Li, Yang, Islam, Ren, "Making AI Less Thirsty", arXiv 2304.03271v5, Table 1, U.S. average on-site WUE. |
| Per token, plus power plants | same kWh | kWh × (0.55 + 1.17 × 3.14) L/kWh | Li et al. v5 Table 1: U.S. average PUE 1.17, EWIF 3.142 L/kWh, citing WRI 2020 ("Guidance for calculating water use embedded in purchased electricity"). |

Weighting: output tokens count 1. Fresh input and cache writes count 0.1 / 0.2 / 0.3. Cache reads count 0.001 / 0.005 / 0.025. Cache reads dominate heavy Claude Code use, so this weight drives most of the range.

Why the per-reply figure is a floor: Google's median prompt is a short chat turn. A Claude Code reply often reads a long context, so it costs more.

Comparisons:
- 500 mL bottle of water. Li et al. use the same unit.
- Kettle boil: heating 1 L of water from 20 °C to 100 °C takes 4.186 kJ/kg/K × 80 K = 335 kJ = 0.093 kWh, rounded to 0.1 kWh with losses.

Not used: shower and coffee comparisons. A cup of coffee's 130–140 L is over 99% rain on the farm and its method is disputed, so it is a different kind of water.
