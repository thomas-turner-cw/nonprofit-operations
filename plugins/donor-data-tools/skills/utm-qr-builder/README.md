# UTM + QR Builder

A single-file, offline tool for building UTM-tagged links and QR codes with a consistent tagging vocabulary.

## Use it
Open `utm-qr-builder.html` in any browser — no install, no internet needed. Pick a Channel, fill URL + Source + Campaign (and Medium, except for Organic Social), then copy the link or download the QR PNG.

## Share it
It's one file. Send `utm-qr-builder.html` by chat or email, put it in shared storage, or host it at an internal URL. Everything runs locally in the browser.

## Keep tagging consistent
- The Channel/Source/Medium/Campaign dropdowns come from the approved lists in the `CONFIG` block at the top of the file. The shipped values are examples. Replace them with your own before first use.
- Live warnings flag uppercase, spaces, and values not in the approved lists.
- "Copy as Library row" copies the 7 fields tab-separated (Channel→Content) so you can paste them into a spreadsheet and keep an append-only log of every link built.

## Tests
Open `utm-qr-builder.html?selftest`. A panel at the top runs all link-assembly and validation cases and shows `N / N PASS`.

## Manual checklist
- [ ] Loads with no network (turn off wifi, open file).
- [ ] Each Channel selectable; hint text updates.
- [ ] Organic Social: Medium can be blank, no "required" warning, `*` hidden.
- [ ] Paid channels: blank Medium warns "required".
- [ ] Uppercase / space / not-in-list each warn.
- [ ] QR scans to exactly the built URL.
- [ ] Copy link, Copy as Library row, Download PNG all work.
