# Historical blocking sleep benchmark

Five repositories new to this benchmark, eight pinned files, 14 genuine changes from time.sleep to awaited asyncio.sleep. GitHub commit search targeted that pattern after freezing fb493e1. We selected direct Python replacements, including tests and learning exercises. Path-of-Modifiers accounts for eight sites. Other projects are python-ml-dali, alx-backend-python, airbnk_mqtt and atlas-web_back_end. [Pins and hashes](../../../backend/delay_cases.json) identify both revisions. No injected bugs or paid services.

| Run | Detected | Passed isolated repair check |
|---|---:|---:|
| [74ef4b1](before.json) | 0/14 | 0/14 |
| [fb493e1](frozen.json) | 14/14 | 12/14 |
| [After multiline support](final.json) | 14/14 | 14/14 |

Only the frozen comparison measures performance before seeing these cases. The last row retests the same data. Neither updated run flagged blocking sleeps in the eight upstream corrected files. This narrow sample cannot estimate general precision or repository-wide recall.

The harness scans each original file and gives the rule-based patcher the location of each matching diagnostic. Missing detections count as misses. Each edit independently passes syntax and Git applicability checks. The harness compares the operation and argument with upstream and runs the extracted statement with controlled inputs. The original must block a queued callback and the patch must let it run while preserving at least 98% of the requested wait. Other sites in the file remain unchanged.

[Additional checks](functions.json) run five reviewed function bodies from three repositories before and after the generated edits. Each pair records whether the callback ran. Device IO uses mocks and the async generator check covers its first yield. These tests exclude application startup, real hardware and complete upstream suites.

With Python 3.12 and local.txt installed, run from backend without optimization flags. The first command caches public sources. For earlier versions run the same scripts against the corresponding app checkout.

```sh
python real_delays.py data/accuracy/delays /tmp/results.json
python delay_functions.py data/accuracy/delays
```
