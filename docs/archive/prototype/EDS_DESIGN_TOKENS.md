# GovHub EDS visual baseline

This baseline was extracted from the 16 supplied screenshots in `/Users/anikaitkadamb/Documents/design params`. The browser, Teams, Figma chrome, cursors, and remote-desktop UI visible in those captures are not design references and were excluded.

## Treatments

- `#eds-colors`: Elevance color and brand treatment. Existing layout, dimensions, spacing, and corner geometry remain intact.
- `#eds-full`: Elevance color and brand treatment plus EDS component geometry, typography, sizing, tabs, badges, form controls, timelines, and surface density.
- No hash: established GovHub application treatment.

The switcher on every surface changes treatment without reloading, and persona links carry the selected treatment across pages.

## Extracted foundation

| Purpose | Value |
| --- | --- |
| Brand/base blue | `#0079C2` |
| Primary action / info | `#286CE2` |
| Dark data blue | `#245AA6` |
| Bright data cyan | `#009FFE` |
| Pale blue surface | `#E1EBFF` |
| White | `#FFFFFF` |
| Canvas gray | `#F7F7F7` |
| Light gray | `#EEEEEE` |
| Border gray | `#CCCCCC` |
| Muted gray | `#656565` |
| Deep gray | `#313133` |
| Black | `#000000` |
| Data green | `#37A66A` |
| Data slate | `#37475A` |
| Data magenta | `#CB2A73` |
| Success | `#108C06` |
| Warning | `#B58700` |
| Error | `#D9144B` |

The reference typeface is `ElevanceSans`. Because the screenshots did not include a distributable font asset, the shell declares `ElevanceSans` first and uses Arial/Helvetica as local fallbacks.

## Extracted component language

- Desktop body: 16px; 28px default line height, 24px compact line height.
- Desktop headings: 60/72, 46/60, 36/54, 28/42, 24/36, 20/30, and 18/28.
- Mobile headings: 40/56, 32/48, 24/40, 22/34, 18/28, and 16/24.
- Primary and secondary action buttons: capsule geometry, approximately 44px tall, blue solid or blue outline.
- Inputs: flat white surfaces, neutral border, minimal corner radius, 44px minimum height.
- Cards and dialogs: flat, thin neutral border, minimal corner radius, little or no shadow.
- Tabs: flat row with a blue active underline.
- Badges: compact rectangular labels rather than rounded pills.
- Alerts: solid or outlined horizontal bands using success, warning, error, and info colors.
- Progress/timelines: thin connected rails with circular milestones and blue active state.
