import { describe, expect, it } from "vitest";
import { isValidSolanaAddress } from "./solana";

describe("isValidSolanaAddress", () => {
  it("accepts real mint and wallet addresses from the backend fixtures", () => {
    expect(isValidSolanaAddress("DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263")).toBe(true);
    expect(isValidSolanaAddress("86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY")).toBe(true);
    expect(isValidSolanaAddress("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v")).toBe(true);
  });

  it("rejects addresses with invalid characters (0, O, I, l)", () => {
    expect(isValidSolanaAddress("0ezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263")).toBe(false);
  });

  it("rejects the wrong length", () => {
    expect(isValidSolanaAddress("short")).toBe(false);
  });

  it("rejects empty input", () => {
    expect(isValidSolanaAddress("")).toBe(false);
  });
});
