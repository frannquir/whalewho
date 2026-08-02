/** Truncates a base58 address/signature to "first…last" for display. */
export function truncateAddress(value: string, chars = 4): string {
  if (value.length <= chars * 2 + 1) return value;
  return `${value.slice(0, chars)}…${value.slice(-chars)}`;
}
