# Bundled third-party files

These files are copied from npm packages so that HosTars works without any external CDN
(many networks cannot reach Google Fonts, jsDelivr or unpkg reliably).

| File | Package | Version | License |
|---|---|---|---|
| chart.umd.js | chart.js | 4.4.7 | MIT |
| lucide.min.js | lucide | 0.469.0 | ISC |
| jalalidatepicker.min.js / .css | @majidh1/jalalidatepicker | 1.0.0 | MIT |
| fonts/Vazirmatn-FD-*.woff2 | vazirmatn (Farsi-Digits build) | 33.0.3 | SIL OFL 1.1 (see fonts/OFL.txt) |

The Farsi-Digits font build shows the digits 0-9 as Persian digits, so numbers, prices and
dates look Persian everywhere without changing the stored values.
