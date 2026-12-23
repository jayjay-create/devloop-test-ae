<!-- devloop: 0.242.0 508737215 -->
# Coding standards

- A test of behaviour with several variants (encodings, signs, blanks on either side, number types) uses an input on which the wrong variant gives a different result.
- Input read from a file that does not have the expected shape is rejected with a message; only what the spec allows to be ignored (empty lines, surrounding blanks, further columns) is dropped silently.
- A page shows words and amounts unbroken at a width of 320 px, which zooming gives, also with a seven-digit amount.
- A rewrite of a file the users share keeps its access mode.
- A form refused for one input comes back with everything typed.
- Where a page could not read part of its input, it says nothing that holds only for complete input (no all-clear, no "there is nothing").
