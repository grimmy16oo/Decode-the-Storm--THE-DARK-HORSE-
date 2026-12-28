# Decode the Storm

**Team DD-2026-3AE9B691** · Decode December Final Round · SkyFleet 2.1.0

An online drone fleet controller for disaster relief deliveries. The planner weighs deadlines and cargo freshness against flight energy, shifting winds, storms, charging outages and no-fly zones.

[বাংলা নির্দেশিকা](START_HERE_BANGLA.md) · [Round guide](Decode_the_Storm_Final_Round_Guide.pdf) · [Strategy](docs/STRATEGY_AND_ARCHITECTURE.md) · [Benchmarks](docs/FINAL_BENCHMARK_REPORT.md) · [Tests](docs/TEST_RESULTS.md)

## Run locally

Use Python 3.12 to match the tested environment. The controller needs no third-party packages. Open a terminal in the folder containing `run.py`. On Windows, use `py` if needed.

```sh
python run.py --all --no-snapshots
python run.py --bot DD-2026-3AE9B691.py --check --all
python run.py --scenario pub_03_cold_chain_surge --view
```

The default [bot.py](bot.py) and the [team submission](DD-2026-3AE9B691.py) are identical. If you edit the team file, copy it to `bot.py` again before running the default command. The original starter lives in [tools/starter_bot.py](tools/starter_bot.py).

## Public benchmark

| Scenario | Score | Delivered | On time |
| --- | ---: | ---: | ---: |
| Valley Ops | 711.84 | 95 / 145 | 93 |
| Gale Corridor | 701.20 | 105 / 155 | 101 |
| Cold Chain Surge | 714.58 | 117 / 160 | 110 |
| Frontier Relay | 628.91 | 76 / 145 | 73 |
| **Public aggregate** | **671.07** | **393 / 605** | **377** |

The aggregate weights the mean at 70% and the lowest score at 30%. All four runs finished with zero crashes, no-fly zone violations and invalid actions. Private maps remain unseen.

## Replay and compare

Open [viewer/index.html](viewer/index.html) locally and drag in a JSON file from [replays](replays/). To compare the two Valley Ops runs, load the final replay first, then select **… → Compare runs** and choose the starter replay. Press **V** for presentation mode. Running with `--view` replaces the working copy in `viewer/replay.json`. The five archived replays remain available.

## Additional tests

```sh
python run.py --bot tools/starter_bot.py --all --no-snapshots
python tools/evaluate.py bot.py --nopub --syn 14 --off 8211
```

The second command runs a local generator on seeds 8211–8224. Use this tool only with trusted local code. The official sandbox check runs through `run.py`.

## Project and submission

[Participant guide](PARTICIPANT_GUIDE.md) · [API](docs/API_REFERENCE.md) · [Rules](docs/RULES_AND_SCORING.md) · [Viewer controls](docs/DEBUGGING_AND_TOOLING.md)

The organizer's runner, engine, public maps and viewer assets are unchanged. The participant guide describes the original starter layout. This repository includes the team's controller, replay examples and testing tools. AI assisted development, testing and documentation.

Keep the repository private during competition unless the organizers authorize sharing. The round guide requests the single team-named Python file and a separate 3–5 minute video with your own voice or written captions.
