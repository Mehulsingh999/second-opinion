# Photo Router · Build #10

Day 9's text invoices were too easy: Claude Haiku read all 40 perfectly. Real bills arrive as photos.
Same 40 invoices, now as images in 3 quality levels:

| Quality | What it looks like |
| --- | --- |
| scan (10) | clean, straight, sharp |
| phone (15) | slight tilt, uneven light, a little blur |
| rough (15) | tilted, shadow, blurry, a smudge, a fold, a coffee ring, low-quality JPEG |

Same 4 strategies: Haiku only, Sonnet only, router by the model's confidence, router by code checks
(line = qty x price, lines add to subtotal, subtotal + tax = total). Results broken down by photo quality.

## Run (PowerShell, one line at a time)
```
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy C:\Users\Mehul\Downloads\model-router\model-router\.env .env
python diagnose.py
python compare.py --yes
streamlit run app.py
```
Full run costs about $1. The photos are already in data/photos (scripts/make_photos.py rebuilds them).
