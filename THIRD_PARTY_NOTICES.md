# Third-party notices

The [MIT license](LICENSE) covers the Papyrus source code. Dependencies, bundled
libraries and downloaded model weights have their own terms. Check the license
files supplied with the versions you install or redistribute.

## PDF processing

- [PyMuPDF](https://pypi.org/project/PyMuPDF/1.27.2.3/) and
  [PyMuPDF4LLM](https://pypi.org/project/pymupdf4llm/1.27.2.3/) offer the GNU
  AGPL v3 or a commercial license from Artifex.
- [PyMuPDF Layout 1.27.2.3](https://pypi.org/project/pymupdf-layout/1.27.2.3/),
  when installed, offers the PolyForm Noncommercial License or a commercial
  license from Artifex.

## Optional OCR

The `heavy` extra installs Marker. Its code and model weights have separate
licenses that vary by release.

| Marker release | Code | Model weights |
| --- | --- | --- |
| [1.8.2](https://pypi.org/project/marker-pdf/1.8.2/) | GPL-3.0-or-later | CC BY-NC-SA 4.0 with exceptions described in the release notes |
| [2.2.1](https://pypi.org/project/marker-pdf/2.2.1/) | Apache-2.0 | Modified [AI Pubs Open RAIL-M](https://github.com/datalab-to/marker/blob/master/MODEL_LICENSE) |

Check the terms for the specific weights you download, including any limits on
commercial use.

## Other runtime dependencies

| Package | License |
| --- | --- |
| [MarkItDown](https://github.com/microsoft/markitdown/blob/main/LICENSE), [python-docx](https://pypi.org/project/python-docx/), [Tomli](https://pypi.org/project/tomli/) | MIT |
| [python-magic](https://pypi.org/project/python-magic/), [python-magic-bin](https://pypi.org/project/python-magic-bin/) | MIT for the Python bindings. Check the notices for the accompanying libmagic library. |
| [Click](https://pypi.org/project/click/) | BSD-3-Clause |
| [NumPy](https://pypi.org/project/numpy/) | BSD-3-Clause for the main library. See the installed package for additional component licenses. |
