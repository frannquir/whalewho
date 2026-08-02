// Mirrors the backend's SolanaAddress validator (app/schemas/common.py): base58,
// 32-44 chars, decodes to exactly 32 bytes.
const BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
const BASE58_PATTERN = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;

function base58Decode(value: string): Uint8Array {
  let num = 0n;
  const base = 58n;
  for (const char of value) {
    const digit = BASE58_ALPHABET.indexOf(char);
    num = num * base + BigInt(digit);
  }
  let hex = num.toString(16);
  if (hex.length % 2) hex = `0${hex}`;
  const bytes = hex.match(/.{2}/g)?.map((byte) => parseInt(byte, 16)) ?? [];
  const leadingZeros = value.length - value.replace(/^1+/, "").length;
  return new Uint8Array([...new Array(leadingZeros).fill(0), ...bytes]);
}

/** True when the string is a well-formed Solana address or mint (base58, decodes to 32 bytes). */
export function isValidSolanaAddress(value: string): boolean {
  const trimmed = value.trim();
  if (!BASE58_PATTERN.test(trimmed)) return false;
  try {
    return base58Decode(trimmed).length === 32;
  } catch {
    return false;
  }
}
