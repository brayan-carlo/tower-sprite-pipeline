## macOS setup and gallery validation

The local gallery can also be checked on macOS using Python 3.12 and Pillow.

The following setup was tested on macOS 26.6.2 using zsh.

```bash
git clone https://github.com/brayan-carlo/tower-sprite-pipeline.git
cd tower-sprite-pipeline

mkdir -p ~/.venvs
python3.12 -m venv ~/.venvs/tower-sprite-pipeline
source ~/.venvs/tower-sprite-pipeline/bin/activate

python -m pip install -r requirements.txt
python -B examples/build.py --check
```

### Tested environment

- Operating system: macOS 26.6.2
- Shell: /bin/zsh
- Python: 3.12.16
- Pillow: 12.3.0

### Gallery validation results

| Example | Dimensions | Frames | Timing | Playback |
|---|---|---|---|---|
| quarry-guardian | 1254 × 1254 | 8 | 100 ms | Loop |
| copperback-boar | 860 × 768 | 8 | 100 ms | Loop |
| zombie-sword | 1254 × 1254 | 8 | 150 ms | One play |
| wolf-bite | 216 × 231 | 8 | 150 ms | One play |

Validation command:

```bash
python -B examples/build.py --check
```

All four gallery examples passed validation on macOS.

