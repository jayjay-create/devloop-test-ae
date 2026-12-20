<!-- devloop: 0.229.0 -->
# Coding standards

- A test of behaviour with several variants (encodings, signs, blanks on either side, number types) uses an input on which the wrong variant gives a different result.
- Input read from a file that does not have the expected shape is rejected with a message; only what the spec allows to be ignored (empty lines, surrounding blanks, further columns) is dropped silently.
