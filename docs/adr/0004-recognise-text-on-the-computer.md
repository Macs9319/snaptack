# Recognise text on the computer, never online

Snaptack will copy text out of snips and pins. It uses Tesseract, which Ubuntu
packages and which works without a network.

Online services and large AI models read difficult images better. But snips can
show anything on the screen, and using a service would send them to a company.
Snaptack promises that it makes no network connections, and we keep that promise
rather than gain accuracy.

## Consequences

- Recognition is weaker on handwriting, photos and low contrast. Users correct
  mistakes where they paste the text.
- Each language is a separate Ubuntu package that has to be installed.
