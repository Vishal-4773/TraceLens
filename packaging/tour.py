"""Create a one-file demo that runs offline in a modern browser."""

import base64
import html
import sys
from pathlib import Path

docs = Path(__file__).resolve().parents[1] / "docs"
text = (docs / "index.html").read_text(encoding="utf-8")
text = text.replace('href="assistant.png"', 'href="#screen" id="screen"').replace(
    'src="assistant.png"',
    'src="data:image/png;base64,'
    + base64.b64encode((docs / "assistant.png").read_bytes()).decode()
    + '"',
)
text = text.replace(
    "Open the screenshot to zoom.", "Use your browser zoom to enlarge the screenshot."
)
for filename, key in (("alert-quality.html", "lab"), ("release-review.html", "report")):
    text = text.replace('href="' + filename + '"', 'href="#' + key + '"')
    inner = html.escape((docs / filename).read_text(encoding="utf8"), quote=True)
    text = text.replace(
        "</body>",
        f'<div class="overlay" id="{key}"><a href="#home">← Back to TraceLens</a><iframe title="Interactive {key}" srcdoc="{inner}"></iframe></div></body>',
    )
text = text.replace("<body>", '<body id="home">').replace(
    "</style>",
    """
.overlay{display:none;position:fixed;inset:0;background:#0c273b;z-index:5}
.overlay:target{display:flex;flex-direction:column}
.overlay>a{padding:12px 4%;color:#9af0dd}.overlay iframe{flex:1;border:0;width:100%;background:white}
body:has(.overlay:target){overflow:hidden}
#screen:target img{outline:3px solid #62ccb7}
</style>""",
)
Path(sys.argv[1]).write_text(text, encoding="utf-8")
