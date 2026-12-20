<!-- devloop: 0.229.0 -->
# Coding standards

- A test of behaviour with several variants (encodings, signs, blanks on either side, number types) uses an input on which the wrong variant gives a different result.
- Input read from a file is rejected when it does not have the expected shape; no part of it is stripped, truncated or dropped without a message.
